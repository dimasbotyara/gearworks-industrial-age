"""
tests/test_chest_and_sign.py — Тесты для железного сундука (1x1) и таблички (1x1),
включая анти-дюп синхронизацию сундука в мультиплеере и UI/tooltip таблички.
"""
import asyncio
import os
import threading
import unittest
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from buildings.chest import Chest
from buildings.conveyor import Conveyor, ConveyorItem
from buildings.drill import DrillBurner, DrillElectric
from buildings.inserter import Inserter
from buildings.sign import Sign, MAX_SIGN_TEXT_LENGTH, sanitize_sign_text
from config import (
    BUILDING_SIZES,
    Direction,
    ItemType,
    MAX_STACK_SIZE,
    PLAYER_INVENTORY_SIZE,
    RECIPES,
)
from core.input_manager import InputManager
from entities.building_inventory import BuildingInventoryAdapter, building_dismantle_contents
from entities.inventory import Inventory, ItemStack
from network.client import GameClient
from network.protocol import MessageType, decode, encode, make_chest_sync, make_sign_update
from network.server import GameServer
from systems.research import ResearchSystem
from ui.building_ui import BuildingUI
from ui.sign_ui import SignUI, render_sign_tooltip, wrap_text
from utils import create_font
from world.grid import Grid


class MemorySettings:
    def save(self, _settings):
        pass


class FakeWebSocket:
    def __init__(self):
        self.sent = []

    async def send(self, message):
        self.sent.append(message)


def _make_grid_with_building(building):
    grid = Grid()
    grid.place_building(building, building.tx, building.ty)
    return grid


class TestChestBuilding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.font.init()

    def test_config_and_unlocks(self):
        self.assertEqual(BUILDING_SIZES[ItemType.CHEST], (1, 1))
        self.assertIn(ItemType.CHEST, RECIPES)
        self.assertEqual(RECIPES[ItemType.CHEST]['building'], 'hand')
        research = ResearchSystem()
        self.assertTrue(research.is_unlocked(ItemType.CHEST))

    def test_slot_count_and_stack_limit_match_player(self):
        chest = Chest(4, 5)
        self.assertEqual(chest.inventory.size, PLAYER_INVENTORY_SIZE)
        self.assertEqual(chest.get_size(), (1, 1))
        for slot in chest.inventory.slots:
            self.assertEqual(slot.max_stack, MAX_STACK_SIZE)

        # Заполнение первого слота до MAX_STACK_SIZE, остаток идёт во второй
        overflow = chest.inventory.add_item(ItemType.IRON_PLATE, MAX_STACK_SIZE + 15)
        self.assertEqual(overflow, 0)
        self.assertEqual(chest.inventory.slots[0].count, MAX_STACK_SIZE)
        self.assertEqual(chest.inventory.slots[1].count, 15)

    def test_drill_conveyor_and_inserter_can_insert(self):
        chest = Chest(5, 5)
        grid = _make_grid_with_building(chest)

        # Бур (электрический) выгружает руду напрямую в соседний сундук
        drill_e = DrillElectric(3, 5, Direction.EAST)
        drill_e.output_buffer = [ItemType.IRON_ORE]
        grid.place_building(drill_e, 3, 5)
        drill_e._try_output(grid)
        self.assertEqual(chest.inventory.count_item(ItemType.IRON_ORE), 1)

        # Твердотопливный бур (1x1) тоже выгружает напрямую
        drill_b = DrillBurner(5, 6, Direction.NORTH)
        drill_b.output_buffer = [ItemType.COAL]
        grid.place_building(drill_b, 5, 6)
        drill_b._try_output(grid)
        self.assertEqual(chest.inventory.count_item(ItemType.COAL), 1)

        # Конвейер передаёт предмет в сундук
        belt = Conveyor(4, 5, Direction.EAST)
        belt_item = ConveyorItem(ItemType.COPPER_ORE, progress=1.0)
        belt.items = [belt_item]
        grid.place_building(belt, 4, 5)
        self.assertTrue(belt._try_transfer(belt_item, grid))
        self.assertEqual(chest.inventory.count_item(ItemType.COPPER_ORE), 1)

        # Манипулятор кладёт предмет в сундук
        ins = Inserter(6, 5, Direction.WEST)
        ins.target = chest
        ins.held_item = ItemType.STONE
        self.assertTrue(ins._try_deliver())
        self.assertEqual(chest.inventory.count_item(ItemType.STONE), 1)

        # Манипулятор забирает предмет из сундука и помечает сундук dirty
        chest.consume_sync_dirty()
        ins_out = Inserter(6, 5, Direction.EAST)
        ins_out.source = chest
        picked = ins_out._try_pickup()
        self.assertIsNotNone(picked)
        self.assertIsNotNone(chest.consume_sync_dirty())

    def test_save_load_and_dismantle_contents(self):
        chest = Chest(7, 8)
        chest.inventory.add_item(ItemType.IRON_PLATE, 42)
        chest.mark_inventory_changed()
        data = chest.to_dict()

        restored = Chest(7, 8)
        restored.load_from_dict(data)
        self.assertEqual(restored.inventory.count_item(ItemType.IRON_PLATE), 42)
        self.assertEqual(restored.inventory_rev, chest.inventory_rev)

        drops = dict(building_dismantle_contents(restored))
        self.assertEqual(drops[ItemType.IRON_PLATE], 42)

    def test_adapter_marks_dirty_and_renders(self):
        chest = Chest(2, 2)
        adapter = BuildingInventoryAdapter(chest)
        cells = adapter.sections()[0]['cells']
        self.assertEqual(len(cells), PLAYER_INVENTORY_SIZE)
        accepted = adapter.insert(cells[0], ItemType.WOOD, 12)
        self.assertEqual(accepted, 12)
        snap = chest.consume_sync_dirty()
        self.assertIsNotNone(snap)
        self.assertEqual(snap['rev'], 1)

        surface = pygame.Surface((200, 200))
        cam = SimpleNamespace(
            zoom=1.0,
            world_to_screen=lambda x, y: (x, y),
        )
        chest.render_building(surface, cam)


class TestChestMultiplayerAntiDupe(unittest.TestCase):
    def _make_server_with_chest(self, chest):
        grid = _make_grid_with_building(chest)
        game = SimpleNamespace(
            grid=grid,
            multiplayer_inventories={},
            is_position_in_demolition_range=lambda x, y, target: True,
        )
        server = GameServer(game, port=0)
        ws1, ws2 = FakeWebSocket(), FakeWebSocket()
        server.clients[ws1] = {'id': 'c1', 'nickname': 'Alice', 'profile_id': 'p1'}
        server.clients[ws2] = {'id': 'c2', 'nickname': 'Bob', 'profile_id': 'p2'}
        server.player_states['c1'] = {'x': chest.tx * 32.0, 'y': chest.ty * 32.0}
        server.player_states['c2'] = {'x': chest.tx * 32.0, 'y': chest.ty * 32.0}
        return server, grid, ws1, ws2

    def _make_client(self, grid, player_id):
        dropped = []
        player = SimpleNamespace(
            inventory=Inventory(PLAYER_INVENTORY_SIZE),
            cursor_stack=ItemStack(max_stack=MAX_STACK_SIZE),
        )
        game = SimpleNamespace(
            grid=grid,
            player=player,
            settings={'multiplayer_profile_id': f'prof-{player_id}'},
            settings_manager=MemorySettings(),
            _spawn_world_drop=lambda item, count: dropped.append((item, count)),
        )
        client = GameClient(game)
        client.player_id = player_id
        client._inventory_sync_received = True
        return client, player, dropped

    def test_simultaneous_take_never_duplicates_items(self):
        chest = Chest(10, 10)
        chest.inventory.slots[0].add(ItemType.IRON_PLATE, 5)
        server, server_grid, ws1, ws2 = self._make_server_with_chest(chest)

        # Клиентские копии того же сундука
        c1_chest = Chest(10, 10)
        c1_chest.inventory.slots[0].add(ItemType.IRON_PLATE, 5)
        c1_chest._authority_client = True
        c2_chest = Chest(10, 10)
        c2_chest.inventory.slots[0].add(ItemType.IRON_PLATE, 5)
        c2_chest._authority_client = True

        client1, p1, _ = self._make_client(_make_grid_with_building(c1_chest), 'c1')
        client2, p2, _ = self._make_client(_make_grid_with_building(c2_chest), 'c2')

        # Оба клиента через BuildingUI кликают «забрать» из одного и того же слота
        ui1 = BuildingUI(SimpleNamespace(player=p1, network_client=client1, settings={'language': 'en'}))
        ui1.open(c1_chest)
        cell1 = BuildingInventoryAdapter(c1_chest).sections()[0]['cells'][0]
        ui1._handle_building_cell(cell1, right_click=False)

        ui2 = BuildingUI(SimpleNamespace(player=p2, network_client=client2, settings={'language': 'en'}))
        ui2.open(c2_chest)
        cell2 = BuildingInventoryAdapter(c2_chest).sections()[0]['cells'][0]
        ui2._handle_building_cell(cell2, right_click=False)

        # Локально никто не получил предметы до подтверждения хоста
        self.assertTrue(p1.cursor_stack.is_empty())
        self.assertTrue(p2.cursor_stack.is_empty())

        # Хост последовательно обрабатывает оба запроса
        req1 = client1._send_queue.pop(0)
        req2 = client2._send_queue.pop(0)
        asyncio.run(server._process_message(ws1, req1))
        asyncio.run(server._process_message(ws2, req2))

        # Доставляем ответы клиентам
        for raw in ws1.sent:
            client1._process_message(raw)
        for raw in ws2.sent:
            client2._process_message(raw)

        total_items = (
            chest.inventory.count_item(ItemType.IRON_PLATE)
            + p1.cursor_stack.count + p1.inventory.count_item(ItemType.IRON_PLATE)
            + p2.cursor_stack.count + p2.inventory.count_item(ItemType.IRON_PLATE)
        )
        self.assertEqual(total_items, 5)
        self.assertEqual(p1.cursor_stack.count, 5)
        self.assertEqual(p2.cursor_stack.count, 0)
        self.assertEqual(c1_chest.inventory.count_item(ItemType.IRON_PLATE), 0)
        self.assertEqual(c2_chest.inventory.count_item(ItemType.IRON_PLATE), 0)

    def test_partial_insert_refunds_remainder_and_ignores_stale_rev(self):
        chest = Chest(12, 12)
        chest.inventory.slots[0].add(ItemType.IRON_PLATE, 80)
        server, _, ws1, ws2 = self._make_server_with_chest(chest)

        c1_chest = Chest(12, 12)
        c1_chest.inventory.slots[0].add(ItemType.IRON_PLATE, 80)
        c1_chest._authority_client = True
        client1, p1, _ = self._make_client(_make_grid_with_building(c1_chest), 'c1')

        # Клиент пытается положить 50 пластин, влезает только 20
        p1.cursor_stack.add(ItemType.IRON_PLATE, 50)
        ui1 = BuildingUI(SimpleNamespace(player=p1, network_client=client1, settings={'language': 'en'}))
        ui1.open(c1_chest)
        cell1 = BuildingInventoryAdapter(c1_chest).sections()[0]['cells'][0]
        ui1._handle_building_cell(cell1, right_click=False)
        # На клиенте предметы удержаны в pending, не в курсоре
        self.assertTrue(p1.cursor_stack.is_empty())

        asyncio.run(server._process_message(ws1, client1._send_queue.pop(0)))
        for raw in ws1.sent:
            client1._process_message(raw)

        self.assertEqual(chest.inventory.slots[0].count, 100)
        self.assertEqual(c1_chest.inventory.slots[0].count, 100)
        self.assertEqual(p1.cursor_stack.count, 30)

        # Повторный пакет с тем же req_id не должен повторно начислять предметы
        client1._process_message(ws1.sent[0])
        self.assertEqual(p1.cursor_stack.count, 30)

        # Устаревший CHEST_SYNC с меньшим rev игнорируется
        stale = make_chest_sync(12, 12, [], rev=0)
        client1._process_message(stale)
        self.assertEqual(c1_chest.inventory.slots[0].count, 100)

        # Локальная вставка от бура на клиенте блокируется
        self.assertFalse(c1_chest.accept_input(ItemType.COAL))

    def test_insert_conflict_refunds_full_amount(self):
        chest = Chest(14, 14)
        chest.inventory.slots[0].add(ItemType.COPPER_PLATE, 10)
        server, _, ws1, _ = self._make_server_with_chest(chest)

        c1_chest = Chest(14, 14)
        c1_chest._authority_client = True
        client1, p1, _ = self._make_client(_make_grid_with_building(c1_chest), 'c1')

        p1.cursor_stack.add(ItemType.IRON_PLATE, 15)
        ui1 = BuildingUI(SimpleNamespace(player=p1, network_client=client1, settings={'language': 'en'}))
        ui1.open(c1_chest)
        cell1 = BuildingInventoryAdapter(c1_chest).sections()[0]['cells'][0]
        ui1._handle_building_cell(cell1, right_click=False)

        asyncio.run(server._process_message(ws1, client1._send_queue.pop(0)))
        for raw in ws1.sent:
            client1._process_message(raw)

        self.assertEqual(chest.inventory.slots[0].item_type, ItemType.COPPER_PLATE)
        self.assertEqual(c1_chest.inventory.slots[0].item_type, ItemType.COPPER_PLATE)
        self.assertEqual(p1.cursor_stack.item_type, ItemType.IRON_PLATE)
        self.assertEqual(p1.cursor_stack.count, 15)

    def test_out_of_range_transfer_rejected_and_refunded(self):
        chest = Chest(20, 20)
        server, _, ws1, _ = self._make_server_with_chest(chest)
        server.game.is_position_in_demolition_range = lambda x, y, target: False

        c1_chest = Chest(20, 20)
        c1_chest._authority_client = True
        client1, p1, _ = self._make_client(_make_grid_with_building(c1_chest), 'c1')

        p1.cursor_stack.add(ItemType.WOOD, 7)
        ui1 = BuildingUI(SimpleNamespace(player=p1, network_client=client1, settings={'language': 'en'}))
        ui1.open(c1_chest)
        cell1 = BuildingInventoryAdapter(c1_chest).sections()[0]['cells'][0]
        ui1._handle_building_cell(cell1, right_click=False)

        asyncio.run(server._process_message(ws1, client1._send_queue.pop(0)))
        for raw in ws1.sent:
            client1._process_message(raw)

        self.assertEqual(chest.inventory.count_item(ItemType.WOOD), 0)
        self.assertEqual(p1.cursor_stack.count, 7)

    def test_dirty_chest_broadcast_from_automation(self):
        chest = Chest(8, 8)
        server, _, ws1, _ = self._make_server_with_chest(chest)
        self.assertTrue(chest.accept_input(ItemType.COAL))
        messages = server._broadcast_dirty_chests_messages()
        self.assertEqual(len(messages), 1)
        msg_type, data, _ = decode(messages[0])
        self.assertEqual(msg_type, MessageType.CHEST_SYNC)
        self.assertEqual(data['rev'], 1)
        # Повторный вызов не шлёт дубликат
        self.assertEqual(server._broadcast_dirty_chests_messages(), [])

    def test_concurrent_server_requests_are_thread_safe(self):
        chest = Chest(6, 6)
        chest.inventory.slots[0].add(ItemType.IRON_PLATE, 10)
        server, _, _, _ = self._make_server_with_chest(chest)
        results = []
        lock = threading.Lock()

        def worker(cid):
            res, _ = server._apply_chest_transfer(cid, {
                'req_id': cid,
                'action': 'take',
                'tx': 6, 'ty': 6, 'slot': 0,
                'item': ItemType.IRON_PLATE,
                'amount': 4,
            })
            with lock:
                results.append(res['accepted'])

        threads = [threading.Thread(target=worker, args=(f'c{i}',)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(sum(results) + chest.inventory.slots[0].count, 10)


class TestSignBuildingAndUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.font.init()

    def test_config_cost_and_unlock(self):
        self.assertEqual(BUILDING_SIZES[ItemType.SIGN], (1, 1))
        self.assertEqual(RECIPES[ItemType.SIGN]['ingredients'], {ItemType.WOOD: 3})
        self.assertEqual(RECIPES[ItemType.SIGN]['building'], 'hand')
        research = ResearchSystem()
        self.assertTrue(research.is_unlocked(ItemType.SIGN))

    def test_text_limit_sanitization_and_pattern(self):
        long_text = "Привет\nмир!" + ("X" * 200)
        cleaned = sanitize_sign_text(long_text)
        self.assertEqual(len(cleaned), MAX_SIGN_TEXT_LENGTH)
        self.assertNotIn('\n', cleaned)

        sign = Sign(3, 4)
        self.assertEqual(sign.set_text(long_text), cleaned)
        p1 = sign.get_pixel_pattern()
        p2 = sign.get_pixel_pattern()
        self.assertEqual(p1, p2)
        self.assertTrue(any(any(row) for row in p1))

        # Сохранение/загрузка
        restored = Sign(3, 4)
        restored.load_from_dict(sign.to_dict())
        self.assertEqual(restored.text, cleaned)

    def test_sign_overlay_submit_cancel_and_render(self):
        sign = Sign(5, 5, text="Old")
        inp = InputManager()
        screen = pygame.Surface((1280, 720))
        sent = []
        client = SimpleNamespace(send_sign_update=lambda tx, ty, txt: sent.append((tx, ty, txt)))
        game = SimpleNamespace(
            input=inp, screen=screen, network_client=client,
            network_server=None, _build_drag_active=True,
        )
        ui = SignUI(game)
        ui.open(sign)
        self.assertTrue(ui.visible)
        self.assertFalse(game._build_drag_active)
        self.assertTrue(inp.text_input_active)

        # Проверка обрезки по лимиту и отправки через Enter
        inp.text_buffer = "A" * (MAX_SIGN_TEXT_LENGTH + 25)
        inp.actions['text_submit'] = inp.text_buffer
        ui.handle_input(inp)
        self.assertFalse(ui.visible)
        self.assertEqual(len(sign.text), MAX_SIGN_TEXT_LENGTH)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][2], "A" * MAX_SIGN_TEXT_LENGTH)

        # Отмена (Esc) не перезаписывает текст
        ui.open(sign)
        inp.text_buffer = "Should not save"
        inp.actions['text_cancel'] = True
        ui.handle_input(inp)
        self.assertEqual(sign.text, "A" * MAX_SIGN_TEXT_LENGTH)

        # Кнопка «Готово» снизу сохраняет текст
        ui.open(sign)
        inp.text_buffer = "Север — рудник"
        _, _, done_rect, _ = ui._layout(screen)
        inp.mouse_screen = done_rect.center
        inp.mouse_left_pressed = True
        inp.actions.clear()
        ui.handle_input(inp)
        self.assertFalse(ui.visible)
        self.assertEqual(sign.text, "Север — рудник")

        # Отрисовка оверлея, самой таблички и tooltip
        ui.open(sign)
        ui.render(screen)
        cam = SimpleNamespace(zoom=1.0, world_to_screen=lambda x, y: (x, y))
        sign.render_building(screen, cam)
        font = create_font(13)
        render_sign_tooltip(screen, font, sign, (1270, 10))
        self.assertTrue(len(wrap_text("длинное_слово_" * 10, font, 120)) >= 2)

    def test_sign_multiplayer_sync_and_truncation(self):
        sign = Sign(9, 9)
        grid = _make_grid_with_building(sign)
        game = SimpleNamespace(
            grid=grid,
            multiplayer_inventories={},
            is_position_in_demolition_range=lambda x, y, target: True,
        )
        server = GameServer(game, port=0)
        ws1, ws2 = FakeWebSocket(), FakeWebSocket()
        server.clients[ws1] = {'id': 'c1', 'nickname': 'Alice', 'profile_id': 'p1'}
        server.clients[ws2] = {'id': 'c2', 'nickname': 'Bob', 'profile_id': 'p2'}
        server.player_states['c1'] = {'x': 9 * 32.0, 'y': 9 * 32.0}

        asyncio.run(server._process_message(
            ws1, make_sign_update(9, 9, "Склад железа " + ("!" * 100))
        ))
        self.assertEqual(len(sign.text), MAX_SIGN_TEXT_LENGTH)
        self.assertEqual(len(ws2.sent), 1)

        client_sign = Sign(9, 9)
        client = GameClient(SimpleNamespace(
            grid=_make_grid_with_building(client_sign),
            player=None,
            settings={'multiplayer_profile_id': 'prof-c2'},
            settings_manager=MemorySettings(),
        ))
        client._process_message(ws2.sent[0])
        self.assertEqual(client_sign.text, sign.text)


if __name__ == '__main__':
    unittest.main()
