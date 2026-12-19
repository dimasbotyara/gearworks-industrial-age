#!/usr/bin/env python3
"""Render reproducible, staged game scenes without touching user saves or settings."""
import argparse
import os
from pathlib import Path
import sys
import time

# These must be set before importing pygame. Do not open a window or audio device.
os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['SDL_AUDIODRIVER'] = 'dummy'
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pygame

from config import DEFAULT_SETTINGS, ItemType, TILE_SIZE
from core.game import (BUILDING_CLASSES, LOADING_HOLD_TIME, Game,
                       GameState)
from core.translations import set_language
from world.world_gen import WorldGenerator
from systems.crafting import CraftingSystem
from ui.menu_backgrounds import FADE_DURATION

SCENES = ('menu', 'menu-background-picker', 'settings', 'language-select',
          'loading', 'gameplay', 'inventory', 'crafting-queue', 'assembler')
WORLD_SCENES = {'gameplay', 'inventory', 'crafting-queue', 'assembler'}
# Сцены, которым нужен таймер генерации (снимок экрана «Генерация мира»).
LOADING_PREVIEW = {
    'progress': 0.62,
    'elapsed': 6.4,
    'message': 'Генерация нефти...',
    'stages': ['Инициализация чанков...', 'Настройка биомов...',
               'Генерация озёр...', 'Расчёт глубины воды...',
               'Генерация жил угля...', 'Генерация жил железа...'],
}


class MemorySettings:
    """Game UI expects a settings manager; never write a real config file."""
    def save(self, settings):
        pass


def create_game(language):
    pygame.init()
    pygame.mixer.init()
    screen = pygame.display.set_mode((1280, 720))
    settings = dict(DEFAULT_SETTINGS, language=language, first_launch=False,
                    screen_width=1280, screen_height=720, show_grid=False)
    set_language(language)
    return Game(screen, pygame.time.Clock(), settings, MemorySettings())


def prepare_world(game, seed):
    """Use the normal world-generation path with an explicit seed."""
    import core.game as game_module
    original = game_module.WorldGenerator
    try:
        game_module.WorldGenerator = lambda: WorldGenerator(seed)
        game.start_new_game()
        deadline = time.monotonic() + 180
        while not game._loading_done:
            if time.monotonic() >= deadline:
                raise TimeoutError('World generation did not finish within 180 seconds')
            time.sleep(0.05)
        if game._loading_error:
            raise RuntimeError(f'World generation failed: {game._loading_error}')
    finally:
        game_module.WorldGenerator = original

    # The loading screen holds the finished timer for a moment so the
    # generation time is readable; step past it to enter the world.
    game.update(LOADING_HOLD_TIME + 0.1)
    tx = int(game.player.x // TILE_SIZE)
    ty = int(game.player.y // TILE_SIZE)
    # A staged showcase, not a claim that the production line is operational.
    buildings = [
        (ItemType.FURNACE_STONE, -7, -4, 0),
        (ItemType.FURNACE_STONE, -4, -4, 0),
        (ItemType.DRILL_BURNER, -10, -4, 0),
        (ItemType.ASSEMBLER, 2, -4, 0),
        (ItemType.STORAGE, 7, -4, 0),
        (ItemType.INSERTER, 1, -3, 1),
        (ItemType.POWER_POLE_SMALL, 5, 2, 0),
        (ItemType.LAB, 8, 1, 0),
    ] + [(ItemType.CONVEYOR, x, -1, 1) for x in range(-9, 8)]
    assembler = None
    for item, dx, dy, rotation in buildings:
        building = BUILDING_CLASSES[item](tx + dx, ty + dy, rotation)
        if not game.grid.place_building(building, tx + dx, ty + dy):
            raise RuntimeError(f'Could not place {item} at offset ({dx}, {dy}); try a different seed')
        if item == ItemType.POWER_POLE_SMALL:
            game.power_grid.add_pole(building)
        if item == ItemType.ASSEMBLER:
            assembler = building
    game.update(0.016)  # Activate nearby chunks so the renderer can draw them.
    game._screenshot_inventory = game.player.inventory.to_dict()
    return assembler


def capture_scene(game, scene, assembler):
    """Select a game UI/state and render it using the normal game renderer."""
    if scene in ('menu', 'settings', 'language-select'):
        game.state = GameState.MENU
        game.menu.screen = {'menu': 'main', 'settings': 'settings',
                            'language-select': 'language_select'}[scene]
        # Оверлей фонов мог остаться открытым после соседней сцены.
        game.menu.settings_screen.menu_bg.close()
        game.render()
        return

    if scene == 'menu-background-picker':
        # Настройки → Графика → «Фоны меню» (оверлей выбора сцен).
        game.state = GameState.MENU
        game.menu.screen = 'settings'
        screen = game.menu.settings_screen
        screen.tab = 'graphics'
        screen._layout_key = None
        screen.menu_bg.open()
        # Превью обновляются порциями по два за кадр — прогреваем сетку.
        for _ in range(len(screen.menu_bg._rects.get('tiles', ())) // 2 + 2):
            screen.menu_bg.update(0.016)
        game.render()
        return

    if scene == 'loading':
        # Экран генерации мира (стенд-ин для снимка: прогресс и таймер
        # выставлены вручную, рендер — настоящий).
        # Сбрасываем возможную предыдущую генерацию (prepare_world мог
        # успеть создать мир для других сцен).
        game.state = GameState.LOADING
        game._loading_done = False
        game._loading_error = None
        game._loading_final_time = None
        game._loading_hold = 0.0
        game._loading_progress = LOADING_PREVIEW['progress']
        game._loading_elapsed = LOADING_PREVIEW['elapsed']
        game._loading_stages = list(LOADING_PREVIEW['stages'])
        game._loading_message = LOADING_PREVIEW['message']
        game._loading_anim = 1.4
        game.render()
        return

    # Each world screenshot starts from the same inventory and empty queue,
    # regardless of which other scenes were requested.
    game.player.inventory.clear()
    game.player.inventory.load_from_dict(game._screenshot_inventory)
    game.crafting = CraftingSystem(game.research)
    game.state = GameState.PLAYING
    game.building_ui.close()
    if scene in ('inventory', 'crafting-queue'):
        game.state = GameState.INVENTORY
        layout = game.inventory_ui._layout()
        game.input.mouse_screen = (layout['list'].x + 10, layout['list'].y + 10)
        if scene == 'crafting-queue':
            if not game.crafting.start_hand_craft(ItemType.COPPER_WIRE, game.player.inventory):
                raise RuntimeError('Failed to queue the demo recipe')
            game.crafting.update(0.2, game.player.inventory)
    elif scene == 'assembler':
        if not assembler.set_recipe(ItemType.IRON_GEAR):
            raise RuntimeError('Failed to select the demo assembler recipe')
        game.building_ui.open(assembler)
    game.render()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenes', nargs='+', choices=SCENES, default=list(SCENES),
                        help='Scenes to capture (default: all)')
    parser.add_argument('--language', choices=('ru', 'en'), default='ru',
                        help='Interface language (default: ru; some game labels remain Russian)')
    parser.add_argument('--seed', type=int, default=436857,
                        help='World generation seed (default: 436857)')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'docs' / 'screenshots',
                        help='Output directory; existing scene PNGs are overwritten')
    args = parser.parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    game = None
    try:
        game = create_game(args.language)
        # The menu now starts on a random scene; pin the first one so the
        # documented screenshots stay reproducible between runs.
        game.menu._bg_current = 0
        game.menu._bg_previous = None
        game.menu._bg_from = None
        game.menu._bg_deck = []
        game.menu._bg_transition_elapsed = FADE_DURATION
        # Initialise translations even when capturing a world scene only.
        game.menu.update(0.1)
        assembler = prepare_world(game, args.seed) if WORLD_SCENES.intersection(args.scenes) else None
        # Process in canonical order, independent of the order passed on the CLI.
        for scene in SCENES:
            if scene not in args.scenes:
                continue
            capture_scene(game, scene, assembler)
            path = args.output_dir / f'{scene}.png'
            pygame.image.save(game.screen, str(path))
            print(f'Saved {path}')
    finally:
        pygame.quit()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
