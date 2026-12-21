"""Regression tests for audited gameplay, building, save, console and network bugs."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')

import asyncio
import math
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import pygame

from buildings.assembler import Assembler
from buildings.boiler import Boiler
from buildings.conveyor import Conveyor, Splitter
from buildings.drill import DrillBurner, DrillElectric
from buildings.inserter import Inserter
from buildings.lab import Lab
from buildings.oil_buildings import ChemicalPlant, Pumpjack, Refinery
from buildings.pipes import FluidType, Pipe
from buildings.rails import Rail
from buildings.rocket_silo import ROCKET_COMPONENTS, RocketSilo
from buildings.steam_turbine import SteamTurbine
from buildings.turrets import FlameTurret, LaserTurret
from config import DEFAULT_SETTINGS, Direction, ItemType, TileType
from core.game import Game
from entities.inventory import Inventory
from entities.items import craft_item
from entities.player import Player
from entities.vehicles import Car, VehicleManager
from network.client import GameClient, RemotePlayer
from network.server import GameServer
from renderer.building_renderer import BuildingRenderer
from systems.biters import ParasiteManager
from systems.combat import CombatSystem
from systems.crafting import CraftingSystem
from systems.fluid_system import FluidSystem
from systems.power_grid import PowerGrid, SmallPowerPole
from systems.research import ResearchSystem
from world.chunk import Chunk
from world.grid import Grid
from world.pollution import PollutionSystem
from world.trees import TreeManager


class MemorySettings:
    def __init__(self):
        self.saved = []

    def save(self, settings):
        self.saved.append(dict(settings))


def make_game():
    settings = dict(DEFAULT_SETTINGS, language='en', first_launch=False)
    saver = MemorySettings()
    game = Game(pygame.display.get_surface(), pygame.time.Clock(), settings, saver)
    game.grid = Grid(settings)
    game.player = Player(20 * 32 + 16, 20 * 32 + 16, 'Tester')
    game.tree_manager = TreeManager(game.grid)
    game.pollution = PollutionSystem(game.grid)
    game.power_grid = PowerGrid(game.grid)
    game.fluid_system = FluidSystem(game.grid)
    game.combat = CombatSystem()
    game.biters = ParasiteManager(game.grid, game.pollution)
    game.research = ResearchSystem()
    game.crafting = CraftingSystem(game.research)
    game.vehicles = VehicleManager()
    game.world_meta = {'seed': 7, 'spawn_tx': 22, 'spawn_ty': 24}
    return game


class BugfixRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_craft_item_uses_can_fit_items_without_attribute_error(self):
        inv = Inventory(2)
        inv.add_item(ItemType.IRON_PLATE, 10)
        self.assertTrue(craft_item(ItemType.IRON_GEAR, inv))
        self.assertEqual(inv.count_item(ItemType.IRON_GEAR), 1)

        full = Inventory(1)
        full.add_item(ItemType.IRON_PLATE, 10)
        self.assertFalse(craft_item(ItemType.IRON_GEAR, full))

    def test_console_give_reports_actual_added_count(self):
        game = make_game()
        game.console.registry.execute(game.console, game, 'cheats')
        game.console.registry.execute(game.console, game, 'give iron_ore 5')
        log = "\n".join(text for text, _, _ in game.console.log_lines)
        self.assertIn('5', log)
        self.assertEqual(game.player.inventory.count_item(ItemType.IRON_ORE), 5)

    def test_console_pollution_clear_zeroes_tile_pollution(self):
        game = make_game()
        tile = game.grid.get_tile(20, 20)
        tile.pollution = 75.0
        chunk = game.grid.get_chunk_at_tile(20, 20)
        chunk.total_pollution = 75.0
        game.pollution.total_pollution = 75.0

        game.console.registry.execute(game.console, game, 'cheats')
        game.console.registry.execute(game.console, game, 'pollution clear')

        self.assertEqual(tile.pollution, 0.0)
        self.assertEqual(chunk.total_pollution, 0.0)
        self.assertEqual(game.pollution.total_pollution, 0.0)

    def test_console_load_reports_failure_and_tech_clears_current_research(self):
        game = make_game()
        game.console.registry.execute(game.console, game, 'cheats')
        game.console.registry.execute(game.console, game, 'load nonexistent_world')
        log = "\n".join(text for text, _, _ in game.console.log_lines)
        self.assertIn('Could not load', log)

        first_key = next(iter(game.research.research_state))
        game.research.select_research(first_key)
        game.console.registry.execute(game.console, game, f'tech {first_key}')
        self.assertIsNone(game.research.current_research)
        self.assertIsNone(game.research.current_data)

    def test_console_mute_persists_settings(self):
        game = make_game()
        game.console.registry.execute(game.console, game, 'mute')
        self.assertTrue(game.settings['muted'])
        self.assertTrue(game.settings_manager.saved)
        self.assertTrue(game.settings_manager.saved[-1]['muted'])

    def test_vehicle_not_double_updated_and_collision_and_fuel_clamped(self):
        game = make_game()
        car = Car(20 * 32 + 16, 20 * 32 + 16)
        car.fuel = car.fuel_max - 0.2
        car.inventory.add_item(ItemType.COAL, 1)
        car.refuel_from_inventory()
        self.assertEqual(car.fuel, car.fuel_max)

        # Diagonal wall at (21, 21) should block X or Y when corner enters it.
        game.grid.set_tile_type(21, 21, TileType.WATER)
        car2 = Car(21 * 32 - 8, 21 * 32 - 8)
        rx, ry = car2._check_grid_collision(21 * 32 - 2, 21 * 32 - 2, game.grid)
        self.assertEqual((rx, ry), (car2.x, car2.y))

        calls = []
        orig_update = car.update

        def tracked_update(*args, **kwargs):
            calls.append((args, kwargs))
            return orig_update(*args, **kwargs)

        car.update = tracked_update
        game.vehicles.add_vehicle(car)
        game.player.enter_vehicle(car)
        game.vehicles.update(0.016, game.grid, skip=game.player.in_vehicle)
        self.assertEqual(len(calls), 0)

    def test_power_grid_counts_turbine_once_and_respects_infinite_power(self):
        game = make_game()
        pole = SmallPowerPole(20, 20)
        turbine = SteamTurbine(21, 20)
        turbine.current_output = 900.0
        drill = DrillElectric(19, 20)
        game.grid.place_building(pole, 20, 20)
        game.grid.place_building(turbine, 21, 20)
        game.grid.place_building(drill, 19, 20)
        game.power_grid.add_pole(pole)
        game.power_grid._update_timer = 1.0
        game.power_grid.update(0.0)

        self.assertEqual(len(game.power_grid.networks), 1)
        self.assertAlmostEqual(game.power_grid.networks[0]['total_production'], 900.0)

        game.power_grid.infinite_power = True
        self.assertTrue(game.power_grid.is_powered(99, 99))

    def test_output_deadlocks_cleared_for_drill_boiler_pumpjack_refinery(self):
        grid = Grid(dict(DEFAULT_SETTINGS))
        belt = Conveyor(11, 10, Direction.EAST)
        grid.place_building(belt, 11, 10)
        grid.set_tile_type(10, 10, TileType.IRON, 100)

        burner = DrillBurner(10, 10, Direction.EAST)
        burner.output_buffer = [ItemType.IRON_ORE] * burner.output_max
        burner.fuel = 0.0
        grid.place_building(burner, 10, 10)
        burner.update(0.1, grid)
        self.assertEqual(len(burner.output_buffer), burner.output_max - 1)

        boiler_grid = Grid(dict(DEFAULT_SETTINGS))
        boiler = Boiler(10, 10, Direction.EAST)
        bw, bh = boiler.get_size()
        pipe_out = Pipe(10 + bw, 10)
        boiler_grid.place_building(boiler, 10, 10)
        boiler_grid.place_building(pipe_out, 10 + bw, 10)
        boiler.steam_amount = boiler.steam_capacity
        boiler.water_amount = 0.0
        boiler.update(0.1, boiler_grid)
        self.assertLess(boiler.steam_amount, boiler.steam_capacity)

        oil_grid = Grid(dict(DEFAULT_SETTINGS))
        oil_grid.set_tile_type(10, 10, TileType.OIL, 500)
        oil_pipe = Pipe(12, 10)
        oil_grid.place_building(oil_pipe, 12, 10)
        pumpjack = Pumpjack(10, 10, Direction.EAST)
        pumpjack.oil_buffer = pumpjack.oil_capacity
        pumpjack.update(0.1, oil_grid)
        self.assertLess(pumpjack.oil_buffer, pumpjack.oil_capacity)

        ref_grid = Grid(dict(DEFAULT_SETTINGS))
        rp = Pipe(13, 10)
        ref_grid.place_building(rp, 13, 10)
        refinery = Refinery(10, 10, Direction.EAST)
        refinery.heavy_oil = refinery.heavy_oil_capacity
        refinery.light_oil = refinery.light_oil_capacity
        refinery.petro_gas = refinery.petro_gas_capacity
        refinery.crude_oil = 0.0
        refinery.update(0.1, ref_grid)
        self.assertLess(refinery.heavy_oil, refinery.heavy_oil_capacity)

    def test_boiler_scales_steam_by_available_water(self):
        boiler = Boiler(0, 0)
        boiler.water_amount = 0.01
        boiler.fuel = 10.0
        boiler.steam_amount = 0.0
        boiler.update(1.0)
        expected = boiler.steam_output * (0.01 / boiler.water_consumption)
        self.assertAlmostEqual(boiler.steam_amount, expected, places=5)

    def test_chemical_plant_blocks_recipe_change_when_nonempty(self):
        plant = ChemicalPlant(0, 0)
        first = next(iter(plant.CHEM_RECIPES))
        second = next(k for k in plant.CHEM_RECIPES if k != first)
        self.assertTrue(plant.set_recipe(first))
        plant.fluid_buffer = 5.0
        self.assertFalse(plant.set_recipe(second))
        self.assertEqual(plant.selected_recipe_key, first)

    def test_conveyor_feeds_splitter_and_splitter_invalidates_dead_outputs(self):
        grid = Grid(dict(DEFAULT_SETTINGS))
        belt = Conveyor(10, 10, Direction.EAST)
        splitter = Splitter(11, 10, Direction.EAST)
        grid.place_building(belt, 10, 10)
        grid.place_building(splitter, 11, 10)
        belt.accept_item(ItemType.IRON_ORE)
        belt.items[0].progress = 0.99
        belt.update(0.1, grid)
        self.assertEqual(splitter.input_buffer, [ItemType.IRON_ORE])

        splitter.output_left = SimpleNamespace(alive=False)
        splitter.invalidate_cache()
        self.assertIsNone(splitter.output_left)

    def test_inserter_drops_dead_cached_references(self):
        ins = Inserter(0, 0)
        ins.source = SimpleNamespace(alive=False, take_item=lambda: ItemType.COAL)
        ins.target = SimpleNamespace(alive=False, accept_item=lambda _: True)
        ins.held_item = ItemType.COAL
        self.assertIsNone(ins._try_pickup())
        self.assertIsNone(ins.source)
        self.assertFalse(ins._try_deliver())
        self.assertIsNone(ins.target)

    def test_pipe_connects_to_boiler_and_resets_type_when_empty(self):
        grid = Grid(dict(DEFAULT_SETTINGS))
        pipe = Pipe(10, 10)
        boiler = Boiler(11, 10)
        grid.place_building(pipe, 10, 10)
        grid.place_building(boiler, 11, 10)
        pipe._find_connections(grid)
        self.assertTrue(any(nb is boiler for _, nb in pipe.connections))

        p2 = Pipe(10, 11)
        pipe.fluid_type = FluidType.WATER
        pipe.fluid_amount = 1.1
        p2.fluid_amount = 0.0
        pipe.connections = [(Direction.SOUTH, p2)]
        pipe._balance_fluid(10.0)
        if pipe.fluid_amount == 0.0:
            self.assertEqual(pipe.fluid_type, FluidType.NONE)

    def test_lab_render_small_zoom_does_not_raise_value_error(self):
        from core.camera import Camera
        lab = Lab(0, 0)
        lab.is_working = True
        cam = Camera(800, 600)
        cam.zoom = 0.25  # produces flask_w == 3 for 3x3 Lab
        surf = pygame.Surface((800, 600))
        with patch('random.random', return_value=0.0):
            lab.render_building(surf, cam)

    def test_assembler_does_not_overflow_output_buffer(self):
        asm = Assembler(0, 0)
        asm.selected_recipe = ItemType.CONVEYOR
        asm.recipe_data = {'ingredients': {ItemType.IRON_PLATE: 1}, 'result_count': 2, 'time': 0.5}
        asm.input_buffer = {ItemType.IRON_PLATE: 2}
        asm.output_buffer = [ItemType.CONVEYOR] * (asm.output_max - 1)
        asm.power_satisfaction = 1.0
        asm.update(0.1)
        self.assertFalse(asm._is_crafting)
        self.assertEqual(len(asm.output_buffer), asm.output_max - 1)

    def test_rocket_silo_transitions_to_ready_and_clears_siege_on_remove(self):
        game = make_game()
        silo = RocketSilo(30, 30)
        game.grid.place_building(silo, 30, 30)
        game.rocket_silo = silo
        for key, info in ROCKET_COMPONENTS.items():
            for _ in range(info['needed']):
                self.assertTrue(silo.accept_input(key))
        self.assertEqual(silo.phase, RocketSilo.PHASE_READY)
        silo.launch_rocket()
        game.biters.activate_siege(silo)
        self.assertTrue(game.biters.siege_mode)

        game._remove_building_from_systems(silo)
        self.assertFalse(game.biters.siege_mode)
        self.assertIsNone(game.rocket_silo)

    def test_rail_load_recomputes_horizontal_and_flame_turret_cooldown(self):
        rail = Rail(1, 2, Direction.NORTH)
        rail.load_from_dict({'tx': 1, 'ty': 2, 'rotation': Direction.EAST})
        self.assertTrue(rail.horizontal)

        turret = FlameTurret(0, 0)
        turret.power_satisfaction = 1.0
        turret.fuel_fluid = 0.01
        turret.target = SimpleNamespace(alive=True, x=64, y=0)
        turret.update(1.0)
        self.assertEqual(turret.fuel_fluid, 0.0)

        turret.fuel_fluid = 10.0
        turret.update(0.016)
        self.assertIsNotNone(turret.try_fire())
        self.assertIsNone(turret.try_fire())
        turret.update(0.12)
        self.assertIsNotNone(turret.try_fire())

    def test_crafting_load_ignores_bool_and_nan_progress(self):
        cs = CraftingSystem()
        cs.load_from_dict([
            {'item_type': ItemType.IRON_GEAR, 'progress': True},
            {'item_type': ItemType.IRON_GEAR, 'progress': float('nan')},
        ])
        for entry in cs.craft_queue:
            self.assertTrue(math.isfinite(entry['progress']))
            self.assertEqual(entry['progress'], 0)

    def test_research_load_clears_stale_completed_state(self):
        rs = ResearchSystem()
        key = next(iter(rs.research_state))
        rs.research_state[key]['completed'] = True
        rs.load_from_dict({'states': {}, 'unlocked': [], 'current': None})
        self.assertFalse(rs.research_state[key]['completed'])

    def test_chunk_from_dict_recomputes_total_pollution_and_pumpjack_any_oil(self):
        chunk = Chunk(0, 0)
        chunk.tiles[0][0].pollution = 12.5
        chunk.tiles[1][1].pollution = 7.5
        restored = Chunk.from_dict(chunk.to_dict())
        self.assertAlmostEqual(restored.total_pollution, 20.0)

        grid = Grid(dict(DEFAULT_SETTINGS))
        grid.set_tile_type(11, 11, TileType.OIL, 500)
        can, _ = grid.can_place_building(10, 10, ItemType.PUMPJACK)
        self.assertTrue(can)

    def test_save_load_preserves_spawn_combat_stats_and_resets_silo(self):
        from save import save_system
        game = make_game()
        game.combat.total_kills = 17
        game.combat.total_buildings_lost = 3
        game.biters.siege_mode = True

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(save_system, 'SAVE_DIR', tmp):
                game.save_game('audit.json')
                loaded = make_game()
                loaded.rocket_silo = RocketSilo(0, 0)
                ok = loaded.load_game('audit.json')
                self.assertTrue(ok)
                self.assertEqual(loaded.world_meta['spawn_tx'], 22)
                self.assertEqual(loaded.world_meta['spawn_ty'], 24)
                self.assertEqual(loaded.combat.total_kills, 17)
                self.assertEqual(loaded.combat.total_buildings_lost, 3)
                self.assertIsNone(loaded.rocket_silo)
                self.assertFalse(loaded.biters.siege_mode)

    def test_network_remote_player_snaps_and_broadcast_safe(self):
        rp = RemotePlayer('p1')
        rp.update_from_data({'x': 500.0, 'y': 700.0})
        self.assertEqual((rp.x, rp.y), (500.0, 700.0))

        game = make_game()
        server = GameServer(game)

        class MutatingWS:
            def __init__(self, target):
                self.target = target
                self.sent = []

            async def send(self, msg):
                self.sent.append(msg)
                self.target.pop(self, None)

        ws = MutatingWS(server.clients)
        server.clients[ws] = {'id': 'p1'}
        asyncio.run(server._broadcast(b'hello'))
        self.assertEqual(ws.sent, [b'hello'])

    def test_building_renderer_pipe_uses_fluid_type_and_non_double_zoom(self):
        from core.camera import Camera
        game = make_game()
        renderer = BuildingRenderer(game)
        pipe = Pipe(10, 10)
        pipe.fluid_type = FluidType.WATER
        pipe.fluid_amount = 50.0
        surf = pygame.Surface((800, 600))
        cam = Camera(800, 600)
        cam.zoom = 2.0
        with patch('renderer.building_renderer.draw_pipe_segment') as mock_draw:
            renderer._render_pipe(pipe, surf, cam, pygame.Rect(0, 0, 64, 64))
            self.assertEqual(mock_draw.call_args.args[3], int(64 * 0.6))
            self.assertIsNotNone(mock_draw.call_args.kwargs['fluid_color'])


if __name__ == '__main__':
    unittest.main()
