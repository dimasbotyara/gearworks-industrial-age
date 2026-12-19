"""Тесты сведений о системе: версия, ОС, процессор, видеокарта."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import sys
import tempfile
import unittest
from unittest.mock import patch

import core.system_info as system_info
from config import GAME_VERSION, GAME_VERSION_LABEL, WINDOW_TITLE


class DistroTests(unittest.TestCase):
    def _write(self, directory, name, text):
        path = os.path.join(directory, name)
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write(text)
        return path

    def test_pretty_name_is_preferred(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, 'os-release', (
                'NAME="Ubuntu"\n'
                'VERSION_ID="22.04"\n'
                'PRETTY_NAME="Ubuntu 22.04.4 LTS"\n'
            ))
            with patch.object(system_info, '_is_linux', lambda: True), \
                    patch.object(system_info, 'OS_RELEASE_PATHS', (path,)):
                self.assertEqual(system_info.get_distro(), 'Ubuntu 22.04.4 LTS')

    def test_name_and_version_are_joined_without_pretty_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, 'os-release', (
                'NAME="Arch Linux"\n'
                'VERSION_ID="rolling"\n'
            ))
            with patch.object(system_info, '_is_linux', lambda: True), \
                    patch.object(system_info, 'OS_RELEASE_PATHS', (path,)):
                self.assertEqual(system_info.get_distro(), 'Arch Linux rolling')

    def test_lsb_release_is_used_as_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, 'lsb-release',
                                'DISTRIB_DESCRIPTION="Debian GNU/Linux 12"\n')
            with patch.object(system_info, '_is_linux', lambda: True), \
                    patch.object(system_info, 'OS_RELEASE_PATHS', ()), \
                    patch.object(system_info, 'DISTRO_FALLBACK_PATHS', (path,)):
                self.assertEqual(system_info.get_distro(),
                                 'Debian GNU/Linux 12')

    def test_missing_files_report_unknown(self):
        with patch.object(system_info, '_is_linux', lambda: True), \
                patch.object(system_info, 'OS_RELEASE_PATHS', ('/nope/os-release',)), \
                patch.object(system_info, 'DISTRO_FALLBACK_PATHS', ('/nope/issue',)):
            self.assertEqual(system_info.get_distro(), system_info.UNKNOWN)

    def test_non_linux_has_no_distro(self):
        with patch.object(system_info, '_is_linux', lambda: False):
            self.assertIsNone(system_info.get_distro())

    @unittest.skipUnless(sys.platform.startswith('linux'),
                         'дистрибутив определяется только на Linux')
    def test_current_distro_is_detected_on_linux(self):
        distro = system_info.get_distro()
        self.assertTrue(distro)
        self.assertEqual(distro, distro.strip())


class PciNameTests(unittest.TestCase):
    SAMPLE = (
        '# комментарий\n'
        '8086  Intel Corporation\n'
        '\t2a02  Mobile GM965/GL960 Integrated Graphics Controller\n'
        '\t\t17aa 20b5  Subsystem\n'
        '10de  NVIDIA Corporation\n'
        '\t0427  G86M [GeForce 8400M GS]\n'
    )

    def test_device_name_is_found_in_pci_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'pci.ids')
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write(self.SAMPLE)
            with patch.object(system_info, 'PCI_IDS_PATHS', (path,)):
                self.assertEqual(
                    system_info.get_pci_device_name(0x8086, 0x2A02),
                    'Mobile GM965/GL960 Integrated Graphics Controller',
                )
                self.assertEqual(
                    system_info.get_pci_device_name(0x10DE, 0x0427),
                    'G86M [GeForce 8400M GS]',
                )
                self.assertIsNone(
                    system_info.get_pci_device_name(0x10DE, 0x1234))

    def test_missing_database_is_not_an_error(self):
        with patch.object(system_info, 'PCI_IDS_PATHS', ('/nope/pci.ids',)):
            self.assertIsNone(system_info.get_pci_device_name(0x8086, 0x2A02))


class SystemReportTests(unittest.TestCase):
    def _info(self, **overrides):
        info = {
            'title': WINDOW_TITLE,
            'version': GAME_VERSION,
            'os': 'Debian GNU/Linux 12',
            'distro': 'Debian GNU/Linux 12',
            'arch': 'x86_64',
            'python': '3.11.2',
            'cpu': 'Intel(R) Core(TM)2 Duo CPU T9300 @ 2.50GHz',
            'cores': 2,
            'memory_mb': 3072,
            'gpu': 'NVIDIA GeForce 8400M GS',
        }
        info.update(overrides)
        return info

    def test_collect_returns_expected_keys(self):
        info = system_info.collect_system_info()
        for key in ('title', 'version', 'os', 'distro', 'arch', 'python',
                    'cpu', 'cores', 'memory_mb', 'gpu'):
            self.assertIn(key, info)
        self.assertEqual(info['version'], GAME_VERSION)
        self.assertEqual(info['title'], WINDOW_TITLE)
        self.assertTrue(info['cpu'])
        self.assertGreaterEqual(info['cores'], 1)

    def test_log_lines_show_version_os_cpu_and_gpu(self):
        lines = system_info.format_log_lines(self._info())
        text = '\n'.join(lines)
        self.assertIn(f"Version: {GAME_VERSION_LABEL}", text)
        self.assertIn(f"({WINDOW_TITLE})", text)
        self.assertIn("OS: Debian GNU/Linux 12 [x86_64]", text)
        self.assertIn("CPU: Intel(R) Core(TM)2 Duo CPU T9300 @ 2.50GHz", text)
        self.assertIn("2 cores", text)
        self.assertIn("3.0 GB RAM", text)
        self.assertIn("GPU: NVIDIA GeForce 8400M GS", text)
        self.assertIn("Python: 3.11.2", text)

    def test_log_lines_survive_unknown_values(self):
        info = self._info(os=system_info.UNKNOWN, cpu=None, gpu=None,
                          memory_mb=None, cores=1)
        lines = system_info.format_log_lines(info)
        self.assertEqual(len(lines), 5)
        self.assertIn("CPU: unknown (1 core)", '\n'.join(lines))
        self.assertIn("GPU: unknown", '\n'.join(lines))

    def test_overlay_lines_are_compact(self):
        lines = system_info.format_overlay_lines(self._info())
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[0], f"Ver: {GAME_VERSION_LABEL}")
        self.assertIn('Debian GNU/Linux 12', lines[1])
        self.assertIn('3.0 GB RAM', lines[1])
        self.assertIn('x2', lines[2])
        self.assertEqual(lines[3], "GPU: NVIDIA GeForce 8400M GS")

    def test_cores_text_is_ascii(self):
        self.assertEqual(system_info._cores_text(1), '1 core')
        for cores in (2, 4, 5, 11, 12, 21, 22):
            self.assertEqual(system_info._cores_text(cores), f'{cores} cores')

    def test_log_lines_are_pure_ascii(self):
        """Консоль Windows с cp1251/cp1252 не должна падать на логе."""
        info = self._info(cpu='Intel(R) Core(TM)2 Duo CPU T9300 @ 2.50GHz',
                          gpu='NVIDIA GeForce 8400M GS',
                          os='Debian GNU/Linux 12 (bookworm)')
        for line in system_info.format_log_lines(info):
            self.assertTrue(line.isascii(), line)

    def test_memory_text_formats(self):
        self.assertEqual(system_info._memory_text(None), '')
        self.assertEqual(system_info._memory_text(0), '')
        self.assertEqual(system_info._memory_text(512), '512 MB RAM')
        self.assertEqual(system_info._memory_text(3072), '3.0 GB RAM')
        self.assertEqual(system_info._memory_text(16384), '16.0 GB RAM')


class VersionConstantTests(unittest.TestCase):
    def test_version_label_matches_version(self):
        self.assertEqual(GAME_VERSION_LABEL, f"v{GAME_VERSION}")
        self.assertRegex(GAME_VERSION, r'^\d+\.\d+')

    def test_menu_and_settings_use_the_shared_version(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for relative in ('ui/menu.py', 'ui/settings_screen.py'):
            with open(os.path.join(root, relative), encoding='utf-8') as handle:
                source = handle.read()
            self.assertIn('GAME_VERSION_LABEL', source)
            self.assertNotIn('"v0.2', source)


if __name__ == '__main__':
    unittest.main()
