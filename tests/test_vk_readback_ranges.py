"""Conservative eligibility and transfer-range coverage for opt-in readback."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import csrc  # noqa: E402


class ReadbackRanges(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc'), 'a host C compiler is required')
    def test_eligibility_and_range_capacity(self):
        dm = Path(__file__).resolve().parents[1] / 'nxnative/dm/android'
        core = (dm/'gfx_vk_core.c').read_text(encoding='utf-8')
        exec_src = csrc.unit((dm/'gfx_vk_exec.c'))
        header = (dm/'gfx_vk.h').read_text(encoding='utf-8')
        enums = '\n'.join(line for line in header.splitlines() if line.startswith(('enum { RK_SUPPORT', 'enum { RD_UBO')))
        controls = '\n'.join(line for line in core.splitlines() if line.startswith(('int vk_readback_ranges(', 'void vk_readback_unknown(')))
        start = core.index('static void sub_gpu_wrote(uint64_t a, uint64_t n) {')
        ranges = csrc.function(core, 'static void sub_gpu_wrote(uint64_t a, uint64_t n) {')
        start = exec_src.index('static VkDescriptorSet stage_set(')
        memo_at = exec_src.index('    int memo =', start)
        gate_end = exec_src.index('    }\n', start) + len('    }\n')
        self.assertLess(gate_end, memo_at)
        gate = exec_src[exec_src.index('\n', start):gate_end]
        # The gate must execute before descriptor memo/cache returns.
        self.assertIn('vk_readback_ranges()', gate)
        for marker in ['vk_gpu_wrote((uint64_t)(uintptr_t)t->mem, len); vk_readback_unknown();',
                       'vk_gpu_wrote(c->src, span); vk_readback_unknown();',
                       'vk_readback_unknown();   // capture extents']:
            self.assertIn(marker, exec_src)
        harness = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
ENUMS
enum { GW_SUB=64 };
typedef struct { struct { uint64_t lo,hi; } gw[64]; int ngw,readback_ranges; } vksub_t;
static vksub_t g_slot[2]; static int g_cur=-1;
typedef struct { int kind,desc; } binding;
typedef struct { int nbind; binding b[2]; } vkshader_t;
CONTROLS
RANGES
static void observe(vkshader_t *s) {
GATE
}
int main(void) {
    assert(!vk_readback_ranges()); vk_readback_unknown();
    g_cur=0; g_slot[0].readback_ranges=1;
    int readonly[]={RD_UBO,RD_SAMPLED,RD_TBUF,RD_IMAGE,RD_SAMPLER};
    for (unsigned i=0;i<sizeof readonly/sizeof *readonly;i++) {
        vkshader_t s={.nbind=1,.b={{RK_CBUF,readonly[i]}}}; observe(&s); assert(vk_readback_ranges());
    }
    int writes[]={RD_SSBO,RD_STORAGE,RD_STORAGE_TBUF,255};
    for (unsigned i=0;i<sizeof writes/sizeof *writes;i++) {
        g_slot[0].readback_ranges=1; vkshader_t s={.nbind=1,.b={{RK_UBO_PTR,writes[i]}}};
        observe(&s); assert(!vk_readback_ranges()); observe(&s); assert(!vk_readback_ranges());
    }
    int kinds[]={RK_SBUF,RK_SBUF_UBO,RK_IMG,RK_IMG_UBO,RK_IMG_TBUF};
    for (unsigned i=0;i<sizeof kinds/sizeof *kinds;i++) {
        g_slot[0].readback_ranges=1; vkshader_t s={.nbind=1,.b={{kinds[i],RD_UBO}}};
        observe(&s); assert(!vk_readback_ranges());
    }
    memset(g_slot,0,sizeof g_slot); g_slot[0].readback_ranges=1;
    sub_gpu_wrote(0,0); assert(!g_slot[0].ngw);
    for (uint64_t i=0;i<100;i++) sub_gpu_wrote(1000+i*1000000,37);
    assert(g_slot[0].ngw<=GW_SUB);
    for (uint64_t i=0;i<100;i++) {
        uint64_t a=1000+i*1000000; int found=0;
        for (int j=0;j<g_slot[0].ngw;j++) found|=g_slot[0].gw[j].lo<=a && g_slot[0].gw[j].hi>=a+37;
        assert(found);
    }
    vk_readback_unknown(); assert(!vk_readback_ranges());
}
'''.replace('ENUMS', enums).replace('CONTROLS', controls).replace('RANGES', ranges).replace('GATE', gate)
        with tempfile.TemporaryDirectory(prefix='nx2a-readback-ranges-') as tmp:
            c, exe = Path(tmp)/'check.c', Path(tmp)/'check'
            c.write_text(harness, encoding='utf-8')
            subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(c), '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=15)

    @unittest.skipUnless(shutil.which('cc'), 'a host C compiler is required')
    def test_invalidate_waits_for_latest_overlapping_submission(self):
        dm = Path(__file__).resolve().parents[1] / 'nxnative/dm/android'
        core = (dm/'gfx_vk_core.c').read_text(encoding='utf-8')
        harness = r'''
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
typedef struct cpend {
    uint64_t fence;
    struct cpend *next;
    int nwrites;
    struct { uint64_t lo, hi; } writes[2];
} cpend;
#include <pthread.h>
static pthread_mutex_t g_cmu = PTHREAD_MUTEX_INITIALIZER;
static cpend *g_ch, *g_submitting;
static uint64_t waited;
static int enabled = 1;
static int invalidate_wait_enabled(void) { return enabled; }
static int gpu_physical_range(uint64_t *a, uint64_t n) { return 1; }
static int mtl_wait(uint64_t f, uint64_t timeout) {
    assert(pthread_mutex_trylock(&g_cmu) == 0);
    pthread_mutex_unlock(&g_cmu);
    waited = f;
    return 1;
}
FUNCTION
int main(void) {
    cpend last = {9, NULL, 1, {{50, 60}}};
    cpend mid = {7, &last, 2, {{0, 5}, {15, 25}}};
    cpend first = {2, &mid, 1, {{10, 20}}};
    assert(invalidate_fence(NULL, 10, 16, 1) == 0);
    assert(invalidate_fence(&first, 5, 10, 1) == 0);
    assert(invalidate_fence(&first, 10, 15, 1) == 2);
    assert(invalidate_fence(&first, 14, 16, 1) == 7);
    assert(invalidate_fence(&first, 25, 50, 1) == 0);
    assert(invalidate_fence(&first, 25, 50, 0) == 9);
    cpend pending = {11, NULL, 1, {{20, 30}}};
    assert(invalidate_target(&first, &pending, 10, 15, 1) == 2);
    assert(invalidate_target(&first, &pending, 15, 20, 1) == 7);
    assert(invalidate_target(&first, &pending, 19, 21, 1) == 11);
    assert(invalidate_target(NULL, &pending, 25, 26, 1) == 11);
    assert(invalidate_target(&first, &pending, 30, 50, 1) == 0);
    assert(invalidate_target(&first, &pending, 30, 50, 0) == 11);
    g_ch = &first;
    g_submitting = &pending;
    vk_invalidate_mapped(10, 5);
    assert(waited == 2);
    vk_invalidate_mapped(19, 2);
    assert(waited == 11);
    waited = 0;
    vk_invalidate_mapped(30, 20);
    vk_invalidate_mapped(20, 0);
    vk_invalidate_mapped(UINT64_MAX - 1, 2);
    enabled = 0;
    vk_invalidate_mapped(19, 2);
    assert(waited == 0);
    last.next = &pending;
    assert(invalidate_target(&first, NULL, 19, 21, 1) == 11);
}
'''.replace('FUNCTION', csrc.function(core, 'static uint64_t invalidate_fence(') + '\n' +
            csrc.function(core, 'static uint64_t invalidate_target(') + '\n' +
            csrc.function(core, 'void vk_invalidate_mapped('))
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp)/'invalidate'
            subprocess.run(['cc', '-pthread', '-std=c11', '-Wall', '-Werror', '-x', 'c', '-', '-o', str(exe)],
                           input=harness, text=True, check=True)
            subprocess.run([str(exe)], check=True, timeout=15)
