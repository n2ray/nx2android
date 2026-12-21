"""Run production range and mip arithmetic without an Android device."""
import subprocess
import tempfile
import unittest
from pathlib import Path
import csrc


class IndirectRanges(unittest.TestCase):
    def test_bounds_and_lifetimes(self):
        dm = Path(__file__).resolve().parents[1] / 'nxnative/dm'
        nvn = (dm/'gfx/nvn/hle_nvn.c').read_text()
        draw = (dm/'android/gfx_vk_exec_xfb.inc').read_text()
        copies = (dm/'android/gfx_vk_exec_copies.inc').read_text()
        start = nvn.index('typedef struct { const void *obj, *pool; uint64_t lo, hi; } index_range;')
        source = '''
#include <assert.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
''' + nvn[start:nvn.index('#endif', start)] + csrc.function(draw, 'static uint64_t mdi_bytes(') + csrc.function(copies, 'static int bc_copy_extent(') + '''
int main(void) {
    int a, b, x, y;
    assert(!nvn_index_extent(4096, &x));
    index_add(&a, &x, 4080, 64);
    index_add(&b, &y, 4096, 8);
    assert(!nvn_index_extent(4079, NULL));
    assert(nvn_index_extent(4080, &x) == 64);
    assert(nvn_index_extent(4096, &y) == 8);
    assert(nvn_index_extent(4096, &x) == 48);
    assert(nvn_index_extent(4143, &x) == 1 && !nvn_index_extent(4144, &x));
    assert(nvn_index_extent(4096, NULL) == 48);
    index_drop(NULL, &x);
    assert(nvn_index_extent(4096, NULL) == 8);
    assert(!nvn_index_extent(4096, &x));
    index_drop(&b, NULL);
    assert(!nvn_index_extent(4096, NULL));
    index_add(&b, &y, 4096, 32);
    assert(nvn_index_extent(4096, NULL) == 32);
    index_drop(&b, NULL);
    index_add(&a, &x, UINT64_MAX - 1, 4);
    assert(!index_count_live);
    assert(mdi_bytes(1, 32, 20) == 20 && mdi_bytes(3, 32, 20) == 84);
    assert(mdi_bytes(2, 32, 16) == 48);
    assert(bc_copy_extent(256, 0, 64) == 256);
    assert(bc_copy_extent(256, 7, 1) == 2 && bc_copy_extent(256, 8, 1) == 1);
    assert(!bc_copy_extent(256, 7, 2) && !bc_copy_extent(256, 32, 1));
    free(index_ranges);
}
'''
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td)/'ranges'
            subprocess.run(['cc', '-std=c11', '-pthread', '-x', 'c', '-', '-o', str(exe)],
                           input=source, text=True, check=True)
            subprocess.run([exe], check=True)
