"""Regression tests for physical parasite colonies and their biomass."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest

import pygame

from config import (
    DEFAULT_SETTINGS, COLONY_LEVELS,
    COLONY_BIOMASS_RECLAIM_INTERVAL, COLONY_BIOMASS_RECLAIM_FADE_SECONDS,
    ItemType,
)
from systems.biters import Biter, Parasite, ParasiteManager
from world.grid import Grid
from world.pollution import PollutionSystem


class ParasiteColonyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((320, 240))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def make_manager(self):
        grid = Grid(dict(DEFAULT_SETTINGS))
        pollution = PollutionSystem(grid)
        manager = ParasiteManager(grid, pollution)
        manager.create_colonies_from_data([{'tx': 80, 'ty': 80, 'seed': 1234}])
        return grid, manager

    def test_legacy_biter_constructor_maps_old_size_type_to_a_mycelid(self):
        legacy = Biter(100, 100, size_type='medium')
        self.assertEqual(legacy.species, 'stalker')
        self.assertEqual(legacy.size_type, 'stalker')

    def test_colonies_start_with_two_to_four_guards(self):
        _, manager = self.make_manager()
        colony = manager.colonies[0]
        count = sum(1 for parasite in manager.parasites
                    if parasite.colony_id == colony.colony_id)
        self.assertIn(count, (2, 3, 4))
        self.assertEqual(count, colony.starting_defenders)

    def test_spatial_hash_separates_overlapping_mycelids_and_player(self):
        grid, manager = self.make_manager()
        manager.biters.clear()
        first = Parasite(1000, 1000)
        second = Parasite(1000, 1000)
        manager.biters.extend((first, second))
        player = type('TestPlayer', (), {
            'x': 1000.0, 'y': 1000.0, 'radius': 10, 'alive': True,
        })()
        manager._resolve_parasite_collisions(player)
        self.assertGreater((first.x - second.x) ** 2 + (first.y - second.y) ** 2, 1)
        for parasite in (first, second):
            self.assertGreaterEqual(
                (parasite.x - player.x) ** 2 + (parasite.y - player.y) ** 2,
                (parasite.body_radius + player.radius - 1) ** 2,
            )

    def test_colony_guards_attack_nearby_player_without_pollution(self):
        _, manager = self.make_manager()
        colony = manager.colonies[0]
        player = type('TestPlayer', (), {
            'x': colony.x + 32.0, 'y': colony.y, 'alive': True,
        })()
        manager._update_ai_targets(player)
        guards = [parasite for parasite in manager.parasites
                  if parasite.colony_id == colony.colony_id]
        self.assertTrue(guards)
        self.assertTrue(all(parasite.target is player for parasite in guards))

    def test_core_occupies_real_collision_tiles_and_paints_real_cells(self):
        grid, manager = self.make_manager()
        colony = manager.colonies[0]

        self.assertGreater(len(colony.get_tiles()), 1)
        self.assertGreater(len(colony.territory), len(colony.get_tiles()))
        for tx, ty in colony.get_tiles():
            self.assertIs(grid.get_parasite_structure_at(tx, ty), colony)
            self.assertFalse(grid.is_passable(tx, ty))

        # A colony core blocks construction but its surrounding biomass is
        # terrain rather than an invisible giant collision circle.
        core_tx, core_ty = next(iter(colony.get_tiles()))
        can_place, _ = grid.can_place_building(core_tx, core_ty, ItemType.WALL)
        self.assertFalse(can_place)
        biomass_tx, biomass_ty = next(
            cell for cell in colony.territory if cell not in colony.get_tiles()
        )
        self.assertGreater(grid.get_biomass_at(biomass_tx, biomass_ty), 0)
        self.assertTrue(grid.is_passable(biomass_tx, biomass_ty))

    def test_colony_spawns_without_waiting_for_pollution_and_types_follow_level(self):
        grid, manager = self.make_manager()
        colony = manager.colonies[0]
        before = len(manager.parasites)
        colony.spawn_timer = COLONY_LEVELS[1]['spawn_cooldown']
        manager._do_spawning()
        self.assertEqual(len(manager.parasites), before + 1)
        self.assertEqual(manager.parasites[-1].species, 'sporeling')

        colony.growth = COLONY_LEVELS[3]['growth_required']
        colony.update(0.0, 0.0, grid)
        self.assertEqual(colony.level, 3)
        self.assertGreaterEqual(len(colony.get_tiles()), 10)
        species = {name for name, _ in COLONY_LEVELS[3]['species']}
        for _ in range(8):
            self.assertIn(colony.spawn_parasite().species, species)

    def test_destroyed_colony_clears_collision_then_reclaims_biomass_gradually(self):
        grid, manager = self.make_manager()
        colony = manager.colonies[0]
        core_cell = (colony.tx, colony.ty)
        before = grid.get_biomass_at(*core_cell)
        self.assertGreater(before, 0)

        self.assertTrue(manager.destroy_colony(colony))
        self.assertIsNone(grid.get_parasite_structure_at(*core_cell))
        self.assertTrue(grid.is_passable(*core_cell),
                        'the core collision must disappear immediately')
        self.assertGreater(grid.get_biomass_at(*core_cell), 0,
                           'land must not pop back to normal immediately')

        # Make this one cell the next recovery step; production state normally
        # has a long queue and thus visibly retracts cell by cell.
        recovery = manager._reclaiming[0]
        recovery['pending'] = [core_cell]
        recovery['cursor'] = 0
        recovery['active'] = {}
        manager._update_reclamation(COLONY_BIOMASS_RECLAIM_INTERVAL)
        mid = grid.get_biomass_at(*core_cell)
        self.assertGreater(mid, 0)
        self.assertLess(mid, before)
        manager._update_reclamation(COLONY_BIOMASS_RECLAIM_FADE_SECONDS)
        self.assertEqual(grid.get_biomass_at(*core_cell), 0.0)

    def test_biomass_survives_grid_round_trip(self):
        grid, _ = self.make_manager()
        data = grid.to_dict()
        restored = Grid(dict(DEFAULT_SETTINGS))
        restored.load_from_dict(data)
        self.assertGreater(len(restored.biomass_tiles), 0)
        tx, ty = next(iter(restored.biomass_tiles))
        self.assertGreater(restored.get_biomass_at(tx, ty), 0)

    def test_authoritative_biomass_snapshot_replaces_stale_cells(self):
        host_grid, _ = self.make_manager()
        host_data = host_grid.to_dict()
        host_cell = next(iter(host_grid.biomass_tiles))
        host_grid.set_biomass(*host_cell, 0.37)
        host_data = host_grid.to_dict()

        client_grid = Grid(dict(DEFAULT_SETTINGS))
        stale_cell = (12, 12)
        client_grid.set_biomass(*stale_cell, 0.91)
        self.assertTrue(client_grid.sync_biomass_from_grid_data(host_data))
        self.assertAlmostEqual(client_grid.get_biomass_at(*host_cell), 0.37)
        self.assertEqual(client_grid.get_biomass_at(*stale_cell), 0.0)

        # A new-format explicit empty list is authoritative too; it must not
        # be mistaken for an old save that lacked biomass support entirely.
        self.assertTrue(client_grid.sync_biomass_from_grid_data({
            'chunks': {}, 'biomass': [],
        }))
        self.assertEqual(client_grid.get_biomass_at(*host_cell), 0.0)


if __name__ == '__main__':
    unittest.main()
