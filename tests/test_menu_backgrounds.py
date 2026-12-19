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
    FADE_DURATION,
    SWITCH_INTERVAL,
    build_background_cycle,
    draw_background,
    pick_starting_background,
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
        self.assertEqual(build_background_cycle(0, count=1), [])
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
        menu.update(SWITCH_INTERVAL * 2)
        self.assertEqual(menu._bg_switch_timer, 0.0)
        self.assertNotEqual(menu._bg_current, 0)
        self.assertIsNotNone(menu._bg_from)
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
