"""Удержание клавиши выброса и возврат к недобитой добыче.

Две механики «как в Factorio»:

* Z: короткое нажатие выбрасывает один предмет, удержание — весь слот
  целиком, чтобы не жать клавишу сто раз.
* Недобитая руда/дерево запоминают прогресс: можно отойти и вернуться.
  Начатая другая цель прогресс прошлой сбрасывает.
"""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest

import pygame

from config import DEFAULT_SETTINGS, ItemType, TILE_SIZE, TileType
from core.game import Game, GameState
from core.input_manager import InputManager
from entities.inventory import ItemStack
from entities.player import Player
from world.grid import Grid


class MemorySettings:
    def save(self, settings):
        pass


def key_event(kind, scancode):
    return pygame.event.Event(kind, scancode=scancode, key=pygame.K_z)


def make_game():
    settings = dict(DEFAULT_SETTINGS, language='ru', first_launch=False)
    game = Game(pygame.display.get_surface(), pygame.time.Clock(),
                settings, MemorySettings())
    game.grid = Grid(settings)
    game.player = Player(20 * TILE_SIZE + 16, 20 * TILE_SIZE + 16, 'Tester')
    game.state = GameState.PLAYING
    return game


class DropHoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((640, 480))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.game = make_game()
        self.player = self.game.player
        self.player.inventory.slots[0] = ItemStack(ItemType.IRON_ORE, 12)
        self.player.selected_hotbar_slot = 0
        self.player.selected_item = ItemType.IRON_ORE

    def _drops(self):
        return self.game.dropped_items.items

    def test_ctrl_a_clears_text_input_for_quick_replacement(self):
        inp = self.game.input
        inp.start_text_input('127.0.0.1')
        event = pygame.event.Event(
            pygame.KEYDOWN, scancode=pygame.KSCAN_A, key=pygame.K_a,
            mod=pygame.KMOD_CTRL,
        )
        inp.update([event], None)
        self.assertEqual(inp.text_buffer, '')
        inp.stop_text_input()

    def test_tap_drops_one_item_and_keeps_the_slot(self):
        self.game.input.update([key_event(pygame.KEYDOWN, pygame.KSCAN_Z)], None)
        self.game._drop_selected_item()
        self.game._update_drop_hold(0.05)
        self.game.input.update([key_event(pygame.KEYUP, pygame.KSCAN_Z)], None)
        self.game._update_drop_hold(0.05)
        self.game._update_drop_hold(1.0)

        slot = self.player.inventory.slots[0]
        self.assertEqual(slot.count, 11)
        self.assertEqual(len(self._drops()), 1)
        self.assertEqual(self._drops()[0].count, 1)

    def test_holding_drops_the_whole_slot_in_one_stack(self):
        self.game.input.update([key_event(pygame.KEYDOWN, pygame.KSCAN_Z)], None)
        self.game._drop_selected_item()
        self.game._update_drop_hold(0.1)
        self.assertEqual(self.player.inventory.slots[0].count, 11,
                         'the delay must not empty the slot instantly')

        self.game._update_drop_hold(0.25)
        slot = self.player.inventory.slots[0]
        self.assertTrue(slot.is_empty(), 'holding must empty the whole slot')
        # Одиннадцать оставшихся предметов уходят одной стопкой (и
        # сливаются с уже лежащим рядом предметом в одну кучку).
        self.assertEqual(sum(drop.count for drop in self._drops()), 12)
        self.assertLessEqual(len(self._drops()), 2,
                             'holding must not create a pile per item')

        # Дальнейшее удержание ничего не добавляет.
        self.game._update_drop_hold(1.0)
        self.assertEqual(sum(drop.count for drop in self._drops()), 12)

    def test_release_rearms_the_next_hold(self):
        game = self.game
        game.input.update([key_event(pygame.KEYDOWN, pygame.KSCAN_Z)], None)
        game._drop_selected_item()
        game._update_drop_hold(0.5)
        self.assertTrue(game.player.inventory.slots[0].is_empty())
        game.input.update([key_event(pygame.KEYUP, pygame.KSCAN_Z)], None)
        game._update_drop_hold(0.05)

        player = game.player
        player.inventory.slots[1] = ItemStack(ItemType.STONE, 5)
        player.selected_hotbar_slot = 1
        player.selected_item = ItemType.STONE
        game.input.update([key_event(pygame.KEYDOWN, pygame.KSCAN_Z)], None)
        game._drop_selected_item()
        game._update_drop_hold(0.5)
        self.assertTrue(player.inventory.slots[1].is_empty())
        self.assertEqual(player.inventory.slots[1].count, 0)

    def test_hold_does_not_empty_the_slot_after_dropping_the_cursor_stack(self):
        game = self.game
        game.state = GameState.INVENTORY
        player = game.player
        player.cursor_stack = ItemStack(ItemType.STONE, 9)
        game.input.update([key_event(pygame.KEYDOWN, pygame.KSCAN_Z)], None)
        game._drop_cursor_item(player)      # обычное нажатие на экране инвентаря
        game._update_drop_hold(0.5)
        self.assertTrue(player.cursor_stack.is_empty())
        # Стопка курсора уже улетела целиком — слот быстрого доступа не трогаем.
        self.assertEqual(sum(drop.count for drop in self._drops()), 9)
        self.assertEqual(player.inventory.slots[0].count, 12)

    def test_input_manager_reports_held_action(self):
        inp = InputManager()
        inp.update([key_event(pygame.KEYDOWN, pygame.KSCAN_Z)], None)
        self.assertTrue(inp.is_action_held('drop_item'))
        inp.update([], None)
        self.assertTrue(inp.is_action_held('drop_item'),
                        'holding must survive frames without events')
        inp.update([key_event(pygame.KEYUP, pygame.KSCAN_Z)], None)
        self.assertFalse(inp.is_action_held('drop_item'))

    def test_focus_loss_releases_the_held_action(self):
        focus_lost = getattr(pygame, 'WINDOWFOCUSLOST', None)
        if focus_lost is None:
            self.skipTest('pygame build has no WINDOWFOCUSLOST event')
        inp = InputManager()
        inp.update([key_event(pygame.KEYDOWN, pygame.KSCAN_Z)], None)
        self.assertTrue(inp.is_action_held('drop_item'))
        # Alt-Tab во время удержания не должен оставлять клавишу «зажатой».
        inp.update([pygame.event.Event(focus_lost)], None)
        self.assertFalse(inp.is_action_held('drop_item'))


class MiningResumeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((640, 480))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.game = make_game()
        self.player = self.game.player
        self.grid = self.game.grid
        self.tx, self.ty = 21, 20
        self.grid.set_tile_type(self.tx, self.ty, TileType.IRON, 500)
        self.tile = self.grid.get_tile(self.tx, self.ty)
        self.other_tx, self.other_ty = 22, 20
        self.grid.set_tile_type(self.other_tx, self.other_ty, TileType.COAL, 500)
        self.other = self.grid.get_tile(self.other_tx, self.other_ty)

    def _mine(self, target, seconds):
        self.player.start_mining(target)
        self.player._update_mining(seconds, self.grid)

    def test_progress_is_kept_when_mining_is_cancelled(self):
        self._mine(self.tile, 1.0)
        self.assertGreater(self.player.mining_progress, 0.0)
        self.player.stop_mining()

        self.assertIsNone(self.player.mining_target)
        self.assertAlmostEqual(self.player.get_mining_resume_fraction(self.tile),
                               0.5, places=2)

        # Возврат к той же жиле продолжает с того же места и добивает её
        # заметно быстрее полного цикла.
        self.player.start_mining(self.tile)
        self.assertAlmostEqual(self.player.mining_progress, 1.0, places=2)
        self.player._update_mining(1.05, self.grid)
        self.assertLess(self.tile.resource_amount, 500)
        self.assertEqual(self.player.get_mining_resume_fraction(), 0.0)

    def test_touching_another_block_resets_the_previous_progress(self):
        self._mine(self.tile, 1.0)
        self.player.stop_mining()
        self.assertGreater(self.player.get_mining_resume_fraction(self.tile), 0.0)

        self._mine(self.other, 0.2)
        self.player.stop_mining()

        self.assertEqual(self.player.get_mining_resume_fraction(self.tile), 0.0,
                         'another block must wipe the old progress')
        self.player.start_mining(self.tile)
        self.assertEqual(self.player.mining_progress, 0.0)

    def test_walking_out_of_range_keeps_progress(self):
        self._mine(self.tile, 1.0)
        self.player.x = self.tile.tx * TILE_SIZE + 400
        self.player.y = self.tile.ty * TILE_SIZE + 400
        self.player._update_mining(0.1, self.grid)
        self.assertIsNone(self.player.mining_target)
        self.assertAlmostEqual(self.player.get_mining_resume_fraction(self.tile),
                               0.5, places=2)

    def test_mined_out_target_forgets_progress(self):
        self.tile.resource_amount = 0
        self._mine(self.tile, 0.5)
        self.player.stop_mining()
        self.assertEqual(self.player.get_mining_resume_fraction(), 0.0)

    def test_tree_progress_survives_a_short_break(self):
        from world.trees import Tree

        tree = Tree(21 * TILE_SIZE + 16, 20 * TILE_SIZE + 16, 16)
        self.player.stop_mining()
        self.player.start_mining(tree)
        self.player._update_mining(0.2, self.grid)
        stored = self.player.mining_progress
        self.assertGreater(stored, 0.0)
        self.player.stop_mining()
        self.assertGreater(self.player.get_mining_resume_fraction(tree), 0.0)

        self.player.start_mining(tree)
        self.assertAlmostEqual(self.player.mining_progress, stored, places=3)


if __name__ == '__main__':
    unittest.main()
