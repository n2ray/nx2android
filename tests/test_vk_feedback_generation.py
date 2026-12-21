"""Depth feedback copies must not survive a new Vulkan pass."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import csrc


class FeedbackGeneration(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc'), 'host compiler required')
    def test_depth_snapshot_lifetime(self):
        root = Path(__file__).resolve().parents[1] / 'nxnative/dm/android'
        draws = (root / 'gfx_vk_exec_draws.inc').read_text()
        passes = (root / 'gfx_vk_exec_passes.inc').read_text()
        self.assertIn('g_cmd_gen++', csrc.function(passes, 'static int pass_commit('))
        self.assertIn('if ((k.dt && k.dw) || k.st) fb_wm |= 1u << 8', draws)
        copy = draws.index('if (fb_stale(g_fbm[i])) fb_fill')
        self.assertLess(draws.index('!pass_commit()', copy), draws.index('g_fbm[i]->fb_gen = g_cmd_gen', copy))
        src = """
#include <assert.h>
#include <stdint.h>
typedef struct { uint64_t fb_gen, fb_wgen; int fb_dirty; } vkimg_t;
static uint64_t g_cmd_gen = 1;
""" + next(line for line in draws.splitlines() if line.startswith('static int fb_stale(')) + '\n' + next(line for line in passes.splitlines() if line.startswith('static void fb_wrote(')) + """
int main(void) {
    vkimg_t depth = {.fb_gen = 1};
    assert(!fb_stale(&depth));
    fb_wrote(&depth);
    assert(fb_stale(&depth));
    depth.fb_dirty = 0;
    ++g_cmd_gen;
    assert(fb_stale(&depth));
    depth.fb_gen = g_cmd_gen;
    assert(!fb_stale(&depth));
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'feedback'
            subprocess.run(['cc', '-std=c11', '-Werror', '-x', 'c', '-', '-o', str(exe)],
                           input=src, text=True, check=True)
            subprocess.run([str(exe)], check=True)
