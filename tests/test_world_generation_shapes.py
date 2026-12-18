"""Regression tests for organic water features and winding ore seams."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest
from unittest.mock import patch

from config import DEFAULT_SETTINGS, TileType
from world.grid import Grid
from world.world_gen import WorldGenerator


class WorldGenerationShapeTests(unittest.TestCase):
    def test_ore_vein_is_a_winding_seam_not_a_round_patch(self):
        generator = WorldGenerator(seed=123)
        grid = Grid(dict(DEFAULT_SETTINGS))
        generator._generate_resource_veins(
            grid, TileType.IRON, 1, scale=0.07, threshold=0.60
        )
        cells = [
            (tile.tx, tile.ty)
            for chunk in grid.chunks.values()
            for row in chunk.tiles
            for tile in row
            if tile.tile_type == TileType.IRON and tile.resource_amount > 0
        ]
        self.assertGreater(len(cells), 30)
        width = max(x for x, _ in cells) - min(x for x, _ in cells) + 1
        height = max(y for _, y in cells) - min(y for _, y in cells) + 1
        self.assertGreater(max(width, height) / min(width, height), 1.4)

    def test_domain_warped_water_creates_multiple_seeded_pools(self):
        # A 256-square test world keeps this regression quick while retaining
        # enough room for the green-biome selector and several lake shapes.
        with patch('world.world_gen.WORLD_SIZE_TILES', 256), \
                patch('world.world_gen.WORLD_SIZE_CHUNKS', 16), \
                patch('world.grid.WORLD_SIZE_TILES', 256), \
                patch('world.grid.WORLD_SIZE_CHUNKS', 16):
            generator = WorldGenerator(seed=123)
            grid = Grid(dict(DEFAULT_SETTINGS))
            generator._generate_water(grid)
            water = {
                (tile.tx, tile.ty)
                for chunk in grid.chunks.values()
                for row in chunk.tiles
                for tile in row
                if tile.tile_type == TileType.WATER
            }
            self.assertGreater(len(water), 100)
            same_seed = WorldGenerator(seed=123)
            other_seed = WorldGenerator(seed=124)
            sample = generator._water_noise(83, 111)
            self.assertEqual(sample, same_seed._water_noise(83, 111))
            self.assertNotEqual(sample, other_seed._water_noise(83, 111))

            unseen = set(water)
            component_sizes = []
            while unseen:
                queue = [unseen.pop()]
                size = 0
                while queue:
                    x, y = queue.pop()
                    size += 1
                    for neighbor in ((x + 1, y), (x - 1, y),
                                     (x, y + 1), (x, y - 1)):
                        if neighbor in unseen:
                            unseen.remove(neighbor)
                            queue.append(neighbor)
                component_sizes.append(size)
            self.assertGreater(len(component_sizes), 3)


if __name__ == '__main__':
    unittest.main()
