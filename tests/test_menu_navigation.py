"""Tests for the nested play and world-creation menus."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest
from types import SimpleNamespace

import pygame

from core.translations import set_language
from ui.menu import MainMenu


class FakeInput:
    def __init__(self, mouse=(0, 0), clicked=False, escape=False):
        self.mouse_screen = mouse
        self.mouse_left_pressed = clicked
        self.mouse_left = clicked
        self.text_input_active = False
        self._escape = escape
        self.callback = None
        self.initial_text = None

    def is_action(self, action):
        return action == 'escape' and self._escape

    def start_text_input(self, initial_text='', callback=None):
        self.text_input_active = True
        self.initial_text = initial_text
        self.callback = callback


class MenuNavigationTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.surface = pygame.display.set_mode((1280, 720))
        set_language('en')
        self.game = SimpleNamespace(
            settings={'language': 'en', 'first_launch': False},
            screen=self.surface,
        )
        self.game.mark_settings_dirty = lambda: None
        self.menu = MainMenu(self.game)

    def tearDown(self):
        pygame.quit()

    def click(self, button):
        self.menu.handle_input(FakeInput(button.rect.center, clicked=True))

    def test_main_menu_exposes_play_instead_of_mode_buttons(self):
        self.assertEqual([button.action for button in self.menu.buttons_main],
                         ['play', 'settings', 'quit'])
        self.click(self.menu.buttons_main[0])
        self.assertEqual(self.menu.screen, 'play')
        self.assertEqual([button.action for button in self.menu.buttons_play],
                         ['singleplayer', 'multiplayer', 'back'])

    def test_singleplayer_has_new_load_and_folder_actions(self):
        self.menu.screen = 'play'
        self.click(self.menu.buttons_play[0])
        self.assertEqual(self.menu.screen, 'singleplayer')
        self.assertEqual([button.action for button in self.menu.buttons_singleplayer],
                         ['new_world', 'load', 'open_saves', 'back'])

    def test_world_form_defaults_to_random_seed_and_returns_world_options(self):
        self.menu.screen = 'new_world'
        self.assertEqual(self.menu.new_world_seed_text, '')
        self.click(self.menu.buttons_new_world[0])
        inp = FakeInput(self.menu.buttons_new_world[0].rect.center, clicked=True)
        self.menu.handle_input(inp)
        inp.callback('Copper Valley')
        self.click(self.menu.buttons_new_world[1])
        inp = FakeInput(self.menu.buttons_new_world[1].rect.center, clicked=True)
        self.menu.handle_input(inp)
        inp.callback('314159')
        result = self.menu.handle_input(FakeInput(
            self.menu.buttons_new_world[2].rect.center, clicked=True,
        ))
        self.assertEqual(result, 'start')
        self.assertEqual(self.menu.new_world_name, 'Copper Valley')
        self.assertEqual(self.menu.new_world_seed, 314159)
        self.assertEqual(self.game.settings['last_world_name'], 'Copper Valley')

    def test_empty_seed_is_random_and_invalid_seed_is_rejected(self):
        self.menu.screen = 'new_world'
        result = self.menu.handle_input(FakeInput(
            self.menu.buttons_new_world[2].rect.center, clicked=True,
        ))
        self.assertEqual(result, 'start')
        self.assertIsNone(self.menu.new_world_seed)
        self.menu.new_world_seed_text = 'not-a-number'
        result = self.menu.handle_input(FakeInput(
            self.menu.buttons_new_world[2].rect.center, clicked=True,
        ))
        self.assertIsNone(result)
        self.assertTrue(self.menu.menu_status)


if __name__ == '__main__':
    unittest.main()
