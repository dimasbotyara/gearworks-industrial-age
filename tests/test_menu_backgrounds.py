"""Tests for menu scene rotation, cycle selection, and drawing."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest
from random import Random
from types import SimpleNamespace
from unittest.mock import patch

import pygame

from ui.menu import MainMenu
from ui.menu_backgrounds import (
    BACKGROUND_COUNT,
    BACKGROUND_DRAWERS,
    DEFAULT_INTERVAL,
    FADE_DURATION,
    MAX_INTERVAL,
    MIN_INTERVAL,
    SWITCH_INTERVAL,
    build_background_cycle,
    draw_background,
    normalize_interval,
    pick_starting_background,
    read_background_options,
    scenes_from_setting,
    step_interval,
)


class FixedRng:
    def __init__(self, value):
        self.value = value

    def random(self):
        return self.value


class MenuBackgroundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1280, 720))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_all_animated_scenes_are_registered_and_drawable(self):
        self.assertEqual(BACKGROUND_COUNT, len(BACKGROUND_DRAWERS))
        # Ротация меню должна оставаться заметно разнообразной.
        self.assertGreaterEqual(BACKGROUND_COUNT, 20)
        self.assertEqual(len(set(BACKGROUND_DRAWERS)), BACKGROUND_COUNT)
        for index in range(BACKGROUND_COUNT):
            with self.subTest(background=index):
                surface = pygame.Surface((320, 180))
                later_frame = pygame.Surface((320, 180))
                draw_background(surface, index, 0.0)
                draw_background(later_frame, index, 1.7)
                self.assertEqual(surface.get_size(), (320, 180))
                self.assertNotEqual(
                    pygame.image.tobytes(surface, 'RGB'),
                    pygame.image.tobytes(later_frame, 'RGB'),
                    'each scene should visibly animate over time',
                )

    def test_cycle_is_a_shuffled_permutation_of_every_scene(self):
        deck = build_background_cycle(5, rng=Random(7))
        self.assertEqual(sorted(deck), list(range(BACKGROUND_COUNT)))
        self.assertNotEqual(deck[0], 5,
                            'a cycle must not open with the current scene')
        # Разные seed-ы дают разный порядок: цикл действительно случайный.
        orders = {tuple(build_background_cycle(None, rng=Random(seed)))
                  for seed in range(12)}
        self.assertGreater(len(orders), 6)

    def test_cycle_never_starts_with_the_scenes_just_shown(self):
        for seed in range(40):
            deck = build_background_cycle(3, recent=(1,), rng=Random(seed))
            self.assertEqual(sorted(deck), list(range(BACKGROUND_COUNT)))
            self.assertNotIn(deck[0], (1, 3),
                             'the scenes just shown must not come back first')
            self.assertNotIn(deck[1], (1, 3))
        # None и мусор в recent просто игнорируются.
        deck = build_background_cycle(3, recent=(None, -4, 99),
                                      rng=Random(1))
        self.assertEqual(sorted(deck), list(range(BACKGROUND_COUNT)))
        self.assertNotEqual(deck[0], 3)

    def test_cycle_respects_custom_counts(self):
        self.assertEqual(build_background_cycle(0, count=1), [0])
        self.assertEqual(build_background_cycle(0, count=0), [])
        deck = build_background_cycle(0, count=3, rng=Random(2))
        self.assertEqual(sorted(deck), [0, 1, 2])
        self.assertNotEqual(deck[0], 0)

    def test_starting_scene_is_random_and_within_range(self):
        self.assertEqual(pick_starting_background(FixedRng(0.0), 4), 0)
        self.assertEqual(pick_starting_background(FixedRng(0.999), 4), 3)
        self.assertEqual(pick_starting_background(FixedRng(0.5), 4), 2)
        starts = {pick_starting_background(Random(seed)) for seed in range(30)}
        self.assertGreater(len(starts), 1,
                           'the first scene must not be hardcoded')
        for index in starts:
            self.assertTrue(0 <= index < BACKGROUND_COUNT)

    def test_menu_uses_the_random_starting_scene(self):
        with patch('ui.menu.pick_starting_background', return_value=7):
            menu = MainMenu(SimpleNamespace(
                settings={'language': 'ru', 'first_launch': False},
            ))
        self.assertEqual(menu._bg_current, 7)
        self.assertEqual(sorted(menu._bg_deck), list(range(BACKGROUND_COUNT)))
        self.assertNotEqual(menu._bg_deck[0], 7)

    def test_menu_shows_every_scene_once_per_cycle(self):
        menu = MainMenu(SimpleNamespace(
            settings={'language': 'ru', 'first_launch': False},
        ))
        cycle = []
        cycles = []
        order = [menu._bg_current]
        for _ in range(BACKGROUND_COUNT * 4):
            menu._start_next_background()
            if len(menu._bg_deck) == BACKGROUND_COUNT - 1:
                cycles.append(cycle)
                cycle = []
            cycle.append(menu._bg_current)
            order.append(menu._bg_current)
        cycles.append(cycle)
        cycles = [item for item in cycles if item]

        self.assertGreater(len(cycles), 2)
        for cycle in cycles:
            self.assertEqual(len(cycle), BACKGROUND_COUNT)
            self.assertEqual(sorted(cycle), list(range(BACKGROUND_COUNT)),
                             'every scene must be shown once per cycle')

        # Ни одна сцена не повторяется дважды подряд, в том числе на стыке.
        for index in range(1, len(order)):
            self.assertNotEqual(order[index], order[index - 1],
                                'the same scene cannot run twice in a row')

    # ---- Настройки фонов: набор сцен, режим и интервал ----
    def test_cycle_can_be_limited_to_selected_scenes(self):
        selected = (2, 5, 9)
        for seed in range(12):
            deck = build_background_cycle(2, rng=Random(seed),
                                          scenes=selected)
            self.assertEqual(sorted(deck), sorted(selected))
            self.assertNotEqual(deck[0], 2,
                                'the current scene must not open the cycle')
        # Ничего не выбрано — цикла нет (чёрный фон).
        self.assertEqual(build_background_cycle(2, scenes=()), [])
        self.assertEqual(pick_starting_background(Random(3), scenes=()),
                         0)

    def test_starting_scene_stays_inside_the_selected_pool(self):
        selected = (4, 11, 18)
        starts = {pick_starting_background(Random(seed), scenes=selected)
                  for seed in range(20)}
        self.assertTrue(starts <= set(selected), starts)
        self.assertGreater(len(starts), 1)

    def test_scenes_from_setting_normalizes_values(self):
        self.assertEqual(scenes_from_setting(None),
                         tuple(range(BACKGROUND_COUNT)))
        self.assertEqual(scenes_from_setting([]), ())
        self.assertEqual(scenes_from_setting([3, 3, 1, '2']), (1, 2, 3))
        # Мусор и отрицательные индексы приводятся к допустимым сценам.
        self.assertEqual(scenes_from_setting([-1, 'x', None]), (21,))

    def test_interval_normalization_and_steps(self):
        self.assertEqual(normalize_interval(None), DEFAULT_INTERVAL)
        self.assertEqual(normalize_interval('abc'), DEFAULT_INTERVAL)
        self.assertEqual(normalize_interval(0), MIN_INTERVAL)
        self.assertEqual(normalize_interval(999), MAX_INTERVAL)
        self.assertEqual(normalize_interval('4.5'), 4.5)
        self.assertEqual(step_interval(DEFAULT_INTERVAL, +1), 8.0)
        self.assertEqual(step_interval(DEFAULT_INTERVAL, -1), 6.0)
        self.assertEqual(step_interval(MAX_INTERVAL, +1), MAX_INTERVAL)
        self.assertEqual(step_interval(MIN_INTERVAL, -1), MIN_INTERVAL)

    def test_read_background_options_normalizes_settings(self):
        options = read_background_options({})
        self.assertEqual(options.mode, 'random')
        self.assertEqual(options.scene, 0)
        self.assertEqual(len(options.scenes), BACKGROUND_COUNT)
        self.assertEqual(options.interval, DEFAULT_INTERVAL)
        self.assertFalse(options.blank)

        options = read_background_options({
            'menu_bg_mode': 'nonsense',
            'menu_bg_scene': 99,
            'menu_bg_scenes': [],
            'menu_bg_interval': 1,
        })
        self.assertEqual(options.mode, 'random')
        self.assertEqual(options.scene, 99 % BACKGROUND_COUNT)
        self.assertEqual(options.scenes, ())
        self.assertTrue(options.blank)
        self.assertEqual(options.interval, MIN_INTERVAL)

        options = read_background_options({
            'menu_bg_mode': 'single',
            'menu_bg_scene': 4,
            'menu_bg_interval': 25,
        })
        self.assertEqual(options.mode, 'single')
        self.assertFalse(options.random)
        self.assertEqual(options.scene, 4)
        self.assertFalse(options.blank)

    def test_menu_single_mode_keeps_one_scene_without_rotation(self):
        game = SimpleNamespace(settings={
            'language': 'ru', 'first_launch': False,
            'menu_bg_mode': 'single', 'menu_bg_scene': 6,
        })
        menu = MainMenu(game)
        self.assertEqual(menu._bg_current, 6)
        for _ in range(5):
            menu.update(SWITCH_INTERVAL)
            self.assertEqual(menu._bg_current, 6,
                             'single mode must never rotate')
        # Переключение выбранной сцены в настройках сразу меняет фон.
        game.settings['menu_bg_scene'] = 12
        menu.update(0.016)
        self.assertEqual(menu._bg_current, 12)
        self.assertIsNotNone(menu._bg_from, 'the change should crossfade')

    def test_menu_rotates_only_selected_scenes(self):
        selected = [1, 4, 7]
        game = SimpleNamespace(settings={
            'language': 'ru', 'first_launch': False,
            'menu_bg_scenes': list(selected), 'menu_bg_interval': 2.0,
        })
        menu = MainMenu(game)
        self.assertIn(menu._bg_current, selected)
        seen = set()
        for _ in range(30):
            menu.update(2.0)
            seen.add(menu._bg_current)
            self.assertIn(menu._bg_current, selected)
        self.assertEqual(seen, set(selected),
                         'every selected scene should appear')

    def test_menu_interval_from_settings_controls_switching(self):
        game = SimpleNamespace(settings={
            'language': 'ru', 'first_launch': False,
            'menu_bg_interval': 2.0,
        })
        menu = MainMenu(game)
        first = menu._bg_current
        menu.update(1.9)
        self.assertEqual(menu._bg_current, first,
                         '2 s interval must not switch after 1.9 s')
        menu.update(0.2)
        self.assertNotEqual(menu._bg_current, first,
                            '2 s interval must switch after 2.1 s')

        # Более длинный интервал из настроек замедляет ротацию.
        game.settings['menu_bg_interval'] = 20.0
        menu._sync_background_options()
        current = menu._bg_current
        menu.update(5.0)
        self.assertEqual(menu._bg_current, current)

    def test_menu_draws_black_when_nothing_is_selected(self):
        game = SimpleNamespace(settings={
            'language': 'ru', 'first_launch': False,
            'menu_bg_scenes': [],
        })
        menu = MainMenu(game)
        surface = pygame.Surface((320, 180))
        surface.fill((255, 0, 255))
        menu._draw_background(surface)
        self.assertEqual(pygame.image.tobytes(surface, 'RGB'),
                         bytes(320 * 180 * 3),
                         'no selected scenes must leave a black background')
        # И ротация в этом режиме не запускается.
        current = menu._bg_current
        menu.update(SWITCH_INTERVAL * 3)
        self.assertEqual(menu._bg_current, current)

    def test_rotation_starts_at_seven_seconds_and_crossfades(self):
        game = SimpleNamespace(
            settings={'language': 'ru', 'first_launch': False},
        )
        menu = MainMenu(game)
        surface = pygame.Surface((640, 360))

        first = menu._bg_current
        menu.update(SWITCH_INTERVAL - 0.01)
        self.assertEqual(menu._bg_current, first)
        self.assertIsNone(menu._bg_from)

        menu.update(0.01)
        self.assertNotEqual(menu._bg_current, first)
        self.assertEqual(menu._bg_from, first)
        self.assertEqual(menu._bg_transition_elapsed, 0.0)

        menu.update(FADE_DURATION / 2)
        menu.render(surface)
        self.assertEqual(menu._bg_transition_elapsed, FADE_DURATION / 2)

        menu.update(FADE_DURATION / 2)
        self.assertIsNone(menu._bg_from)
        menu.render(surface)

    def test_long_frame_does_not_drift_the_seven_second_schedule(self):
        menu = MainMenu(SimpleNamespace(
            settings={'language': 'ru', 'first_launch': False},
        ))
        # Стартовая сцена и колода случайны: раньше тест требовал
        # ``_bg_current != 0`` после двух интервалов, хотя 0 мог честно
        # выпасть вторым в колоде (и тест падал примерно в 1 запуске из 10).
        # Задаём сцену и колоду явно, чтобы проверять именно расписание.
        menu._bg_current = 0
        menu._bg_previous = None
        menu._bg_deck = [5, 9, 2, 3]
        menu.update(SWITCH_INTERVAL * 2)
        self.assertEqual(menu._bg_switch_timer, 0.0)
        self.assertEqual(menu._bg_current, 9)
        self.assertEqual(menu._bg_from, 5)
        self.assertEqual(menu._bg_transition_elapsed, 0.0)

    def test_backgrounds_cannot_be_switched_by_input(self):
        menu = MainMenu(SimpleNamespace(
            settings={'language': 'ru', 'first_launch': False},
        ))
        current = menu._bg_current
        input_state = SimpleNamespace(
            mouse_screen=(-100, -100),
            mouse_left_pressed=False,
            is_action=lambda action: action in {
                'background_next', 'background_previous',
            },
        )

        menu.handle_input(input_state)

        self.assertEqual(menu._bg_current, current)


if __name__ == '__main__':
    unittest.main()
