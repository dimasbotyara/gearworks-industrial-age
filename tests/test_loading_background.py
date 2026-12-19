"""Экран генерации использует ту же живую сцену, что и главное меню."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest

import pygame

import core.game as game_module
from config import DEFAULT_SETTINGS, GAME_VERSION
from core.game import Game, GameState
from ui.menu_backgrounds import draw_background


class MemorySettings:
    def save(self, settings):
        pass


class LoadingBackgroundTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.mixer.init()
        self.screen = pygame.display.set_mode((1280, 720))
        settings = dict(DEFAULT_SETTINGS, language='ru', first_launch=False,
                        screen_width=1280, screen_height=720,
                        menu_background='random')
        self.game = Game(self.screen, pygame.time.Clock(), settings,
                         MemorySettings())
        self.game.menu._bg_current = 0
        self.game.menu._bg_from = None
        self.game.menu._bg_timer = 0.0

    def tearDown(self):
        pygame.quit()

    def test_scene_is_shared_with_the_menu(self):
        scene = self.game._loading_background_scene()
        self.assertEqual(scene, self.game.menu.current_background())
        self.assertEqual(scene[0], self.game.menu._bg_current)
        self.assertEqual(scene[1], self.game.menu._bg_timer)

    def test_black_menu_background_falls_back_to_the_gradient(self):
        self.game.settings['menu_bg_mode'] = 'random'
        self.game.settings['menu_bg_scenes'] = []
        self.game.menu._sync_background_options()
        self.assertTrue(self.game.menu._bg_options.blank)
        self.assertIsNone(self.game.menu.current_background())
        self.assertIsNone(self.game._loading_background_scene())
        # Кадр всё равно рисуется: путь «тёмный градиент» остался рабочим.
        self.game._draw_loading_backdrop(1280, 720)
        self.assertEqual(self.screen.get_size(), (1280, 720))

    def test_backdrop_draws_the_scene_under_a_grid_overlay(self):
        self.game.menu._bg_timer = 2.5
        self.game._draw_loading_backdrop(1280, 720)
        produced = self.screen.copy()

        expected = pygame.Surface((1280, 720))
        draw_background(expected, self.game.menu._bg_current, 2.5, 1280, 720)
        expected.blit(self.game._loading_overlay(1280, 720), (0, 0))

        bytes_of = (pygame.image.tobytes if hasattr(pygame.image, 'tobytes')
                    else pygame.image.tostring)
        self.assertEqual(bytes_of(produced, 'RGB'),
                         bytes_of(expected, 'RGB'))

    def test_loading_updates_the_menu_background(self):
        self.game.state = GameState.LOADING
        self.game._loading_done = False
        before = self.game.menu._bg_timer
        self.game.update(0.1)
        self.assertGreater(self.game.menu._bg_timer, before)

    def test_loading_screen_shows_the_current_version(self):
        # Подпись на экране генерации берётся из GAME_VERSION_LABEL.
        from config import GAME_VERSION_LABEL
        self.assertEqual(GAME_VERSION, '0.2.1')
        self.assertIn('0.2.1', GAME_VERSION_LABEL)
        self.assertTrue(game_module.GAME_VERSION_LABEL == GAME_VERSION_LABEL)


if __name__ == '__main__':
    unittest.main()
