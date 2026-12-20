import random

import pygame
import pytest

from core.camera import Camera
from world import trees
from world.trees import Tree, TreeState


@pytest.mark.parametrize('zoom', [0.25, 0.5])
@pytest.mark.parametrize('surface_flags', [0, pygame.SRCALPHA])
def test_cached_tree_matches_direct_drawing(zoom, surface_flags):
    camera = Camera(150, 100)
    camera.zoom = zoom
    camera.x = camera.y = 200
    rng = random.Random(735)
    for i in range(100):
        tree = Tree(rng.uniform(-100, 500), rng.uniform(-100, 500),
                    rng.randint(6, 30), rng.randrange(-20, 20))
        tree.state = [TreeState.HEALTHY, TreeState.SICK, TreeState.DEAD][i % 3]
        tree.pollution_absorbed = i
        tree._update_colors()
        expected = pygame.Surface((150, 100), surface_flags, 32)
        expected.fill((50, 70, 90, 127))
        actual = expected.copy()
        sx, sy = camera.world_to_screen(tree.wx, tree.wy)
        radius = max(2, int(tree.radius * zoom))
        if not (sx + radius < 0 or sx - radius > 150 or
                sy + radius < 0 or sy - radius > 100):
            draw = tree._draw_pine if tree.shape == tree.SHAPE_PINE else tree._draw_leafy
            draw(expected, int(sx), int(sy), radius)
        tree.render(actual, camera)
        assert pygame.image.tobytes(actual, 'RGBA') == pygame.image.tobytes(expected, 'RGBA')


def test_cache_invalidates_color_and_is_bounded(monkeypatch):
    trees._tree_sprites.clear()
    trees._tree_sprite_bytes = 0
    monkeypatch.setattr(trees, '_TREE_SPRITE_LIMIT', 2)
    tree = Tree(5, 6)
    original = trees._tree_sprite(tree, 4)
    assert trees._tree_sprite(tree, 4) is original
    tree.state = TreeState.DEAD
    tree._update_colors()
    assert trees._tree_sprite(tree, 4) is not original
    trees._tree_sprite(tree, 5)
    assert len(trees._tree_sprites) == 2
    assert trees._tree_sprite_bytes == sum(s.get_pitch() * s.get_height() for s in trees._tree_sprites.values())
    trees._tree_sprites.clear()
    trees._tree_sprite_bytes = 0
