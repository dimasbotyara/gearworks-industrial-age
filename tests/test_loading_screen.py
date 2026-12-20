"""Tests for the world-generation screen: timer, stages and transition."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import time
import unittest

import pygame

from config import DEFAULT_SETTINGS, Colors
from core.game import (LOADING_HOLD_TIME, LOADING_SHEEN_COLOR,
                       LOADING_STAGE_LINES, Game, GameState, format_seconds)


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

    # ---- Блик на полосе прогресса ----
    def _bar_geometry(self):
        """Прямоугольник полосы прогресса так же, как его считает экран."""
        sw, sh = self.game.screen.get_size()
        from utils import scale_ui
        panel_w = min(scale_ui(880), sw - scale_ui(80))
        panel_h = min(scale_ui(372), sh - scale_ui(80))
        panel = pygame.Rect(0, 0, max(scale_ui(520), panel_w),
                            max(scale_ui(300), panel_h))
        panel.center = (sw // 2, sh // 2)
        pad = scale_ui(26)
        icon = scale_ui(44)
        stage_y = panel.y + pad + icon + scale_ui(12)
        bar = pygame.Rect(panel.x + pad, stage_y + scale_ui(26),
                          panel.w - pad * 2, scale_ui(22))
        return bar

    def test_sheen_capsule_is_flat_and_round(self):
        """Капсула: плоский цвет (без градиента) и круглые торцы."""
        capsule = self.game._loading_sheen_capsule(138, 22)
        w, h = capsule.get_size()
        for corner in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
            self.assertEqual(capsule.get_at(corner)[3], 0,
                             'торцы капсулы должны быть скруглены')
        middle = capsule.get_at((w // 2, h // 2))
        self.assertEqual(tuple(middle[:3]), tuple(LOADING_SHEEN_COLOR[:3]))
        self.assertEqual(middle[3], LOADING_SHEEN_COLOR[3])
        self.assertGreaterEqual(middle[3], 150, 'блик должен быть плотным')
        self.assertLess(middle[3], 230, 'блик не должен пересвечивать')
        # Gruvbox yellow, а не белый: синий канал сильно ниже красного.
        self.assertLess(middle[2], middle[0] - 120)
        self.assertNotEqual(tuple(middle[:3]), (255, 255, 255))

    def test_sheen_is_a_flat_rectangle_without_gradient(self):
        """Внутри блика нет градиента — ровный прямоугольник, как раньше."""
        self._start_loading()
        self.game._loading_progress = 0.42
        self.game._loading_message = 'x'
        self.game._loading_anim = 1.2
        self.game.render()
        bar = self._bar_geometry()
        y = bar.centery
        colors = {tuple(self.screen.get_at((x, y))[:3])
                  for x in range(bar.left + 2, bar.x + int(bar.w * 0.42))}
        # Ровно два цвета: заливка и блик, никаких промежуточных оттенков.
        self.assertEqual(len(colors), 2, f'градиент внутри блика: {colors}')
        sheen = max(colors, key=lambda c: c[1])
        self.assertLess(sheen[2], sheen[0] - 100,
                        'блик должен оставаться жёлтым, а не белым')

    def test_sheen_cache_is_reused(self):
        first = self.game._loading_sheen_capsule(800, 22)
        second = self.game._loading_sheen_capsule(800, 22)
        self.assertIs(first, second,
                      'капсула не должна пересобираться каждый кадр')

    def test_sheen_runs_along_the_whole_bar_without_leaking(self):
        """Блик виден по всей полосе, но не выходит за её скругления."""
        self._start_loading()
        self.game._loading_progress = 0.42
        self.game._loading_message = 'x'
        self.game._loading_anim = 0.0
        self.game.render()
        clean = pygame.image.tobytes(self.screen, 'RGB')

        bar = self._bar_geometry()
        sw, _sh = self.screen.get_size()
        changed_on_bar = 0
        changed_outside = 0
        for anim in (0.0, 0.6, 1.2, 2.0, 3.0, 3.6):
            self.game._loading_anim = anim
            self.game.render()
            shot = pygame.image.tobytes(self.screen, 'RGB')
            for y in range(bar.top - 8, bar.bottom + 8):
                for x in range(bar.left - 8, bar.right + 8):
                    i = (y * sw + x) * 3
                    if shot[i:i + 3] == clean[i:i + 3]:
                        continue
                    if bar.collidepoint(x, y):
                        changed_on_bar += 1
                    else:
                        changed_outside += 1
        self.assertEqual(changed_outside, 0,
                         'блик не должен выходить за полосу')
        self.assertGreater(changed_on_bar, 5000,
                           'блик должен быть заметен на полосе')

    def test_sheen_is_visible_from_the_first_frame(self):
        """Генерация бывает короткой — блик ждать не должен."""
        self._start_loading()
        self.game._loading_progress = 0.42
        self.game._loading_message = 'x'
        self.game._loading_anim = 0.0
        self.game.render()
        bar = self._bar_geometry()
        y = bar.centery
        accent = Colors.UI_ACCENT
        track = Colors.UI_BG_LIGHT
        lit = 0
        for x in range(bar.left + 2, bar.x + int(bar.w * 0.42)):
            color = tuple(self.screen.get_at((x, y))[:3])
            if color not in (accent, track):
                lit += 1
        self.assertGreater(lit, 20,
                           'с первого кадра на заливке должен быть блик')

    def test_sheen_stays_inside_the_rounded_bar_at_full_progress(self):
        """Полная полоса: блик не закрашивает углы скругления."""
        self._start_loading()
        self.game._loading_progress = 1.0
        self.game._loading_done = True
        self.game._loading_message = 'x'
        bar = self._bar_geometry()

        # Углы рамки всегда вне скругления, поэтому не должны меняться.
        corners = [(bar.left, bar.top), (bar.right - 1, bar.top),
                   (bar.left, bar.bottom - 1), (bar.right - 1, bar.bottom - 1)]

        self.game._loading_anim = 0.0
        self.game.render()
        clean = [tuple(self.screen.get_at(corner)[:3]) for corner in corners]

        for anim in (0.0, 1.6, 3.2, 3.9, 4.4):
            self.game._loading_anim = anim
            self.game.render()
            moved = [tuple(self.screen.get_at(corner)[:3]) for corner in corners]
            self.assertEqual(clean, moved,
                             'в углах скругления блик рисоваться не должен')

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
