"""Gradient caching must preserve the original rasterization exactly."""
import pygame
import pytest

from renderer import primitives


@pytest.mark.parametrize('radius,alpha,center', [(1, 255, (20, 20)), (12, 255, (20, 20)),
                                                (36, 83, (3, 5))])
def test_gradient_matches_original_and_reuses_sprite(radius, alpha, center):
    primitives._SPRITE_CACHE.clear()
    background = (60, 100, 160)
    expected = pygame.Surface((80, 80))
    actual = pygame.Surface((80, 80))
    expected.fill(background)
    actual.fill(background)
    inner, outer = (240, 190, 80), (100, 40, 10)
    sprite = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
    for r in range(radius, 0, -1):
        ratio = r / radius
        color = tuple(int(inner[i] * (1 - ratio) + outer[i] * ratio)
                      for i in range(3))
        pygame.draw.circle(sprite, (*color, alpha), (radius, radius), r)
    expected.blit(sprite, (center[0] - radius, center[1] - radius))
    primitives.draw_gradient_circle(actual, center, radius, inner, outer, alpha)
    assert pygame.image.tobytes(actual, 'RGB') == pygame.image.tobytes(expected, 'RGB')
    cached = next(iter(primitives._SPRITE_CACHE.values()))
    primitives.draw_gradient_circle(actual, center, radius, inner, outer, alpha)
    assert next(iter(primitives._SPRITE_CACHE.values())) is cached
    assert len(primitives._SPRITE_CACHE) == 1


def test_gradient_cache_distinguishes_alpha_and_colors():
    primitives._SPRITE_CACHE.clear()
    target = pygame.Surface((50, 50))
    for color, alpha in [((1, 2, 3), 255), ((1, 2, 3), 128), ((3, 2, 1), 255)]:
        primitives.draw_gradient_circle(target, (20, 20), 10, color, (0, 0, 0), alpha)
    assert len(primitives._SPRITE_CACHE) == 3
