"""Regression tests for equipment, stack dragging, world drops and Lucide assets."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pygame

from config import DEFAULT_SETTINGS, ItemType
from core.game import Game, GameState
from core.input_manager import InputManager
from entities.dropped_items import DroppedItemManager
from entities.inventory import Inventory, ItemStack
from entities.items import get_item_icon
from entities.player import Player
from renderer.lucide_icons import get_lucide_icon
from save.save_system import SaveSystem
from systems.crafting import CraftingSystem
from ui.hud import HUD
from ui.inventory_ui import InventoryUI


class MemorySettings:
    def save(self, settings):
        pass


class InventoryFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def make_ui(self, size=(800, 600)):
        inp = InputManager()
        player = Player(100, 100, 'Inventory tester')
        game = SimpleNamespace(
            screen=pygame.Surface(size), player=player, input=inp,
            settings={'language': 'ru'}, crafting=CraftingSystem(),
            sound=SimpleNamespace(play=lambda name: None),
        )
        return game, InventoryUI(game)

    def click(self, game, ui, pos, button='left'):
        game.input.mouse_screen = pos
        game.input.mouse_left_pressed = button == 'left'
        game.input.mouse_right_pressed = button == 'right'
        ui.handle_input(game.input, game.player)
        game.input.mouse_left_pressed = False
        game.input.mouse_right_pressed = False

    def test_left_click_takes_then_moves_or_swaps_stack(self):
        game, ui = self.make_ui()
        inventory = game.player.inventory
        inventory.clear()
        inventory.add_item(ItemType.WOOD, 12)
        inventory.add_item(ItemType.STONE, 5)
        layout = ui._layout()
        slot0 = pygame.Rect(layout['grid_x'], layout['grid_y'],
                            layout['slot'], layout['slot'])
        slot1 = pygame.Rect(layout['grid_x'] + layout['slot'] + 4,
                            layout['grid_y'], layout['slot'], layout['slot'])

        self.click(game, ui, slot0.center)
        self.assertEqual(game.player.cursor_stack.to_dict(),
                         {'type': ItemType.WOOD, 'count': 12})
        self.assertTrue(inventory.slots[0].is_empty())
        self.click(game, ui, slot1.center)
        self.assertEqual(inventory.slots[1].item_type, ItemType.WOOD)
        self.assertEqual(inventory.slots[1].count, 12)
        self.assertEqual(game.player.cursor_stack.item_type, ItemType.STONE)
        self.assertEqual(game.player.cursor_stack.count, 5)

        # Clicking the empty original slot puts the remaining cursor stack down.
        self.click(game, ui, slot0.center)
        self.assertEqual(inventory.slots[0].item_type, ItemType.STONE)
        self.assertTrue(game.player.cursor_stack.is_empty())

    def test_right_click_splits_ceil_to_cursor_and_floor_stays(self):
        game, ui = self.make_ui()
        game.player.inventory.clear()
        game.player.inventory.add_item(ItemType.WOOD, 17)
        layout = ui._layout()
        slot = pygame.Rect(layout['grid_x'], layout['grid_y'],
                           layout['slot'], layout['slot'])
        self.click(game, ui, slot.center, 'right')
        self.assertEqual(game.player.inventory.slots[0].count, 8)
        self.assertEqual(game.player.cursor_stack.count, 9)

        game, ui = self.make_ui()
        game.player.inventory.clear()
        game.player.inventory.add_item(ItemType.WOOD, 1)
        layout = ui._layout()
        slot = pygame.Rect(layout['grid_x'], layout['grid_y'],
                           layout['slot'], layout['slot'])
        self.click(game, ui, slot.center, 'right')
        self.assertTrue(game.player.inventory.slots[0].is_empty())
        self.assertEqual(game.player.cursor_stack.count, 1)

    def test_cursor_can_be_merged_back_one_item_at_a_time(self):
        game, ui = self.make_ui()
        game.player.inventory.clear()
        game.player.inventory.add_item(ItemType.WOOD, 8)
        game.player.cursor_stack = ItemStack(ItemType.WOOD, 9)
        layout = ui._layout()
        slot = pygame.Rect(layout['grid_x'], layout['grid_y'],
                           layout['slot'], layout['slot'])
        self.click(game, ui, slot.center, 'right')
        self.assertEqual(game.player.inventory.slots[0].count, 9)
        self.assertEqual(game.player.cursor_stack.count, 8)

    def test_equipment_slots_are_outside_inventory_and_can_be_dragged(self):
        game, ui = self.make_ui()
        player = game.player
        self.assertEqual(player.axe, ItemType.AXE)
        self.assertEqual(player.pickaxe, ItemType.PICKAXE)
        self.assertEqual(player.inventory.count_item(ItemType.AXE), 0)
        self.assertEqual(player.inventory.count_item(ItemType.PICKAXE), 0)

        ui._left_click_equipment(player, 'axe')
        self.assertIsNone(player.axe)
        self.assertEqual(player.cursor_stack.item_type, ItemType.AXE)
        empty_slot = player.inventory.size - 1
        ui._left_click_inventory(player, empty_slot)
        self.assertEqual(player.inventory.slots[empty_slot].item_type, ItemType.AXE)
        self.assertTrue(player.cursor_stack.is_empty())

        ui._left_click_inventory(player, empty_slot)
        ui._left_click_equipment(player, 'axe')
        self.assertEqual(player.axe, ItemType.AXE)
        self.assertTrue(player.cursor_stack.is_empty())
        self.assertEqual(player.inventory.count_item(ItemType.AXE), 0)

    def test_inventory_layout_fits_compact_and_standard_resolutions(self):
        for size in ((640, 360), (800, 600), (1280, 720)):
            with self.subTest(size=size):
                game, ui = self.make_ui(size)
                layout = ui._layout()
                inventory_rects = [
                    pygame.Rect(
                        layout['grid_x'] + i % layout['cols'] * (layout['slot'] + 4),
                        layout['grid_y'] + i // layout['cols'] * (layout['slot'] + 4),
                        layout['slot'], layout['slot'],
                    )
                    for i in range(game.player.inventory.size)
                ]
                self.assertLessEqual(
                    max(rect.bottom for rect in inventory_rects),
                    layout['trash'].top - 8,
                )
                self.assertLessEqual(
                    max(rect.bottom for rect in layout['equipment_rects']),
                    layout['trash'].top - 8,
                )
                self.assertGreaterEqual(
                    min(rect.x for rect in layout['equipment_rects']),
                    layout['grid_x'] + layout['grid_w'],
                )
                self.assertLessEqual(layout['trash'].bottom,
                                     layout['left'].bottom)
                self.assertNotIn('hotbar_rects', layout)
                self.assertFalse(any(
                    slot.colliderect(equipment)
                    for slot in inventory_rects
                    for equipment in layout['equipment_rects']
                ))
                ui.render(game.screen, game.player)

    def test_number_keys_emit_all_eight_quickbar_indices(self):
        inp = InputManager()
        for index in range(8):
            inp.update([pygame.event.Event(
                pygame.KEYDOWN, scancode=pygame.KSCAN_1 + index,
                key=pygame.K_1 + index,
            )], None)
            self.assertEqual(inp.get_action('hotbar'), index)

        # The freed "9" key must not report a ninth hotbar slot.
        inp.update([pygame.event.Event(
            pygame.KEYDOWN, scancode=pygame.KSCAN_9, key=pygame.K_9,
        )], None)
        self.assertIsNone(inp.get_action('hotbar'))

    def test_hud_hotbar_click_uses_the_game_selection_handler(self):
        game, _ = self.make_ui((640, 360))
        game.player.inventory.slots[7].clear()
        game.player.inventory.slots[7].add(ItemType.WALL, 2)

        def select_slot(index):
            game.player.selected_hotbar_slot = index
            game.player.sync_hotbar_selection()
            if game.player.selected_item in {
                    ItemType.WALL, ItemType.WOOD, ItemType.STONE}:
                game.input.select_building(game.player.selected_item)
            return True

        game._handle_hotbar = select_slot
        hud = HUD(game)
        rects, *_ = hud._hotbar_layout(640, 360, game.player)
        game.input.mouse_screen = rects[7].center
        game.input.mouse_left_pressed = True
        self.assertTrue(hud.handle_input(game.input))
        self.assertEqual(game.player.selected_hotbar_slot, 7)
        self.assertEqual(game.player.selected_item, ItemType.WALL)

    def test_player_save_round_trip_preserves_equipment_cursor_and_real_quickbar(self):
        player = Player(123, 456, 'Save tester')
        player.axe = None
        player.inventory.slots[7].clear()
        player.inventory.slots[7].add(ItemType.WOOD, 17)
        player.selected_hotbar_slot = 7
        player.sync_hotbar_selection()
        player.cursor_stack = ItemStack(ItemType.WOOD, 17)
        saved = json.loads(json.dumps(player.to_dict()))
        self.assertNotIn('hotbar_items', saved)
        restored = Player(0, 0)
        restored.load_from_dict(saved)
        self.assertIsNone(restored.axe)
        self.assertEqual(restored.pickaxe, ItemType.PICKAXE)
        self.assertEqual(restored.cursor_stack.to_dict(),
                         {'type': ItemType.WOOD, 'count': 17})
        self.assertEqual(restored.inventory.slots[7].item_type, ItemType.WOOD)
        self.assertEqual(restored.selected_hotbar_slot, 7)
        self.assertEqual(restored.selected_item, ItemType.WOOD)

        # Old saves may still point at the former ninth slot: with an
        # eight-slot quickbar the selection is dropped instead of restored.
        legacy_slot = json.loads(json.dumps(saved))
        legacy_slot['selected_hotbar_slot'] = 8
        clamped = Player(0, 0)
        clamped.load_from_dict(legacy_slot)
        self.assertEqual(clamped.selected_hotbar_slot, -1)
        self.assertIsNone(clamped.selected_item)

        # A pre-equipment save is compatible and starts with both work tools.
        legacy = Player(0, 0)
        legacy.load_from_dict({
            'x': 1, 'y': 2, 'weapon': ItemType.PISTOL,
            'inventory': [],
        })
        self.assertEqual(legacy.axe, ItemType.AXE)
        self.assertEqual(legacy.pickaxe, ItemType.PICKAXE)
        self.assertTrue(legacy.cursor_stack.is_empty())

    def test_world_drops_are_pickable_and_keep_overflow(self):
        player = SimpleNamespace(x=0.0, y=0.0, alive=True,
                                 inventory=Inventory(1))
        player.inventory.add_item(ItemType.WOOD, 100)
        drops = DroppedItemManager()
        drops.drop(ItemType.COAL, 5, 0, 0)
        drops.update(0.1, player)
        self.assertEqual(len(drops.items), 1)
        self.assertEqual(drops.items[0].count, 5)

        player.inventory.remove_item(ItemType.WOOD, 100)
        drops.update(0.1, player)
        self.assertEqual(player.inventory.count_item(ItemType.COAL), 5)
        self.assertEqual(drops.items, [])

        drops.drop(ItemType.IRON_ORE, 7, 20, 30)
        restored = DroppedItemManager()
        restored.load_from_dict(json.loads(json.dumps(drops.to_dict())))
        self.assertEqual(restored.to_dict()[0]['type'], ItemType.IRON_ORE)
        self.assertEqual(restored.to_dict()[0]['count'], 7)

    def test_closing_inventory_drops_cursor_stack_and_z_has_an_action(self):
        settings = dict(DEFAULT_SETTINGS, language='ru', first_launch=False)
        game = Game(pygame.display.get_surface(), pygame.time.Clock(),
                    settings, MemorySettings())
        game.player = Player(100, 100)
        game.state = GameState.INVENTORY
        game.player.cursor_stack = ItemStack(ItemType.STONE, 17)
        game._close_inventory()
        self.assertEqual(game.state, GameState.PLAYING)
        self.assertTrue(game.player.cursor_stack.is_empty())
        self.assertEqual(game.dropped_items.items[0].item_type, ItemType.STONE)
        self.assertEqual(game.dropped_items.items[0].count, 17)

        inp = InputManager()
        inp.update([pygame.event.Event(
            pygame.KEYDOWN, scancode=pygame.KSCAN_Z, key=pygame.K_z,
        )], None)
        self.assertTrue(inp.is_action('drop_item'))

    def test_drop_button_uses_front_of_player_and_avoids_instant_repickup(self):
        settings = dict(DEFAULT_SETTINGS, language='ru', first_launch=False)
        game = Game(pygame.display.get_surface(), pygame.time.Clock(),
                    settings, MemorySettings())
        game.player = Player(100, 100)
        game.crafting = CraftingSystem()
        ui = InventoryUI(game)
        game.player.cursor_stack = ItemStack(ItemType.STONE, 17)
        layout = ui._layout()

        self.click(game, ui, layout['drop'].center)
        self.assertTrue(game.player.cursor_stack.is_empty())
        self.assertEqual(len(game.dropped_items.items), 1)
        dropped = game.dropped_items.items[0]
        self.assertGreater(
            pygame.Vector2(dropped.x, dropped.y).distance_to(
                (game.player.x, game.player.y)
            ), 36,
        )
        game.dropped_items.update(0.016, game.player)
        self.assertEqual(len(game.dropped_items.items), 1)

    def test_save_file_includes_version_four_drop_list(self):
        obj = SimpleNamespace(to_dict=lambda: {}, get_stats=lambda: {})
        player = Player(0, 0)
        grid = SimpleNamespace(to_dict=lambda: {}, all_buildings=[])
        dropped_items = DroppedItemManager()
        dropped_items.drop(ItemType.COAL, 3, 10, 20)
        game = SimpleNamespace(
            world_meta={}, player=player, grid=grid, tree_manager=obj,
            pollution=obj, power_grid=obj, research=obj, biters=obj,
            vehicles=obj, combat=obj, rocket_silo=None,
            crafting=CraftingSystem(), multiplayer_inventories={},
            dropped_items=dropped_items,
        )
        with tempfile.TemporaryDirectory() as temp, patch(
                'save.save_system.SAVE_DIR', Path(temp)):
            self.assertTrue(SaveSystem().save('drop-test.json', game))
            data = json.loads((Path(temp) / 'drop-test.json').read_text())
        self.assertEqual(data['version'], 5)
        self.assertEqual(data['dropped_items'][0]['type'], ItemType.COAL)
        self.assertEqual(data['dropped_items'][0]['count'], 3)
        self.assertEqual(data['player']['axe'], ItemType.AXE)

    def test_bundled_lucide_icons_load_without_runtime_npm(self):
        for name in ('axe', 'pickaxe', 'shield', 'trash-2', 'package-open',
                     'factory', 'droplets', 'crosshair', 'tree-pine'):
            icon = get_lucide_icon(name, 28, (250, 189, 47))
            self.assertIsNotNone(icon, name)
            self.assertEqual(icon.get_size(), (28, 28))
        self.assertEqual(get_item_icon(ItemType.AXE, 24).get_size(), (24, 24))


if __name__ == '__main__':
    unittest.main()
