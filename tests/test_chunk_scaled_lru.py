import pygame

from world.chunk import Chunk


def test_scaled_cache_is_lru_and_never_flushes_hot_size():
    chunk = Chunk(0, 0)
    chunk._surface = pygame.Surface((512, 512), pygame.SRCALPHA)
    original = chunk._get_scaled(128, 128)
    for size in (129, 130, 131):
        chunk._get_scaled(size, size)
    assert chunk._get_scaled(128, 128) is original
    chunk._get_scaled(132, 132)
    assert len(chunk._scaled_cache) == 4
    assert (129, 129) not in chunk._scaled_cache
    assert chunk._get_scaled(128, 128) is original
