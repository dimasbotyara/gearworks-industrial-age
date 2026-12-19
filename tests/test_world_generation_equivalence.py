"""Ускоренная генерация мира обязана давать ровно тот же мир.

Проверяем две вещи:
* векторизованный шум (numpy) считает бит в бит то же, что и скалярный;
* быстрые пути воды и лесов дают те же тайлы и тот же список деревьев,
  что и прежний скалярный код, включая порядок вызовов rng.
"""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import random
import unittest
from unittest.mock import patch

from config import DEFAULT_SETTINGS, TileType
from utils import NUMPY_AVAILABLE, SimpleNoise, numpy_noise2d
from world.grid import Grid
from world.world_gen import WorldGenerator

needs_numpy = unittest.skipUnless(NUMPY_AVAILABLE, 'нужен numpy')


def make_grid(settings=None):
    return Grid(dict(settings or DEFAULT_SETTINGS))


def small_generator(seed=12345, chunks=8):
    """Генератор с урезанным миром: тесты остаются быстрыми."""
    gen = WorldGenerator(seed=seed)
    gen.spawn_x = gen.spawn_y = chunks * 8
    # Небольшой оазис внутри урезанного мира — проверяем и ветку blend.
    gen.green_biome_center = (chunks * 12, chunks * 12)
    gen.green_biome_radius = 40
    return gen


class NoiseEquivalenceTests(unittest.TestCase):
    @needs_numpy
    def test_vectorised_noise_matches_scalar_bit_for_bit(self):
        import numpy as np
        noise = SimpleNoise(seed=4242)
        fast = numpy_noise2d(noise)
        rng = random.Random(9)
        xs = [rng.uniform(-4096, 4096) for _ in range(400)]
        ys = [rng.uniform(-4096, 4096) for _ in range(400)]
        values = fast(np.array(xs, dtype=np.float64),
                      np.array(ys, dtype=np.float64))
        for x, y, value in zip(xs, ys, values):
            self.assertEqual(noise.noise2d(x, y), value)

    @needs_numpy
    def test_vectorised_noise_matches_on_integer_lattice(self):
        import numpy as np
        noise = SimpleNoise(seed=7)
        fast = numpy_noise2d(noise)
        coords = np.arange(-32, 32, dtype=np.float64)
        gx, gy = np.meshgrid(coords, coords)
        values = fast(gx, gy)
        for row in range(gx.shape[0]):
            for col in range(gx.shape[1]):
                self.assertEqual(
                    noise.noise2d(float(gx[row, col]), float(gy[row, col])),
                    values[row, col],
                )

    def test_missing_numpy_falls_back_to_none(self):
        with patch('utils._np', None):
            self.assertIsNone(numpy_noise2d(SimpleNoise(seed=1)))


class WaterEquivalenceTests(unittest.TestCase):
    def _water_tiles(self, grid, chunks):
        return [
            (tile.tx, tile.ty, tile.tile_type, tile.color,
             tile.water_depth, tile._base_color, tile.is_water)
            for cy in range(chunks)
            for cx in range(chunks)
            for row in grid.get_chunk(cx, cy).tiles
            for tile in row
        ]

    def setUp(self):
        self.chunks = 8
        self.patches = patch.multiple(
            'world.world_gen', WORLD_SIZE_CHUNKS=self.chunks,
            WORLD_SIZE_TILES=self.chunks * 16,
        )

    def _prepared_world(self):
        """Генератор и сетка до воды (создаём вне патча размеров мира)."""
        gen = small_generator(chunks=self.chunks)
        grid = make_grid()
        with self.patches:
            gen._init_chunks(grid)
            gen._apply_biomes(grid)
        return gen, grid

    @needs_numpy
    def test_fast_water_matches_scalar_water(self):
        scalar_gen, scalar_grid = self._prepared_world()
        fast_gen, fast_grid = self._prepared_world()
        with self.patches:
            scalar_gen._generate_water_scalar(scalar_grid, 0.72, 0.50)
            applied = fast_gen._generate_water_vectorized(
                fast_grid, 0.72, 0.50)

        self.assertTrue(applied)
        scalar_tiles = self._water_tiles(scalar_grid, self.chunks)
        self.assertEqual(scalar_tiles,
                         self._water_tiles(fast_grid, self.chunks))
        self.assertTrue(any(tile[2] == TileType.WATER
                            for tile in scalar_tiles))

    @needs_numpy
    def test_water_falls_back_when_numpy_is_missing(self):
        scalar_gen, scalar_grid = self._prepared_world()
        with self.patches:
            scalar_gen._generate_water_scalar(scalar_grid, 0.72, 0.50)
        reference = self._water_tiles(scalar_grid, self.chunks)

        gen, grid = self._prepared_world()
        with self.patches:
            with patch('world.world_gen.numpy_noise2d', lambda noise: None):
                self.assertFalse(
                    gen._generate_water_vectorized(grid, 0.72, 0.50))
                gen._generate_water(grid)
        self.assertEqual(reference, self._water_tiles(grid, self.chunks))


class ForestEquivalenceTests(unittest.TestCase):
    def _build_world(self, chunks=4):
        gen = small_generator(chunks=chunks)
        grid = make_grid()
        with patch.multiple('world.world_gen',
                            WORLD_SIZE_CHUNKS=chunks,
                            WORLD_SIZE_TILES=chunks * 16):
            gen._init_chunks(grid)
            gen._apply_biomes(grid)
        return gen, grid

    @needs_numpy
    def test_fast_forests_match_scalar_forests(self):
        fast_gen, fast_grid = self._build_world()
        with patch.multiple('world.world_gen',
                            WORLD_SIZE_CHUNKS=4, WORLD_SIZE_TILES=64):
            fast = fast_gen._generate_forests(fast_grid)

        scalar_gen, scalar_grid = self._build_world()
        with patch.multiple('world.world_gen',
                            WORLD_SIZE_CHUNKS=4, WORLD_SIZE_TILES=64):
            with patch('world.world_gen.numpy_noise2d',
                       lambda noise: None):
                scalar = scalar_gen._generate_forests(scalar_grid)

        self.assertEqual(fast, scalar)
        self.assertTrue(fast)
        # rng продвинулся одинаково: следующие значения совпадают.
        self.assertEqual(fast_gen.rng.random(), scalar_gen.rng.random())


class TileColorTests(unittest.TestCase):
    def test_color_is_computed_on_first_read_and_cached(self):
        from world.tile import Tile
        tile = Tile(101, 202)
        self.assertIsNone(tile._color)
        color = tile.color
        self.assertEqual(color, tile._color)
        self.assertIs(tile.color, color)
        self.assertEqual(color, Tile(101, 202)._pick_color())

    def test_explicit_color_assignment_wins(self):
        from world.tile import Tile
        tile = Tile(1, 1)
        tile.color = (1, 2, 3)
        self.assertEqual(tile.color, (1, 2, 3))

    def test_water_tile_color_matches_eager_value(self):
        from world.tile import Tile
        tile = Tile(5, 5, TileType.WATER)
        reference = Tile(5, 5, TileType.WATER)
        reference.water_depth = tile.water_depth = 0.35
        self.assertEqual(tile.color, reference._pick_color())


class TreeRegistrationTests(unittest.TestCase):
    def test_bulk_registration_matches_add_tree(self):
        from world.trees import TreeManager
        trees_data = [
            {'wx': 100.0 + i * 40, 'wy': 200.0 + i * 40, 'radius': 12 + i % 4,
             'green_var': i % 7, 'initial_stump': i % 5 == 0}
            for i in range(40)
        ]
        bulk_manager = TreeManager(make_grid())
        bulk_manager.create_trees_from_data(trees_data)

        manual_manager = TreeManager(make_grid())
        from world.trees import Tree
        for td in trees_data:
            manual_manager.add_tree(Tree(td['wx'], td['wy'], td['radius'],
                                         td['green_var'],
                                         initial_stump=td['initial_stump']))

        self.assertEqual(len(bulk_manager.trees), len(trees_data))
        self.assertEqual(len(manual_manager.trees), len(trees_data))
        self.assertEqual([tree.wx for tree in bulk_manager.trees],
                         [tree.wx for tree in manual_manager.trees])
        self.assertEqual(sorted(bulk_manager._chunk_trees),
                         sorted(manual_manager._chunk_trees))
        self.assertEqual(len(bulk_manager.grid.all_trees),
                         len(manual_manager.grid.all_trees))


if __name__ == '__main__':
    unittest.main()
