"""Building item panels, fuel queues and dismantling regressions."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import asyncio
import unittest
from collections import Counter
from types import SimpleNamespace

import pygame

from buildings.boiler import Boiler
from buildings.drill import DrillBurner
from buildings.furnace import FurnaceStone
from buildings.rails import Rail
from buildings.storage import Storage
from buildings.turrets import GunTurret
from config import DEFAULT_SETTINGS, Direction, ItemType
from core.command_registry import _cmd_destroy
from core.game import Game, GameState
from core.input_manager import InputManager
from entities.building_inventory import (
    BuildingInventoryAdapter, building_dismantle_contents,
)
from entities.vehicles import VehicleManager
from entities.player import Player
from network.client import GameClient
from network.protocol import MessageType, decode, encode
from network.server import GameServer
from systems.combat import CombatSystem
from systems.fluid_system import FluidSystem
from systems.power_grid import PowerGrid
from systems.biters import ParasiteManager
from world.grid import Grid
from world.pollution import PollutionSystem
from world.trees import TreeManager
from ui.building_ui import BuildingUI


class MemorySettings:
    def save(self, settings):
        pass


class FakeWebSocket:
    def __init__(self):
        self.sent = []

    async def send(self, message):
        self.sent.append(message)


def make_game():
    settings = dict(DEFAULT_SETTINGS, language='ru', first_launch=False)
    game = Game(pygame.display.get_surface(), pygame.time.Clock(),
                settings, MemorySettings())
    game.grid = Grid(settings)
    game.player = Player(20 * 32 + 16, 20 * 32 + 16, 'Building tester')
    game.tree_manager = TreeManager(game.grid)
    game.pollution = PollutionSystem(game.grid)
    game.power_grid = PowerGrid(game.grid)
    game.fluid_system = FluidSystem(game.grid)
    game.combat = CombatSystem()
    game.vehicles = VehicleManager()
    game.biters = ParasiteManager(game.grid, game.pollution)
    game.state = GameState.PLAYING
    return game


class BuildingInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_furnace_waits_for_target_and_locks_active_recipe(self):
        furnace = FurnaceStone()
        self.assertTrue(furnace.accept_input(ItemType.COAL))
        furnace.update(1.0)
        self.assertEqual(furnace.fuel, 0.0)
        self.assertEqual(furnace.fuel_buffer, [ItemType.COAL])
        self.assertIsNone(furnace.current_recipe)

        self.assertTrue(furnace.accept_input(ItemType.IRON_ORE))
        furnace.smelt_time = 0.1
        furnace.update(0.01)
        self.assertEqual(furnace.current_recipe,
                         (ItemType.IRON_ORE, ItemType.IRON_PLATE))
        self.assertEqual(furnace.input_buffer, [])
        self.assertEqual(furnace.fuel_buffer, [])
        self.assertGreater(furnace.fuel, 0.0)

        adapter = BuildingInventoryAdapter(furnace)
        input_cell = next(
            cell for section in adapter.sections()
            if section['key'] == 'input'
            for cell in section['cells']
            if cell.item_type == ItemType.IRON_ORE
        )
        self.assertTrue(input_cell.locked)
        self.assertFalse(input_cell.can_take)
        self.assertEqual(adapter.take(input_cell), (None, 0))

        remaining_fuel = furnace.fuel
        furnace.input_buffer.clear()
        furnace.current_recipe = None
        furnace.update(1.0)
        self.assertAlmostEqual(furnace.fuel, remaining_fuel)

    def test_building_ui_moves_items_both_directions_between_real_buffers(self):
        game = SimpleNamespace(
            screen=pygame.Surface((800, 600)),
            player=Player(0, 0), input=InputManager(),
            settings={'language': 'en'},
        )
        game.player.inventory.clear()
        game.player.inventory.slots[0].add(ItemType.IRON_PLATE, 8)
        storage = Storage(4, 4)
        ui = BuildingUI(game)
        ui.open(storage)
        layout = ui._layout()
        ui._place_building_cells(layout)
        storage_cell_rect = ui._hit_building_cells[0][1]

        def click(position, button='left'):
            game.input.mouse_screen = position
            game.input.mouse_left_pressed = button == 'left'
            game.input.mouse_right_pressed = button == 'right'
            ui.handle_input(game.input)
            game.input.mouse_left_pressed = False
            game.input.mouse_right_pressed = False

        click(layout['player_slots'][0].center)
        self.assertEqual(game.player.cursor_stack.count, 8)
        click(storage_cell_rect.center)
        self.assertTrue(game.player.cursor_stack.is_empty())
        self.assertEqual(storage.inventory.count_item(ItemType.IRON_PLATE), 8)

        ui._place_building_cells(layout)
        storage_cell_rect = ui._hit_building_cells[0][1]
        click(storage_cell_rect.center)
        self.assertEqual(game.player.cursor_stack.item_type, ItemType.IRON_PLATE)
        self.assertEqual(game.player.cursor_stack.count, 8)
        self.assertEqual(storage.inventory.count_item(ItemType.IRON_PLATE), 0)
        click(layout['player_slots'][2].center)
        self.assertEqual(game.player.inventory.slots[2].count, 8)
        self.assertTrue(game.player.cursor_stack.is_empty())

    def test_closing_building_panel_drops_an_unplaced_cursor_stack(self):
        game = make_game()
        game.player.cursor_stack.item_type = ItemType.WOOD
        game.player.cursor_stack.count = 3
        game.building_ui.open(Storage(21, 20))

        game.building_ui.close()

        self.assertTrue(game.player.cursor_stack.is_empty())
        self.assertEqual(len(game.dropped_items.items), 1)
        self.assertEqual(game.dropped_items.items[0].item_type, ItemType.WOOD)
        self.assertEqual(game.dropped_items.items[0].count, 3)

    def test_fuel_sections_and_partial_turret_ammo_are_transferable(self):
        furnace = FurnaceStone()
        adapter = BuildingInventoryAdapter(furnace)
        fuel = next(section for section in adapter.sections()
                    if section['key'] == 'fuel')['cells']
        coal = next(cell for cell in fuel if cell.item_type == ItemType.COAL)
        wood = next(cell for cell in fuel if cell.item_type == ItemType.WOOD)
        self.assertEqual(adapter.insert(coal, ItemType.COAL, 2), 2)
        self.assertEqual(adapter.insert(wood, ItemType.WOOD, 1), 1)
        self.assertEqual(furnace.fuel_buffer,
                         [ItemType.COAL, ItemType.COAL, ItemType.WOOD])

        turret = GunTurret()
        turret.ammo_type = ItemType.AMMO_NORMAL
        turret.ammo_buffer = 4
        ammo_cell = BuildingInventoryAdapter(turret).sections()[0]['cells'][0]
        self.assertEqual(ammo_cell.count, 1)
        self.assertTrue(ammo_cell.can_take)
        self.assertEqual(
            BuildingInventoryAdapter(turret).take(ammo_cell),
            (ItemType.AMMO_NORMAL, 1),
        )
        self.assertEqual(turret.ammo_buffer, 0)

    def test_last_armor_piercing_round_keeps_its_shot_damage(self):
        turret = GunTurret()
        self.assertTrue(turret.accept_input(ItemType.AMMO_AP))
        turret.ammo_buffer = 1
        turret.target = SimpleNamespace(alive=True)

        bullet = turret.try_fire()

        self.assertEqual(bullet['damage'], 15)
        self.assertEqual(turret.ammo_buffer, 0)
        self.assertEqual(turret.damage, 10)
        self.assertIsNone(turret.ammo_type)

    def test_dismantling_keeps_furnace_exception_and_recovers_other_fuel(self):
        furnace = FurnaceStone()
        furnace.input_buffer = [ItemType.IRON_ORE]
        furnace.current_recipe = (ItemType.COPPER_ORE, ItemType.COPPER_PLATE)
        furnace.output_buffer = [ItemType.IRON_PLATE]
        furnace.fuel_buffer = [ItemType.COAL, ItemType.WOOD]
        furnace.fuel = 0.4
        furnace_contents = Counter(dict(building_dismantle_contents(furnace)))
        self.assertEqual(furnace_contents, Counter({
            ItemType.IRON_ORE: 1,
            ItemType.COPPER_ORE: 1,
            ItemType.IRON_PLATE: 1,
        }))

        drill = DrillBurner()
        drill.output_buffer = [ItemType.IRON_ORE]
        drill.fuel_buffer = [ItemType.COAL]
        drill.fuel = 0.2
        self.assertEqual(Counter(dict(building_dismantle_contents(drill))), Counter({
            ItemType.IRON_ORE: 1,
            ItemType.COAL: 2,
        }))

        boiler = Boiler()
        boiler.fuel_buffer = [ItemType.COAL]
        boiler.fuel = 1.2
        self.assertEqual(Counter(dict(building_dismantle_contents(boiler))),
                         Counter({ItemType.COAL: 3}))

    def test_manual_demolition_spills_contents_and_they_can_be_picked_up(self):
        game = make_game()
        furnace = FurnaceStone(21, 20)
        self.assertTrue(game.grid.place_building(furnace, 21, 20))
        starting_furnaces = game.player.inventory.count_item(ItemType.FURNACE_STONE)
        furnace.input_buffer = [ItemType.IRON_ORE]
        furnace.current_recipe = (ItemType.COPPER_ORE, ItemType.COPPER_PLATE)
        furnace.output_buffer = [ItemType.IRON_PLATE]
        furnace.fuel_buffer = [ItemType.COAL]
        furnace.fuel = 0.5

        game._finish_demolish(furnace)
        self.assertIsNone(game.grid.get_building_at(21, 20))
        self.assertEqual(
            game.player.inventory.count_item(ItemType.FURNACE_STONE),
            starting_furnaces + 1,
        )
        dropped = Counter()
        for item in game.dropped_items.items:
            dropped[item.item_type] += item.count
        self.assertEqual(dropped, Counter({
            ItemType.IRON_ORE: 1,
            ItemType.COPPER_ORE: 1,
            ItemType.IRON_PLATE: 1,
        }))

        pickup_x, pickup_y = game.dropped_items.items[0].x, game.dropped_items.items[0].y
        game.player.x, game.player.y = pickup_x, pickup_y
        game.dropped_items.update(0.016, game.player)
        self.assertEqual(game.dropped_items.items, [])
        self.assertEqual(game.player.inventory.count_item(ItemType.IRON_ORE), 1)
        self.assertEqual(game.player.inventory.count_item(ItemType.COPPER_ORE), 1)

    def test_console_and_legacy_network_destruction_spill_contents(self):
        game = make_game()
        storage = Storage(21, 20)
        self.assertTrue(game.grid.place_building(storage, 21, 20))
        storage.inventory.add_item(ItemType.WOOD, 6)
        game.input.mouse_tile = (21, 20)
        messages = []
        _cmd_destroy(SimpleNamespace(game=game, out=lambda *args: messages.append(args)), [])
        self.assertEqual(game.dropped_items.items[0].item_type, ItemType.WOOD)
        self.assertEqual(game.dropped_items.items[0].count, 6)

        host = make_game()
        host_storage = Storage(21, 20)
        self.assertTrue(host.grid.place_building(host_storage, 21, 20))
        host_storage.inventory.add_item(ItemType.STONE, 4)
        server = GameServer(host)
        sender, observer = FakeWebSocket(), FakeWebSocket()
        server.clients = {
            sender: {'id': 'remote-1'},
            observer: {'id': 'remote-2'},
        }
        asyncio.run(server._process_message(
            sender,
            encode(MessageType.DEMOLISH, {
                'id': 'remote-1', 'tx': 21, 'ty': 20,
            }),
        ))
        self.assertEqual(sender.sent, [])
        self.assertEqual(len(observer.sent), 1)
        msg_type, packet_data, _ = decode(observer.sent[0])
        self.assertEqual(msg_type, MessageType.DEMOLISH)
        self.assertEqual(packet_data['item'], ItemType.STORAGE)
        self.assertEqual(packet_data['drops'], [
            {'type': ItemType.STONE, 'count': 4},
        ])

        client = make_game()
        client_storage = Storage(21, 20)
        self.assertTrue(client.grid.place_building(client_storage, 21, 20))
        client_storage.inventory.add_item(ItemType.STONE, 99)
        GameClient._apply_remote_demolish(
            SimpleNamespace(game=client, player_id='remote-2'), packet_data,
        )
        self.assertIsNone(client.grid.get_building_at(21, 20))
        self.assertEqual(client.dropped_items.items[0].count, 4)
        self.assertEqual(client.player.inventory.count_item(ItemType.STORAGE), 0)

        # A legacy host only sends coordinates; recover what remains in the
        # mirrored building instead of silently deleting its inventory.
        old_host_client = make_game()
        mirrored = Storage(21, 20)
        self.assertTrue(old_host_client.grid.place_building(mirrored, 21, 20))
        mirrored.inventory.add_item(ItemType.WOOD, 3)
        GameClient._apply_remote_demolish(
            SimpleNamespace(game=old_host_client, player_id='remote-3'),
            {'tx': 21, 'ty': 20},
        )
        self.assertIsNone(old_host_client.grid.get_building_at(21, 20))
        self.assertEqual(old_host_client.dropped_items.items[0].item_type,
                         ItemType.WOOD)
        self.assertEqual(old_host_client.dropped_items.items[0].count, 3)

    def test_cooperative_demolition_applies_authoritative_building_contents(self):
        client = make_game()
        storage = Storage(21, 20)
        self.assertTrue(client.grid.place_building(storage, 21, 20))
        storage.inventory.add_item(ItemType.STONE, 99)
        client.network_client = SimpleNamespace(player_id='worker-1')

        client.apply_remote_demolition_complete({
            'kind': 'building', 'tx': 21, 'ty': 20,
            'key': 'building:21,20', 'item': ItemType.STORAGE,
            'reward_to': 'worker-1',
            'drops': [{'type': ItemType.STONE, 'count': 4}],
            'drop_position': [800.0, 640.0],
        })

        self.assertIsNone(client.grid.get_building_at(21, 20))
        self.assertEqual(client.dropped_items.items[0].item_type, ItemType.STONE)
        self.assertEqual(client.dropped_items.items[0].count, 4)
        self.assertEqual((client.dropped_items.items[0].x,
                          client.dropped_items.items[0].y), (800.0, 640.0))
        self.assertEqual(client.player.inventory.count_item(ItemType.STORAGE), 1)

    def test_world_sync_serializes_and_restores_dropped_items(self):
        host = make_game()
        host.dropped_items.drop(ItemType.IRON_PLATE, 3, 600.0, 720.0)
        host.research = SimpleNamespace(to_dict=lambda: {})
        socket = FakeWebSocket()
        server = GameServer(host)
        asyncio.run(server._send_world_sync(socket))

        self.assertEqual(len(socket.sent), 1)
        msg_type, world_data, _ = decode(socket.sent[0])
        self.assertEqual(msg_type, MessageType.WORLD_SYNC)
        self.assertEqual(world_data['dropped_items'][0]['type'],
                         ItemType.IRON_PLATE)
        self.assertEqual(world_data['dropped_items'][0]['count'], 3)

        client = make_game()
        client.dropped_items.drop(ItemType.WOOD, 1, 100.0, 100.0)
        GameClient._apply_world_sync(
            SimpleNamespace(game=client), world_data,
        )
        self.assertEqual(len(client.dropped_items.items), 1)
        self.assertEqual(client.dropped_items.items[0].item_type,
                         ItemType.IRON_PLATE)
        self.assertEqual(client.dropped_items.items[0].count, 3)

    def test_building_interaction_requires_reach_and_e_closes_the_panel(self):
        game = make_game()
        storage = Storage(21, 20)
        self.assertTrue(game.grid.place_building(storage, 21, 20))
        game.input.mouse_tile = (21, 20)
        game.input.actions['interact'] = True
        game._handle_playing_input()
        self.assertTrue(game.building_ui.visible)
        self.assertIs(game.building_ui.target_building, storage)

        game.input.actions.clear()
        game.input.actions['interact'] = True
        game._handle_playing_input()
        self.assertFalse(game.building_ui.visible)
        self.assertEqual(game.state, GameState.PLAYING)

        game.input.actions.clear()
        game.input.mouse_tile = (21, 20)
        game.input.mouse_screen = (400, 200)
        game.input.mouse_left_pressed = True
        game._handle_playing_input()
        game.input.mouse_left_pressed = False
        self.assertTrue(game.building_ui.visible)
        game.building_ui.close()

        far_storage = Storage(40, 20)
        self.assertTrue(game.grid.place_building(far_storage, 40, 20))
        game.input.actions.clear()
        game.input.actions['interact'] = True
        game.input.mouse_tile = (40, 20)
        game._handle_playing_input()
        self.assertFalse(game.building_ui.visible)

    def test_rail_is_not_accidentally_treated_as_storage(self):
        self.assertEqual(BuildingInventoryAdapter(Rail()).sections(), [])

    def test_slot_stack_limit_is_100_for_player_and_buildings(self):
        from buildings.assembler import Assembler
        from buildings.drill import DrillElectric
        from buildings.furnace import FurnaceElectric
        from buildings.lab import Lab
        from buildings.oil_buildings import ChemicalPlant
        from config import MAX_STACK_SIZE
        from entities.inventory import ItemStack, max_stack_for

        self.assertEqual(MAX_STACK_SIZE, 100)
        self.assertEqual(max_stack_for(ItemType.IRON_PLATE), 100)
        self.assertEqual(ItemStack().max_stack, 100)

        player = Player(0, 0)
        self.assertEqual(player.inventory.add_item(ItemType.IRON_PLATE, 100), 0)
        self.assertEqual(player.inventory.slots[0].count, 100)

        storage = Storage()
        self.assertEqual(storage.inventory.add_item(ItemType.IRON_PLATE, 100), 0)
        self.assertEqual(storage.inventory.slots[0].count, 100)
        self.assertEqual(
            BuildingInventoryAdapter(storage).sections()[0]['cells'][0].capacity,
            100,
        )

        furnace = FurnaceStone()
        self.assertEqual((furnace.input_max, furnace.output_max, furnace.fuel_max),
                         (100, 100, 100))
        for _ in range(100):
            self.assertTrue(furnace.accept_input(ItemType.IRON_ORE))
        self.assertFalse(furnace.accept_input(ItemType.IRON_ORE))

        efurnace = FurnaceElectric()
        self.assertEqual((efurnace.input_max, efurnace.output_max), (100, 100))

        burner = DrillBurner()
        self.assertEqual((burner.output_max, burner.fuel_max), (100, 100))

        edrill = DrillElectric()
        self.assertEqual(edrill.output_max, 100)

        boiler = Boiler()
        self.assertEqual(boiler.fuel_max, 100)

        assembler = Assembler()
        assembler.set_recipe(ItemType.IRON_GEAR)
        self.assertEqual((assembler.input_max_per_type, assembler.output_max),
                         (100, 100))
        for _ in range(100):
            self.assertTrue(assembler.accept_input(ItemType.IRON_PLATE))
        self.assertFalse(assembler.accept_input(ItemType.IRON_PLATE))
        asm_input = next(s for s in BuildingInventoryAdapter(assembler).sections()
                         if s['key'] == 'input')['cells'][0]
        self.assertEqual(asm_input.capacity, 100)

        lab = Lab()
        self.assertEqual(lab.pack_max, 100)
        for _ in range(100):
            self.assertTrue(lab.accept_input(ItemType.SCIENCE_PACK_RED))
        self.assertFalse(lab.accept_input(ItemType.SCIENCE_PACK_RED))

        chem = ChemicalPlant()
        self.assertEqual((chem.solid_max, chem.output_max), (100, 100))

        turret = GunTurret()
        self.assertEqual(turret.ammo_max, 1000)
        ammo_cell = BuildingInventoryAdapter(turret).sections()[0]['cells'][0]
        self.assertEqual(ammo_cell.capacity, 100)
        for _ in range(100):
            self.assertTrue(turret.accept_input(ItemType.AMMO_NORMAL))
        self.assertFalse(turret.accept_input(ItemType.AMMO_NORMAL))


if __name__ == '__main__':
    unittest.main()
