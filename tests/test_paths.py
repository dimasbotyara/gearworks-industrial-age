import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from paths import resource_path
from config import DEFAULT_KEYBINDS
from save.settings import SettingsManager
from save.save_system import SaveSystem


class PathsTest(unittest.TestCase):
    def test_resources_do_not_depend_on_working_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, str(resource_path('main.py')), '--smoke-test'],
                                    cwd=tmp, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_settings_create_parent_and_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'config' / 'settings.json'
            manager = SettingsManager(path)
            manager.save({'screen_width': 800, 'screen_height': 600, 'nickname': 'Test'})
            self.assertEqual(manager.load()['nickname'], 'Test')

    def test_save_directory_is_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'data' / 'saves'
            with patch('save.save_system.SAVE_DIR', path):
                saves = SaveSystem()
                (path / 'world.json').write_text('{}', encoding='utf-8')
                self.assertEqual(saves.get_save_list()[0]['filename'], 'world.json')
                saves.delete_save('world.json')
                self.assertEqual(saves.get_save_list(), [])

    def test_save_operations_reject_paths_outside_save_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            save_dir = Path(tmp) / 'saves'
            outside = Path(tmp) / 'outside.json'
            outside.write_text('keep me', encoding='utf-8')
            with patch('save.save_system.SAVE_DIR', save_dir):
                saves = SaveSystem()
                self.assertFalse(saves.save('../outside.json', None))
                self.assertFalse(saves.load('../outside.json', None))
                self.assertFalse(saves.delete_save('../outside.json'))
            self.assertEqual(outside.read_text(encoding='utf-8'), 'keep me')

    def test_settings_with_non_object_json_fall_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'settings.json'
            path.write_text('[]', encoding='utf-8')
            manager = SettingsManager(path)
            with patch('save.settings.detect_screen_resolution', return_value=(1280, 720)):
                settings = manager.load()
            self.assertEqual(settings['screen_width'], 1280)
            self.assertEqual(settings['screen_height'], 720)
            self.assertEqual(settings['keybinds'], DEFAULT_KEYBINDS)

    @unittest.skipUnless(sys.platform.startswith('linux'), 'XDG paths are Linux-specific')
    def test_xdg_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, XDG_CONFIG_HOME=tmp + '/config', XDG_DATA_HOME=tmp + '/data')
            code = 'from paths import settings_path, saves_path; print(settings_path()); print(saves_path())'
            result = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout.splitlines(), [tmp + '/config/GearworksIndustrialAge/settings.json',
                                                         tmp + '/data/GearworksIndustrialAge/saves'])
