"""Regression checks for the actual menu and storage rendering paths."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest
from types import SimpleNamespace

import pygame
from buildings.storage import Storage
from config import ItemType
from entities.inventory import Inventory
from renderer.building_renderer import BuildingRenderer
from ui.menu import MainMenu


class RenderSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1280, 720))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_menu_opens_on_first_and_subsequent_launches(self):
        for first_launch in (True, False):
            game = SimpleNamespace(settings={'language': 'ru', 'first_launch': first_launch})
            menu = MainMenu(game)
            self.assertEqual(menu.screen, 'language_select' if first_launch else 'main')
            menu.render(pygame.Surface((1280, 720)))

    def test_storage_renderer_and_fill_fraction(self):
        storage = Storage()
        renderer = BuildingRenderer(SimpleNamespace())
        surface = pygame.Surface((100, 100))
        camera = SimpleNamespace(zoom=1)
        rect = pygame.Rect(10, 10, 64, 64)
        renderer._render_storage(storage, surface, camera, rect)
        storage.inventory.add_item(ItemType.IRON_PLATE, 100)
        self.assertAlmostEqual(storage.inventory.get_fill_percent(), 1 / 48)
        renderer._render_storage(storage, surface, camera, rect)
        self.assertEqual(Inventory(0).get_fill_percent(), 0)


if __name__ == '__main__':
    unittest.main()
