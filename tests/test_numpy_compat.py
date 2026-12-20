"""Compatibility policy for optional NumPy acceleration."""
import unittest

from utils import _numpy_disabled_reason


class NumpyCompatibilityTests(unittest.TestCase):
    def test_legacy_x86_linux_uses_scalar_path_without_sse42(self):
        reason = _numpy_disabled_reason(
            env_value='', system='Linux', machine='x86_64',
            cpu_flags=['sse', 'sse2', 'ssse3'],
        )
        self.assertIn('no SSE4.2', reason)

    def test_modern_x86_linux_can_use_numpy(self):
        reason = _numpy_disabled_reason(
            env_value='', system='Linux', machine='x86_64',
            cpu_flags=['sse2', 'sse4_1', 'sse4_2', 'avx'],
        )
        self.assertIsNone(reason)

    def test_environment_override_disables_numpy_on_any_cpu(self):
        reason = _numpy_disabled_reason(
            env_value='1', system='Linux', machine='x86_64',
            cpu_flags=['sse4_2'],
        )
        self.assertEqual(reason, 'disabled by GEARWORKS_DISABLE_NUMPY')

    def test_non_linux_platforms_are_not_gated_by_linux_cpu_flags(self):
        reason = _numpy_disabled_reason(
            env_value='', system='Darwin', machine='x86_64', cpu_flags=[],
        )
        self.assertIsNone(reason)


if __name__ == '__main__':
    unittest.main()
