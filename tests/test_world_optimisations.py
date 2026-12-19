"""Мир и его чанки после оптимизаций должны остаться прежними.

Здесь проверяется то, что легко сломать незаметно: пакетное создание тайлов,
кэш «плана» деталей земли и повторная сборка поверхности чанка.
"""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest

import pygame

from config import DEFAULT_SETTINGS
from world.chunk import Chunk
from world.grid import Grid
from world.tile import Tile


class TileBatchTests(unittest.TestCase):
    def test_batch_grid_matches_regular_tiles(self):
        tiles = Tile.build_grid(48, 112, 4)
        self.assertEqual(len(tiles), 4)
        for ly, row in enumerate(tiles):
            self.assertEqual(len(row), 4)
            for lx, tile in enumerate(row):
                reference = Tile(48 + lx, 112 + ly)
                for slot in Tile.__slots__:
                    self.assertEqual(
                        getattr(tile, slot), getattr(reference, slot),
                        f'{slot} отличается у тайла ({lx}, {ly})',
                    )

    def test_chunk_tiles_cover_the_chunk_area(self):
        chunk = Chunk(3, 5)
        self.assertEqual(len(chunk.tiles), 16)
        for ly, row in enumerate(chunk.tiles):
            self.assertEqual(len(row), 16)
            for lx, tile in enumerate(row):
                self.assertEqual(tile.tx, 3 * 16 + lx)
                self.assertEqual(tile.ty, 5 * 16 + ly)
                self.assertIsNone(tile._color)

    def test_batch_tiles_draw_the_same_colour(self):
        batch = Tile.build_grid(200, 200, 2)
        for ly in range(2):
            for lx in range(2):
                reference = Tile(200 + lx, 200 + ly)
                self.assertEqual(batch[ly][lx].color, reference.color)


class ChunkDetailPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((320, 240))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_plan_is_deterministic_and_cached(self):
        chunk = Chunk(7, 9)
        first = chunk._ground_detail_plan(3, 4)
        second = Chunk(7, 9)._ground_detail_plan(3, 4)
        self.assertEqual(first, second)
        self.assertEqual(tuple(first), tuple(second))

    def test_rebuilding_chunk_surface_keeps_pixels(self):
        grid = Grid(dict(DEFAULT_SETTINGS))
        chunk = grid.get_chunk(4, 4)
        chunk._rebuild_surface(False, False, False, grid)
        first = pygame.image.tobytes(chunk._surface, 'RGBA') \
            if hasattr(pygame.image, 'tobytes') \
            else pygame.image.tostring(chunk._surface, 'RGBA')
        chunk._rebuild_surface(False, False, False, grid)
        second = pygame.image.tobytes(chunk._surface, 'RGBA') \
            if hasattr(pygame.image, 'tobytes') \
            else pygame.image.tostring(chunk._surface, 'RGBA')
        self.assertEqual(first, second)

    def test_ground_details_stay_stable_after_freezing_colours(self):
        """Повторная отрисовка не зависит от порядка обращения к цвету."""
        chunk = Chunk(2, 6)
        chunk._surface = pygame.Surface((512, 512), pygame.SRCALPHA)
        scheme = [tile.color for row in chunk.tiles for tile in row]
        chunk._surface.fill((0, 0, 0, 0))
        for ly in range(16):
            for lx in range(16):
                chunk._draw_ground_details(lx, ly, chunk.tiles[ly][lx],
                                           lx * 32, ly * 32)
        first = pygame.image.tobytes(chunk._surface, 'RGBA') \
            if hasattr(pygame.image, 'tobytes') \
            else pygame.image.tostring(chunk._surface, 'RGBA')
        self.assertEqual(scheme, [tile.color for row in chunk.tiles for tile in row])
        chunk._surface.fill((0, 0, 0, 0))
        for ly in range(16):
            for lx in range(16):
                chunk._draw_ground_details(lx, ly, chunk.tiles[ly][lx],
                                           lx * 32, ly * 32)
        second = pygame.image.tobytes(chunk._surface, 'RGBA') \
            if hasattr(pygame.image, 'tobytes') \
            else pygame.image.tostring(chunk._surface, 'RGBA')
        self.assertEqual(first, second)


if __name__ == '__main__':
    unittest.main()
