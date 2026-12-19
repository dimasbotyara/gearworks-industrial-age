"""Tests for the menu-background picker (Settings → Graphics → backgrounds)."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest
from types import SimpleNamespace

import pygame

from core.translations import set_language
from ui.menu_backgrounds import (BACKGROUND_COUNT, MAX_INTERVAL,
                                 read_background_options)
from ui.settings_screen import SettingsScreen


class FakeInput:
    """Минимальный InputManager: клик мышью без клавиш."""

    def __init__(self, mouse=(0, 0), clicked=False):
        self.mouse_screen = mouse
        self.mouse_left_pressed = clicked
        self.mouse_left = clicked
        self.mouse_wheel = 0
        self.capture_armed = False
        self.text_input_active = False
        self.text_buffer = ''

    def is_action(self, _name):
        return False

    def get_action(self, _name):
        return None

    def start_text_input(self, *_args, **_kwargs):
        self.text_input_active = True

    def stop_text_input(self):
        self.text_input_active = False

    def binding_for(self, _action):
        return 0

    def reload_bindings(self):
        pass


class MenuBackgroundPickerTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.screen = pygame.display.set_mode((1280, 720))
        set_language('en')
        self.saves = 0
        self.game = self._make_game()
        self.settings_screen = SettingsScreen(self.game)
        self.settings_screen.tab = 'graphics'
        self.settings_screen._layout_key = None
        self.settings_screen._ensure_layout()
        self.picker = self.settings_screen.menu_bg

    def tearDown(self):
        pygame.quit()

    def _make_game(self, **overrides):
        settings = {'language': 'en', 'first_launch': False, **overrides}
        game = SimpleNamespace(settings=settings, screen=self.screen)
        game.mark_settings_dirty = self._mark_dirty
        return game

    def _mark_dirty(self):
        self.saves += 1

    def _open(self):
        self.picker.open()
        self.assertTrue(self.picker.active)

    def _row(self):
        for row in self.settings_screen._rows:
            if row['id'] == 'act_menu_bg':
                return row
        return None

    # ---- Строка в настройках ----
    def test_graphics_tab_has_menu_background_row(self):
        row = self._row()
        self.assertIsNotNone(row, 'the graphics tab needs a backgrounds row')
        self.assertEqual(row['kind'], 'action')
        self.assertEqual(row['action'], 'menu_bg')
        self.assertIn('22/22', row['get']())

    def test_row_summary_reflects_mode_and_selection(self):
        row = self._row()
        self.assertIn('Random', row['get']())
        self.game.settings['menu_bg_scenes'] = [1, 2]
        self.game.settings['menu_bg_interval'] = 12.0
        summary = row['get']()
        self.assertIn('2/22', summary)
        self.assertIn('12', summary)
        self.game.settings['menu_bg_scenes'] = []
        self.assertIn('black', row['get']().lower())
        self.game.settings['menu_bg_mode'] = 'single'
        self.game.settings['menu_bg_scene'] = 3
        self.assertIn('Always', row['get']())

    def test_clicking_the_row_opens_the_overlay(self):
        row = self._row()
        rect = self.settings_screen._row_screen_rect(row)
        inp = FakeInput(mouse=rect.center, clicked=True)
        self.settings_screen.handle_input(inp)
        self.assertTrue(self.picker.active)

    def test_escape_closes_the_overlay(self):
        self._open()
        inp = FakeInput()
        inp.is_action = lambda name: name == 'escape'
        result = self.picker.handle_input(inp)
        self.assertEqual(result, 'close')
        self.assertFalse(self.picker.active)

    # ---- Галочки сцен ----
    def test_toggling_a_scene_updates_the_setting(self):
        self._open()
        self.picker.toggle_scene(3)
        stored = self.game.settings['menu_bg_scenes']
        self.assertNotIn(3, stored)
        self.assertEqual(len(stored), BACKGROUND_COUNT - 1)
        self.picker.toggle_scene(3)
        self.assertIn(3, self.game.settings['menu_bg_scenes'])
        self.assertEqual(len(self.game.settings['menu_bg_scenes']),
                         BACKGROUND_COUNT)
        self.assertGreater(self.saves, 0, 'changes must be marked for saving')

    def test_all_and_none_buttons(self):
        self._open()
        self.picker.select_none()
        self.assertEqual(self.game.settings['menu_bg_scenes'], [])
        self.assertTrue(read_background_options(self.game.settings).blank)

        self.picker.select_all()
        self.assertEqual(sorted(self.game.settings['menu_bg_scenes']),
                         list(range(BACKGROUND_COUNT)))
        self.assertFalse(read_background_options(self.game.settings).blank)

    def test_clicking_a_preview_toggles_it_in_random_mode(self):
        self._open()
        index, rect = self.picker._rects['tiles'][5]
        self.assertEqual(index, 5)
        self.picker.handle_input(FakeInput(mouse=rect.center, clicked=True))
        self.assertNotIn(index, self.game.settings['menu_bg_scenes'])
        self.picker.handle_input(FakeInput(mouse=rect.center, clicked=True))
        self.assertIn(index, self.game.settings['menu_bg_scenes'])

    # ---- Режим и интервал ----
    def test_single_mode_click_selects_one_scene(self):
        self._open()
        self.picker.set_mode('single')
        index, rect = self.picker._rects['tiles'][11]
        self.picker.handle_input(FakeInput(mouse=rect.center, clicked=True))
        options = read_background_options(self.game.settings)
        self.assertEqual(options.mode, 'single')
        self.assertEqual(options.scene, 11)

    def test_mode_buttons_switch_mode(self):
        self._open()
        for mode, rect in self.picker._rects['modes']:
            self.picker.handle_input(FakeInput(mouse=rect.center, clicked=True))
            self.assertEqual(self.game.settings['menu_bg_mode'], mode)

    def test_interval_buttons_step_and_clamp(self):
        self._open()
        settings = self.game.settings
        self.picker.change_interval(+1)
        self.assertEqual(settings['menu_bg_interval'], 8.0)
        self.picker.change_interval(-1)
        self.assertEqual(settings['menu_bg_interval'], 7.0)
        settings['menu_bg_interval'] = MAX_INTERVAL
        self.picker.change_interval(+1)
        self.assertEqual(settings['menu_bg_interval'], MAX_INTERVAL)

        plus = self.picker._rects['interval_plus']
        settings['menu_bg_interval'] = 10.0
        self.picker.handle_input(FakeInput(mouse=plus.center, clicked=True))
        self.assertEqual(settings['menu_bg_interval'], 12.0)
        minus = self.picker._rects['interval_minus']
        self.picker.handle_input(FakeInput(mouse=minus.center, clicked=True))
        self.assertEqual(settings['menu_bg_interval'], 10.0)

    def test_done_button_and_outside_click_close_the_overlay(self):
        self._open()
        self.picker.handle_input(
            FakeInput(mouse=self.picker._rects['done'].center, clicked=True))
        self.assertFalse(self.picker.active)
        self._open()
        self.picker.handle_input(FakeInput(mouse=(2, 2), clicked=True))
        self.assertFalse(self.picker.active)

    # ---- Отрисовка ----
    def test_overlay_renders_previews_and_stays_cheap(self):
        self._open()
        tiles = self.picker._rects['tiles']
        self.assertEqual(len(tiles), BACKGROUND_COUNT)

        surface = pygame.Surface((1280, 720))
        for _ in range(len(tiles) // 2 + 2):
            self.picker.update(0.016)
        self.assertEqual(len(self.picker._thumbs), BACKGROUND_COUNT,
                         'every preview should be rendered eventually')

        self.picker.render(surface)
        shot = pygame.image.tobytes(surface, 'RGB')
        self.assertNotEqual(shot, bytes(1280 * 720 * 3),
                            'the overlay must actually draw something')
        # Панель тёмная — проверяем, что превью отличаются от подложки.
        self.assertGreater(len(set(shot[3::997])), 12)


if __name__ == '__main__':
    unittest.main()
