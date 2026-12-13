"""Exercise the screenshot tool from outside the checkout with isolated user data."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'tools' / 'capture_screenshots.py'


class ScreenshotToolTests(unittest.TestCase):
    def test_capture_scenes_without_writing_user_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            user_dir = tmp / 'home'
            user_dir.mkdir()
            output = tmp / 'pictures'
            env = dict(os.environ, HOME=str(user_dir), USERPROFILE=str(user_dir),
                       LOCALAPPDATA=str(user_dir), XDG_CONFIG_HOME=str(user_dir / 'config'),
                       XDG_DATA_HOME=str(user_dir / 'data'), PYTHONUTF8='1')
            result = subprocess.run(
                [sys.executable, str(SCRIPT), '--output-dir', str(output),
                 '--language', 'en', '--scenes', 'settings', 'language-select', 'crafting-queue', 'assembler'],
                cwd=tmp, env=env, capture_output=True, text=True, timeout=180,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual({p.name for p in output.iterdir()},
                             {'settings.png', 'language-select.png', 'crafting-queue.png', 'assembler.png'})
            for path in output.iterdir():
                data = path.read_bytes()
                self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
                self.assertEqual(struct.unpack('>II', data[16:24]), (1280, 720))
                self.assertGreater(len(data), 5000)
            self.assertEqual(list(user_dir.iterdir()), [])

    def test_invalid_scene_is_rejected(self):
        result = subprocess.run([sys.executable, str(SCRIPT), '--scenes', 'missing'],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)


if __name__ == '__main__':
    unittest.main()
