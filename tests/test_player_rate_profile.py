"""Exercise the Android build selection with the same profile header and pacing code as the APK."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from porter.upstream import android_profile

DM = Path(__file__).resolve().parents[1] / 'nxnative/dm'
MARIO = '010028600EBDA000'
OCTOPATH = '010057D006492000'


class PlayerRateProfile(unittest.TestCase):
    def test_tick_hook_matches_the_pre_migration_guest_code(self):
        profile = android_profile.load(MARIO).game
        code = bytes.fromhex(''.join(v for (v,) in profile.values('android_tick_bytes')))
        self.assertEqual(hashlib.sha256(code).hexdigest(), '2a748d42fcb2801adee5e53e40839b6ea329da35cbd6f7818454f814132c3064')

    @unittest.skipUnless(shutil.which('cc'), 'a C compiler is required')
    def test_known_unknown_and_saved_rates(self):
        front = (DM / 'android/front_android.c').read_text()
        functions = front[front.index('static _Atomic int g_set_framegen;'):front.index('static _Atomic int g_set_sr;')]
        for title, build, default in [
                (MARIO, '635fe25c7cb69847f41b49f19cd9aa89', 30),
                (OCTOPATH, 'd2d9a400f18d374980b0f8951e3b0db9', 60),
                (OCTOPATH, '67dacc049ceee8585b1583336c565b43', 60),
                (None, '', 0)]:
            with self.subTest(title=title, build=build), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                profile = android_profile.load(title) if title else None
                source = '#include <stdatomic.h>\n#include <assert.h>\n#include <string.h>\n'
                (folder / 'android_profile.h').write_text(android_profile.header(profile))
                source += '#include "android_profile.h"\n' + functions + '''
int main(void) {
    dm_player_rate_select_build("unknown");
    assert(dm_player_display_rate() == 0);
    dm_player_rate_select_build(BUILD);
    assert(dm_player_display_rate() == DEFAULT_RATE);
    assert(dm_player_render_rate() == DEFAULT_RATE);
    atomic_store(&g_set_framegen, 1);
    player_rate_sync();
    assert(dm_player_render_rate() == DEFAULT_RATE / 2);
#ifdef DM_TICK_BUILD
    assert(atomic_load(&dm_player_ticks) == 4);
#endif
    atomic_store(&g_display_rate, 60);
    player_rate_sync();
    assert(dm_player_render_rate() == (DEFAULT_RATE ? 30 : 0));
#ifdef DM_TICK_BUILD
    assert(atomic_load(&dm_player_ticks) == 2);
#endif
    atomic_store(&g_display_rate, 30);
    atomic_store(&g_set_framegen, 0);
    player_rate_sync();
    assert(dm_player_render_rate() == (DEFAULT_RATE ? 30 : 0));
#ifdef DM_TICK_BUILD
    assert(atomic_load(&dm_player_ticks) == 2);
#endif
    atomic_store(&g_display_rate, 0);
    player_rate_sync();
    assert(dm_player_rate_choice() == 0 && dm_player_render_rate() == DEFAULT_RATE);
    dm_player_rate_select_build("unregistered");
    assert(dm_player_render_rate() == 0);
}
'''
                path = folder / 'check.c'
                path.write_text(source)
                subprocess.run(['cc', '-std=c11', f'-DBUILD="{build}"', f'-DDEFAULT_RATE={default}',
                                str(path), '-o', str(folder / 'check')], check=True)
                subprocess.run([str(folder / 'check')], check=True)
