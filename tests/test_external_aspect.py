import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class ExternalAspectTest(unittest.TestCase):
    def test_projection_compensation(self):
        cc = shutil.which('cc')
        if not cc:
            self.skipTest('C compiler unavailable')
        source = r'''
#include <assert.h>
#include <math.h>
#include "external_aspect.h"
int main(void) {
    int r[4];
    dm_fit_picture(1222, 720, 1920, 1080, (2560.0/1440)/(2560.0/1508), r);
    assert(fabs((r[2] * 2560.0 / 1222) / (r[3] * 1440.0 / 720) - 16.0/9) < .005);
    assert(r[0] >= 0 && r[1] >= 0 && r[2] <= 1222 && r[3] <= 720);
    dm_fit_picture(1280, 720, 1920, 1080, 1.0, r);
    assert(r[0] == 0 && r[1] == 0 && r[2] == 1280 && r[3] == 720);
    dm_fit_picture(1600, 1000, 1920, 1080, 1.0, r);
    assert(r[0] == 0 && r[1] == 50 && r[2] == 1600 && r[3] == 900);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            src = pathlib.Path(tmp) / 'check.c'
            src.write_text(source, encoding='utf-8')
            exe = pathlib.Path(tmp) / 'check'
            subprocess.run([cc, '-I', str(ROOT / 'nxnative/dm/android'), str(src), '-lm', '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True)
