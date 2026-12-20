"""Regression checks for gameplay fixes: bullet collisions, build range,
RMB build-cancel and timed building demolition."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest
from types import SimpleNamespace

import pygame

from config import (
    DEFAULT_SETTINGS, Direction, ItemType, TileType,
    BUILDING_MINE_TIMES, PLAYER_BUILD_RANGE,
)
from core.game import Game
from entities.player import Player
from systems.combat import CombatSystem
from systems.biters import ParasiteManager
from systems.fluid_system import FluidSystem
from systems.power_grid import PowerGrid
from world.grid import Grid
from world.pollution import PollutionSystem
from world.trees import Tree, TreeManager
from buildings.walls import Wall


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
    return game


def fire_bullet_at(game, x, y, angle, max_steps=100):
    """Fire a bullet and step the combat system until it dies or leaves."""
    bullet = game.combat.fire_bullet({
        'x': x, 'y': y, 'angle': angle,
        'speed': 600, 'damage': 10, 'max_lifetime': 3.0,
    })
    for _ in range(max_steps):
        game.combat.update(0.016, [], [], game.grid, game.tree_manager, None)
        if not bullet.alive:
            break
    return bullet


class BulletCollisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_bullet_stops_at_tree_and_damages_it(self):
        game = make_game()
        tree = Tree(12 * 32, 5 * 32, 14)
        game.tree_manager.add_tree(tree)

        bullet = fire_bullet_at(game, 5 * 32, 5 * 32, 0.0)

        self.assertFalse(bullet.alive, 'пуля должна остановиться о дерево')
        self.assertLess(tree.health, tree.max_health,
                        'дерево должно получить урон от пули')

    def test_bullet_passes_over_water(self):
        game = make_game()
        game.grid.set_tile_type(8, 5, TileType.WATER)

        bullet = fire_bullet_at(game, 5 * 32, 5 * 32, 0.0)

        self.assertTrue(bullet.alive,
                        'пуля не должна врезаться в воду')

    def test_bullet_stops_at_solid_building(self):
        game = make_game()
        wall = Wall(8, 5, Direction.NORTH)
        self.assertTrue(game.grid.place_building(wall, 8, 5))

        bullet = fire_bullet_at(game, 5 * 32, 5 * 32, 0.0)

        self.assertFalse(bullet.alive, 'пуля должна остановиться о стену')


class BuildRangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_build_range_boundary(self):
        game = make_game()
        # Игрок на тайле (20, 20)
        self.assertTrue(game._in_build_range(20 + PLAYER_BUILD_RANGE, 20))
        self.assertFalse(game._in_build_range(20 + PLAYER_BUILD_RANGE + 1, 20))
        self.assertTrue(game._in_build_range(20 - PLAYER_BUILD_RANGE, 20))

    def test_building_beyond_range_is_not_placed(self):
        game = make_game()
        game.player.inventory.add_item(ItemType.CONVEYOR, 5)
        inp = game.input
        inp.build_item = ItemType.CONVEYOR
        inp.build_rotation = Direction.NORTH

        inp.build_ghost_tx = 20 + PLAYER_BUILD_RANGE + 2
        inp.build_ghost_ty = 20
        game._handle_build(is_drag=False)
        self.assertIsNone(
            game.grid.get_building_at(inp.build_ghost_tx, inp.build_ghost_ty),
            'за пределами дистанции строить нельзя')

        inp.build_ghost_tx = 20 + PLAYER_BUILD_RANGE - 2
        inp.build_ghost_ty = 20
        game._handle_build(is_drag=False)
        self.assertIsNotNone(
            game.grid.get_building_at(inp.build_ghost_tx, inp.build_ghost_ty),
            'в пределах дистанции строить можно')

    def test_multitile_building_uses_nearest_tile(self):
        game = make_game()
        # Котёл 3x2: игрок рядом с дальним углом — всё равно в радиусе
        self.assertTrue(game._in_build_range(25, 20, ItemType.BOILER))
        # Но не бесконечно далеко
        self.assertFalse(game._in_build_range(40, 20, ItemType.BOILER))


class BuildCancelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_right_click_keeps_build_mode(self):
        """ПКМ больше не выходит из строительства: только снос/добыча."""
        game = make_game()
        inp = game.input
        inp.select_building(ItemType.WALL)
        inp.mouse_right_pressed = True

        game._handle_playing_input()

        self.assertEqual(inp.build_item, ItemType.WALL,
                         'режим строительства живёт до выбора другого предмета')


class ToolRequirementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_space_shot_temporarily_draws_weapon_and_slot_change_clears_it(self):
        game = make_game()
        player = game.player
        self.assertEqual(player.weapon, ItemType.PISTOL)
        self.assertIsNone(player.get_held_item())

        game.input.actions['shoot'] = True
        game._handle_playing_input()
        self.assertAlmostEqual(player.temporary_weapon_timer, 3.0)
        self.assertEqual(player.get_held_item(), ItemType.PISTOL)

        player.update(2.5, {}, None)
        self.assertGreater(player.temporary_weapon_timer, 0.0)
        player.update(0.51, {}, None)
        self.assertEqual(player.temporary_weapon_timer, 0.0)
        self.assertIsNone(player.get_held_item())

        player.hold_temporary_weapon(3.0)
        self.assertTrue(game._handle_hotbar(0))
        self.assertEqual(player.temporary_weapon_timer, 0.0)
        self.assertEqual(player.selected_hotbar_slot, 0)

    def test_missing_axe_disables_tree_and_parasite_structure_work(self):
        game = make_game()
        game.player.axe = None
        tree = Tree(21 * 32 + 16, 20 * 32 + 16, 14)
        game.tree_manager.add_tree(tree)
        game.input.mouse_tile = (21, 20)
        game.input.mouse_world = (tree.wx, tree.wy)
        game.input.mouse_right = True
        game._handle_right_click(is_drag=False)
        self.assertTrue(tree.alive)
        self.assertIsNone(game.player.mining_target)

        manager = ParasiteManager(game.grid, game.pollution)
        manager.create_colonies_from_data([
            {'tx': 22, 'ty': 20, 'seed': 4123},
        ])
        game.biters = manager
        game.input.mouse_tile = (22, 20)
        game._handle_right_click(is_drag=False)
        self.assertIsNone(game._demolish_target)
        self.assertTrue(manager.colonies[0].alive)

    def test_missing_pickaxe_disables_ore_and_player_building_work(self):
        game = make_game()
        game.player.pickaxe = None
        game.grid.set_tile_type(21, 20, TileType.IRON, 200)
        game.input.mouse_tile = (21, 20)
        game.input.mouse_world = (21 * 32 + 16, 20 * 32 + 16)
        game.input.mouse_right = True
        game._handle_right_click(is_drag=False)
        self.assertIsNone(game.player.mining_target)
        self.assertEqual(game.grid.get_tile(21, 20).resource_amount, 200)

        wall = Wall(22, 20, Direction.NORTH)
        self.assertTrue(game.grid.place_building(wall, 22, 20))
        game.input.mouse_tile = (22, 20)
        game._handle_right_click(is_drag=False)
        self.assertIsNone(game._demolish_target)
        self.assertIs(game.grid.get_building_at(22, 20), wall)

    def test_all_eight_hotbar_slots_select_real_inventory_stacks(self):
        game = make_game()
        game.player.inventory.clear()
        items = [
            ItemType.WOOD, ItemType.WALL, ItemType.STONE,
            ItemType.CONVEYOR, ItemType.COAL, ItemType.DRILL_BURNER,
            ItemType.IRON_PLATE, ItemType.FURNACE_STONE,
        ]
        for slot, item_type in zip(game.player.inventory.slots, items):
            slot.add(item_type, 2)

        for index, item_type in enumerate(items):
            self.assertTrue(game._handle_hotbar(index))
            self.assertEqual(game.player.selected_hotbar_slot, index)
            self.assertEqual(game.player.selected_item, item_type)
            if item_type == ItemType.WALL:
                self.assertEqual(game.input.build_item, ItemType.WALL)
            # Repeating the same key clears both selection and build mode.
            self.assertFalse(game._handle_hotbar(index))
            self.assertEqual(game.player.selected_hotbar_slot, -1)
            self.assertIsNone(game.player.selected_item)
            self.assertIsNone(game.input.build_item)

        # Selecting an empty physical slot remains an empty-hand selection.
        game.player.inventory.slots[7].clear()
        self.assertFalse(game._handle_hotbar(7))
        self.assertEqual(game.player.selected_hotbar_slot, 7)
        self.assertIsNone(game.player.selected_item)
        self.assertIsNone(game.player.get_held_item())
        self.assertFalse(game._handle_hotbar(7))
        self.assertEqual(game.player.selected_hotbar_slot, -1)

        # The ninth inventory slot is no longer part of the quickbar.
        game.player.inventory.slots[8].clear()
        game.player.inventory.slots[8].add(ItemType.AMMO_NORMAL, 2)
        self.assertFalse(game._handle_hotbar(8))
        self.assertEqual(game.player.selected_hotbar_slot, -1)


class DemolishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_demolish_takes_time_and_returns_item(self):
        game = make_game()
        wall = Wall(21, 20, Direction.NORTH)
        self.assertTrue(game.grid.place_building(wall, 21, 20))

        inp = game.input
        inp.mouse_tile = (21, 20)
        inp.mouse_right = True

        game._handle_right_click(is_drag=False)
        self.assertIs(game._demolish_target, wall)
        self.assertIsNotNone(game.grid.get_building_at(21, 20),
                             'снос не должен быть мгновенным')

        # Половина времени — ещё стоит
        game._update_demolish(BUILDING_MINE_TIMES[ItemType.WALL] * 0.5)
        self.assertIsNotNone(game.grid.get_building_at(21, 20))

        # Остаток — снесено, предмет возвращён
        game._update_demolish(BUILDING_MINE_TIMES[ItemType.WALL] * 0.6)
        self.assertIsNone(game.grid.get_building_at(21, 20))
        self.assertIsNone(game._demolish_target)
        self.assertTrue(game.player.inventory.has_item(ItemType.WALL),
                        'предмет здания должен вернуться в инвентарь')

    def test_releasing_rmb_cancels_demolish(self):
        game = make_game()
        wall = Wall(21, 20, Direction.NORTH)
        self.assertTrue(game.grid.place_building(wall, 21, 20))

        inp = game.input
        inp.mouse_tile = (21, 20)
        inp.mouse_right = True
        game._handle_right_click(is_drag=False)
        self.assertIs(game._demolish_target, wall)

        inp.mouse_right = False
        game._update_demolish(0.1)
        self.assertIsNone(game._demolish_target,
                          'отпустил ПКМ — снос отменён')
        self.assertIsNotNone(game.grid.get_building_at(21, 20))

    def test_demolish_times_differ_per_building(self):
        self.assertLess(BUILDING_MINE_TIMES[ItemType.PIPE],
                        BUILDING_MINE_TIMES[ItemType.FURNACE_ELECTRIC])
        self.assertLess(BUILDING_MINE_TIMES[ItemType.CONVEYOR],
                        BUILDING_MINE_TIMES[ItemType.ROCKET_SILO])
        self.assertGreater(BUILDING_MINE_TIMES[ItemType.ROCKET_SILO], 4.0)


if __name__ == '__main__':
    unittest.main()
