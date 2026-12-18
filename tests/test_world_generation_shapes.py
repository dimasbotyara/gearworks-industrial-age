"""Shape regressions for organic ore patches, water and colony territory."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import math
import unittest
from collections import defaultdict
from unittest.mock import patch

from config import DEFAULT_SETTINGS, TileType
from systems.biters import ParasiteColony
from world.grid import Grid
from world.world_gen import WorldGenerator


def radial_frontier_spread(cells, cx, cy, sectors=16):
    radii = defaultdict(list)
    for x, y in cells:
        dx, dy = x - cx, y - cy
        if dx == 0 and dy == 0:
            continue
        angle = math.atan2(dy, dx)
        sector = int((angle + math.pi) / math.tau * sectors) % sectors
        radii[sector].append(math.hypot(dx, dy))
    outer = [max(values) for values in radii.values() if values]
    return max(outer) - min(outer) if outer else 0.0


def component_count(cells):
    unseen = set(cells)
    components = 0
    while unseen:
        components += 1
        queue = [unseen.pop()]
        while queue:
            x, y = queue.pop()
            for neighbor in ((x + 1, y), (x - 1, y),
                             (x, y + 1), (x, y - 1)):
                if neighbor in unseen:
                    unseen.remove(neighbor)
                    queue.append(neighbor)
    return components


class WorldGenerationShapeTests(unittest.TestCase):
    def test_ore_deposit_stays_compact_but_has_a_rough_outline(self):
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
        self.assertLess(max(width, height) / min(width, height), 1.8,
                        'ore deposits must not collapse into long sticks')
        center_x = sum(x for x, _ in cells) / len(cells)
        center_y = sum(y for _, y in cells) / len(cells)
        self.assertGreater(
            radial_frontier_spread(cells, center_x, center_y), 1.4,
            'the deposit perimeter should not be a perfect circle',
        )
        self.assertEqual(component_count(cells), 1)

    def test_rare_linear_ore_veins_are_elongated_but_exclude_oil(self):
        generator = WorldGenerator(seed=42)
        grid = Grid(dict(DEFAULT_SETTINGS))
        self.assertEqual(
            generator._generate_linear_ore_veins(grid, TileType.IRON, 1), 1
        )
        ore_cells = {
            (tile.tx, tile.ty)
            for chunk in grid.chunks.values()
            for row in chunk.tiles
            for tile in row
            if tile.tile_type == TileType.IRON and tile.resource_amount > 0
        }
        width = max(x for x, _ in ore_cells) - min(x for x, _ in ore_cells) + 1
        height = max(y for _, y in ore_cells) - min(y for _, y in ore_cells) + 1
        self.assertGreater(max(width, height) / min(width, height), 3.0)
        self.assertEqual(component_count(ore_cells), 1)
        self.assertEqual(
            generator._generate_linear_ore_veins(grid, TileType.OIL, 3), 0
        )
        self.assertFalse(any(
            tile.tile_type == TileType.OIL
            for chunk in grid.chunks.values()
            for row in chunk.tiles
            for tile in row
        ))

    def test_oil_patch_also_has_a_rough_edge(self):
        generator = WorldGenerator(seed=321)
        grid = Grid(dict(DEFAULT_SETTINGS))
        generator._generate_resource(
            grid, TileType.OIL, 1, amount_min=800, amount_max=3000
        )
        cells = [
            (tile.tx, tile.ty)
            for chunk in grid.chunks.values()
            for row in chunk.tiles
            for tile in row
            if tile.tile_type == TileType.OIL and tile.resource_amount > 0
        ]
        self.assertGreater(len(cells), 10)
        width = max(x for x, _ in cells) - min(x for x, _ in cells) + 1
        height = max(y for _, y in cells) - min(y for _, y in cells) + 1
        self.assertLess(max(width, height) / min(width, height), 1.8)
        self.assertGreater(
            radial_frontier_spread(
                cells, sum(x for x, _ in cells) / len(cells),
                sum(y for _, y in cells) / len(cells),
            ),
            0.8,
        )

    def test_colony_biomass_frontier_is_irregular_and_connected(self):
        grid = Grid(dict(DEFAULT_SETTINGS))
        colony = ParasiteColony(100, 100, {'seed': 1234, 'level': 4})
        colony._grow_territory(grid, count=1000)
        cells = colony.territory
        self.assertGreater(len(cells), 100)
        self.assertGreater(
            radial_frontier_spread(cells, colony.tx, colony.ty), 2.5,
            'colony influence should not form a circular ring',
        )
        self.assertEqual(component_count(cells), 1,
                         'territory growth must stay connected')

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
            self.assertGreater(component_count(water), 3)


if __name__ == '__main__':
    unittest.main()
