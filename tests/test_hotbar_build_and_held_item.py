"""Regression checks for quickbar building and the held-item visuals.

Two long-standing annoyances are covered here:

* clicking a hotbar slot with the left button used to place the selected
  building instantly (the still-held button continued as a drag-build on the
  next frame);
* once the selected stack was emptied by that placement, build mode was lost
  until the player switched to another slot and back again.

The second block checks that the held item is drawn in front of the face
(instead of hanging at the player's side) for every item type and that
switching slots runs the smooth "into the body / out of the body" animation.
"""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest

import pygame

from config import DEFAULT_SETTINGS, ItemType
from core.game import Game, GameState
from entities.player import Player
from systems.biters import ParasiteManager
from systems.combat import CombatSystem
from systems.fluid_system import FluidSystem
from systems.power_grid import PowerGrid
from world.grid import Grid
from world.pollution import PollutionSystem
from world.trees import TreeManager


class MemorySettings:
    def save(self, settings):
        pass


def make_game():
    settings = dict(DEFAULT_SETTINGS, language='ru', first_launch=False)
    screen = pygame.display.get_surface()
    game = Game(screen, pygame.time.Clock(), settings, MemorySettings())
    game.grid = Grid(settings)
    game.player = Player(20 * 32 + 16, 20 * 32 + 16, 'Tester')
    game.tree_manager = TreeManager(game.grid)
    game.pollution = PollutionSystem(game.grid)
    game.power_grid = PowerGrid(game.grid)
    game.fluid_system = FluidSystem(game.grid)
    game.combat = CombatSystem()
    game.biters = ParasiteManager(game.grid, game.pollution)
    game.state = GameState.PLAYING
    return game


def mouse_event(kind, pos, button=1):
    return pygame.event.Event(kind, {'pos': pos, 'button': button})


def motion_event(pos):
    return pygame.event.Event(pygame.MOUSEMOTION,
                              {'pos': pos, 'rel': (0, 0), 'buttons': (1, 0, 0)})


def hotbar_center(game, slot=0):
    rects, *_ = game.hud._hotbar_layout(*game.screen.get_size(), game.player)
    return rects[slot].center


def aim_at(game, tx, ty):
    """Point the building ghost at a tile without a real camera mapping."""
    game.input.mouse_tile = (tx, ty)
    game.input._update_build_ghost()


class HotbarClickBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1280, 720))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def select_wall_slot(self, game, count=5):
        game.player.inventory.clear()
        game.player.inventory.slots[0].add(ItemType.WALL, count)

    def test_hotbar_click_does_not_place_until_button_is_released(self):
        game = make_game()
        self.select_wall_slot(game)

        # Frame 1: press the left button over quickbar slot 1.
        game.input.update([mouse_event(pygame.MOUSEBUTTONDOWN,
                                       hotbar_center(game))], None)
        game._handle_playing_input()
        self.assertEqual(game.input.build_item, ItemType.WALL)
        self.assertEqual(game.player.inventory.slots[0].count, 5)

        # Frame 2: the button is still held while the cursor moved into the
        # world. This must not place anything.
        game.input.update([motion_event((500, 300))], None)
        aim_at(game, 22, 20)
        game._handle_playing_input()
        self.assertEqual(game.player.inventory.slots[0].count, 5,
                         'клик по хотбару не должен ставить постройку')
        self.assertIsNone(game.grid.get_building_at(22, 20))

        # Release, then a fresh world click builds normally.
        game.input.update([mouse_event(pygame.MOUSEBUTTONUP, (500, 300))],
                          None)
        game._handle_playing_input()
        game.input.update([mouse_event(pygame.MOUSEBUTTONDOWN, (500, 300))],
                          None)
        aim_at(game, 22, 20)
        game._handle_playing_input()
        self.assertEqual(game.player.inventory.slots[0].count, 4)
        self.assertIsNotNone(game.grid.get_building_at(22, 20))

    def test_drag_build_still_works_after_a_fresh_world_press(self):
        game = make_game()
        self.select_wall_slot(game)
        game._handle_hotbar(0)

        game.input.update([mouse_event(pygame.MOUSEBUTTONDOWN, (500, 300))],
                          None)
        aim_at(game, 22, 20)
        game._handle_playing_input()
        self.assertIsNotNone(game.grid.get_building_at(22, 20))

        # Keep the button held and drag to the next tile.
        game.input.update([motion_event((520, 300))], None)
        aim_at(game, 23, 20)
        game._handle_playing_input()
        self.assertIsNotNone(game.grid.get_building_at(23, 20))

    def test_build_mode_returns_when_the_selected_stack_is_refilled(self):
        game = make_game()
        self.select_wall_slot(game, count=1)

        game.input.update([mouse_event(pygame.MOUSEBUTTONDOWN,
                                       hotbar_center(game))], None)
        game._handle_playing_input()
        game.input.update([mouse_event(pygame.MOUSEBUTTONUP, (500, 300))],
                          None)
        game.input.update([mouse_event(pygame.MOUSEBUTTONDOWN, (500, 300))],
                          None)
        aim_at(game, 22, 20)
        game._handle_playing_input()

        self.assertEqual(game.player.inventory.slots[0].count, 0)
        self.assertIsNotNone(game.grid.get_building_at(22, 20))
        self.assertIsNone(game.input.build_item,
                          'пустой стек убирает призрак постройки')

        # The same slot gets items again (crafting, pickup, inventory move).
        game.player.inventory.slots[0].add(ItemType.WALL, 3)
        game._sync_hotbar_selection()
        self.assertEqual(game.player.selected_hotbar_slot, 0)
        self.assertEqual(game.input.build_item, ItemType.WALL,
                         'стек снова полон — призрак должен вернуться')

        game.input.update([mouse_event(pygame.MOUSEBUTTONUP, (500, 300))],
                          None)
        game.input.update([mouse_event(pygame.MOUSEBUTTONDOWN, (500, 300))],
                          None)
        aim_at(game, 23, 20)
        game._handle_playing_input()
        self.assertIsNotNone(game.grid.get_building_at(23, 20),
                             'после возврата предметов строить можно снова')

    def test_right_click_keeps_build_mode(self):
        """ПКМ режим строительства больше не закрывает — только снос/добыча."""
        game = make_game()
        self.select_wall_slot(game)
        game._handle_hotbar(0)
        self.assertEqual(game.input.build_item, ItemType.WALL)

        game.input.update([mouse_event(pygame.MOUSEBUTTONDOWN, (500, 300),
                                       button=3)], None)
        game._handle_playing_input()
        self.assertEqual(game.input.build_item, ItemType.WALL,
                         'ПКМ не выходит из режима строительства')

    def test_escape_keeps_build_mode(self):
        """Esc ставит игру на паузу, но призрак постройки не убирает."""
        game = make_game()
        self.select_wall_slot(game)
        game._handle_hotbar(0)
        game.input.actions['escape'] = True
        game._handle_playing_input()
        self.assertEqual(game.state, GameState.PAUSED)
        self.assertEqual(game.input.build_item, ItemType.WALL,
                         'выход из режима — только выбор другого предмета')

    def test_picked_up_building_rearms_build_mode(self):
        """Пустой слот + подобранное здание = призрак включается сам."""
        game = make_game()
        game.player.inventory.clear()
        game._handle_hotbar(0)
        self.assertIsNone(game.input.build_item)
        self.assertEqual(game.player.selected_hotbar_slot, 0)

        # Снесли стену, предмет подобрался в выбранный пустой слот.
        game.player.inventory.slots[0].add(ItemType.WALL, 1)
        game._sync_hotbar_selection()
        self.assertEqual(game.input.build_item, ItemType.WALL,
                         'подбор в выбранный слот сразу включает строительство')

    def test_selecting_other_item_is_the_only_way_out(self):
        game = make_game()
        self.select_wall_slot(game)
        game._handle_hotbar(0)
        self.assertEqual(game.input.build_item, ItemType.WALL)
        game.player.inventory.slots[1].add(ItemType.IRON_ORE, 3)
        game._handle_hotbar(1)
        self.assertIsNone(game.input.build_item)
        self.assertIsNone(game.input.build_item,
                          'другой (нестроительный) предмет закрывает режим')

    def test_number_key_selection_while_holding_left_button_does_not_build(self):
        game = make_game()
        self.select_wall_slot(game)
        game.input.mouse_left = True
        game.input.mouse_left_pressed = False
        game.input.actions['hotbar'] = 0
        game._handle_playing_input()
        self.assertEqual(game.player.selected_hotbar_slot, 0)

        aim_at(game, 22, 20)
        game._handle_playing_input()
        self.assertEqual(game.player.inventory.slots[0].count, 5)
        self.assertIsNone(game.grid.get_building_at(22, 20))


class HeldItemVisualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((320, 240))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def make_player(self, item, r=20):
        player = Player(0, 0, 'Tester')
        player.inventory.clear()
        player.weapon = None
        player.armor = None
        player.axe = ItemType.AXE
        player.pickaxe = ItemType.PICKAXE
        if item in (ItemType.PISTOL, ItemType.RIFLE):
            player.weapon = item
            player.selected_item = item
        elif item in (ItemType.AXE, ItemType.PICKAXE):
            player.selected_item = item
        else:
            player.inventory.slots[0].add(item, 2)
            player.selected_item = item
        player.angle = 0.0
        player._update_held_item_animation(0.0)
        player._update_held_item_animation(10.0)  # settle instantly
        return player

    def test_held_item_is_drawn_in_front_of_the_face(self):
        for item in (ItemType.PISTOL, ItemType.RIFLE, ItemType.AXE,
                     ItemType.PICKAXE, ItemType.WALL, ItemType.FURNACE_STONE):
            with self.subTest(item=item):
                player = self.make_player(item)
                surface = pygame.Surface((320, 320), pygame.SRCALPHA)
                player._render_held_item_topdown(surface, 160, 160, 20, None)
                rect = surface.get_bounding_rect()
                self.assertFalse(rect.width == 0 and rect.height == 0,
                                 'предмет должен быть виден')
                self.assertGreater(
                    rect.left, 160 + 10,
                    'предмет не должен висеть сбоку/под телом',
                )
                self.assertGreater(
                    rect.right, 160 + 34,
                    'предмет должен выступать перед игроком',
                )

    def test_slot_change_runs_the_in_and_out_animation(self):
        player = self.make_player(ItemType.WALL)
        self.assertEqual(player._held_visual_item, ItemType.WALL)

        player.selected_item = ItemType.AXE  # new slot (axe is equipped)
        player._update_held_item_animation(0.01)
        self.assertEqual(player._held_visual_item, 'axe')
        self.assertEqual(player._held_prev_item, ItemType.WALL)
        self.assertLess(player._held_anim_elapsed,
                        player._held_anim_duration)

        # The outgoing item shrinks/fades, the incoming one grows in.
        scaled = player._get_held_anim_sprite('axe', 20, None, 0.0, 0.5, 255)
        full = player._get_held_anim_sprite('axe', 20, None, 0.0, 1.0, 255)
        self.assertLess(scaled.get_width(), full.get_width())
        faded = player._get_held_anim_sprite('axe', 20, None, 0.0, 1.0, 90)
        self.assertEqual(faded.get_alpha(), 90)

        player._update_held_item_animation(player._held_anim_duration)
        self.assertEqual(player._held_anim_elapsed,
                         player._held_anim_duration)

    def test_render_smoke_with_held_items(self):
        surface = pygame.Surface((320, 240))
        for item in (None, ItemType.PISTOL, ItemType.RIFLE, ItemType.AXE,
                     ItemType.PICKAXE, ItemType.WALL, ItemType.WOOD):
            player = self.make_player(item) if item else None
            if player is None:
                player = Player(0, 0, 'Tester')
                player.selected_item = None
                player._update_held_item_animation(0.0)
            player.x = 0
            player.y = 0
            surface.fill((40, 60, 40))
            player.render(surface, _StaticCamera(2.0, 160, 120))
            player.update(0.05, {}, None)


class _StaticCamera:
    """Minimal camera stub for rendering a single player at a fixed spot."""

    def __init__(self, zoom, screen_x, screen_y):
        self.zoom = zoom
        self.screen_x = screen_x
        self.screen_y = screen_y

    def world_to_screen(self, x, y):
        return self.screen_x + x * self.zoom, self.screen_y + y * self.zoom

    def screen_to_world(self, x, y):
        return ((x - self.screen_x) / self.zoom,
                (y - self.screen_y) / self.zoom)

    def is_visible(self, x, y, margin=0):
        return True


if __name__ == '__main__':
    unittest.main()
