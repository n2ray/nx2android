"""Check the production bindless word lookup with counted pool and data accesses."""
from pathlib import Path
import subprocess
import tempfile
import unittest

import host_cc


class BindlessRange(unittest.TestCase):
    @unittest.skipUnless(host_cc.ubsan(), 'host C compiler with UBSan required')
    def test_pool_lifetime_and_live_words(self):
        path = Path(__file__).resolve().parents[1] / 'nxnative/dm/android/gfx_vk_exec_descriptors.inc'
        src = path.read_text(encoding='utf-8')
        word = src[src.index('static uint32_t ubo_word('):src.index('static int ubo_sampler_merge(')]
        code = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef struct { uint64_t addr, size; } p_bind_buf;
static struct { p_bind_buf ubo[6][16]; } S;
typedef struct { uint64_t lo, hi; int has_inner; } vkpool_t;
static vkpool_t pool = {4096,4352,0};
static uint32_t gen, calls, reads, update;
uint32_t vk_pool_gen(void) { return gen; }
static vkpool_t *vk_pool_of(uint64_t a, uint64_t n) {
    calls++;
    return a >= pool.lo && a+n <= pool.hi ? &pool : NULL;
}
static void vk_ubd_read(uint64_t a, uint64_t n, uint8_t *dst) {
    uint32_t v = a + update;
    reads++;
    memcpy(dst,&v,n);
}
""" + word + r"""
int main(void) {
    p_bind_buf *u = &S.ubo[5][15];
    *u = (p_bind_buf){4096,512};
    for (int k=0;k<32;k++) assert(ubo_word(5,15,8*k)==4096+8*k);
    assert(calls==1 && reads==32);
    update=7;
    assert(ubo_word(5,15,0)==4103 && calls==1 && reads==33);
    assert(!ubo_word(5,15,254) && calls==2 && reads==33);
    pool.lo=4352; pool.hi=4608; gen++;
    assert(!ubo_word(5,15,0) && calls==3 && reads==33);
    pool.has_inner=1;
    assert(ubo_word(5,15,256)==4359 && ubo_word(5,15,264)==4367 && calls==5);
    *u = (p_bind_buf){4352,0};
    assert(ubo_word(5,15,0)==4359 && calls==6);
    assert(!ubo_word(5,15,1) && !ubo_word(5,15,-1));
    assert(!ubo_word(6,15,0) && !ubo_word(5,16,0));
    *u = (p_bind_buf){UINT64_MAX-2,64};
    assert(!ubo_word(5,15,0) && !ubo_word(5,15,8) && calls==6 && reads==36);
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'check'
            subprocess.run(['cc', '-std=gnu11', '-fsanitize=undefined', '-fno-sanitize-recover=all',
                            '-x', 'c', '-', '-o', str(exe)], input=code, text=True, check=True)
            subprocess.run([str(exe)], check=True)
