"""Tests for menu scene rotation, weighted selection, and drawing."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest
from types import SimpleNamespace

import pygame

from ui.menu import MainMenu
from ui.menu_backgrounds import (
    BACKGROUND_COUNT,
    BACKGROUND_DRAWERS,
    FADE_DURATION,
    SWITCH_INTERVAL,
    background_weight,
    draw_background,
    pick_next_background,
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

    def test_unseen_scenes_have_five_times_the_selection_weight(self):
        seen = {1}
        self.assertEqual(background_weight(1, seen), 1.0)
        self.assertEqual(background_weight(2, seen), 5.0)

        # With scene 1 seen, a roll just past its small weighted bucket
        # lands on the first unseen candidate (scene 2).
        self.assertEqual(
            pick_next_background(0, seen, rng=FixedRng(0.10), count=4), 2,
        )

    def test_rotation_starts_at_seven_seconds_and_crossfades(self):
        game = SimpleNamespace(
            settings={'language': 'ru', 'first_launch': False},
        )
        menu = MainMenu(game)
        surface = pygame.Surface((640, 360))

        menu.update(SWITCH_INTERVAL - 0.01)
        self.assertEqual(menu._bg_current, 0)
        self.assertIsNone(menu._bg_from)

        menu.update(0.01)
        self.assertNotEqual(menu._bg_current, 0)
        self.assertEqual(menu._bg_from, 0)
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
