"""Регрессии производительности: загрязнение, кэши примитивов, мини-карта.

Первая проблема: работающая буровая начинает выделять загрязнение, а тинт
загрязнения был зашит в цвет каждого тайла. Любое изменение оттенка (раз в
полсекунды, при диффузии — по нескольким чанкам сразу) перерисовывало чанк
целиком, включая дорогую фактуру руды и воды. На плотной рудной жиле это
десятки миллисекунд на чанк, и FPS проваливался с 120 до 25.
"""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest

import pygame

import renderer.primitives as primitives
from config import CHUNK_PIXEL_SIZE, DEFAULT_SETTINGS, ItemType, TILE_SIZE, TileType
from core.camera import Camera
from world.chunk import Chunk
from world.grid import Grid


def snapshot(surface):
    if hasattr(pygame.image, 'tobytes'):
        return pygame.image.tobytes(surface, 'RGBA')
    return pygame.image.tostring(surface, 'RGBA')  # pygame < 2.3


class ChunkPollutionCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((320, 240))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def _chunk(self):
        chunk = Chunk(0, 0)
        for ly in range(2):
            for lx in range(2):
                chunk.set_tile_type(lx, ly, TileType.IRON, 5000)
        chunk._rebuild_surface(False, True, False, None)
        chunk._dirty = False
        return chunk

    def test_pollution_change_does_not_redraw_terrain(self):
        chunk = self._chunk()
        calls = {'base': 0}
        original = chunk._rebuild_base

        def counting(*args, **kwargs):
            calls['base'] += 1
            return original(*args, **kwargs)

        chunk._rebuild_base = counting
        before = snapshot(chunk._surface)
        for ly in range(16):
            for lx in range(16):
                chunk.tiles[ly][lx].pollution = 120.0
        chunk._refresh_pollution_dirty()
        self.assertTrue(chunk._dirty, 'pollution must still mark the chunk dirty')
        chunk._rebuild_surface(False, True, False, None)
        chunk._dirty = False

        self.assertEqual(calls['base'], 0,
                         'pollution must reuse the cached terrain')
        self.assertNotEqual(before, snapshot(chunk._surface),
                            'the visible tint has to change')

    def test_pollution_tint_matches_a_freshly_built_chunk(self):
        spread = self._chunk()
        for ly in range(16):
            for lx in range(16):
                spread.tiles[ly][lx].pollution = 90.0
        spread._refresh_pollution_dirty()
        spread._rebuild_surface(False, True, False, None)

        fresh = Chunk(0, 0)
        for ly in range(2):
            for lx in range(2):
                fresh.set_tile_type(lx, ly, TileType.IRON, 5000)
        for ly in range(16):
            for lx in range(16):
                fresh.tiles[ly][lx].pollution = 90.0
        fresh._rebuild_surface(False, True, False, None)

        self.assertEqual(snapshot(spread._surface), snapshot(fresh._surface))

    def test_clean_chunk_reuses_base_surface_without_copy(self):
        chunk = self._chunk()
        chunk._dirty = True
        chunk._rebuild_surface(False, True, False, None)
        self.assertIs(chunk._surface, chunk._base_surface)

    def test_pollution_only_rebuild_skips_the_grid_budget(self):
        grid = Grid(dict(DEFAULT_SETTINGS))
        camera = Camera(640, 360)
        camera.snap_to(camera.world_width / 2, camera.world_height / 2)
        camera.zoom = 1.0
        surface = pygame.Surface((640, 360))
        grid.render(surface, camera)

        min_cx, min_cy, max_cx, max_cy = camera.get_visible_chunk_range()
        polluted = [grid.get_chunk(cx, cy)
                    for cy in range(min_cy, max_cy)
                    for cx in range(min_cx, max_cx)]
        self.assertTrue(polluted)
        for chunk in polluted:
            for row in chunk.tiles:
                for tile in row:
                    tile.pollution = 60.0
            chunk._refresh_pollution_dirty()

        grid.render(surface, camera)
        self.assertEqual(grid.last_rebuilds, 0,
                         'pollution must not spend the terrain rebuild budget')
        self.assertGreater(grid.last_composites, 0,
                           'pollution chunks are still recomposited')


class TreeSpatialQueryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_trees_near_skips_distant_chunks(self):
        grid = Grid(dict(DEFAULT_SETTINGS))
        near = grid.get_chunk(0, 0)
        far = grid.get_chunk(6, 0)

        class Tree:
            def __init__(self, wx, wy):
                self.wx, self.wy = wx, wy

        near_tree = Tree(64.0, 64.0)
        far_tree = Tree(6 * CHUNK_PIXEL_SIZE + 64.0, 64.0)
        near.add_tree(near_tree)
        far.add_tree(far_tree)
        grid.all_trees.extend([near_tree, far_tree])

        found = grid.get_trees_near(64.0, 64.0, 10.0)
        self.assertIn(near_tree, found)
        self.assertNotIn(far_tree, found)
        self.assertLess(len(found), len(grid.all_trees))


class SpriteCacheEvictionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((320, 240))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        primitives._SPRITE_CACHE.clear()
        self._limit = primitives._SPRITE_CACHE_LIMIT

    def tearDown(self):
        primitives._SPRITE_CACHE_LIMIT = self._limit
        primitives._SPRITE_CACHE.clear()

    def test_overflow_evicts_oldest_entries_only(self):
        primitives._SPRITE_CACHE_LIMIT = 8
        primitives._cache_sprite(('hot',), lambda: pygame.Surface((4, 4)))
        for step in range(20):
            primitives._cache_sprite(('cold', step),
                                     lambda: pygame.Surface((4, 4)))
            # «горячий» спрайт используется каждый кадр, как пластины зданий
            primitives._cache_sprite(('hot',), lambda: pygame.Surface((4, 4)))
        self.assertIn(('hot',), primitives._SPRITE_CACHE,
                      'the cache must not be flushed completely on overflow')
        self.assertLessEqual(len(primitives._SPRITE_CACHE),
                             primitives._SPRITE_CACHE_LIMIT)

    def test_gear_rotation_reuses_sprites(self):
        surface = pygame.Surface((120, 120))
        primitives._GEAR_CACHE.clear()
        # Полный оборот за 60 кадров (как у работающей буровой).
        for frame in range(60):
            primitives.draw_gear(surface, (60, 60), 12, teeth=6,
                                 rotation=frame * 3.0 / 60.0)
        self.assertLessEqual(len(primitives._GEAR_CACHE), 60,
                             'rotating gear must reuse cached sprites')
        cached = len(primitives._GEAR_CACHE)
        for frame in range(60):
            primitives.draw_gear(surface, (60, 60), 12, teeth=6,
                                 rotation=frame * 3.0 / 60.0)
        self.assertEqual(len(primitives._GEAR_CACHE), cached,
                         'the same rotation must not allocate a new sprite')


class MinimapIncrementalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((640, 360))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_rebuild_is_spread_over_frames(self):
        from ui.minimap import Minimap

        grid = Grid(dict(DEFAULT_SETTINGS))
        for cx in range(4):
            for cy in range(4):
                grid.get_chunk(cx, cy)

        class Game:
            pass

        game = Game()
        game.grid = grid
        game.player = None
        game.camera = Camera(320, 180)
        game.biters = None

        minimap = Minimap(game)
        minimap.CHUNKS_PER_FRAME = 4
        minimap._dirty = True
        surface = pygame.Surface((640, 360))

        # Первый кадр строит карту сразу, чтобы она не была пустой.
        minimap.render(surface)
        self.assertTrue(minimap._built_once)
        self.assertIsNone(minimap._build_surface)

        # Плановое обновление размазано по кадрам: карта меняется только
        # после того, как собраны все чанки.
        old_surface = minimap.surface
        minimap._dirty = True
        minimap.render(surface)
        self.assertIsNotNone(minimap._build_surface,
                             'planned rebuild must not block one frame')
        self.assertGreater(len(minimap._build_keys), 0)
        self.assertIs(minimap.surface, old_surface,
                      'the old map stays visible while rebuilding')

        for _ in range(6):
            minimap.render(surface)
        self.assertIsNone(minimap._build_surface,
                          'the rebuild must finish after a few frames')
        self.assertIsNot(minimap.surface, old_surface)


if __name__ == '__main__':
    unittest.main()
