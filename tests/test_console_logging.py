"""Tests for dependency-free terminal logging and graceful Ctrl+C handling."""
import io
import logging
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

from core.console import ConsoleFormatter, configure_logging
from core.sound_manager import SoundManager
import main


class ConsoleLoggingTests(unittest.TestCase):
    def test_formatter_adds_ansi_colors_when_enabled(self):
        record = logging.LogRecord(
            "gearworks.worldgen", logging.INFO, __file__, 12,
            "Generated %d chunks", (42,), None,
        )

        output = ConsoleFormatter(color_enabled=True).format(record)

        self.assertIn("\x1b[", output)
        self.assertIn("WORLDGEN", output)
        self.assertIn("\x1b[36m", output)
        self.assertIn("Generated 42 chunks", output)

    def test_success_level_uses_green(self):
        record = logging.LogRecord(
            "gearworks.main", 25, __file__, 16, "Startup complete", (), None,
        )

        output = ConsoleFormatter(color_enabled=True).format(record)

        self.assertIn("SUCCESS", output)
        self.assertIn("\x1b[32m", output)

    def test_formatter_stays_plain_when_colors_are_disabled(self):
        record = logging.LogRecord(
            "gearworks.main", logging.WARNING, __file__, 20,
            "Audio is unavailable", (), None,
        )

        output = ConsoleFormatter(color_enabled=False).format(record)

        self.assertNotIn("\x1b[", output)
        self.assertIn("WARNING", output)
        self.assertIn("Audio is unavailable", output)

    def test_console_configuration_does_not_duplicate_handler(self):
        root = logging.getLogger()
        old_level = root.level
        stream = io.StringIO()
        handler = None
        try:
            handler = configure_logging(
                level=logging.INFO, stream=stream, color_enabled=False
            )
            second_handler = configure_logging(
                level=logging.INFO, stream=stream, color_enabled=False
            )
            self.assertIs(handler, second_handler)
            self.assertEqual(
                sum(getattr(item, "_gearworks_console_handler", False)
                    for item in root.handlers),
                1,
            )
        finally:
            if handler is not None:
                root.removeHandler(handler)
                handler.close()
            root.setLevel(old_level)


class SilentAudioTests(unittest.TestCase):
    def test_sound_manager_remains_safe_without_audio_device(self):
        with (
            patch("pygame.mixer.get_init", return_value=None),
            patch("core.sound_manager.logger.warning"),
        ):
            manager = SoundManager({})
            manager.play("missing_sound")
            manager.play_loop("missing_loop")
            manager.play_music("game_ambient")
            manager.stop_music()
            manager.set_enabled(True)

        self.assertFalse(manager._enabled)
        self.assertFalse(manager._audio_available)


class CtrlCShutdownTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((640, 480))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_ctrl_c_returns_success_and_runs_cleanup(self):
        settings = {
            "fullscreen": False,
            "screen_width": 640,
            "screen_height": 480,
            "vsync": False,
            "target_fps": 60,
        }
        settings_manager = Mock()
        settings_manager.filepath = "settings.json"
        settings_manager.load.return_value = settings

        clock = Mock()
        clock.tick.side_effect = KeyboardInterrupt
        game = Mock()
        game.camera = SimpleNamespace(on_resize=Mock())

        with (
            patch.object(main, "configure_logging"),
            patch.object(main, "SettingsManager", return_value=settings_manager),
            patch("pygame.time.Clock", return_value=clock),
            patch("core.game.Game", return_value=game),
            patch.object(pygame, "quit") as pygame_quit,
        ):
            exit_code = main.main()

        self.assertEqual(exit_code, 0)
        settings_manager.save.assert_called_once_with(settings)
        game.disconnect_network.assert_called_once_with()
        pygame_quit.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
