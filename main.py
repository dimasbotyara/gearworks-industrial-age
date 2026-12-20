"""Application entry point: initialize Pygame and run the game loop."""
import os

# Keep Pygame's import-time greeting out of the game log.
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import platform
import sys

import pygame

from config import FPS_TARGET, GAME_VERSION, WINDOW_TITLE
from core.console import configure_logging, get_logger, log_success
from core.system_info import collect_system_info, format_log_lines
from save.settings import SettingsManager


logger = get_logger("main")


def main() -> int:
    """Start the game and shut it down cleanly, including on Ctrl+C."""
    configure_logging()
    logger.info("============================================================")
    logger.info("Starting %s v%s", WINDOW_TITLE, GAME_VERSION)
    # Версия, ОС, процессор и видеокарта — первым делом в логе: по этой
    # информации проще всего понять, на чём запущена игра. Сбор данных не
    # должен мешать старту, поэтому любые сюрпризы только логируются.
    try:
        for line in format_log_lines(collect_system_info()):
            logger.info(line)
    except Exception:
        logger.warning("Could not collect system information.", exc_info=True)
    logger.info(
        "Runtime: Python %s | Pygame %s | SDL %s",
        platform.python_version(), pygame.version.ver,
        ".".join(str(part) for part in pygame.get_sdl_version()),
    )

    settings_manager = None
    settings = None
    screen = None
    game = None
    exit_code = 0

    try:
        logger.info("Initializing Pygame subsystems...")
        initialized, failed = pygame.init()
        if failed:
            logger.warning(
                "Pygame initialized with %d unavailable subsystem(s) "
                "(%d ready, %d failed).", failed, initialized, failed,
            )
        else:
            logger.info("Pygame initialized (%d subsystem(s) ready).", initialized)

        try:
            pygame.mixer.init()
            mixer_spec = pygame.mixer.get_init()
            if mixer_spec:
                frequency, audio_format, channels = mixer_spec
                logger.info(
                    "Audio output ready (%s Hz, format %s, %s channel(s)).",
                    frequency, audio_format, channels,
                )
            else:
                logger.warning(
                    "Audio output is unavailable; the game will continue silently."
                )
        except pygame.error as exc:
            logger.warning(
                "Could not initialize audio (%s); continuing without sound.", exc
            )

        logger.info("Loading user settings...")
        settings_manager = SettingsManager()
        settings = settings_manager.load()
        logger.info("Settings file: %s", settings_manager.filepath)

        fullscreen = bool(settings.get("fullscreen", True))
        if fullscreen:
            try:
                screen_w, screen_h = pygame.display.get_desktop_sizes()[0]
            except Exception as exc:
                screen_w = settings.get("screen_width", 1920)
                screen_h = settings.get("screen_height", 1080)
                logger.warning(
                    "Could not detect desktop resolution (%s); using saved size %sx%s.",
                    exc, screen_w, screen_h,
                )
            flags = pygame.FULLSCREEN
            display_mode = "fullscreen"
        else:
            screen_w = settings.get("screen_width", 1920)
            screen_h = settings.get("screen_height", 1080)
            flags = pygame.RESIZABLE
            display_mode = "windowed"

        from config import calculate_ui_scale, ui_scale_multiplier
        import config

        # Пользовательский масштаб интерфейса (ui_scale_pref) применяется
        # внутри calculate_ui_scale через config.UI_SCALE_MULT.
        config.UI_SCALE_MULT = ui_scale_multiplier(settings.get("ui_scale_pref"))
        config.UI_SCALE = calculate_ui_scale(screen_w, screen_h)
        logger.info(
            "Display configuration: %s %sx%s | UI scale %.2fx | VSync %s | target %s FPS.",
            display_mode, screen_w, screen_h, config.UI_SCALE,
            "on" if settings.get("vsync", True) else "off",
            settings.get("target_fps", FPS_TARGET),
        )

        screen = pygame.display.set_mode(
            (screen_w, screen_h),
            flags,
            vsync=1 if settings.get("vsync", True) else 0,
        )
        pygame.display.set_caption(WINDOW_TITLE)
        actual_w, actual_h = screen.get_size()
        logger.info("Display ready: %sx%s (%s mode).", actual_w, actual_h, display_mode)

        clock = pygame.time.Clock()

        logger.info("Importing game systems...")
        from core.game import Game
        from utils import NUMPY_DISABLED_REASON

        if NUMPY_DISABLED_REASON:
            logger.info("Optional NumPy acceleration disabled: %s.",
                        NUMPY_DISABLED_REASON)
        logger.info("Constructing the game instance...")
        game = Game(screen, clock, settings, settings_manager)
        game.camera.on_resize(actual_w, actual_h)
        log_success(logger, "Game initialized; the main menu is ready.")

        running = True
        while running:
            dt = clock.tick(settings.get("target_fps", FPS_TARGET)) / 1000.0
            dt = min(dt, 0.05)

            events = pygame.event.get()
            for event in events:
                if event.type == pygame.QUIT:
                    running = False
                    break
                if event.type == pygame.VIDEORESIZE:
                    new_flags = (
                        pygame.FULLSCREEN
                        if settings.get("fullscreen") else pygame.RESIZABLE
                    )
                    screen = pygame.display.set_mode(
                        (event.w, event.h), new_flags,
                        vsync=1 if settings.get("vsync", True) else 0,
                    )
                    game.screen = screen
                    game._windowed_size = (event.w, event.h)
                    config.UI_SCALE = calculate_ui_scale(event.w, event.h)
                    game.camera.on_resize(event.w, event.h)
                    from utils import _font_cache
                    _font_cache.clear()
                    game._refresh_fonts()
                    logger.info(
                        "Window resized to %sx%s; UI scale is now %.2fx.",
                        event.w, event.h, config.UI_SCALE,
                    )

            if not running:
                break

            result = game.handle_events(events)
            if result is False:
                running = False
                break

            game.update(dt)
            game.render()
            pygame.display.flip()

    except KeyboardInterrupt:
        logger.info("Ctrl+C received; stopping the game cleanly.")
    except Exception:
        exit_code = 1
        logger.exception("The game stopped because of an unexpected error.")
    finally:
        logger.info("Shutting down...")

        if settings is not None:
            if screen is not None:
                try:
                    settings["screen_width"] = screen.get_width()
                    settings["screen_height"] = screen.get_height()
                except pygame.error:
                    logger.debug("Display is already unavailable; keeping saved dimensions.")
            if settings_manager is not None:
                try:
                    settings_manager.save(settings)
                except Exception:
                    logger.exception("Could not save user settings during shutdown.")

        if game is not None:
            try:
                game.disconnect_network()
            except Exception:
                logger.exception("An error occurred while closing network connections.")

        try:
            if pygame.get_init():
                pygame.quit()
        except Exception:
            logger.exception("An error occurred while shutting down Pygame.")

        log_success(logger, "Shutdown complete.")

    return exit_code


if __name__ == "__main__":
    if sys.argv[1:] == ["--smoke-test"]:
        # Exercise imports and bundled fonts without requiring a display or audio device.
        from core.game import Game  # noqa: F401
        from utils import FONT_PATHS
        import msgpack  # noqa: F401
        import websockets  # noqa: F401

        for path in FONT_PATHS.values():
            if not os.path.isfile(path):
                raise FileNotFoundError(path)
        pygame.font.init()
        for path in FONT_PATHS.values():
            pygame.font.Font(path, 12)
        print(f"Smoke test passed: {WINDOW_TITLE} v{GAME_VERSION}")
        try:
            for line in format_log_lines(collect_system_info()):
                print(f"  {line}")
        except Exception as exc:  # консоль Windows может быть в cp1251
            print(f"  system info unavailable: {exc}")
    else:
        sys.exit(main())
