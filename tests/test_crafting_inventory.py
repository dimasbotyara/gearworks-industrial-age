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
from buildings.assembler import Assembler
from config import ItemType
from core.input_manager import InputManager
from entities.inventory import Inventory
from save.save_system import SaveSystem
from systems.crafting import CraftingSystem
from ui.inventory_ui import InventoryUI
from ui.building_ui import BuildingUI


class CraftingTests(unittest.TestCase):
    def test_inventory_stacking_and_atomic_removal(self):
        inv = Inventory(2)
        self.assertEqual(inv.add_item(ItemType.IRON_PLATE, 150), 0)
        self.assertEqual(inv.count_item(ItemType.IRON_PLATE), 150)
        self.assertFalse(inv.remove_items({ItemType.IRON_PLATE: 2, ItemType.WOOD: 1}))
        self.assertEqual(inv.count_item(ItemType.IRON_PLATE), 150)
        restored = Inventory(2)
        restored.load_from_dict(inv.to_dict())
        self.assertEqual(restored.get_all_items(), inv.get_all_items())

    def test_inventory_load_replaces_old_contents_and_clears_unused_slots(self):
        inv = Inventory(3)
        inv.add_item(ItemType.IRON_PLATE, 12)
        inv.add_item(ItemType.WOOD, 4)

        # Loading a shorter save must not retain items from its old trailing slots.
        inv.load_from_dict([{'type': ItemType.COAL, 'count': 7}])
        self.assertEqual(inv.get_all_items(), {ItemType.COAL: 7})

        # Empty serialized inventories are meaningful and clear existing state.
        inv.load_from_dict([])
        self.assertTrue(inv.is_empty())

    def test_hand_craft_gear_and_cancel(self):
        inv = Inventory(3)
        inv.add_item(ItemType.IRON_PLATE, 10)
        craft = CraftingSystem()
        self.assertTrue(craft.start_hand_craft(ItemType.IRON_GEAR, inv))
        self.assertEqual(inv.count_item(ItemType.IRON_PLATE), 8)
        craft.update(1, inv)
        self.assertEqual(inv.count_item(ItemType.IRON_GEAR), 1)
        self.assertTrue(craft.start_hand_craft(ItemType.IRON_GEAR, inv))
        self.assertTrue(craft.cancel_craft(inv))
        self.assertEqual(inv.count_item(ItemType.IRON_PLATE), 8)
        self.assertFalse(craft.start_hand_craft(ItemType.IRON_PLATE, inv))

    def test_full_inventory_waits_for_result_without_losing_it(self):
        inv = Inventory(1)
        inv.add_item(ItemType.IRON_PLATE, 3)
        craft = CraftingSystem()
        self.assertTrue(craft.start_hand_craft(ItemType.IRON_GEAR, inv))
        craft.update(3, inv)
        self.assertEqual(craft.get_queue_length(), 1)
        self.assertEqual(inv.count_item(ItemType.IRON_PLATE), 1)
        inv.remove_item(ItemType.IRON_PLATE, 1)
        craft.update(0, inv)
        self.assertEqual(inv.count_item(ItemType.IRON_GEAR), 1)
        self.assertEqual(craft.get_queue_length(), 0)

    def test_cancel_does_not_lose_ingredients_if_inventory_full(self):
        inv = Inventory(1)
        inv.add_item(ItemType.IRON_PLATE, 2)
        craft = CraftingSystem()
        craft.start_hand_craft(ItemType.IRON_GEAR, inv)
        inv.add_item(ItemType.WOOD, 100)
        self.assertFalse(craft.cancel_craft(inv))
        self.assertEqual(craft.get_queue_length(), 1)
        inv.remove_item(ItemType.WOOD, 100)
        self.assertTrue(craft.cancel_craft(inv))
        self.assertEqual(inv.count_item(ItemType.IRON_PLATE), 2)

    def test_queue_round_trip_and_old_save(self):
        inv = Inventory(4)
        inv.add_item(ItemType.IRON_PLATE, 10)
        craft = CraftingSystem()
        craft.start_hand_craft(ItemType.IRON_GEAR, inv)
        craft.update(.2, inv)
        loaded = CraftingSystem()
        loaded.load_from_dict(json.loads(json.dumps(craft.to_dict())))
        self.assertAlmostEqual(loaded.get_progress(), .4)
        loaded.update(.3, inv)
        self.assertEqual(inv.count_item(ItemType.IRON_GEAR), 1)
        loaded.load_from_dict([])
        self.assertFalse(loaded.is_crafting)

    def test_assembler_cannot_discard_buffers_on_recipe_change(self):
        machine = Assembler()
        self.assertTrue(machine.set_recipe(ItemType.IRON_GEAR))
        machine.accept_input(ItemType.IRON_PLATE)
        self.assertFalse(machine.set_recipe(ItemType.COPPER_WIRE))
        self.assertEqual(machine.input_buffer[ItemType.IRON_PLATE], 1)
        self.assertTrue(machine.set_recipe(ItemType.IRON_GEAR))

    def test_changing_assembler_recipe_returns_all_items(self):
        machine = Assembler()
        inv = Inventory(4)
        machine.set_recipe(ItemType.IRON_GEAR)
        machine.input_buffer = {ItemType.IRON_PLATE: 3}
        machine.output_buffer = [ItemType.IRON_GEAR]
        machine._is_crafting = True
        self.assertTrue(machine.change_recipe(ItemType.COPPER_WIRE, inv))
        self.assertEqual(inv.count_item(ItemType.IRON_PLATE), 5)
        self.assertEqual(inv.count_item(ItemType.IRON_GEAR), 1)
        self.assertEqual(machine.selected_recipe, ItemType.COPPER_WIRE)
        self.assertFalse(machine._is_crafting)

    def test_changing_assembler_recipe_with_full_inventory_is_atomic(self):
        machine = Assembler()
        inv = Inventory(1)
        inv.add_item(ItemType.WOOD, 100)
        machine.set_recipe(ItemType.IRON_GEAR)
        machine.input_buffer = {ItemType.IRON_PLATE: 3}
        self.assertFalse(machine.change_recipe(ItemType.COPPER_WIRE, inv))
        self.assertEqual(machine.input_buffer[ItemType.IRON_PLATE], 3)
        self.assertEqual(machine.selected_recipe, ItemType.IRON_GEAR)

    def test_queue_is_written_to_world_save(self):
        obj = SimpleNamespace(to_dict=lambda: {}, get_stats=lambda: {})
        inv = Inventory(1)
        inv.add_item(ItemType.IRON_PLATE, 2)
        craft = CraftingSystem()
        craft.start_hand_craft(ItemType.IRON_GEAR, inv)
        grid = SimpleNamespace(to_dict=lambda: {}, all_buildings=[])
        multiplayer_inventories = {
            'profile-1': {'nickname': 'Engineer', 'inventory': [None]}
        }
        game = SimpleNamespace(world_meta={}, player=obj, grid=grid, tree_manager=obj,
                               pollution=obj, power_grid=obj, research=obj, biters=obj,
                               vehicles=obj, combat=obj, rocket_silo=None, crafting=craft,
                               multiplayer_inventories=multiplayer_inventories)
        with tempfile.TemporaryDirectory() as tmp, patch('save.save_system.SAVE_DIR', Path(tmp)):
            self.assertTrue(SaveSystem().save('test.json', game))
            data = json.loads((Path(tmp) / 'test.json').read_text())
            self.assertEqual(data['craft_queue'][0]['item_type'], ItemType.IRON_GEAR)
            self.assertEqual(data['multiplayer_inventories'], multiplayer_inventories)


class InventoryUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def make_game(self, size=(800, 600)):
        inp = InputManager()
        player = SimpleNamespace(inventory=Inventory(40), weapon=None, armor=None)
        game = SimpleNamespace(screen=pygame.Surface(size), player=player, input=inp,
                               settings={'language': 'ru'}, crafting=CraftingSystem(),
                               sound=SimpleNamespace(play=lambda name: None))
        return game

    def test_render_and_scroll_click_matching(self):
        for size in [(640, 480), (800, 600), (1280, 720)]:
            game = self.make_game(size)
            game.player.inventory.add_item(ItemType.IRON_PLATE, 50)
            ui = InventoryUI(game)
            layout = ui._layout()
            game.input.mouse_screen = layout['list'].center
            game.input.update([pygame.event.Event(pygame.MOUSEWHEEL, y=-5, x=0)], None)
            ui.handle_input(game.input, game.player)
            self.assertEqual(ui.recipe_scroll, 5)
            game.input.mouse_screen = (layout['list'].x + 4, layout['list'].y + 4)
            game.input.mouse_wheel = 0
            ui.handle_input(game.input, game.player)
            self.assertEqual(ui.hovered_recipe, 5)
            ui.render(game.screen, game.player)
            self.assertTrue(layout['right'].contains(layout['detail']))
            self.assertFalse(layout['list'].colliderect(layout['detail']))

    def test_click_visible_recipe_enqueues_it_and_filter_works(self):
        game = self.make_game()
        game.player.inventory.add_item(ItemType.IRON_PLATE, 10)
        ui = InventoryUI(game)
        layout = ui._layout()
        game.input.mouse_screen = layout['filter'].center
        game.input.mouse_left_pressed = True
        ui.handle_input(game.input, game.player)
        self.assertTrue(ui.only_craftable)
        recipes = ui._recipes(game.player)
        self.assertTrue(all(r['can_craft'] for r in recipes))
        expected = recipes[0]['item_type']
        game.input.mouse_screen = (layout['list'].x + 5, layout['list'].y + 5)
        ui.handle_input(game.input, game.player)
        self.assertEqual(game.crafting.get_current_item(), expected)

    def test_equipment_swap_does_not_lose_old_item(self):
        game = self.make_game()
        game.player.inventory = Inventory(1)
        game.player.inventory.add_item(ItemType.RIFLE, 2)
        game.player.weapon = ItemType.PISTOL
        ui = InventoryUI(game)
        ui._try_equip(game.player, ItemType.RIFLE, 0)
        self.assertEqual(game.player.weapon, ItemType.PISTOL)
        self.assertEqual(game.player.inventory.count_item(ItemType.RIFLE), 2)

    def test_assembler_visible_settings_row_selects_same_recipe(self):
        game = self.make_game()
        ui = BuildingUI(game)
        building = Assembler()
        ui.open(building)
        ui.view = 'settings'
        ui.recipe_scroll = 12
        layout = ui._layout()
        expected = ui._assembler_recipes()[12]
        _, rows, _ = ui._recipe_layout(layout)
        self.assertEqual(rows[0][0], expected)
        ui._handle_click(*rows[0][1].center)
        self.assertEqual(building.selected_recipe, expected)
        ui.render(game.screen)


if __name__ == '__main__':
    unittest.main()
