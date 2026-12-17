"""Regression tests for the tree, stump and roots lifecycle."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest
from unittest.mock import patch

import pygame

from config import DEFAULT_SETTINGS, TREE_ROOTS_DURATION
from entities.player import Player
from world.grid import Grid
from world.trees import Tree, TreeManager, TreeState


class TreeLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((320, 240))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def make_grid(self):
        return Grid(dict(DEFAULT_SETTINGS))

    def test_generated_stump_is_visible_solid_and_mineable(self):
        tree = Tree(160, 160, 16, initial_stump=True)

        self.assertEqual(tree.state, TreeState.STUMP)
        self.assertTrue(tree.alive)
        self.assertGreaterEqual(tree.stump_radius, 7)
        self.assertGreater(tree.get_collision_radius(), 0)
        self.assertTrue(tree.is_mineable())
        self.assertNotEqual(tree._color_crown, (50, 40, 30))
        self.assertGreater(tree._color_crown[0], tree._color_crown[1])
        self.assertGreater(tree._color_crown_light[0], tree._color_crown_light[2])

    def test_manual_chop_uses_the_thirty_percent_stump_chance(self):
        with patch('world.trees.random.random', return_value=0.29):
            stump_tree = Tree(160, 160, 16)
            stump_tree.finish_manual_chop()
        self.assertEqual(stump_tree.state, TreeState.STUMP)
        self.assertTrue(stump_tree.alive)

        with patch('world.trees.random.random', return_value=0.30):
            gone_tree = Tree(192, 160, 16)
            gone_tree.finish_manual_chop()
        self.assertFalse(gone_tree.alive)
        self.assertEqual(gone_tree.state, TreeState.DEAD)

    def test_stump_yields_exactly_zero_or_one_wood(self):
        with patch('world.trees.random.random', return_value=0.19):
            no_wood_tree = Tree(160, 160, 16, initial_stump=True)
            self.assertEqual(no_wood_tree.finish_manual_chop(), 0)
        self.assertEqual(no_wood_tree.state, TreeState.ROOTS)

        with patch('world.trees.random.random', return_value=0.20):
            wood_tree = Tree(192, 160, 16, initial_stump=True)
            self.assertEqual(wood_tree.finish_manual_chop(), 1)
        self.assertEqual(wood_tree.state, TreeState.ROOTS)

    def test_roots_fade_for_thirty_seconds_without_collision_or_mining(self):
        grid = self.make_grid()
        manager = TreeManager(grid)
        tree = Tree(160, 160, 16, initial_stump=True)
        manager.add_tree(tree)

        with patch('world.trees.random.random', return_value=0.20):
            tree.take_damage(tree.health)

        self.assertEqual(tree.state, TreeState.ROOTS)
        self.assertEqual(tree.roots_timer, TREE_ROOTS_DURATION)
        self.assertFalse(tree.is_collidable())
        self.assertFalse(tree.is_mineable())
        self.assertIsNone(manager.get_tree_at(tree.wx, tree.wy, 24))
        self.assertEqual(manager.get_tree_hit(tree.wx, tree.wy), None)

        tree.update(15.0, grid)
        self.assertEqual(tree.roots_timer, 15.0)
        self.assertTrue(tree.alive)
        tree.update(15.0, grid)
        self.assertFalse(tree.alive)
        self.assertEqual(tree.roots_timer, 0.0)

    def test_burn_can_leave_an_ignited_stump_then_roots(self):
        grid = self.make_grid()
        tree = Tree(160, 160, 16)
        tree.ignite()

        # First roll: stump appears. Second roll: the new stump ignites.
        with patch('world.trees.random.random', side_effect=(0.19, 0.69)):
            tree.update(tree.burn_duration, grid)
        self.assertEqual(tree.state, TreeState.STUMP)
        self.assertTrue(tree.stump_burning)

        tree.update(tree.stump_burn_duration, grid)
        self.assertEqual(tree.state, TreeState.ROOTS)
        self.assertTrue(tree.alive)
        self.assertFalse(tree.is_collidable())

    def test_burn_without_stump_has_no_residual_collision(self):
        grid = self.make_grid()
        manager = TreeManager(grid)
        tree = Tree(160, 160, 16)
        manager.add_tree(tree)
        tree.ignite()

        with patch('world.trees.random.random', return_value=0.80):
            tree.update(tree.burn_duration, grid)

        self.assertFalse(tree.alive)
        self.assertFalse(tree.is_collidable())
        self.assertIsNone(manager.get_tree_at(tree.wx, tree.wy, 24))
        self.assertEqual(manager.get_tree_hit(tree.wx, tree.wy), None)

    def test_player_does_not_collide_with_roots(self):
        grid = self.make_grid()
        tree = Tree(160, 160, 16, initial_stump=True)
        tree._leave_roots()
        grid.add_tree(tree)
        player = Player(120, 160, 'Tester')

        result_x, result_y = player._check_collision(140, 160, grid)
        self.assertEqual((result_x, result_y), (140, 160))

    def test_new_stump_fields_round_trip_and_legacy_defaults(self):
        tree = Tree(160, 160, 16, initial_stump=True)
        tree.ignite_stump()
        tree.stump_burn_timer = 0.75
        data = tree.to_dict()
        loaded = Tree.from_dict(data)

        self.assertEqual(loaded.state, TreeState.STUMP)
        self.assertEqual(loaded.stump_radius, tree.stump_radius)
        self.assertEqual(loaded.stump_variant, tree.stump_variant)
        self.assertTrue(loaded.stump_burning)
        self.assertEqual(loaded.stump_burn_timer, 0.75)

        legacy = Tree.from_dict({
            'wx': 160, 'wy': 160, 'radius': 16,
            'state': TreeState.STUMP, 'health': 14,
            'pollution': 0, 'green_var': 0, 'alive': True,
        })
        self.assertEqual(legacy.state, TreeState.STUMP)
        self.assertGreaterEqual(legacy.stump_radius, 7)
        self.assertFalse(legacy.stump_burning)
        self.assertEqual(legacy.roots_timer, 0.0)


if __name__ == '__main__':
    unittest.main()
