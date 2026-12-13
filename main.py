"""
main.py — Точка входа в игру. Инициализация Pygame, запуск Game.
"""
import sys
import os
import pygame
from config import SCREEN_WIDTH, SCREEN_HEIGHT, FPS_TARGET, WINDOW_TITLE, DEFAULT_SETTINGS
from save.settings import SettingsManager


def main():
    pygame.init()
    pygame.mixer.init()

    settings_manager = SettingsManager()
    settings = settings_manager.load()

    # Получаем разрешение из настроек (автоопределённое)
    screen_w = settings.get("screen_width", 1920)
    screen_h = settings.get("screen_height", 1080)
    fullscreen = settings.get("fullscreen", True)

    # ✅ ВЫЧИСЛЯЕМ UI SCALE
    from config import calculate_ui_scale
    import config
    config.UI_SCALE = calculate_ui_scale(screen_w, screen_h)
    print(f"[UI] Разрешение: {screen_w}x{screen_h}, Scale: {config.UI_SCALE:.2f}x")

    # Создаём окно
    if fullscreen:
        flags = pygame.FULLSCREEN
    else:
        flags = pygame.RESIZABLE

    screen = pygame.display.set_mode(
        (screen_w, screen_h),
        flags,
        vsync=1 if settings.get("vsync", True) else 0,
    )
    pygame.display.set_caption(WINDOW_TITLE)

    clock = pygame.time.Clock()

    from core.game import Game
    game = Game(screen, clock, settings, settings_manager)
    game.camera.on_resize(screen_w, screen_h)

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
                # Пересчитываем scale при ресайзе
                config.UI_SCALE = calculate_ui_scale(event.w, event.h)
                game.camera.on_resize(event.w, event.h)
                # Сбрасываем кэш шрифтов
                from utils import _font_cache
                _font_cache.clear()

        if not running:
            break

        result = game.handle_events(events)
        if result is False:
            running = False
            break

        game.update(dt)
        game.render()

        pygame.display.flip()

    # Сохраняем текущее разрешение
    settings['screen_width'] = screen.get_width()
    settings['screen_height'] = screen.get_height()
    settings_manager.save(settings)

    game.disconnect_network()
    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    if sys.argv[1:] == ["--smoke-test"]:
        # Exercise imports and bundled fonts without requiring a display or audio device.
        from core.game import Game
        from utils import FONT_PATHS
        import msgpack
        import websockets
        for path in FONT_PATHS.values():
            if not os.path.isfile(path):
                raise FileNotFoundError(path)
        pygame.font.init()
        for path in FONT_PATHS.values():
            pygame.font.Font(path, 12)
        print("Smoke test passed")
    else:
        main()