import pygame

from config import CHUNK_PIXEL_SIZE
from core.camera import Camera
from world.grid import Grid


def test_return_to_evicted_area_restores_exact_pixels():
    grid = Grid({'show_grid': False, 'show_pollution': True})
    grid.RENDER_CACHE_BYTES_LIMIT = 1024 * 1024
    camera = Camera(128, 128)
    surface = pygame.Surface((128, 128))
    x = 10 * CHUNK_PIXEL_SIZE + CHUNK_PIXEL_SIZE // 2
    y = 10 * CHUNK_PIXEL_SIZE + CHUNK_PIXEL_SIZE // 2
    camera.snap_to(x, y)
    grid.render(surface, camera)
    expected = pygame.image.tobytes(surface, 'RGB')
    first_chunk = grid.get_chunk(10, 10)
    assert first_chunk._surface is not None
    camera.snap_to(x + 4 * CHUNK_PIXEL_SIZE, y)
    grid.render(surface, camera)
    assert first_chunk._surface is None
    camera.snap_to(x, y)
    grid.render(surface, camera)
    assert pygame.image.tobytes(surface, 'RGB') == expected
    assert grid._render_cache_bytes <= grid.RENDER_CACHE_BYTES_LIMIT
