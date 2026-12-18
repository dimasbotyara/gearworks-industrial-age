"""Regression checks for the frame-time fixes: tree root index, nearby fire
spread, quantised pollution dirtying, cached sprites and render-cache
invalidation when visual settings change."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest
from unittest.mock import patch

import pygame

from config import DEFAULT_SETTINGS, TREE_ROOTS_DURATION
from renderer.primitives import get_alpha_circle
from world.grid import Grid
from world.trees import Tree, TreeManager, TreeState


class TreeRootIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((320, 240))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.grid = Grid(dict(DEFAULT_SETTINGS))
        self.manager = TreeManager(self.grid)

    def test_roots_outside_active_chunks_expire_and_leave_the_index(self):
        tree = Tree(160, 160, 16)
        tree._leave_roots()
        self.manager.add_tree(tree)
        self.assertIn(tree, self.manager._roots)

        self.manager.update(TREE_ROOTS_DURATION + 1.0, [])

        self.assertFalse(tree.alive)
        self.assertNotIn(tree, self.manager.trees)
        self.assertNotIn(tree, self.manager._roots)

    def test_roots_are_not_double_advanced_when_chunk_is_active(self):
        tree = Tree(160, 160, 16)
        tree._leave_roots()
        self.manager.add_tree(tree)
        chunk = self.grid.get_chunk(0, 0)

        self.manager.update(1.0, [chunk])

        self.assertAlmostEqual(tree.roots_timer, TREE_ROOTS_DURATION - 1.0)

    def test_stump_that_finishes_burning_joins_root_index(self):
        # The real path: a stump burns down inside an active chunk and its
        # roots must then be tracked for the out-of-range expiry walk.
        tree = Tree(160, 160, 16, initial_stump=True)
        self.manager.add_tree(tree)
        self.assertNotIn(tree, self.manager._roots)
        tree.ignite_stump()
        tree.stump_burn_timer = tree.stump_burn_duration - 0.01
        self.manager.update(0.02, [self.grid.get_chunk(0, 0)])
        self.assertEqual(tree.state, TreeState.ROOTS)
        self.assertIn(tree, self.manager._roots)

    def test_fire_spreads_to_trees_in_adjacent_chunk(self):
        # Chunk size is 512 px: x=500 and x=530 sit in different chunks but
        # are only 30 px apart, so fire must cross the chunk border.
        burning = Tree(500, 160, 16)
        neighbour = Tree(530, 160, 16)
        self.manager.add_tree(burning)
        self.manager.add_tree(neighbour)
        burning.ignite()
        burning.burn_timer = 1.0

        with patch('world.trees.random.random', return_value=0.0):
            self.manager.update(0.016, [self.grid.get_chunk(0, 0)])

        self.assertEqual(neighbour.state, TreeState.BURNING)

    def test_fire_does_not_spread_beyond_spread_range(self):
        burning = Tree(100, 160, 16)
        far = Tree(300, 160, 16)  # same chunk, 200 px away: out of range
        self.manager.add_tree(burning)
        self.manager.add_tree(far)
        burning.ignite()
        burning.burn_timer = 1.0

        with patch('world.trees.random.random', return_value=0.0):
            self.manager.update(0.016, [self.grid.get_chunk(0, 0)])

        self.assertNotEqual(far.state, TreeState.BURNING)


class PollutionDirtyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((320, 240))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.grid = Grid(dict(DEFAULT_SETTINGS))
        self.chunk = self.grid.get_chunk(2, 2)
        self.chunk._rebuild_surface(True, True, False, self.grid)
        self.chunk._dirty = False

    def test_tiny_pollution_change_does_not_rebuild_chunk(self):
        self.chunk.add_pollution(3, 3, 0.5)
        self.assertFalse(self.chunk._dirty)

    def test_visible_pollution_change_rebuilds_chunk(self):
        self.chunk.add_pollution(3, 3, 50.0)
        self.assertTrue(self.chunk._dirty)

    def test_pollution_hidden_chunk_ignores_pollution_changes(self):
        self.chunk._rebuild_surface(True, False, False, self.grid)
        self.chunk._dirty = False
        self.chunk.add_pollution(3, 3, 500.0)
        self.assertFalse(self.chunk._dirty)

    def test_invalidate_render_cache_marks_loaded_chunks_dirty(self):
        chunk = self.grid.get_chunk(4, 4)
        chunk._rebuild_surface(True, True, False, self.grid)
        chunk._dirty = False
        self.grid.invalidate_render_cache()
        self.assertTrue(chunk._dirty)
        self.assertTrue(self.chunk._dirty)


class SpriteCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((320, 240))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_alpha_circle_is_reused_for_same_key(self):
        a = get_alpha_circle(6, (80, 80, 80), 120)
        b = get_alpha_circle(6, (80, 80, 80), 120)
        self.assertIs(a, b)
        self.assertEqual(a.get_size(), (12, 12))

    def test_alpha_circle_differs_for_other_radius(self):
        self.assertIsNot(get_alpha_circle(6, (80, 80, 80), 120),
                         get_alpha_circle(7, (80, 80, 80), 120))


if __name__ == '__main__':
    unittest.main()
