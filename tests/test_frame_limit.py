from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class FrameLimit(unittest.TestCase):
    def test_settings_round_trip_keeps_layout(self):
        cc = shutil.which('cc') or shutil.which('clang')
        if not cc:
            self.skipTest('C compiler required')
        source = (ROOT / 'nxnative/dm/android/front_android.c').read_text()
        first = source.index('static void settings_load(void) {')
        last = source.index('void dm_lan_android_start(', first)
        code = source[source.index('static int fps_opt_parse'):source.index('static int fps_opt_press')] + source[first:last]
        startup = source[source.index('static _Atomic int g_limit_alternate'):source.index('static _Atomic int g_set_opacity')]
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdatomic.h>
#include <string.h>
#include "overlay_layout.h"
#include "frame_limit.h"
#define LOG(...) ((void)0)
static char g_root[512] = ".";
static _Atomic int g_set_overlay = 1, g_set_rumble = 1, g_set_fps, g_set_limit, g_active_limit;
static _Atomic int g_set_zone, g_set_sr, g_set_sharp, g_fps_opts = FPSO_DEFAULT;
static _Atomic int g_set_opacity = 60, g_set_grid, g_set_labels = -1;
static _Atomic int g_cust[2][2][OV_N][4];
static const char *const LAYOUT_NAMES[2] = {"tablet", "phone"};
static int ctl_named(const char *n) { for (int i = 0; i < OV_N; i++) if (!strcmp(OV_LAYOUTS[0][i].name, n)) return i; return -1; }
static int dm_opmode(void) { return 0; }
#undef DM_ANDROID_FPS_MODES
#define DM_ANDROID_FPS_MODES {"a", 30}, {"b", 60},
''' + startup + code + r'''
int main(void) {
    int c = ctl_named("menu"); assert(c >= 0);
    atomic_store(&g_cust[0][1][c][0], 1235);
    atomic_store(&g_cust[0][1][c][1], 5679);
    atomic_store(&g_set_limit, 30); settings_save();
    atomic_store(&g_set_limit, 0); atomic_store(&g_cust[0][1][c][0], 0);
    settings_load(); assert(atomic_load(&g_set_limit) == 30);
    assert(atomic_load(&g_cust[0][1][c][0]) == 1235);
    atomic_store(&g_set_limit, 60); settings_save(); atomic_store(&g_set_limit, 0);
    settings_load(); assert(atomic_load(&g_set_limit) == 60);
    setenv("DM_FPS_TARGET", "30", 1); dm_android_fps_profile("b");
    assert(!strcmp(getenv("DM_FPS_TARGET"), "60") && atomic_load(&g_active_limit) == 60);
    atomic_store(&g_set_limit, 30); dm_android_fps_profile("a");
    assert(!strcmp(getenv("DM_FPS_TARGET"), "30") && atomic_load(&g_active_limit) == 30);
    atomic_store(&g_set_limit, 0); settings_save(); atomic_store(&g_set_limit, 0);
    settings_load(); assert(atomic_load(&g_set_limit) == 0);
    setenv("DM_FPS_TARGET", "60", 1); dm_android_fps_profile("unknown");
    assert(!strcmp(getenv("DM_FPS_TARGET"), "60") && atomic_load(&g_active_limit) == 0);
    assert(atomic_load(&g_cust[0][1][c][0]) == 1235);
    atomic_store(&g_set_limit, 30); dm_android_fps_profile("unknown");
    assert(!dm_menu_limit_alternate() && !atomic_load(&g_active_limit) && !atomic_load(&g_set_limit));
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='nx2a_frame_settings_') as tmp:
            tmp = Path(tmp)
            import sys
            sys.path.insert(0, str(ROOT / 'nxnative/dm/android/tools'))
            import android_profile
            (tmp / 'android_profile.h').write_text(android_profile.header(None))
            c, exe = tmp / 'check.c', tmp / 'check'
            c.write_text(harness)
            inc = ROOT / 'nxnative/dm'
            result = subprocess.run([cc, '-std=gnu11', '-Wall', '-Wextra', '-Werror', f'-I{tmp}', f'-I{inc / "android"}', f'-I{inc / "host"}', str(c), '-o', str(exe)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(exe)], cwd=tmp, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_game_interval_and_frame_step_are_respected(self):
        cc = shutil.which('cc') or shutil.which('clang')
        if not cc:
            self.skipTest('C compiler required')
        source = (ROOT / 'nxnative/dm/gfx/nvn/hle_nvn.c').read_text()
        first = source.index('static int present_itv(const win_t *o) {')
        last = source.index('// The period the acquire thread', first)
        code = source[first:last]
        harness = r'''
#include <assert.h>
#include <stdint.h>
#include <stdatomic.h>
typedef struct { int interval; } win_t;
static int selected, cap, g_hz = 60, g_display_mode;
int dm_user_present_hz(void);
static _Atomic int g_game_itv, g_fs_k;
static _Atomic uint64_t g_itv2_since;
static int fps_step_cap(void) { return cap; }
static int fstep_on(void) { return 0; }
static uint64_t now_ns(void) { return 1; }
static void present_cfg(const win_t *w) { (void)w; }
static uint64_t dm_present_period_adapt(uint64_t p) { return p; }
''' + code + r'''
int dm_user_present_hz(void) { return selected; }
int main(void) {
    win_t w = {1};
    assert(present_period(&w) == 1000000000ull / 60);
    selected = 30; assert(present_period(&w) == 1000000000ull / 30);
    selected = 60; assert(present_period(&w) == 1000000000ull / 60);
    w.interval = 2; assert(present_period(&w) == 2 * (1000000000ull / 60) + 1);
    w.interval = 1; cap = 30; assert(present_period(&w) == 2 * (1000000000ull / 60) + 1);
    selected = 0; cap = 0; assert(present_period(&w) == 1000000000ull / 60);
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='nx2a_frame_limit_') as tmp:
            c, exe = Path(tmp) / 'check.c', Path(tmp) / 'check'
            c.write_text(harness)
            result = subprocess.run([cc, '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(c), '-o', str(exe)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
