"""Shape regressions for organic ore patches, water and colony territory."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import math
import unittest
from collections import defaultdict
from unittest.mock import patch

from config import DEFAULT_SETTINGS, BiomeType, CHUNK_SIZE, TileType, \
    WORLD_SIZE_CHUNKS
from systems.biters import ParasiteColony
from world.grid import Grid
from utils import SimpleNoise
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


def _reference_noise2d(perm, x, y):
    """Прямолинейная эталонная реализация шума (без оптимизаций)."""
    def fade(value):
        return value * value * value * (value * (value * 6 - 15) + 10)

    def grad(hash_value, gx, gy):
        direction = hash_value & 3
        if direction == 0:
            return gx + gy
        if direction == 1:
            return -gx + gy
        if direction == 2:
            return gx - gy
        return -gx - gy

    def mix(a, b, t):
        return a + (b - a) * t

    grid_x = int(math.floor(x)) & 255
    grid_y = int(math.floor(y)) & 255
    x -= math.floor(x)
    y -= math.floor(y)
    u = fade(x)
    v = fade(y)
    a = perm[grid_x] + grid_y
    b = perm[grid_x + 1] + grid_y
    return mix(
        mix(grad(perm[a], x, y), grad(perm[b], x - 1, y), u),
        mix(grad(perm[a + 1], x, y - 1), grad(perm[b + 1], x - 1, y - 1), u),
        v,
    )


class GenerationSpeedupRegressionTests(unittest.TestCase):
    """Быстрые пути генерации обязаны совпадать с прежней математикой."""

    def test_optimised_noise_matches_the_reference_bit_for_bit(self):
        noise = SimpleNoise(seed=987)
        checks = 0
        for step in range(-60, 61):
            for scale in (0.013, 0.04, 0.105, 0.15, 1.0):
                x = step * 7.13 * scale + 173.0
                y = step * 5.71 * scale - 91.0
                self.assertEqual(
                    noise.noise2d(x, y),
                    _reference_noise2d(noise.perm, x, y),
                    f'noise mismatch at scaled sample {step}/{scale}',
                )
                checks += 1
        self.assertGreater(checks, 500)

    def test_apply_biomes_leaves_land_outside_the_oasis_untouched(self):
        generator = WorldGenerator(seed=321)
        grid = Grid(dict(DEFAULT_SETTINGS))
        generator._init_chunks(grid)
        center_x, center_y = generator.green_biome_center
        far_chunk = grid.get_chunk(0, 0)
        if (abs(far_chunk.cx * CHUNK_SIZE - center_x) < 200 and
                abs(far_chunk.cy * CHUNK_SIZE - center_y) < 200):
            far_chunk = grid.get_chunk(WORLD_SIZE_CHUNKS - 1,
                                       WORLD_SIZE_CHUNKS - 1)
        before = [[tile.color for tile in row] for row in far_chunk.tiles]
        generator._apply_biomes(grid)
        after = [[tile.color for tile in row] for row in far_chunk.tiles]
        self.assertEqual(before, after,
                         'far-away ground must keep its initial palette')
        for row in far_chunk.tiles:
            for tile in row:
                self.assertEqual(tile.biome_blend, 0.0)
                self.assertEqual(tile.biome, BiomeType.NORMAL)

    def test_spawn_clear_radius_ignores_water_and_ores(self):
        generator = WorldGenerator(seed=5)
        self.assertTrue(generator._is_near_spawn(generator.spawn_x,
                                                 generator.spawn_y))
        limit = generator.spawn_clear_radius
        self.assertTrue(generator._is_near_spawn(generator.spawn_x + limit - 1,
                                                 generator.spawn_y))
        self.assertFalse(generator._is_near_spawn(generator.spawn_x + limit,
                                                  generator.spawn_y))
        self.assertFalse(generator._is_near_spawn(generator.spawn_x,
                                                  generator.spawn_y - limit))


if __name__ == '__main__':
    unittest.main()
