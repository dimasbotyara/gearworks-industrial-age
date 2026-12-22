"""Regression tests for the second repository audit."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')

import json
import math
import socket
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import pygame

from buildings.boiler import Boiler
from buildings.conveyor import Conveyor, Splitter
from buildings.furnace import FurnaceElectric, FurnaceStone
from buildings.oil_buildings import ChemicalPlant, Refinery
from buildings.pipes import FluidType, Pipe
from buildings.rocket_silo import RocketSilo
from buildings.steam_turbine import SteamTurbine
from buildings.turrets import FlameTurret, GunTurret, LaserTurret
from buildings.walls import Wall
from buildings.water_pump import WaterPump
from config import DEFAULT_SETTINGS, Direction, ItemType, TileType
from core.game import Game, GameState
from core.input_manager import InputManager
from entities.player import Player
from entities.vehicles import VehicleManager
from network.client import GameClient
from network.discovery import DISCOVERY_MAGIC, LanScanner
from network.protocol import MessageType, decode, encode
from network.server import GameServer
from save.save_system import SaveSystem
from systems.biters import Parasite, ParasiteManager
from systems.combat import CombatSystem
from systems.crafting import CraftingSystem
from systems.fluid_system import FluidSystem
from systems.power_grid import PowerGrid, SmallPowerPole
from systems.research import ResearchSystem
from world.grid import Grid
from world.pollution import PollutionSystem
from world.trees import TreeManager


def make_game():
    settings = dict(DEFAULT_SETTINGS, language='en', first_launch=False)
    saver = SimpleNamespace(save=lambda _settings: None)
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
    game.state = GameState.PLAYING
    return game


class AuditCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    def setUp(self):
        self.game = make_game()

    def place(self, building):
        self.assertTrue(self.game.grid.place_building(
            building, building.tx, building.ty))
        return building


class FluidTests(AuditCase):
    def test_steam_power_plant_starts_without_external_electricity(self):
        """Pump -> pipe -> boiler -> pipe -> turbine is the first power source."""
        self.game.grid.set_tile_type(10, 10, TileType.WATER)
        pump = self.place(WaterPump(10, 10, Direction.EAST))
        pipes = [self.place(Pipe(x, 10)) for x in (11, 12)]
        boiler = self.place(Boiler(13, 10, Direction.SOUTH))
        width, height = boiler.get_size()
        steam_pipe = self.place(Pipe(13, 10 + height))
        turbine = self.place(SteamTurbine(13, 11 + height))
        for _ in range(20):
            boiler.accept_input(ItemType.COAL)
        for _ in range(300):
            self.game.power_grid.update(0.1)
            for building in (pump, *pipes, boiler, steam_pipe, turbine):
                building.update(0.1, self.game.grid)
            self.game.fluid_system.update(0.1)
        self.assertGreater(turbine.current_output, 0)

    def test_pipe_only_feeds_matching_fluid_and_conserves_it(self):
        pipe = self.place(Pipe(10, 10))
        refinery = self.place(Refinery(11, 10))
        pipe.add_fluid(FluidType.WATER, 20)
        for _ in range(10):
            pipe.update(0.1, self.game.grid)
        self.assertEqual((pipe.fluid_amount, refinery.crude_oil), (20, 0))
        pipe.take_fluid(20)
        pipe.add_fluid(FluidType.CRUDE_OIL, 20)
        pipe.update(0.1, self.game.grid)
        self.assertGreater(refinery.crude_oil, 0)
        self.assertAlmostEqual(pipe.fluid_amount + refinery.crude_oil, 20)

    def test_network_is_whole_before_first_pipe_update(self):
        for x in range(10, 14):
            self.place(Pipe(x, 10))
        self.game.fluid_system.rebuild_networks()
        self.assertEqual(len(self.game.fluid_system.pipe_networks), 1)


class ProductionTests(AuditCase):
    def test_partial_batch_does_not_block_ore_behind_it(self):
        for furnace in (FurnaceStone(), FurnaceElectric()):
            furnace.accept_input(ItemType.COAL)
            furnace.accept_input(ItemType.IRON_PLATE)
            furnace.accept_input(ItemType.IRON_ORE)
            for _ in range(200):
                furnace.update(0.1)
            self.assertIn(ItemType.IRON_PLATE, furnace.output_buffer)
            self.assertEqual(furnace.input_buffer, [ItemType.IRON_PLATE])

    def test_splitter_feeds_belts_in_front_of_both_halves(self):
        for index, rotation in enumerate((Direction.NORTH, Direction.EAST,
                                          Direction.SOUTH, Direction.WEST)):
            tx, ty = 10 + index * 8, 10
            splitter = self.place(Splitter(tx, ty, rotation))
            dx, dy = Direction.DELTA[rotation]
            belts = [self.place(Conveyor(x + dx, y + dy, rotation))
                     for x, y in splitter.get_tiles()]
            for _ in range(2):
                splitter.accept_item(ItemType.COAL)
            for _ in range(4):
                splitter.update(0.1, self.game.grid)
            self.assertEqual([len(belt.items) for belt in belts], [1, 1])

    def test_chemical_plant_recipe_can_be_selected_and_changed(self):
        plant = self.place(ChemicalPlant(10, 10))
        ui = self.game.building_ui
        ui.open(plant)
        ui.view = 'settings'
        layout = ui._layout()
        self.assertIsNotNone(layout['settings'])
        _, rows, _ = ui._recipe_layout(layout)
        rects = dict(rows)
        ui._handle_settings_click(*rects['plastic'].center, layout)
        self.assertEqual(plant.selected_recipe_key, 'plastic')
        plant.accept_input(ItemType.COAL)
        before = self.game.player.inventory.count_item(ItemType.COAL)
        ui._handle_settings_click(*rects['lubricant'].center, layout)
        self.assertEqual(plant.selected_recipe_key, 'lubricant')
        self.assertEqual(
            self.game.player.inventory.count_item(ItemType.COAL), before + 1)
        ui.render(self.game.screen)

    def test_buildings_run_in_real_time(self):
        with patch.object(self.game, '_update_buildings') as update:
            for _ in range(600):
                self.game.update(1 / 60)
        simulated = sum(call.args[0] for call in update.call_args_list)
        self.assertAlmostEqual(simulated, 10.0, delta=0.15)


class PowerPoleTests(AuditCase):
    def add(self, tx, ty):
        pole = self.place(SmallPowerPole(tx, ty))
        self.game.power_grid.add_pole(pole)
        return pole

    def networks(self):
        self.game.power_grid.rebuild_networks()
        return len(self.game.power_grid.networks)

    def test_clustered_poles_leave_a_free_connector(self):
        for position in ((10, 10), (14, 10), (12, 12), (13, 12)):
            self.add(*position)
        self.assertEqual(self.networks(), 1)

    def test_neighbours_reconnect_after_middle_pole_is_removed(self):
        self.add(10, 10)
        middle = self.add(13, 10)
        self.add(16, 10)
        self.game.grid.remove_building(13, 10)
        self.game._remove_building_from_systems(middle)
        self.assertEqual(self.networks(), 1)


class CombatTests(AuditCase):
    def test_parasites_can_damage_buildings_of_any_size(self):
        for cls in (Wall, FurnaceStone, Boiler, Refinery, RocketSilo):
            game = make_game()
            building = cls(20, 20)
            game.grid.place_building(building, 20, 20)
            for start in ((14, 21), (22, 14)):
                health = building.health
                biter = Parasite(start[0] * 32, start[1] * 32, 'sporeling')
                biter.target = building
                for _ in range(60 * 15):
                    biter.update(1 / 60, game.grid)
                self.assertLess(building.health, health, (cls, start))

    def test_blocked_parasite_walks_to_reachable_cell_nearest_the_goal(self):
        # Water pocket around the goal: no full route exists.
        for x in range(28, 33):
            for y in range(18, 23):
                if max(abs(x - 30), abs(y - 20)) == 2:
                    self.game.grid.set_tile_type(x, y, TileType.WATER)
        # A long wall between them: getting closer requires a detour.
        for y in range(10, 31):
            self.game.grid.set_tile_type(24, y, TileType.WATER)
        biter = Parasite(20.5 * 32, 20.5 * 32, 'sporeling')
        self.assertTrue(biter._plan_path(
            self.game.grid, 30.5 * 32, 20.5 * 32, 10.0))
        self.assertLess(math.dist(biter.path[-1], (30.5 * 32, 20.5 * 32)), 3.5 * 32)

    def test_diagonal_turret_shot_leaves_its_own_body(self):
        turret = self.place(GunTurret(20, 20))
        turret.accept_input(ItemType.PIERCING_AMMO)
        self.assertEqual(turret.damage, 15)
        turret.turret_angle = math.radians(45)
        cx, cy = turret.get_center_world()
        target = Parasite(cx + 140, cy + 140, 'mauler')
        turret.target = target
        self.game.combat.fire_bullet(turret.try_fire())
        for _ in range(60):
            self.game.combat.update(1 / 60, [target], [turret], self.game.grid)
        self.assertEqual(target.health, target.max_health - 15)

    def test_flame_hits_along_the_stream_but_not_behind(self):
        for offset, hit in ((50, True), (100, True), (160, True), (-60, False)):
            combat = CombatSystem()
            target = Parasite(500 + offset, 500, 'guardian')
            health = target.health
            combat.fire_flame({'x': 500, 'y': 500, 'angle': 0.0,
                               'range': 192, 'aoe_radius': 64, 'damage': 15})
            combat.update(0.05, [target], [])
            self.assertEqual(target.health < health, hit, offset)

    def test_flame_pollution_does_not_depend_on_fps(self):
        totals = []
        for fps in (30, 120):
            grid = SimpleNamespace(total=0.0)
            grid.add_pollution = lambda _x, _y, amount, g=grid: setattr(
                g, 'total', g.total + amount)
            flame = SimpleNamespace(damage=1, aoe_radius=64,
                                    get_hit_point=lambda: (0, 0))
            for _ in range(fps):
                self.game.combat._do_flame_damage(flame, 1 / fps, [], None, grid)
            totals.append(grid.total)
        self.assertAlmostEqual(*totals)

    def test_turrets_are_idle_without_a_target(self):
        for turret in (GunTurret(), LaserTurret(), FlameTurret()):
            turret.ammo_buffer = 10
            turret.fuel_fluid = 10
            turret.target = Parasite(100, 100)
            turret.update(0.1)
            self.assertTrue(turret.is_working)
            turret.find_target([])
            turret.update(0.1)
            self.assertFalse(turret.is_working)


class RocketTests(AuditCase):
    def test_countdown_pollutes_and_victory_is_shown_once(self):
        silo = self.place(RocketSilo(30, 30))
        self.game.rocket_silo = silo
        silo.phase = silo.PHASE_READY
        silo.launch_rocket()
        self.game._update_rocket_silo(0.1)
        self.assertIn(silo, self.game.pollution.pollution_sources)

        silo.phase = silo.PHASE_LAUNCHED
        self.game._update_rocket_silo(0.1)
        self.assertEqual(self.game.state, GameState.VICTORY)
        self.game.state = GameState.PLAYING
        self.game._update_rocket_silo(0.1)
        self.assertEqual(self.game.state, GameState.PLAYING)
        restored = RocketSilo()
        restored.load_from_dict(silo.to_dict())
        self.assertTrue(restored.victory_shown)


class InputAndSaveTests(AuditCase):
    def test_focus_loss_releases_mouse_buttons(self):
        inp = InputManager()
        inp.mouse_left = inp.mouse_right = True
        inp.update([pygame.event.Event(pygame.WINDOWFOCUSLOST)], None)
        self.assertFalse(inp.mouse_left or inp.mouse_right)

    def test_escape_closes_chat(self):
        chat = self.game.chat
        chat.open(self.game.input)
        self.game.input.update([pygame.event.Event(
            pygame.KEYDOWN, scancode=pygame.KSCAN_ESCAPE, key=pygame.K_ESCAPE,
            mod=0)], None)
        chat.update(0.1)
        self.assertFalse(chat.is_open)

    def test_failed_write_keeps_previous_save(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch('save.save_system.SAVE_DIR', folder):
            saver = SaveSystem()
            self.assertTrue(saver.save('world.json', self.game))
            path = os.path.join(folder, 'world.json')
            with open(path, encoding='utf-8') as file:
                original = file.read()

            def broken_dump(_data, file, **_kwargs):
                file.write('{"broken":')
                raise OSError('disk full')

            with patch('save.save_system.json.dump', broken_dump), \
                    self.assertLogs('gearworks.save', 'ERROR'):
                self.assertFalse(saver.save('world.json', self.game))
            with open(path, encoding='utf-8') as file:
                self.assertEqual(file.read(), original)
            self.assertEqual(os.listdir(folder), ['world.json'])

    def test_quickload_keeps_the_worlds_own_save_file(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch('save.save_system.SAVE_DIR', folder):
            self.game.world_save_filename = 'My_World.json'
            self.game.save_game('quicksave.json')
            self.assertTrue(self.game.load_game('quicksave.json'))
            self.assertEqual(self.game.world_save_filename, 'My_World.json')
            # A renamed ordinary save keeps following its actual filename.
            os.rename(os.path.join(folder, 'quicksave.json'),
                      os.path.join(folder, 'copy.json'))
            self.assertTrue(self.game.load_game('copy.json'))
            self.assertEqual(self.game.world_save_filename, 'copy.json')
            # A tampered name cannot escape the save directory.
            with open(os.path.join(folder, 'quicksave.json'), 'w') as file:
                json.dump({'world_save_filename': '../evil.json'}, file)
            self.assertTrue(self.game.load_game('quicksave.json'))
            self.assertEqual(self.game.world_save_filename, 'quicksave.json')


class NetworkTests(AuditCase):
    def test_scanner_survives_malformed_player_count(self):
        scanner = LanScanner()
        packet = json.dumps({'type': DISCOVERY_MAGIC, 'port': 7777,
                             'players': 'many'}).encode()
        scanner._handle_packet(packet, ('10.0.0.1', 1))
        self.assertEqual(scanner.hosts[('10.0.0.1', 7777)]['players'], 0)

    def test_client_is_updated_while_inventory_or_pause_is_open(self):
        calls = []
        self.game.network_client = SimpleNamespace(
            update=calls.append, connected=True, player_id='p')
        for state in (GameState.INVENTORY, GameState.PAUSED, GameState.PLAYING):
            self.game.state = state
            self.game.update(0.01)
        self.assertEqual(len(calls), 3)

    def test_host_actions_are_broadcast(self):
        sent = []
        self.game.network_server = SimpleNamespace(
            queue_broadcast=sent.append, player_states={})
        self.game.player.inventory.add_item(ItemType.WALL, 1)
        inp = self.game.input
        inp.select_building(ItemType.WALL)
        inp.mouse_tile = (22, 20)
        inp._update_build_ghost()
        self.game._handle_build()
        self.game._sync_shot({'x': 1, 'y': 2, 'angle': 0.5}, 'pistol')
        self.game.chat.send('hello')
        self.assertEqual([decode(raw)[0] for raw in sent],
                         [MessageType.BUILD, MessageType.SHOOT, MessageType.CHAT])

    def test_real_session_chat_rejection_and_reconnect(self):
        """Host and client talk through a real localhost websocket."""
        def wait(condition, *clients):
            deadline = time.time() + 10
            while time.time() < deadline:
                for client in clients:
                    client.update(0.02)
                if condition():
                    return True
                time.sleep(0.02)
            return False

        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        host, guest = self.game, make_game()
        with patch('network.server.LanBeacon'):
            server = GameServer(host, host='127.0.0.1', port=port)
            host.network_server = server
            server.start()
        client = GameClient(guest)
        client.reconnect_delay = 0.1
        guest.network_client = client
        try:
            time.sleep(0.3)
            client.connect('127.0.0.1', port)
            self.assertTrue(wait(lambda: client._inventory_sync_received, client))

            guest.chat.send('hi')
            self.assertTrue(wait(lambda: host.chat.messages, client))
            host.chat.send('welcome')
            self.assertTrue(wait(lambda: len(guest.chat.messages) >= 2, client))
            self.assertEqual([m[1] for m in guest.chat.messages], ['hi', 'welcome'])

            # The host owns (30, 30); the client still believes it is free.
            host.grid.place_building(Wall(30, 30), 30, 30)
            guest.grid.place_building(FurnaceStone(30, 30), 30, 30)
            client.send_build(ItemType.FURNACE_STONE, 30, 30, 0)
            self.assertTrue(wait(
                lambda: isinstance(guest.grid.get_building_at(30, 30), Wall), client))
            self.assertEqual(guest.player.inventory.count_item(
                ItemType.FURNACE_STONE), 1 + Player(0, 0, 'x').inventory.count_item(
                    ItemType.FURNACE_STONE))

            # Drop the socket from the host side: the client must come back.
            first_id = client.player_id
            old = next(iter(server.clients))
            import asyncio
            asyncio.run_coroutine_threadsafe(old.close(), server._loop).result(5)
            self.assertTrue(wait(
                lambda: client.connected and client.player_id
                and client._ws is not None and old not in server.clients
                and len(server.clients) == 1, client), first_id)
        finally:
            client.disconnect()
            server.stop()


if __name__ == '__main__':
    unittest.main()
