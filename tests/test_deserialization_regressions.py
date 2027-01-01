"""Regression tests for tolerant deserialization of saves/settings/network.

Битые значения из сейвов (ручная правка, старые версии, обрезанный файл),
файла настроек и сетевых пакетов раньше роняли загрузку посредине —
текущий мир при этом уже был очищен. Загрузчики теперь заменяют мусор
дефолтами поточечно, а структурно неверный сейв отклоняется до мутации.
"""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')

import asyncio
import json
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import msgpack
import pygame

from buildings.conveyor import Conveyor, ConveyorItem
from buildings.furnace import FurnaceStone
from config import (
    DEFAULT_SETTINGS, MAX_STACK_SIZE, PLAYER_HEALTH, Direction, ItemType,
    calculate_ui_scale, ui_scale_multiplier,
)
from core.game import Game, GameState
from entities.inventory import Inventory, ItemStack
from entities.player import Player
from entities.vehicles import VehicleManager
from network.protocol import decode, encode, MessageType
from network.server import GameServer
from save.save_system import SaveSystem
from save.settings import SettingsManager
from systems.biters import ParasiteManager
from systems.combat import CombatSystem
from systems.crafting import CraftingSystem
from systems.fluid_system import FluidSystem
from systems.power_grid import PowerGrid, SmallPowerPole
from systems.research import ResearchSystem
from utils import safe_float, safe_int
from world.grid import Grid
from world.pollution import PollutionSystem
from world.trees import Tree, TreeManager, TreeState


class SafeNumberTests(unittest.TestCase):
    def test_safe_int_rejects_garbage_and_non_finite(self):
        self.assertEqual(safe_int('junk', 7), 7)
        self.assertEqual(safe_int(None, 7), 7)
        self.assertEqual(safe_int(True, 7), 7)
        self.assertEqual(safe_int(float('nan'), 7), 7)
        self.assertEqual(safe_int(float('inf'), 7), 7)
        self.assertEqual(safe_int([1], 7), 7)
        self.assertEqual(safe_int('bad-default', 'also-bad'), 0)

    def test_safe_int_accepts_numbers_and_numeric_strings(self):
        self.assertEqual(safe_int(5, 0), 5)
        self.assertEqual(safe_int(-3, 0), -3)
        self.assertEqual(safe_int(2.9, 0), 2)
        self.assertEqual(safe_int('42', 0), 42)
        self.assertEqual(safe_int(-2.5, 9), -2)

    def test_safe_float_rejects_garbage_and_non_finite(self):
        self.assertEqual(safe_float('junk', 1.5), 1.5)
        self.assertEqual(safe_float(False, 1.5), 1.5)
        self.assertEqual(safe_float(float('nan'), 1.5), 1.5)
        self.assertEqual(safe_float(float('-inf'), 1.5), 1.5)
        self.assertEqual(safe_float(3, 1.5), 3.0)


class InventoryDeserializationTests(unittest.TestCase):
    def test_from_dict_tolerates_non_dict_slots(self):
        for junk in ('junk', 5, ['wood'], 2.5):
            self.assertTrue(ItemStack.from_dict(junk).is_empty(), junk)
        self.assertTrue(ItemStack.from_dict(None).is_empty())

    def test_from_dict_validates_type_and_count(self):
        self.assertTrue(ItemStack.from_dict(
            {'type': 123, 'count': 3}).is_empty())
        self.assertTrue(ItemStack.from_dict(
            {'type': '', 'count': 3}).is_empty())
        self.assertTrue(ItemStack.from_dict(
            {'type': ItemType.WOOD, 'count': True}).is_empty())
        self.assertTrue(ItemStack.from_dict(
            {'type': ItemType.WOOD, 'count': 'many'}).is_empty())
        self.assertTrue(ItemStack.from_dict(
            {'type': ItemType.WOOD, 'count': -5}).is_empty())
        self.assertTrue(ItemStack.from_dict(
            {'type': ItemType.WOOD, 'count': float('nan')}).is_empty())

    def test_from_dict_clamps_count_to_stack_size(self):
        stack = ItemStack.from_dict(
            {'type': ItemType.WOOD, 'count': 10 ** 9})
        self.assertEqual(stack.count, MAX_STACK_SIZE)
        # Строковое число и дробное — терпимо (ручная правка сейва).
        self.assertEqual(ItemStack.from_dict(
            {'type': ItemType.WOOD, 'count': '5'}).count, 5)
        self.assertEqual(ItemStack.from_dict(
            {'type': ItemType.WOOD, 'count': 2.7}).count, 2)
        # Неизвестный тип предмета сохраняем как есть (совместимость
        # с более новыми сейвами), но только если это строка.
        stack = ItemStack.from_dict({'type': 'future_item', 'count': 3})
        self.assertEqual(stack.to_dict(), {'type': 'future_item', 'count': 3})

    def test_load_from_dict_skips_bad_slots_and_keeps_good_ones(self):
        inv = Inventory(4)
        inv.add_item(ItemType.IRON_PLATE, 12)
        inv.load_from_dict([
            'junk',
            {'type': ItemType.COAL, 'count': 'many'},
            {'type': ItemType.WOOD, 'count': 7},
            {'type': ItemType.STONE, 'count': 10 ** 6},
        ])
        self.assertEqual(inv.slots[2].to_dict(),
                         {'type': ItemType.WOOD, 'count': 7})
        self.assertEqual(inv.slots[3].count, MAX_STACK_SIZE)
        self.assertTrue(inv.slots[0].is_empty())
        self.assertTrue(inv.slots[1].is_empty())

    def test_load_from_dict_non_list_clears_without_crashing(self):
        inv = Inventory(2)
        inv.add_item(ItemType.WOOD, 5)
        inv.load_from_dict({'not': 'a list'})
        self.assertTrue(inv.is_empty())


class BuildingDeserializationTests(unittest.TestCase):
    def test_base_load_sanitizes_rotation_health_and_position(self):
        conveyor = Conveyor(1, 2, Direction.SOUTH)
        conveyor.load_from_dict({
            'tx': 'bad', 'ty': 3.9, 'rotation': 99,
            'health': float('inf'), 'is_working': 'yes',
        })
        self.assertEqual(conveyor.tx, 1)
        self.assertEqual(conveyor.ty, 3)
        self.assertEqual(conveyor.rotation, Direction.NORTH)
        self.assertEqual(conveyor.health, conveyor.max_health)
        self.assertTrue(conveyor.alive)

    def test_base_load_clamps_negative_health(self):
        conveyor = Conveyor(0, 0)
        conveyor.load_from_dict({'health': -10})
        self.assertEqual(conveyor.health, 0.0)
        self.assertFalse(conveyor.alive)

    def test_base_load_tolerates_non_dict(self):
        conveyor = Conveyor(4, 5)
        conveyor.load_from_dict('junk')
        self.assertEqual((conveyor.tx, conveyor.ty), (4, 5))

    def test_furnace_stone_load_tolerates_bad_fuel(self):
        furnace = FurnaceStone(0, 0)
        furnace.load_from_dict({'fuel': 'bad', 'health': 'bad'})
        self.assertEqual(furnace.fuel, 0.0)
        self.assertIsNone(furnace.burning_fuel_type)

    def test_conveyor_items_skip_bad_entries(self):
        conveyor = Conveyor(0, 0)
        conveyor.load_from_dict({'items': [
            'junk',
            {'type': ItemType.WOOD, 'progress': 'bad'},
            {'progress': 0.5},
            {'type': ItemType.COAL, 'progress': 0.25},
        ]})
        self.assertEqual(
            [(item.item_type, item.progress) for item in conveyor.items],
            [(ItemType.WOOD, 0.0), (ItemType.COAL, 0.25)])
        self.assertIsNone(ConveyorItem.from_dict('junk'))
        self.assertIsNone(ConveyorItem.from_dict({'progress': 1}))


class PlayerAndVehicleTests(unittest.TestCase):
    def test_player_load_sanitizes_garbage_scalars(self):
        player = Player(10, 20, 'Tester')
        player.load_from_dict({
            'x': 'a', 'y': None, 'health': float('inf'),
            'nickname': 123, 'weapon': 42,
            'inventory': ['junk', {'type': ItemType.WOOD, 'count': 'many'}],
            'cursor_stack': 'junk',
        })
        self.assertEqual((player.x, player.y), (10.0, 20.0))
        self.assertEqual(player.health, PLAYER_HEALTH)
        self.assertEqual(player.nickname, 'Engineer')
        self.assertIsNone(player.weapon)
        self.assertTrue(player.cursor_stack.is_empty())
        self.assertTrue(player.inventory.is_empty())

    def test_player_load_tolerates_non_dict(self):
        player = Player(3, 4)
        player.load_from_dict('junk')
        self.assertEqual((player.x, player.y), (3, 4))

    def test_vehicle_manager_skips_bad_entries(self):
        manager = VehicleManager()
        manager.load_from_dict([
            'junk',
            {'type': 'nope', 'x': 1, 'y': 2},
            {'type': ItemType.CAR, 'x': 'bad', 'y': None,
             'health': 'bad', 'inventory': ['junk']},
        ])
        self.assertEqual(len(manager.vehicles), 1)
        vehicle = manager.vehicles[0]
        self.assertEqual((vehicle.x, vehicle.y), (0.0, 0.0))
        self.assertEqual(vehicle.health, vehicle.max_health)
        manager.load_from_dict(None)
        self.assertEqual(manager.vehicles, [])


class WorldDeserializationTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((64, 64))

    def test_tree_from_dict_sanitizes_state_and_numbers(self):
        tree = Tree.from_dict({'wx': 'a', 'wy': 10, 'radius': 'big',
                               'state': 99, 'health': 'bad'})
        self.assertEqual(tree.wx, 0.0)
        self.assertEqual(tree.radius, 12)
        self.assertEqual(tree.state, TreeState.HEALTHY)
        self.assertEqual(tree.health, 50.0)
        fresh = Tree.from_dict('junk')
        self.assertEqual(fresh.state, TreeState.HEALTHY)

    def test_tree_manager_skips_non_dict_entries(self):
        grid = Grid({})
        manager = TreeManager(grid)
        manager.load_from_dict(['junk', {'wx': 32, 'wy': 32}, None])
        self.assertEqual(len(manager.trees), 1)
        manager.load_from_dict('junk')
        self.assertEqual(manager.trees, [])

    def test_grid_load_tolerates_garbage_root_and_chunks(self):
        grid = Grid({})
        grid.load_from_dict('junk')
        grid.load_from_dict({'chunks': []})
        grid.load_from_dict({'chunks': {'bad-key': {'tiles': []},
                                        '5,6': 'junk'}})
        self.assertEqual(grid.chunks, {})

    def test_pollution_load_tolerates_garbage(self):
        system = PollutionSystem(Grid({}))
        system.load_from_dict('junk')
        self.assertEqual(system.evolution, 0.0)
        system.load_from_dict({'evolution': 'bad', 'game_time': -5,
                               'total_pollution': float('inf')})
        self.assertEqual(
            (system.evolution, system.game_time, system.total_pollution),
            (0.0, 0.0, 0.0))
        system.load_from_dict({'evolution': 2.5})
        self.assertEqual(system.evolution, 1.0)

    def test_power_grid_load_connections_skips_garbage(self):
        grid = Grid({})
        pole_a = SmallPowerPole(1, 1)
        pole_b = SmallPowerPole(2, 1)
        grid.place_building(pole_a, 1, 1)
        grid.place_building(pole_b, 2, 1)
        power = PowerGrid(grid)
        power.poles = [pole_a, pole_b]
        power.load_connections({'connections': [
            'junk', {'from': 'bad'}, {'from': [1, 1]},
            {'from': [1, 1], 'to': [2, 1]},
            {'from': ['x', 1], 'to': [2, 1]},
        ]})
        self.assertIn(pole_b, pole_a.connections)
        power.load_connections('junk')
        power.load_connections(None)


class ResearchDeserializationTests(unittest.TestCase):
    def test_load_tolerates_garbage(self):
        research = ResearchSystem()
        research.load_from_dict('junk')
        research.load_from_dict({
            'states': {'automation': 'junk', 'logistics_1': {
                'progress': 'bad', 'packs': ['nope']}},
            'unlocked': 'automation',
            'total_packs': [1, 2],
            'current': 'no_such_tech',
        })
        # Строка в unlocked раньше превращалась в буквы 'a', 'u', 't', ...
        self.assertNotIn('a', research.unlocked_items)
        self.assertIn(ItemType.CONVEYOR, research.unlocked_items)
        self.assertEqual(research.total_packs_consumed, {})
        self.assertIsNone(research.current_research)
        self.assertEqual(
            research.research_state['logistics_1']['progress'], 0.0)


class ColonyDeserializationTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((64, 64))

    def test_colony_from_bad_data_loads_with_defaults(self):
        grid = Grid({})
        manager = ParasiteManager(grid, PollutionSystem(grid))
        manager.load_from_dict({
            'colonies': ['junk', {'tx': 'a', 'level': 'bad',
                                  'growth': float('inf'),
                                  'territory': ['junk', [1, 'x']]}],
            'parasites': [{'id': 'p1', 'x': 'bad', 'hp': 'bad'}],
            'structures': [{'id': 's1', 'tx': 'bad', 'health': 'bad'}],
            'larvae': [{'id': 'l1', 'tx': 'bad', 'health': 'bad'}],
            'reclaiming': [{'pending': [['a', 1], [2, 3]],
                            'schedule_version': 'bad',
                            'cursor': 'bad'}],
        })
        self.assertEqual(len(manager.nests), 1)
        colony = manager.nests[0]
        self.assertEqual((colony.tx, colony.ty, colony.level), (0, 0, 1))
        self.assertEqual(colony.growth, 0.0)


class SettingsTests(unittest.TestCase):
    def test_load_sanitizes_bad_dimensions_and_fps(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'settings.json'
            path.write_text(json.dumps({
                'screen_width': 'wide', 'screen_height': -5,
                'target_fps': 'fast', 'nickname': 'Tester',
            }), encoding='utf-8')
            manager = SettingsManager(path)
            with patch('save.settings.detect_screen_resolution',
                       return_value=(1280, 720)):
                settings = manager.load()
            self.assertEqual(settings['screen_width'], 1280)
            self.assertEqual(settings['screen_height'], 720)
            self.assertEqual(settings['target_fps'], 60)
            self.assertEqual(settings['nickname'], 'Tester')

    def test_load_keeps_valid_dimensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'settings.json'
            path.write_text(json.dumps({
                'screen_width': 800, 'screen_height': 600,
                'target_fps': 144,
            }), encoding='utf-8')
            manager = SettingsManager(path)
            with patch('save.settings.detect_screen_resolution',
                       return_value=(1280, 720)):
                settings = manager.load()
            self.assertEqual((settings['screen_width'],
                              settings['screen_height']), (800, 600))
            self.assertEqual(settings['target_fps'], 144)

    def test_ui_scale_helpers_tolerate_garbage(self):
        self.assertEqual(calculate_ui_scale('wide', None), 1.0)
        self.assertEqual(calculate_ui_scale(0, float('inf')), 1.0)
        self.assertEqual(calculate_ui_scale(1920, 1080), 1.0)
        self.assertEqual(ui_scale_multiplier('big'), 1.0)
        self.assertEqual(ui_scale_multiplier(float('nan')), 1.0)
        self.assertEqual(ui_scale_multiplier(None), 1.0)

    def test_failed_save_keeps_previous_settings_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'settings.json'
            manager = SettingsManager(path)
            manager.save({'nickname': 'First'})
            original = path.read_text(encoding='utf-8')

            def broken_dump(_data, file, **_kwargs):
                file.write('{"nickname": "part')
                raise OSError('disk full')

            with patch('save.settings.json.dump', broken_dump):
                manager.save({'nickname': 'Second'})
            self.assertEqual(path.read_text(encoding='utf-8'), original)
            self.assertEqual([p.name for p in Path(tmp).iterdir()],
                             ['settings.json'])


class FakeWebSocket:
    def __init__(self):
        self.sent = []

    async def send(self, message):
        self.sent.append(message)


class ProtocolTests(unittest.TestCase):
    def test_decode_rejects_malformed_structures(self):
        bad_payloads = [
            msgpack.packb([1, 2]),
            msgpack.packb({'d': {}}),
            msgpack.packb({'t': 1}),
            msgpack.packb({'t': 'x', 'd': {}}),
            msgpack.packb({'t': True, 'd': {}}),
            msgpack.packb({'t': 1, 'd': []}),
            msgpack.packb('just a string'),
        ]
        for raw in bad_payloads:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    decode(raw)

    def test_decode_round_trip_still_works(self):
        raw = encode(MessageType.PING, {'t': 123.5})
        msg_type, data, _ts = decode(raw)
        self.assertEqual(msg_type, MessageType.PING)
        self.assertEqual(data, {'t': 123.5})

    def test_server_drops_malformed_packet_without_disconnecting(self):
        game = SimpleNamespace(multiplayer_inventories={})
        server = GameServer(game)
        websocket = FakeWebSocket()
        server.clients[websocket] = {'id': 'session', 'nickname': 'Tester'}
        # Раньше это исключение улетало в обработчик подключения и
        # закрывало сессию клиента.
        asyncio.run(server._process_message(websocket, b'not msgpack!!'))
        asyncio.run(server._process_message(
            websocket, msgpack.packb({'no': 'type'})))
        self.assertIn(websocket, server.clients)
        # А валидное сообщение после мусора обрабатывается как раньше.
        asyncio.run(server._process_message(websocket, encode(
            MessageType.HANDSHAKE,
            {'nickname': 'Tester', 'profile_id': 'profile-1'})))
        self.assertEqual(server.clients[websocket]['profile_id'],
                         'profile-1')
        self.assertTrue(websocket.sent)


def make_game():
    settings = dict(DEFAULT_SETTINGS, language='en', first_launch=False)
    saver = SimpleNamespace(save=lambda _settings: None)
    game = Game(pygame.display.get_surface(), pygame.time.Clock(),
                settings, saver)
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


class SaveSystemValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    def setUp(self):
        self.game = make_game()
        self.saver = SaveSystem()

    def _write_save(self, folder, payload):
        path = Path(folder) / 'world.json'
        path.write_text(json.dumps(payload), encoding='utf-8')
        return path

    def test_structurally_invalid_save_leaves_current_world_untouched(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch('save.save_system.SAVE_DIR', folder):
            self.assertTrue(self.saver.save('world.json', self.game))
            original_grid = self.game.grid
            original_player = self.game.player

            with open(Path(folder) / 'world.json', encoding='utf-8') as file:
                data = json.load(file)
            data['trees'] = 'junk'
            self._write_save(folder, data)

            self.assertFalse(self.saver.load('world.json', self.game))
            self.assertIs(self.game.grid, original_grid)
            self.assertIs(self.game.player, original_player)

    def test_non_object_save_is_rejected_without_touching_game(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch('save.save_system.SAVE_DIR', folder):
            self._write_save(folder, [1, 2, 3])
            original_grid = self.game.grid
            self.assertFalse(self.saver.load('world.json', self.game))
            self.assertIs(self.game.grid, original_grid)

    def test_save_with_bad_inner_values_loads_with_defaults(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch('save.save_system.SAVE_DIR', folder):
            conveyor = Conveyor(30, 30, Direction.EAST)
            self.assertTrue(
                self.game.grid.place_building(conveyor, 30, 30))
            self.game.player.inventory.add_item(ItemType.WOOD, 7)
            self.assertTrue(self.saver.save('world.json', self.game))

            with open(Path(folder) / 'world.json', encoding='utf-8') as file:
                data = json.load(file)
            data['player']['health'] = 'bad'
            data['player']['x'] = 'bad'
            for slot in data['player']['inventory']:
                if slot and slot.get('type') == ItemType.WOOD:
                    slot['count'] = 'many'
            data['buildings'][0]['health'] = float('inf')
            data['buildings'][0]['rotation'] = 99
            data['combat_stats'] = {'total_kills': 'bad',
                                    'buildings_lost': None}
            self._write_save(folder, data)

            self.assertTrue(self.saver.load('world.json', self.game))
            self.assertEqual(self.game.player.health, PLAYER_HEALTH)
            self.assertTrue(math.isfinite(self.game.player.x))
            self.assertEqual(
                self.game.player.inventory.count_item(ItemType.WOOD), 0)
            loaded = self.game.grid.all_buildings
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].rotation, Direction.NORTH)
            self.assertEqual(loaded[0].health, loaded[0].max_health)
            self.assertEqual(self.game.combat.total_kills, 0)


if __name__ == '__main__':
    unittest.main()
