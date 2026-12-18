"""Regression tests for physical parasite colonies and their biomass."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pygame

from config import (
    DEFAULT_SETTINGS, COLONY_LEVELS, PARASITE_STATS, TileType, FPS_TARGET,
    COLONY_BIOMASS_RECLAIM_FADE_SECONDS, ItemType,
)
from systems.biters import (
    Biter, Parasite, ParasiteManager, ParasiteColony, ParasiteLarva,
    ParasiteColonyStructure,
    _BROOD_SPAWN_INTERVAL, _LARVA_HATCH_SECONDS,
)
from entities.player import Player
from renderer.entity_renderer import EntityRenderer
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

    def test_core_hit_radius_matches_its_rendered_footprint(self):
        center = (256, 256)
        for level in range(1, 5):
            colony = ParasiteColony(40, 40, {'level': level, 'seed': 1234})
            for zoom in (1.0, 0.25):
                surface = pygame.Surface((512, 512), pygame.SRCALPHA)
                camera = SimpleNamespace(
                    zoom=zoom,
                    world_to_screen=lambda x, y, colony=colony: (
                        center[0] + x - colony.x, center[1] + y - colony.y,
                    ),
                )
                colony.render(surface, camera)
                visible = surface.get_bounding_rect()
                rendered_half_width = max(
                    center[0] - visible.left, visible.right - center[0]
                )
                self.assertAlmostEqual(
                    colony.hit_radius * zoom, rendered_half_width, delta=5.0,
                    msg=f'level {level} at zoom {zoom} should scale with the visible core',
                )

    def test_axe_cutting_edge_runs_sideways_across_the_handle(self):
        axe = Player(0, 0)._build_tool_base(20, 'axe')
        bright_edge = [
            (x, y)
            for y in range(axe.get_height())
            for x in range(axe.get_width())
            if axe.get_at((x, y))[:3] == (246, 249, 247)
        ]
        self.assertTrue(bright_edge, 'the blade should retain a bright sharpened edge')
        span_x = max(x for x, _ in bright_edge) - min(x for x, _ in bright_edge)
        span_y = max(y for _, y in bright_edge) - min(y for _, y in bright_edge)
        self.assertGreater(span_y, span_x * 5,
                           'the sharp edge must be perpendicular to the +X haft')

    def test_parasites_move_ten_percent_slower_outside_pink_biomass(self):
        grid = Grid(dict(DEFAULT_SETTINGS))
        pink = Parasite(3 * 32 + 16, 3 * 32 + 16)
        plain = Parasite(6 * 32 + 16, 3 * 32 + 16)
        grid.set_biomass(3, 3, 0.8)
        pink_start, plain_start = pink.x, plain.x
        pink.set_target_pos(pink.x + 400, pink.y)
        plain.set_target_pos(plain.x + 400, plain.y)

        pink.update(0.25, grid)
        plain.update(0.25, grid)
        pink_distance = pink.x - pink_start
        plain_distance = plain.x - plain_start
        self.assertGreater(pink_distance, 0)
        self.assertAlmostEqual(plain_distance / pink_distance, 0.90, places=6)

    def test_brood_sac_spawns_species_specific_larvae_before_mobile_units(self):
        grid, manager = self.make_manager()
        colony = manager.colonies[0]
        brood = next(structure for structure in manager.structures
                     if structure.colony_id == colony.colony_id
                     and structure.kind == 'brood_sac')
        before = len(manager.parasites)
        brood.spawn_timer = _BROOD_SPAWN_INTERVAL[1]
        manager._do_spawning()

        self.assertEqual(len(manager.parasites), before,
                         'a fresh birth must incubate before it can move')
        self.assertEqual(len(manager.larvae), 1)
        larva = manager.larvae[0]
        self.assertEqual(
            max(abs(larva.tx - brood.tx), abs(larva.ty - brood.ty)), 1,
            'new larvae must stay in the ring immediately beside their brood sac',
        )
        self.assertEqual(larva.species, 'sporeling')
        self.assertEqual(larva.hatch_duration, _LARVA_HATCH_SECONDS['sporeling'])
        self.assertLess(larva.max_health, PARASITE_STATS['sporeling']['hp'])

        larva.hatch_elapsed = larva.hatch_duration - .1
        manager.update(.2)
        self.assertEqual(len(manager.larvae), 0)
        newborns = [parasite for parasite in manager.parasites
                    if parasite.entity_id != '']
        self.assertGreaterEqual(len(newborns), before + 1)
        self.assertEqual(newborns[-1].species, 'sporeling')

        colony.growth = COLONY_LEVELS[3]['growth_required']
        colony.update(0.0, 0.0, grid)
        self.assertEqual(colony.level, 3)
        self.assertGreaterEqual(len(colony.get_tiles()), 10)
        species = {name for name, _ in COLONY_LEVELS[3]['species']}
        for _ in range(8):
            self.assertIn(colony.spawn_parasite().species, species)

    def test_parasite_health_is_halved_and_sporelings_can_die_to_one_shot(self):
        self.assertEqual(
            {species: stats['hp'] for species, stats in PARASITE_STATS.items()},
            {'sporeling': 10, 'stalker': 31, 'mauler': 85, 'guardian': 220},
        )
        shot = SimpleNamespace(is_projectile=True)
        lucky_sporeling = Parasite(0, 0, 'sporeling')
        with patch('systems.biters.random.random', return_value=.29):
            lucky_sporeling.take_damage(1, source=shot)
        self.assertFalse(lucky_sporeling.alive)

        surviving_sporeling = Parasite(0, 0, 'sporeling')
        with patch('systems.biters.random.random', return_value=.31):
            surviving_sporeling.take_damage(1, source=shot)
        self.assertTrue(surviving_sporeling.alive)
        self.assertEqual(surviving_sporeling.health, 9)

    def test_orphan_decay_pulses_twice_per_second_for_five_plus_minus_two(self):
        scout = Parasite(0, 0, 'sporeling')
        guardian = Parasite(0, 0, 'guardian')
        for parasite in (scout, guardian):
            parasite.orphaned = True
            parasite.orphan_elapsed = 5.0

        # No damage between half-second pulses, independent of update cadence.
        scout._update_orphan_status(0.49)
        guardian._update_orphan_status(0.49)
        self.assertEqual(scout.health, scout.max_health)
        self.assertEqual(guardian.health, guardian.max_health)
        with patch('systems.biters.random.uniform', side_effect=(3.0, 7.0)):
            scout._update_orphan_status(0.01)
            guardian._update_orphan_status(0.01)
        self.assertAlmostEqual(scout.max_health - scout.health, 3.0)
        self.assertAlmostEqual(guardian.max_health - guardian.health, 7.0)

        hitch = Parasite(0, 0, 'guardian')
        hitch.orphaned = True
        hitch.orphan_elapsed = 5.0
        with patch('systems.biters.random.uniform', side_effect=(3.0, 5.0, 7.0)):
            hitch._update_orphan_status(1.5)
        self.assertAlmostEqual(hitch.max_health - hitch.health, 15.0,
                               'elapsed pulses during a frame hitch still apply individually')

        # Equal fixed pulses let the heavier species outlast the small scouts,
        # rather than every orphan dying after the same percentage drain.
        pulse = 0
        while scout.alive:
            pulse += 1
            with patch('systems.biters.random.uniform', return_value=5.0):
                scout._update_orphan_status(0.5)
        self.assertTrue(pulse > 0)
        self.assertTrue(guardian.alive)
        self.assertGreater(guardian.health, 0)

    def test_larvae_and_support_buildings_use_rebalanced_health_without_changing_core(self):
        grid = Grid(dict(DEFAULT_SETTINGS))
        manager = ParasiteManager(grid, PollutionSystem(grid))
        manager.create_colonies_from_data([
            {'tx': 80, 'ty': 80, 'seed': 1234},
            {'tx': 120, 'ty': 120, 'seed': 5678, 'level': 2},
        ])
        level_one = next(colony for colony in manager.colonies if colony.level == 1)
        level_two = next(colony for colony in manager.colonies if colony.level == 2)
        self.assertEqual(level_one.max_health, 260.0,
                         'the main core health remains on its existing balance')
        self.assertEqual(level_two.max_health, 430.0)

        brood = next(structure for structure in manager.structures
                     if structure.colony_id == level_two.colony_id
                     and structure.kind == 'brood_sac')
        spire = next(structure for structure in manager.structures
                     if structure.colony_id == level_two.colony_id
                     and structure.kind == 'spore_spire')
        self.assertEqual(brood.max_health, 150.0)
        self.assertEqual(spire.max_health, 200.0)
        upgraded_brood = ParasiteColonyStructure(
            0, 0, 'brood_sac', 'legacy', {'health': 45, 'max_health': 90},
        )
        self.assertEqual(upgraded_brood.max_health, 150.0)
        self.assertAlmostEqual(upgraded_brood.health, 75.0)

        for species, stats in PARASITE_STATS.items():
            larva = ParasiteLarva(0, 0, species, level_two.colony_id)
            self.assertAlmostEqual(
                larva.max_health, max(5.0, stats['hp'] * 0.45)
            )
            self.assertLess(larva.max_health, stats['hp'] * 0.70)
        legacy_larva = ParasiteLarva(
            0, 0, 'mauler', level_two.colony_id,
            {'health': 29.75, 'max_health': 59.5},
        )
        self.assertAlmostEqual(legacy_larva.max_health, 38.25)
        self.assertAlmostEqual(legacy_larva.health, 19.125)

    def test_destroyed_core_orphans_guards_then_disarms_and_damages_them(self):
        grid, manager = self.make_manager()
        colony = manager.colonies[0]
        parasite = manager.parasites[0]
        player = SimpleNamespace(x=parasite.x + 400, y=parasite.y,
                                 alive=True, radius=10)
        original = parasite.base_color

        self.assertTrue(manager.destroy_colony(colony))
        self.assertTrue(parasite.orphaned)
        manager._update_ai_targets(player)
        self.assertIsNone(parasite.target,
                          'orphaned units wait through their five-second transition')

        first_multiplier = parasite._update_orphan_status(2.5)
        self.assertAlmostEqual(first_multiplier, .83, places=2)
        self.assertFalse(parasite.no_attack)
        self.assertNotEqual(parasite.color, original)
        before_final_phase = parasite.health
        final_multiplier = parasite._update_orphan_status(2.5)
        self.assertEqual(final_multiplier, .27)
        self.assertTrue(parasite.no_attack)
        self.assertEqual(parasite.color, (124, 128, 130))
        self.assertEqual(parasite.health, before_final_phase,
                         'decay begins after the five-second warning phase')
        manager._update_ai_targets(player)
        self.assertIs(parasite.target, player,
                      'the disarmed orphan starts following only after the transition')

        hits = []
        target = SimpleNamespace(
            x=parasite.x + 2, y=parasite.y, radius=1, alive=True,
            take_damage=lambda amount, source=None: hits.append(amount),
        )
        parasite.target = target
        parasite.target_x, parasite.target_y = target.x, target.y
        health_before_decay = parasite.health
        with patch('systems.biters.random.uniform', return_value=5.0):
            parasite.update(0.5, grid)
        self.assertEqual(hits, [], 'an orphan must not attack after the transition')
        self.assertLess(parasite.health, health_before_decay,
                        'orphan damage arrives on a half-second pulse')

    def test_stuck_chaser_uses_a_path_around_a_long_water_barrier(self):
        grid = Grid(dict(DEFAULT_SETTINGS))
        # A one-tile-wide lake wall is much taller than the old fixed sidestep
        # distance. Its ends are open, so a proper route exists around it.
        for ty in range(5, 17):
            grid.set_tile_type(12, ty, TileType.WATER)
        parasite = Parasite(10 * 32 + 16, 10 * 32 + 16)
        parasite.set_target_pos(15 * 32 + 16, 10 * 32 + 16)
        start_x = parasite.x
        start_y = parasite.y

        max_detour = 0.0
        for _ in range(1800):
            parasite.update(1 / 60, grid)
            max_detour = max(max_detour, abs(parasite.y - start_y))

        self.assertGreater(parasite.x, 12 * 32,
                           'a chaser must route around the lake instead of camping at its shore')
        self.assertGreater(max_detour, 100,
                           'the route should move around the end of the obstacle')
        self.assertGreater(parasite.x, start_x)
        self.assertLess((parasite.target_x - parasite.x) ** 2 +
                        (parasite.target_y - parasite.y) ** 2, 64 ** 2)

    def test_orphaned_colony_guards_keep_goals_then_follow_in_separate_slots(self):
        grid, manager = self.make_manager()
        manager.create_colonies_from_data([{'tx': 120, 'ty': 120, 'seed': 5678}])
        doomed = manager.colonies[0]
        surviving = next(colony for colony in manager.colonies
                         if colony.colony_id != doomed.colony_id)
        doomed_guards = [p for p in manager.parasites
                         if p.colony_id == doomed.colony_id]
        surviving_guards = [p for p in manager.parasites
                            if p.colony_id == surviving.colony_id]
        for index, parasite in enumerate(doomed_guards):
            parasite.set_target_pos(parasite.x + 192 + index * 24,
                                    parasite.y + 64)
        transition_targets = [(p.target_x, p.target_y) for p in doomed_guards]
        transition_positions = [(p.x, p.y) for p in doomed_guards]
        player = SimpleNamespace(x=900.0, y=900.0, alive=True, radius=10)

        self.assertTrue(manager.destroy_colony(doomed))
        manager._update_ai_targets(player)
        self.assertTrue(all(p.orphaned for p in doomed_guards))
        self.assertTrue(all(p.target is None for p in doomed_guards),
                        'position orders should not be replaced by the player yet')
        self.assertEqual([(p.target_x, p.target_y) for p in doomed_guards],
                         transition_targets,
                         'orphans keep their distinct transition goals')
        self.assertTrue(all(not p.orphaned and p.target is not player
                            for p in surviving_guards),
                        'destroying one core must not redirect another colony')

        for _ in range(301):
            for parasite in doomed_guards:
                parasite.update(1 / 60, grid)
        self.assertTrue(any((p.x - x) ** 2 + (p.y - y) ** 2 > 1.0
                            for p, (x, y) in zip(doomed_guards, transition_positions)),
                        'orphaned units keep moving toward their old orders while slowing')
        manager._update_ai_targets(player)
        self.assertTrue(all(p.target is player for p in doomed_guards))
        for parasite in doomed_guards:
            parasite.update(.01, grid)
        follow_points = {(round(p.target_x, 2), round(p.target_y, 2))
                         for p in doomed_guards}
        self.assertEqual(len(follow_points), len(doomed_guards),
                         'orphan follow slots should not all share the player position')
        self.assertTrue(all(point != (player.x, player.y) for point in follow_points))

    def test_pollution_without_a_live_source_does_not_pull_every_colony_to_a_chunk_center(self):
        grid, manager = self.make_manager()
        grid.add_pollution(80, 80, 100.0)
        parasites = list(manager.parasites)
        manager._update_ai_targets(None)
        self.assertTrue(all(p.target is None and p.target_x == 0 and p.target_y == 0
                            for p in parasites),
                        'stale pollution must not create a shared arbitrary movement goal')

    def test_spore_spire_unlocks_and_buffs_its_colony(self):
        grid, manager = self.make_manager()
        colony = manager.colonies[0]
        colony.growth = COLONY_LEVELS[2]['growth_required']
        manager.update(.01)
        manager.update(.01)  # the new spire's aura applies on the next simulation tick
        spire = next(structure for structure in manager.structures
                     if structure.colony_id == colony.colony_id
                     and structure.kind == 'spore_spire')
        parasite = manager.parasites[0]
        self.assertAlmostEqual(parasite.colony_speed_multiplier, 1.12)
        self.assertAlmostEqual(parasite.colony_damage_multiplier, 1.10)
        self.assertTrue(manager.destroy_parasite_structure(spire))
        manager._ensure_colony_supports(colony)
        self.assertFalse(any(structure.kind == 'spore_spire'
                             and structure.colony_id == colony.colony_id
                             for structure in manager.structures),
                         'a destroyed support building must not respawn for free')

    def test_health_bars_are_drawn_in_a_separate_final_pass(self):
        manager = ParasiteManager(Grid(dict(DEFAULT_SETTINGS)), None)
        parasite = Parasite(200, 150, 'sporeling')
        parasite.health -= 1
        manager.biters.append(parasite)
        game = SimpleNamespace(settings={}, biters=manager, network_client=None,
                               player=None)
        renderer = EntityRenderer(game)
        camera = SimpleNamespace(
            x=200, y=150, zoom=1.0,
            world_to_screen=lambda x, y: (x, y),
            is_visible=lambda *args, **kwargs: True,
        )
        events = []
        surface = pygame.Surface((400, 300))
        with patch.object(Parasite, 'render',
                          lambda self, *_: events.append('body')):
            with patch.object(Parasite, 'render_health_bar',
                              lambda self, *_: events.append('health')):
                renderer.render_biters(surface, camera)
                renderer.render_health_bars(surface, camera)
        self.assertEqual(events, ['body', 'health'])

    def test_orphan_and_larva_state_survives_manager_save_round_trip(self):
        grid, manager = self.make_manager()
        colony = manager.colonies[0]
        parasite = manager.parasites[0]
        brood = next(structure for structure in manager.structures
                     if structure.kind == 'brood_sac')
        site = manager._find_larva_site(brood)
        self.assertIsNotNone(site)
        larva = ParasiteLarva(site[0], site[1], 'mauler', colony.colony_id)
        self.assertTrue(grid.register_parasite_structure(larva))
        manager.larvae.append(larva)
        manager.destroy_colony(colony)
        parasite._update_orphan_status(2.0)
        larva.hatch_elapsed = 1.25

        restored_grid = Grid(dict(DEFAULT_SETTINGS))
        restored = ParasiteManager(restored_grid, None)
        restored.load_from_dict(manager.to_dict())
        restored_parasite = next(p for p in restored.parasites
                                 if p.entity_id == parasite.entity_id)
        restored_larva = next(item for item in restored.larvae
                              if item.entity_id == larva.entity_id)
        self.assertTrue(restored_parasite.orphaned)
        self.assertAlmostEqual(restored_parasite.orphan_elapsed, 2.0)
        self.assertTrue(restored_larva.orphaned)
        self.assertAlmostEqual(restored_larva.hatch_elapsed, 1.25)
        self.assertIs(restored_grid.get_parasite_structure_at(*site), restored_larva)

    def test_full_world_save_load_restores_colonies_structures_and_orphans(self):
        from entities.player import Player
        from entities.vehicles import VehicleManager
        from save.save_system import SaveSystem
        from systems.combat import CombatSystem
        from systems.crafting import CraftingSystem
        from systems.fluid_system import FluidSystem
        from systems.power_grid import PowerGrid
        from systems.research import ResearchSystem
        from world.trees import TreeManager

        grid, manager = self.make_manager()
        pollution = manager.pollution
        # Keep one developed colony alive to verify its support buildings are
        # part of the world save while a second colony's defenders go orphaned.
        manager.create_colonies_from_data([{
            'tx': 120, 'ty': 120, 'seed': 5678, 'level': 2,
        }])
        doomed = manager.colonies[0]
        active = next(colony for colony in manager.colonies
                      if colony.colony_id != doomed.colony_id)
        active_brood = next(structure for structure in manager.structures
                            if structure.colony_id == active.colony_id
                            and structure.kind == 'brood_sac')
        active_site = manager._find_larva_site(active_brood)
        self.assertIsNotNone(active_site)
        active_larva = ParasiteLarva(
            active_site[0], active_site[1], 'stalker', active.colony_id
        )
        self.assertTrue(grid.register_parasite_structure(active_larva))
        manager.larvae.append(active_larva)

        doomed_brood = next(structure for structure in manager.structures
                            if structure.colony_id == doomed.colony_id
                            and structure.kind == 'brood_sac')
        doomed_site = manager._find_larva_site(doomed_brood)
        self.assertIsNotNone(doomed_site)
        doomed_larva = ParasiteLarva(
            doomed_site[0], doomed_site[1], 'mauler', doomed.colony_id
        )
        self.assertTrue(grid.register_parasite_structure(doomed_larva))
        manager.larvae.append(doomed_larva)
        doomed_guard = next(parasite for parasite in manager.parasites
                            if parasite.colony_id == doomed.colony_id)
        self.assertTrue(manager.destroy_colony(doomed))
        doomed_guard._update_orphan_status(2.0)
        doomed_larva.hatch_elapsed = 1.25
        doomed_larva.orphan_elapsed = 2.0

        game = SimpleNamespace(
            settings=dict(DEFAULT_SETTINGS), world_meta={'seed': 1234},
            player=Player(500, 500, 'Tester'), grid=grid,
            tree_manager=TreeManager(grid), pollution=pollution,
            power_grid=PowerGrid(grid), fluid_system=FluidSystem(grid),
            combat=CombatSystem(), biters=manager, research=ResearchSystem(),
            crafting=CraftingSystem(), vehicles=VehicleManager(),
            rocket_silo=None, multiplayer_inventories={},
            camera=SimpleNamespace(snap_to=lambda *_: None),
            set_cheats_state=lambda *_args, **_kwargs: None,
        )
        expected_support_ids = {structure.entity_id
                                for structure in manager.structures}
        with tempfile.TemporaryDirectory() as temp_dir, \
                patch('save.save_system.SAVE_DIR', Path(temp_dir)):
            self.assertTrue(SaveSystem().save('parasites.json', game))
            self.assertTrue(SaveSystem().load('parasites.json', game))

        restored = game.biters
        restored_grid = game.grid
        self.assertIn(doomed.colony_id, restored._destroyed_colony_ids)
        self.assertTrue(any(colony.colony_id == active.colony_id
                            for colony in restored.colonies))
        self.assertEqual({structure.entity_id for structure in restored.structures},
                         expected_support_ids)
        self.assertIsNotNone(restored_grid.get_parasite_structure_at(*active_site))
        restored_guard = next(parasite for parasite in restored.parasites
                              if parasite.entity_id == doomed_guard.entity_id)
        self.assertTrue(restored_guard.orphaned)
        self.assertAlmostEqual(restored_guard.orphan_elapsed, 2.0)
        restored_active_larva = next(larva for larva in restored.larvae
                                     if larva.entity_id == active_larva.entity_id)
        restored_doomed_larva = next(larva for larva in restored.larvae
                                     if larva.entity_id == doomed_larva.entity_id)
        self.assertFalse(restored_active_larva.orphaned)
        self.assertTrue(restored_doomed_larva.orphaned)
        self.assertAlmostEqual(restored_doomed_larva.hatch_elapsed, 1.25)
        self.assertAlmostEqual(restored_doomed_larva.orphan_elapsed, 2.0)
        self.assertIs(restored_grid.get_parasite_structure_at(*active_site),
                      restored_active_larva)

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

        recovery = manager._reclaiming[0]
        other_cells = [cell for cell in colony.territory if cell != core_cell][:2]
        cells = [core_cell, *other_cells]
        recovery['pending'] = cells
        recovery['cursor'] = 0
        recovery['active'] = {}
        recovery['originals'] = {
            f'{tx},{ty}': grid.get_biomass_at(tx, ty) for tx, ty in cells
        }
        recovery['elapsed'] = 0.0
        recovery['timer'] = 0.0
        recovery['schedule_version'] = 1
        second_before = grid.get_biomass_at(*cells[1])
        third_before = grid.get_biomass_at(*cells[2])

        # Three cells share the configured 36-second window: the core cell
        # clears first, then the next fades while the last remains pink.
        manager._update_reclamation(COLONY_BIOMASS_RECLAIM_FADE_SECONDS / 3)
        self.assertEqual(grid.get_biomass_at(*core_cell), 0.0)
        self.assertEqual(grid.get_biomass_at(*cells[1]), second_before)
        self.assertEqual(grid.get_biomass_at(*cells[2]), third_before)

        manager._update_reclamation(COLONY_BIOMASS_RECLAIM_FADE_SECONDS / 6)
        mid = grid.get_biomass_at(*cells[1])
        self.assertGreater(mid, 0.0)
        self.assertLess(mid, second_before)
        self.assertEqual(grid.get_biomass_at(*cells[2]), third_before,
                         'later cells stay untouched until their own turn')

        # The partial sequence survives a save/load round trip.
        saved = manager.to_dict()
        restored_grid = Grid(dict(DEFAULT_SETTINGS))
        restored_grid.load_from_dict(grid.to_dict())
        restored = ParasiteManager(restored_grid, None)
        restored.load_from_dict(saved)
        restored._update_reclamation(COLONY_BIOMASS_RECLAIM_FADE_SECONDS / 2)
        self.assertTrue(all(restored_grid.get_biomass_at(*cell) == 0.0
                            for cell in cells))

    def test_cellwise_reclamation_finishes_in_36_seconds_at_game_tick_rate(self):
        grid, manager = self.make_manager()
        colony = manager.colonies[0]
        colony._set_level(4, grid)
        colony._grow_territory(grid, count=500)
        cells = set(colony.territory)
        self.assertGreater(len(cells), 72,
                           'exercise sub-half-second cell windows on a large colony')
        manager.destroy_colony(colony)

        tick = 1.0 / FPS_TARGET
        for _ in range(round(COLONY_BIOMASS_RECLAIM_FADE_SECONDS * FPS_TARGET)):
            manager._update_reclamation(tick)

        self.assertFalse(manager._reclaiming,
                         'float accumulation must not leave a completed reclaim queued')
        self.assertTrue(all(grid.get_biomass_at(*cell) == 0.0 for cell in cells))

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
