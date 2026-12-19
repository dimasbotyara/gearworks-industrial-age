"""Tests for the world-generation screen: timer, stages and transition."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import time
import unittest

import pygame

from config import DEFAULT_SETTINGS
from core.game import (LOADING_HOLD_TIME, LOADING_STAGE_LINES, Game,
                       GameState, format_seconds)


class MemorySettings:
    """Менеджер настроек, который никогда не пишет файл."""

    def save(self, settings):
        pass


class LoadingScreenTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.mixer.init()
        self.screen = pygame.display.set_mode((1280, 720))
        settings = dict(DEFAULT_SETTINGS, language='ru', first_launch=False,
                        screen_width=1280, screen_height=720)
        self.game = Game(self.screen, pygame.time.Clock(), settings,
                         MemorySettings())

    def tearDown(self):
        pygame.quit()

    def _start_loading(self, elapsed=0.0):
        game = self.game
        game.state = GameState.LOADING
        game._loading_started_at = time.perf_counter() - elapsed
        game._loading_elapsed = elapsed
        game._loading_final_time = None
        game._loading_done = False
        game._loading_error = None
        game._loading_hold = 0.0
        game._loading_stages = []

    # ---- Формат времени ----
    def test_format_seconds_uses_one_decimal(self):
        self.assertEqual(format_seconds(11.456), '11.5')
        self.assertEqual(format_seconds(0), '0.0')
        self.assertEqual(format_seconds(127.04), '127.0')
        self.assertEqual(format_seconds(0.04), '0.0')
        self.assertEqual(format_seconds('abc'), '0.0')
        self.assertEqual(format_seconds(None), '0.0')
        self.assertEqual(format_seconds(-3), '0.0')
        self.assertEqual(format_seconds(float('nan')), '0.0')

    # ---- Таймер ----
    def test_timer_reads_the_real_elapsed_time(self):
        self._start_loading(elapsed=3.25)
        self.game._update_loading(0.016)
        self.assertGreaterEqual(self.game._loading_elapsed, 3.25)
        self.assertLess(self.game._loading_elapsed, 4.25)
        self.assertEqual(self.game.state, GameState.LOADING)
        # Таймер идёт по часам, а не по кадрам: генерация идёт в потоке.
        self.game._loading_started_at = time.perf_counter() - 12.5
        self.game._update_loading(0.016)
        self.assertGreaterEqual(self.game._loading_elapsed, 12.5)
        self.assertLess(self.game._loading_elapsed, 13.5)

    def test_finished_generation_keeps_its_measured_time(self):
        self._start_loading(elapsed=11.53)
        self.game._loading_final_time = 11.53
        self.game._loading_done = True
        # Даже спустя время таймер не «едет» дальше.
        self.game._update_loading(0.3)
        self.assertAlmostEqual(self.game._loading_elapsed, 11.53, places=3)
        self.assertAlmostEqual(self.game._loading_duration(), 11.53, places=3)

    def test_ready_world_waits_before_entering_gameplay(self):
        self._start_loading(elapsed=4.0)
        self.game._loading_final_time = 4.0
        self.game._loading_done = True
        self.game._update_loading(LOADING_HOLD_TIME / 2)
        self.assertEqual(self.game.state, GameState.LOADING,
                         'the screen should show the final time first')
        self.game._update_loading(LOADING_HOLD_TIME)
        self.assertEqual(self.game.state, GameState.PLAYING)
        self.assertAlmostEqual(self.game.last_world_gen_time, 4.0, places=3)

    def test_error_returns_to_menu_without_hold(self):
        self._start_loading(elapsed=2.0)
        self.game._loading_done = True
        self.game._loading_error = 'boom'
        self.game._update_loading(0.016)
        self.assertEqual(self.game.state, GameState.MENU)

    # ---- Этапы ----
    def test_stage_lines_end_with_the_current_stage(self):
        self._start_loading()
        self.game._loading_stages = [f'stage {i}' for i in range(8)]
        self.game._loading_message = 'Generating oil...'
        lines = self.game._loading_stage_lines()
        self.assertEqual(len(lines), LOADING_STAGE_LINES)
        self.assertEqual(lines[-1], ('Generating oil...', True))
        self.assertTrue(all(not current for _text, current in lines[:-1]))
        self.assertEqual(lines[0][0], 'stage 8'.replace('8', '4'),
                         'the oldest stages should scroll away')

    def test_finished_stage_list_has_no_current_line(self):
        self._start_loading()
        self.game._loading_done = True
        self.game._loading_stages = ['a', 'b']
        self.game._loading_message = 'Готово!'
        lines = self.game._loading_stage_lines()
        self.assertTrue(all(not current for _text, current in lines))
        self.assertEqual([text for text, _ in lines], ['a', 'b'])

    # ---- Отрисовка ----
    def test_loading_screen_renders_timer_and_stages(self):
        self._start_loading(elapsed=6.4)
        self.game._loading_progress = 0.62
        self.game._loading_stages = ['Настройка биомов...', 'Генерация озёр...']
        self.game._loading_message = 'Генерация нефти...'
        self.game.render()

        shot = pygame.image.tobytes(self.screen, 'RGB')
        self.assertNotEqual(shot, bytes(1280 * 720 * 3),
                            'the loading screen must not stay blank')
        self.assertGreater(len(set(shot[3::503])), 20,
                           'the screen should draw a panel, a bar and text')

        # Кадр генерации дешёвый: фон кэшируется, рисуется по минимуму.
        start = time.perf_counter()
        for _ in range(20):
            self.game._loading_anim += 0.016
            self.game.render()
        per_frame = (time.perf_counter() - start) / 20
        self.assertLess(per_frame, 0.05,
                        f'loading frame took {per_frame * 1000:.1f} ms')

    def test_loading_screen_fits_small_windows(self):
        small = pygame.display.set_mode((960, 540))
        self.game.screen = small
        self._start_loading(elapsed=2.0)
        self.game._loading_progress = 0.3
        self.game.render()
        self.assertGreater(len(set(pygame.image.tobytes(small, 'RGB')[3::503])),
                           10)


if __name__ == '__main__':
    unittest.main()
