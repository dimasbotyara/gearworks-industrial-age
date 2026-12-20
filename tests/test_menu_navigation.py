"""Tests for the nested play and world-creation menus."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import pygame

from core.translations import set_language
from renderer.lucide_icons import get_lucide_icon
from ui.menu import BUTTON_ICONS, Button, MainMenu


class FakeInput:
    def __init__(self, mouse=(0, 0), clicked=False, escape=False,
                 text_cancel=False):
        self.mouse_screen = mouse
        self.mouse_left_pressed = clicked
        self.mouse_left = clicked
        self.text_input_active = False
        self._escape = escape
        self._text_cancel = text_cancel
        self.callback = None
        self.initial_text = None
        self.text_buffer = ''

    def is_action(self, action):
        return ((action == 'escape' and self._escape)
                or (action == 'text_cancel' and self._text_cancel))

    def start_text_input(self, initial_text='', callback=None):
        self.text_input_active = True
        self.initial_text = initial_text
        self.text_buffer = initial_text
        self.callback = callback

    def stop_text_input(self):
        self.text_input_active = False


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

    def test_play_button_has_a_valid_icon_and_centered_label(self):
        button = Button('Play', 'play', pygame.font.Font(None, 20))
        button.rect = pygame.Rect(100, 100, 400, 56)
        self.assertIsNotNone(get_lucide_icon(BUTTON_ICONS['play'], 20))
        with patch('ui.menu.draw_text') as draw_text:
            button.render(self.surface)
        self.assertEqual(draw_text.call_args.args[2], button.rect.centerx)
        self.assertEqual(draw_text.call_args.kwargs['anchor'], 'center')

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

    def test_multiplayer_address_and_port_use_the_same_input_overlay(self):
        self.menu.screen = 'mp_join'
        address_button = self.menu.buttons_mp_join[0]
        address_input = FakeInput(address_button.rect.center, clicked=True)
        self.menu.handle_input(address_input)
        self.assertEqual(self.menu._mp_editing, 'join_address')
        address_input.text_buffer = '10.0.0.42'
        self.menu.handle_input(address_input)
        self.menu.render(self.surface)
        address_input.callback(address_input.text_buffer)
        self.assertEqual(self.menu.mp_address, '10.0.0.42')
        self.assertIsNone(self.menu._mp_editing)

        port_button = self.menu.buttons_mp_join[1]
        port_input = FakeInput(port_button.rect.center, clicked=True)
        self.menu.handle_input(port_input)
        self.assertEqual(self.menu._mp_editing, 'join_port')
        port_input.text_buffer = '3456'
        self.menu.handle_input(port_input)
        port_input.callback(port_input.text_buffer)
        self.assertEqual(self.menu.mp_port, '3456')

    def test_host_port_uses_modal_input_overlay(self):
        self.menu.screen = 'mp_host'
        port_input = FakeInput(self.menu.buttons_mp_host[0].rect.center,
                               clicked=True)
        self.menu.handle_input(port_input)
        self.assertEqual(self.menu._mp_editing, 'host_port')
        port_input.text_buffer = '4567'
        self.menu.handle_input(port_input)
        self.menu.render(self.surface)
        port_input.callback(port_input.text_buffer)
        self.assertEqual(self.menu.mp_port, '4567')

    def test_escape_cancels_ip_edit_without_leaving_join_screen(self):
        self.menu.screen = 'mp_join'
        old_address = self.menu.mp_address
        inp = FakeInput(self.menu.buttons_mp_join[0].rect.center, clicked=True)
        self.menu.handle_input(inp)
        inp.text_buffer = '10.0.0.42'
        self.menu.handle_input(inp)
        self.menu.handle_input(FakeInput(text_cancel=True))
        self.assertEqual(self.menu.mp_address, old_address)
        self.assertIsNone(self.menu._mp_editing)
        self.assertEqual(self.menu.screen, 'mp_join')

    def test_world_fields_open_a_modal_input_overlay(self):
        name_button = self.menu.buttons_new_world[0]
        inp = FakeInput(name_button.rect.center, clicked=True)
        self.menu.screen = 'new_world'
        self.menu.handle_input(inp)
        self.assertEqual(self.menu._world_editing, 'name')
        inp.text_buffer = 'Copper Ridge'
        self.menu.handle_input(inp)
        self.assertEqual(self.menu._world_edit_buffer, 'Copper Ridge')
        self.menu.render(self.surface)

        # Escape cancels the edit and leaves the world form open.
        self.menu.handle_input(FakeInput(text_cancel=True))
        self.assertIsNone(self.menu._world_editing)
        self.assertEqual(self.menu.screen, 'new_world')
        self.assertEqual(self.menu.new_world_name, 'New World')

    def test_world_menu_actions_use_bundled_icons(self):
        for action in ('open_saves', 'edit_world_name', 'edit_seed',
                       'toggle_cheats', 'create_world'):
            with self.subTest(action=action):
                icon_name = BUTTON_ICONS[action]
                self.assertIsNotNone(get_lucide_icon(icon_name, 20))

    def test_world_form_defaults_to_random_seed_and_returns_world_options(self):
        self.menu.screen = 'new_world'
        self.assertEqual(self.menu.new_world_seed_text, '')
        inp = FakeInput(self.menu.buttons_new_world[0].rect.center, clicked=True)
        self.menu.handle_input(inp)
        inp.callback('Copper Valley')
        inp = FakeInput(self.menu.buttons_new_world[1].rect.center, clicked=True)
        self.menu.handle_input(inp)
        inp.callback('314159')
        result = self.menu.handle_input(FakeInput(
            self.menu.buttons_new_world[3].rect.center, clicked=True,
        ))
        self.assertEqual(result, 'start')
        self.assertEqual(self.menu.new_world_name, 'Copper Valley')
        self.assertEqual(self.menu.new_world_seed, 314159)
        self.assertEqual(self.game.settings['last_world_name'], 'Copper Valley')

    def test_empty_seed_is_random_and_invalid_seed_is_rejected(self):
        self.menu.screen = 'new_world'
        result = self.menu.handle_input(FakeInput(
            self.menu.buttons_new_world[3].rect.center, clicked=True,
        ))
        self.assertEqual(result, 'start')
        self.assertIsNone(self.menu.new_world_seed)
        self.menu.new_world_seed_text = 'not-a-number'
        result = self.menu.handle_input(FakeInput(
            self.menu.buttons_new_world[3].rect.center, clicked=True,
        ))
        self.assertIsNone(result)
        self.assertTrue(self.menu.menu_status)

    def test_cheats_toggle_is_optional_and_carried_to_world_start(self):
        self.menu.screen = 'new_world'
        toggle = self.menu.buttons_new_world[2]
        self.click(toggle)
        self.assertTrue(self.menu.new_world_cheats)
        self.assertEqual(self.menu.buttons_new_world[2].action, 'toggle_cheats')
        result = self.menu.handle_input(FakeInput(
            self.menu.buttons_new_world[3].rect.center, clicked=True,
        ))
        self.assertEqual(result, 'start')
        self.assertTrue(self.menu.new_world_cheats)


if __name__ == '__main__':
    unittest.main()
