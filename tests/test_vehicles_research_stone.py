"""Regression tests: drivable vehicles, research menu, stone ore, walls."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')

import asyncio
import json
import math
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import pygame

from buildings.drill import DrillBurner
from buildings.lab import Lab
from buildings.walls import Wall
from config import RESEARCH_TREE, Direction, ItemType, TileType
from core.command_registry import _cmd_tank
from core.game import GameState
from core.translations import (RESEARCH_NAMES_EN, TRANSLATIONS, research_name,
                               set_language)
from entities.dropped_items import DroppedItemManager
from entities.vehicles import Car, Tank
from network.client import GameClient
from network.protocol import MessageType, decode
from network.server import GameServer
from save.save_system import SaveSystem
from systems.combat import CombatSystem
from systems.power_grid import PowerGrid
from test_audit_regressions import AuditCase, make_game
from world.grid import Grid
from world.world_gen import WorldGenerator

TILE = 32


class PlayCase(AuditCase):
    def setUp(self):
        super().setUp()
        set_language('en')

    def aim(self, wx, wy):
        inp = self.game.input
        inp.mouse_world = (wx, wy)
        inp.mouse_tile = (int(wx // TILE), int(wy // TILE))
        inp.build_ghost_tx, inp.build_ghost_ty = inp.mouse_tile

    def frame(self, dt=1 / 60, actions=(), held=(), keys=(), **mouse):
        """One frame with exactly this input."""
        game, inp = self.game, self.game.input
        inp.actions = {name: True for name in actions}
        inp.held_actions = set(held)
        inp.keys = {name: name in keys
                    for name in ('up', 'down', 'left', 'right')}
        inp.mouse_screen = (400, 200)
        for name in ('mouse_left', 'mouse_left_pressed',
                     'mouse_right', 'mouse_right_pressed'):
            setattr(inp, name, mouse.get(name, False))
        game._handle_playing_input()
        game.update(dt)

    def add(self, vehicle):
        self.game.vehicles.add_vehicle(vehicle)
        return vehicle

    def drive(self, vehicle_class=Tank, **supplies):
        player = self.game.player
        vehicle = self.add(vehicle_class(player.x + 60, player.y))
        for item, count in supplies.items():
            player.inventory.add_item(getattr(ItemType, item), count)
        self.frame(actions=['interact'])
        self.assertIs(player.in_vehicle, vehicle)
        return vehicle


class VehicleTests(PlayCase):
    def test_crafted_vehicles_are_placed_from_the_hotbar(self):
        game, player = self.game, self.game.player
        for item, offset in ((ItemType.CAR, 4), (ItemType.TANK, -6)):
            player.inventory.clear()
            player.inventory.add_item(item, 1)
            player.selected_hotbar_slot = -1
            game._handle_hotbar(0)
            self.assertEqual(game.input.build_item, item)
            game.input.build_rotation = Direction.SOUTH
            self.aim(player.x + offset * TILE, player.y)
            before = len(game.vehicles.vehicles)
            self.frame(mouse_left=True, mouse_left_pressed=True)
            self.assertEqual(len(game.vehicles.vehicles), before + 1)
            vehicle = game.vehicles.vehicles[-1]
            self.assertEqual(vehicle.item_type, item)
            self.assertAlmostEqual(vehicle.angle, math.pi / 2)
            self.assertEqual(player.inventory.count_item(item), 0)
            self.assertIsNone(game.input.build_item)

    def test_vehicle_is_not_placed_on_a_building(self):
        game, player = self.game, self.game.player
        self.place(Wall(25, 20))
        player.inventory.clear()
        player.inventory.add_item(ItemType.CAR, 1)
        game._handle_hotbar(0)
        self.aim(24 * TILE + 5, 20 * TILE + 5)
        self.frame(mouse_left=True, mouse_left_pressed=True)
        self.assertEqual(game.vehicles.vehicles, [])
        self.assertEqual(player.inventory.count_item(ItemType.CAR), 1)

    def test_tank_burns_coal_from_the_drivers_inventory(self):
        self.game.player.inventory.clear()
        tank = self.drive(COAL=5)
        x = tank.x
        for _ in range(60):
            self.frame(keys=['up'])
        self.assertGreater(tank.x, x + 40)
        self.assertLess(self.game.player.inventory.count_item(ItemType.COAL), 5)

    def test_empty_tank_explains_why_it_does_not_move_or_shoot(self):
        game = self.game
        game.player.inventory.clear()
        tank = self.drive()
        self.assertIn('fuel', game.notice_text.lower())
        self.aim(tank.x + 300, tank.y)
        self.frame(mouse_left=True, mouse_left_pressed=True)
        self.assertIn('shells', game.notice_text)
        self.frame(actions=['shoot'])
        self.assertIn('ammo', game.notice_text.lower())
        self.assertEqual(len(game.combat.bullet_pool.get_active()), 0)

    def test_tank_fires_cannon_and_machine_gun(self):
        game = self.game
        game.player.inventory.clear()
        tank = self.drive(TANK_SHELL=2, AMMO_NORMAL=20)
        self.aim(tank.x + 300, tank.y)
        # A buildable item in the hotbar must not swallow the click.
        slot = game.player.inventory.slots[5]
        slot.item_type, slot.count = ItemType.WALL, 5
        game._handle_hotbar(5)
        self.frame(mouse_left=True, mouse_left_pressed=True)
        shells = [b for b in game.combat.bullet_pool.get_active()
                  if b.explosive]
        self.assertEqual(len(shells), 1)
        self.assertEqual(game.player.inventory.count_item(ItemType.TANK_SHELL), 1)
        for _ in range(30):
            self.frame(held=['shoot'])
        self.assertLess(
            game.player.inventory.count_item(ItemType.AMMO_NORMAL), 18)

    def test_console_tank_is_ready_to_drive_and_shoot(self):
        messages = []
        _cmd_tank(SimpleNamespace(
            game=self.game,
            out=lambda key, *_args, **kw: messages.append(kw)), [])
        tank = self.game.vehicles.vehicles[0]
        self.assertEqual(tank.fuel, tank.fuel_max)
        self.assertGreater(tank.count_supply(ItemType.TANK_SHELL), 0)
        self.assertGreater(tank.count_supply(ItemType.AMMO_NORMAL), 0)
        self.assertNotEqual(messages[0]['name'], ItemType.TANK)

    def test_driver_gets_out_onto_free_ground(self):
        game = self.game
        tank = self.drive()
        for ty in range(16, 26):
            for tx in range(int(tank.x // TILE) + 1, 30):
                game.grid.get_tile(tx, ty).tile_type = TileType.WATER
        self.frame(actions=['interact'])
        player = game.player
        self.assertIsNone(player.in_vehicle)
        self.assertFalse(
            game._body_is_blocked(player.x, player.y, player.radius))

    def test_holding_right_click_picks_the_vehicle_up_with_its_trunk(self):
        game, player = self.game, self.game.player
        player.inventory.clear()
        car = self.add(Car(player.x + 70, player.y))
        car.inventory.add_item(ItemType.AMMO_NORMAL, 7)
        car.add_fuel(11)
        self.aim(car.x, car.y)
        for _ in range(30):
            self.frame(mouse_right=True)
        self.assertGreater(car.pickup_progress, 0.4)
        self.frame()
        self.assertEqual(car.pickup_progress, 0)
        for _ in range(70):
            self.frame(mouse_right=True)
        self.assertEqual(game.vehicles.vehicles, [])
        for item, count in ((ItemType.CAR, 1), (ItemType.AMMO_NORMAL, 7),
                            (ItemType.COAL, 2)):
            self.assertEqual(player.inventory.count_item(item), count)

    def test_vehicle_takes_the_hit_instead_of_its_driver(self):
        tank = self.drive()
        health = self.game.player.health
        self.game.player.take_damage(10)
        self.assertEqual(self.game.player.health, health)
        self.assertEqual(tank.health, tank.max_health - 10)
        self.game.player.take_damage(tank.max_health)
        self.frame()
        self.assertIsNone(self.game.player.in_vehicle)
        self.assertEqual(self.game.vehicles.vehicles, [])

    def test_vehicle_survives_a_save_and_the_hud_renders(self):
        tank = self.drive(COAL=1)
        self.game.hud.render(self.game.screen)
        restored = type(self.game.vehicles)()
        restored.load_from_dict(self.game.vehicles.to_dict())
        self.assertEqual(restored.vehicles[0].vid, tank.vid)

    def test_players_see_each_others_vehicles(self):
        host, guest = self.game, make_game()
        server = GameServer(host)
        client = GameClient(guest)
        client.player_id = 'guest'

        async def broadcast(message, exclude=None):
            pass
        server._broadcast = broadcast

        car = Car(900, 700)
        guest.vehicles.add_vehicle(car)
        guest.network_client = client
        guest._enter_vehicle(car)
        car.x = 960
        guest._sync_vehicle(car)
        for message in client._send_queue:
            kind, data, _ = decode(message)
            self.assertEqual(kind, MessageType.VEHICLE_STATE)
            self.assertTrue(server._apply_vehicle_state('guest', data))
        copy = host.vehicles.find(car.vid)
        self.assertEqual(copy.remote_driver, 'guest')
        self.assertIsNone(host.vehicles.get_reachable(copy.x, copy.y, 40))
        for _ in range(60):
            copy.update(1 / 30, {}, host.grid)
        self.assertAlmostEqual(copy.x, 960, delta=1)
        self.assertEqual(server._vehicle_snapshot()[0]['driver'], 'guest')

        host.vehicles.release_driver('guest')
        self.assertFalse(copy.occupied)
        with self.assertLogs('gearworks.network.server', 'WARNING'):
            self.assertFalse(
                server._apply_vehicle_state('guest', {'vehicle': 1}))
        server._apply_vehicle_state(
            'guest', {'vehicle': {'vid': car.vid}, 'gone': True})
        self.assertEqual(host.vehicles.vehicles, [])

    def test_remote_tank_shell_keeps_its_damage(self):
        GameServer(self.game)._apply_shoot(
            {'x': 0, 'y': 0, 'a': 0, 'w': 'tank_cannon'})
        shell = self.game.combat.bullet_pool.get_active()[0]
        self.assertTrue(shell.explosive)
        self.assertGreater(shell.damage, 8)


class ResearchMenuTests(PlayCase):
    def click(self, ui, rect):
        inp = self.game.input
        inp.mouse_screen = rect.center
        inp.mouse_left_pressed = True
        ui.handle_input(inp, self.game.player)
        inp.mouse_left_pressed = False

    def test_research_is_chosen_from_the_inventory(self):
        game, ui = self.game, self.game.inventory_ui
        game.state = GameState.INVENTORY
        self.click(ui, ui._layout()['research'])
        panel = ui.research
        self.assertTrue(panel.visible)
        ui.render(game.screen, game.player)
        rows = dict(panel._row_rects(panel._layout()['list']))
        self.click(ui, rows['military_1'])
        self.click(ui, panel._layout()['action'])
        self.assertEqual(game.research.current_research, 'military_1')

        # Pausing keeps the packs already spent.
        game.research.consume_pack(ItemType.SCIENCE_PACK_RED)
        self.click(ui, panel._layout()['action'])
        self.assertIsNone(game.research.current_research)
        self.assertGreater(game.research.get_progress_for('military_1'), 0)

        # A locked technology cannot be started.
        panel.selected = 'rocket_silo_tech'
        self.click(ui, panel._layout()['action'])
        self.assertIsNone(game.research.current_research)

        # Escape leaves the panel first, then the inventory.
        with patch.object(game.input, 'update'):
            game.input.actions = {'escape': True}
            game.handle_events([])
        self.assertFalse(panel.visible)
        self.assertEqual(game.state, GameState.INVENTORY)

    def test_powered_lab_finishes_the_chosen_research(self):
        game = self.game
        lab = self.place(Lab(24, 20))
        needed = RESEARCH_TREE['automation']['cost'][ItemType.SCIENCE_PACK_RED]
        for _ in range(needed):
            self.assertTrue(lab.accept_input(ItemType.SCIENCE_PACK_RED))
        self.assertTrue(game.choose_research('automation'))
        with patch.object(PowerGrid, 'update', lambda *_args: None):
            for _ in range(60 * 60 * 5):
                lab.power_satisfaction = 1.0
                lab.is_powered = True
                self.frame(dt=1 / 10)
                if game.research.current_research is None:
                    break
        self.assertIn('automation', game.research.get_completed_research())
        self.assertIn('Automation', game.notice_text)

    def test_button_does_not_overlap_other_controls(self):
        ui = self.game.inventory_ui
        original = self.game.screen
        try:
            for size in ((640, 360), (800, 600), (1280, 720), (1920, 1080)):
                self.game.screen = pygame.Surface(size)
                layout = ui._layout()
                button = layout['research']
                with self.subTest(size=size):
                    self.assertTrue(layout['right'].contains(button))
                    self.assertFalse(button.colliderect(layout['filter']))
                    self.assertFalse(button.colliderect(layout['list']))
                    ui.research.open()
                    for key in RESEARCH_TREE:
                        ui.research.selected = key
                        ui.research.render(self.game.screen)
                    ui.research.close()
        finally:
            self.game.screen = original

    def test_every_technology_has_an_english_name(self):
        self.assertEqual(set(RESEARCH_NAMES_EN), set(RESEARCH_TREE))
        self.assertEqual(set(TRANSLATIONS['en']), set(TRANSLATIONS['ru']))
        set_language('ru')
        try:
            self.assertEqual(research_name('automation'),
                             RESEARCH_TREE['automation']['name'])
        finally:
            set_language('en')

    def test_guest_choice_reaches_the_host_and_progress_comes_back(self):
        host, guest = self.game, make_game()
        client = GameClient(guest)
        client.player_id = 'guest'
        guest.network_client = client
        self.assertTrue(guest.choose_research('automation'))
        kind, data, _ = decode(client._send_queue[-1])
        server = GameServer(host)
        self.assertEqual(kind, MessageType.RESEARCH_SELECT)
        asyncio.run(server._process_message(
            object(), client._send_queue[-1]))
        self.assertEqual(host.research.current_research, 'automation')

        needed = RESEARCH_TREE['automation']['cost'][ItemType.SCIENCE_PACK_RED]
        for _ in range(needed):
            host.research.consume_pack(ItemType.SCIENCE_PACK_RED)
        client._apply_research_sync(host.research.to_dict())
        self.assertIn('automation', guest.research.get_completed_research())
        self.assertIn('Automation', guest.notice_text)


class StoneAndWallTests(PlayCase):
    def test_worlds_get_stone_near_the_start_and_keep_everything_else(self):
        grid = Grid(self.game.settings)
        info = WorldGenerator(42).generate(grid)
        spawn = info['spawn_tx'], info['spawn_ty']
        stone = [
            (tx, ty)
            for ty in range(spawn[1] - 40, spawn[1] + 41)
            for tx in range(spawn[0] - 40, spawn[0] + 41)
            if grid.get_tile(tx, ty).tile_type == TileType.STONE
        ]
        self.assertGreater(len(stone), 20)
        self.assertNotIn(spawn, stone)

    def test_save_made_before_stone_existed_receives_it_on_load(self):
        game = self.game
        game.power_grid.rebuild_networks()
        game.dropped_items = DroppedItemManager()
        wall = self.place(Wall(34, 10))
        with tempfile.TemporaryDirectory() as folder, \
                patch('save.save_system.SAVE_DIR', folder):
            saver = SaveSystem()
            self.assertTrue(saver.save('old.json', game))
            path = os.path.join(folder, 'old.json')
            with open(path, encoding='utf-8') as file:
                data = json.load(file)
            data['version'] = 4
            with open(path, 'w', encoding='utf-8') as file:
                json.dump(data, file)
            self.assertTrue(saver.load('old.json', game))
        found = {
            (tx, ty) for ty in range(0, 24) for tx in range(24, 44)
            if game.grid.get_tile(tx, ty).tile_type == TileType.STONE
        }
        self.assertTrue(found)
        self.assertNotIn((wall.tx, wall.ty), found)

    def test_drill_mines_stone(self):
        for tx in range(24, 27):
            for ty in range(20, 23):
                tile = self.game.grid.get_tile(tx, ty)
                tile.tile_type = TileType.STONE
                tile.resource_amount = 100
        drill = self.place(DrillBurner(24, 20))
        for _ in range(5):
            drill.accept_input(ItemType.COAL)
        for _ in range(60 * 20):
            drill.update(1 / 60, self.game.grid)
        self.assertIn(ItemType.STONE, drill.output_buffer)

    def test_turret_fires_over_walls_but_others_do_not(self):
        self.place(Wall(24, 20))
        y = 20 * TILE + 16
        for owner, hits in (('turret', True), ('player', False)):
            combat = CombatSystem()
            target = SimpleNamespace(x=26 * TILE, y=y, radius=10, alive=True,
                                     health=50)
            target.take_damage = lambda amount, *_a, **_k: setattr(
                target, 'health', target.health - amount)
            combat.fire_bullet({'x': 22 * TILE, 'y': y, 'angle': 0,
                                'damage': 5, 'speed': 600, 'owner': owner})
            for _ in range(60):
                combat.update(1 / 60, [target],
                              self.game.grid.all_buildings, self.game.grid)
            self.assertEqual(target.health < 50, hits, owner)


if __name__ == '__main__':
    unittest.main()
