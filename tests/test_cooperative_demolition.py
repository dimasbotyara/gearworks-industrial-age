"""Regression tests for shared RMB dismantling and contextual hand tools."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest

import pygame

from buildings.walls import Wall
from config import DEFAULT_SETTINGS, Direction, ItemType, TileType
from core.game import Game
from entities.player import Player
from systems.biters import ParasiteManager, ParasiteLarva
from systems.combat import CombatSystem
from systems.fluid_system import FluidSystem
from systems.power_grid import PowerGrid
from world.grid import Grid
from world.pollution import PollutionSystem
from world.trees import Tree, TreeManager


class MemorySettings:
    def save(self, settings):
        pass


def make_game():
    settings = dict(DEFAULT_SETTINGS, language='ru', first_launch=False)
    game = Game(pygame.display.get_surface(), pygame.time.Clock(), settings,
                MemorySettings())
    game.grid = Grid(settings)
    game.player = Player(20 * 32 + 16, 20 * 32 + 16, 'Tester')
    game.tree_manager = TreeManager(game.grid)
    game.pollution = PollutionSystem(game.grid)
    game.power_grid = PowerGrid(game.grid)
    game.fluid_system = FluidSystem(game.grid)
    game.combat = CombatSystem()
    game.biters = ParasiteManager(game.grid, game.pollution)
    return game


class CooperativeDemolitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def _start_wall_demolition(self, game):
        wall = Wall(21, 20, Direction.NORTH)
        self.assertTrue(game.grid.place_building(wall, 21, 20))
        game.input.mouse_right = True
        game.input.mouse_tile = (21, 20)
        game._handle_right_click()
        return wall

    def test_joining_and_leaving_worker_preserves_progress_and_speed(self):
        game = make_game()
        wall = self._start_wall_demolition(game)
        self.assertFalse(game.grid.is_passable(21, 20),
                         'player buildings must be real collision solids')
        self.assertEqual(game.player.active_tool, 'pickaxe')

        game._update_demolish(0.20)
        first_progress = game._demolish_progress
        self.assertAlmostEqual(first_progress, 0.20)

        # The second worker joins an already active session; no reset occurs
        # and the next 0.1 seconds contribute at exactly 2x.
        session = game.register_remote_demolition('remote-1', 'building', 21, 20)
        self.assertIsNotNone(session)
        self.assertAlmostEqual(session.progress, first_progress)
        game._update_demolish(0.10)
        self.assertAlmostEqual(game._demolish_progress, first_progress + 0.20)

        # Releasing RMB / Alt+F4 for the remote worker removes only that
        # worker. The host still proceeds at 1x from the same progress.
        game.stop_remote_demolition('remote-1')
        game._update_demolish(0.10)
        self.assertAlmostEqual(game._demolish_progress, first_progress + 0.30)
        active = game.demolition.get('building:21:20')
        self.assertEqual(active.worker_count, 1)

        game._update_demolish(2.0)
        self.assertIsNone(game.grid.get_building_at(21, 20))
        self.assertTrue(game.grid.is_passable(21, 20),
                        'no building collision may remain after removal')
        self.assertTrue(game.player.inventory.has_item(ItemType.WALL))
        self.assertIsNone(game.player.active_tool)
        self.assertIsNone(game._demolish_target)

    def test_disconnected_worker_cannot_keep_contributing_after_timeout(self):
        game = make_game()
        self._start_wall_demolition(game)
        game.register_remote_demolition('remote-1', 'building', 21, 20)
        game._update_demolish(0.1)
        game.stop_remote_demolition('remote-1')
        # Host is still working, so this next tick must use one worker only.
        before = game._demolish_progress
        game._update_demolish(0.1)
        self.assertAlmostEqual(game._demolish_progress, before + 0.1)

    def test_held_rmb_rejoins_after_an_empty_authoritative_snapshot(self):
        game = make_game()
        wall = self._start_wall_demolition(game)
        self.assertIsNotNone(game.demolition.get('building:21:20'))

        # A client can receive a just-before-start empty snapshot. The next
        # held-RMB input must register again instead of leaving it stuck.
        game.demolition.clear()
        game._handle_right_click(is_drag=True)
        session = game.demolition.get('building:21:20')
        self.assertIsNotNone(session)
        self.assertIs(session.target, wall)

    def test_manual_colony_dismantling_deals_direct_hp_damage_over_about_a_minute(self):
        game = make_game()
        game.biters.create_colonies_from_data([{'tx': 21, 'ty': 20, 'seed': 42}])
        colony = game.biters.colonies[0]
        max_health = colony.max_health
        game.input.mouse_right = True
        game.input.mouse_tile = (21, 20)
        game.input.mouse_world = (21 * 32 + 16, 20 * 32 + 16)
        game._handle_right_click()

        self.assertEqual(game._demolish_total, 60.0)
        game._update_demolish(30.0)
        self.assertAlmostEqual(colony.health, max_health / 2, delta=0.01)
        self.assertTrue(colony.alive)

        game._update_demolish(30.0)
        self.assertNotIn(colony, game.biters.colonies)

    def test_completion_clears_held_tool_after_colony_sync_removed_target(self):
        game = make_game()
        game.biters.create_colonies_from_data([{'tx': 21, 'ty': 20, 'seed': 42}])
        colony = game.biters.colonies[0]
        game.input.mouse_right = True
        game.input.mouse_tile = (21, 20)
        game.input.mouse_world = (21 * 32 + 16, 20 * 32 + 16)
        game._handle_right_click()
        key = game._local_demolition_key
        self.assertEqual(game.player.active_tool, 'axe')

        # Host colony sync may remove the core immediately before the matching
        # demolition-complete packet reaches this client.
        game.biters.destroy_colony(colony)
        game.apply_remote_demolition_complete({
            'kind': 'colony', 'tx': 21, 'ty': 20, 'key': key,
        })
        self.assertIsNone(game._local_demolition_key)
        self.assertIsNone(game.player.active_tool)

    def test_larva_can_be_chopped_with_axe_before_it_hatches(self):
        game = make_game()
        game.biters.create_colonies_from_data([{'tx': 20, 'ty': 20, 'seed': 18}])
        colony = game.biters.colonies[0]
        brood = next(structure for structure in game.biters.structures
                     if structure.kind == 'brood_sac')
        site = game.biters._find_larva_site(brood)
        self.assertIsNotNone(site)
        larva = ParasiteLarva(site[0], site[1], 'guardian', colony.colony_id)
        self.assertTrue(game.grid.register_parasite_structure(larva))
        game.biters.larvae.append(larva)

        game.input.mouse_right = True
        game.input.mouse_tile = site
        game.input.mouse_world = (site[0] * 32 + 16, site[1] * 32 + 16)
        game._handle_right_click()
        self.assertIs(game._demolish_target, larva)
        self.assertEqual(game.player.active_tool, 'axe')

        game._update_demolish(game._demolish_total + .1)
        self.assertNotIn(larva, game.biters.larvae)
        self.assertIsNone(game.grid.get_parasite_structure_at(*site))
        self.assertIsNone(game._demolish_target)

    def test_contextual_tools_use_axe_for_nature_and_colony_pickaxe_for_ore(self):
        game = make_game()
        game.input.mouse_right = True

        tree = Tree(21 * 32 + 16, 20 * 32 + 16, 14)
        game.tree_manager.add_tree(tree)
        game.input.mouse_world = (tree.wx, tree.wy)
        game.input.mouse_tile = (21, 20)
        game._handle_right_click()
        self.assertEqual(game.player.active_tool, 'axe')
        self.assertIs(game.player.mining_target, tree)

        # An ore tile has no tree priority and uses a pickaxe.
        game.player.stop_mining()
        game.tree_manager.remove_tree(tree)
        game.grid.set_tile_type(21, 20, TileType.IRON, 100)
        game._handle_right_click()
        self.assertEqual(game.player.active_tool, 'pickaxe')

        # A physical parasite core is organic, so it switches to the axe even
        # though it is also a collidable, dismantlable structure.
        game.player.stop_mining()
        game.biters.create_colonies_from_data([{'tx': 21, 'ty': 20, 'seed': 42}])
        game._handle_right_click()
        self.assertEqual(game.player.active_tool, 'axe')
        self.assertTrue(getattr(game._demolish_target, 'is_parasite_colony', False))


if __name__ == '__main__':
    unittest.main()
