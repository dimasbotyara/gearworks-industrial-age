"""Regression checks for the actual menu and storage rendering paths."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest
from types import SimpleNamespace

import pygame
from buildings.storage import Storage
from config import DEFAULT_SETTINGS, ItemType
from core.camera import Camera
from entities.inventory import Inventory
from renderer.building_renderer import BuildingRenderer
from ui.menu import MainMenu
from world.grid import Grid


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

    def test_fast_zoom_out_rebuilds_visible_chunks_incrementally(self):
        grid = Grid(dict(DEFAULT_SETTINGS))
        camera = Camera(640, 360)
        camera.snap_to(camera.world_width / 2, camera.world_height / 2)
        camera.zoom = camera.zoom_min
        surface = pygame.Surface((640, 360))

        grid.render(surface, camera)

        min_cx, min_cy, max_cx, max_cy = camera.get_visible_chunk_range()
        visible = [
            grid.get_chunk(cx, cy)
            for cy in range(min_cy, max_cy)
            for cx in range(min_cx, max_cx)
        ]
        self.assertTrue(visible)
        built_first_frame = sum(chunk._surface is not None for chunk in visible)
        self.assertLessEqual(
            built_first_frame, grid.REBUILD_BUDGET_PER_FRAME,
            'a sudden zoom-out must not synchronously rebuild every visible tile',
        )
        for _ in range((len(visible) + grid.REBUILD_BUDGET_PER_FRAME - 1) //
                       grid.REBUILD_BUDGET_PER_FRAME + 2):
            grid.render(surface, camera)
        self.assertTrue(
            all(chunk._surface is not None for chunk in visible),
            'visible chunks should all become cached after a few frames',
        )


if __name__ == '__main__':
    unittest.main()
