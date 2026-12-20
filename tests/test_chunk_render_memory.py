"""The world cache is bounded without throwing away simulation state."""
import pygame

from config import CHUNK_PIXEL_SIZE, TileType
from core.camera import Camera
from world.chunk import Chunk
from world.grid import Grid


def pixels(surface):
    return pygame.image.tobytes(surface, 'RGBA')


def test_evicted_polluted_chunk_rebuilds_identically():
    grid = Grid({'show_grid': False, 'show_pollution': True})
    chunk = grid.get_chunk(8, 8)
    chunk.set_tile_type(4, 5, TileType.IRON, 1000)
    chunk.tiles[4][5].pollution = 90
    chunk.total_pollution = 90
    chunk._rebuild_surface(False, True, False, grid)
    chunk._dirty = False
    before = pixels(chunk._surface)
    chunk._get_scaled(128, 128)
    assert chunk.render_cache_bytes() > 2 * 1024 * 1024
    chunk.release_render_cache()
    assert chunk.render_cache_bytes() == 0
    assert chunk.tiles[5][4].resource_amount == 1000
    assert chunk.tiles[4][5].pollution == 90
    chunk._rebuild_surface(False, True, False, grid)
    assert pixels(chunk._surface) == before


def test_cache_lru_counts_alias_and_preserves_visible():
    grid = Grid()
    grid.RENDER_CACHE_BYTES_LIMIT = 1024 * 1024
    a, b = grid.get_chunk(1, 1), grid.get_chunk(2, 1)
    for chunk in (a, b):
        chunk._surface = pygame.Surface((512, 512), pygame.SRCALPHA)
        chunk._base_surface = chunk._surface
        grid._track_render_cache(chunk)
    assert grid._render_cache_bytes == 2 * 1024 * 1024
    grid._evict_render_cache({a})
    assert a._surface is not None
    assert b._surface is None
    assert grid._render_cache_bytes == 1024 * 1024


def test_visible_larger_than_budget_does_not_thrash():
    grid = Grid({'show_grid': False})
    grid.RENDER_CACHE_BYTES_LIMIT = 1
    camera = Camera(200, 150)
    camera.snap_to(10 * CHUNK_PIXEL_SIZE, 10 * CHUNK_PIXEL_SIZE)
    surface = pygame.Surface((200, 150))
    for _ in range(3):
        grid.render(surface, camera)
    assert grid.last_rebuilds == 0
    assert grid.last_prefetched == 0
    assert grid._render_cache_bytes > grid.RENDER_CACHE_BYTES_LIMIT


def test_prefetch_stops_at_budget_and_cache_reuses_stationary_view():
    grid = Grid({'show_grid': False})
    grid.RENDER_CACHE_BYTES_LIMIT = 10 * 1024 * 1024
    camera = Camera(100, 100)
    camera.snap_to(10 * CHUNK_PIXEL_SIZE, 10 * CHUNK_PIXEL_SIZE)
    surface = pygame.Surface((100, 100))
    for _ in range(20):
        grid.render(surface, camera)
    first = grid._render_cache_bytes
    assert first <= grid.RENDER_CACHE_BYTES_LIMIT
    for _ in range(10):
        grid.render(surface, camera)
        assert grid.last_rebuilds == 0
        assert grid.last_prefetched == 0
    assert grid._render_cache_bytes == first


def test_load_discards_render_cache_bookkeeping():
    grid = Grid()
    chunk = grid.get_chunk(0, 0)
    chunk._surface = pygame.Surface((2, 2))
    grid._track_render_cache(chunk)
    grid._prefetch_key = (0, 0, 1, 1)
    grid.load_from_dict({})
    assert not grid._render_cache_lru
    assert grid._render_cache_bytes == 0
    assert grid._prefetch_key is None
