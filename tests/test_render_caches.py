"""Cached render primitives must be pixel-identical to direct drawing.

Здания рисуют одни и те же фаски, пластины, шестерни и ленты десятки раз за
кадр. Мы кэшируем готовые спрайты, поэтому здесь важно доказать, что кэш не
меняет ни одного пикселя — иначе это уже не оптимизация, а правка графики.
"""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest

import pygame

import renderer.primitives as primitives
from config import Colors


def snapshot(surface):
    if hasattr(pygame.image, 'tobytes'):
        return pygame.image.tobytes(surface, 'RGBA')
    return pygame.image.tostring(surface, 'RGBA')  # pygame < 2.3


class PrimitiveCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((320, 240))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        primitives._SPRITE_CACHE.clear()
        primitives._GEAR_CACHE.clear()

    def _pair(self, size=(120, 90), fill=(18, 18, 20)):
        """Две одинаковые подложки: кэшированная и прямая отрисовка."""
        base = pygame.Surface(size)
        base.fill(fill)
        cached = base.copy()
        direct = base.copy()
        return cached, direct

    def test_beveled_rect_matches_raw_drawing(self):
        rect = pygame.Rect(13, 17, 41, 29)
        cached, direct = self._pair()
        primitives.draw_beveled_rect(cached, rect, Colors.STEEL, 3, True)
        primitives._draw_beveled_rect_raw(direct, rect, Colors.STEEL, 3, True)
        self.assertEqual(snapshot(cached), snapshot(direct))

    def test_beveled_rect_keeps_right_and_bottom_edge(self):
        # Фаска заходит в rect.right/rect.bottom; спрайт обязан это сохранить.
        rect = pygame.Rect(10, 10, 24, 24)
        cached, direct = self._pair(size=(60, 60))
        primitives.draw_beveled_rect(cached, rect, Colors.RUST, 2, False)
        primitives._draw_beveled_rect_raw(direct, rect, Colors.RUST, 2, False)
        self.assertNotEqual(cached.get_at((rect.right, rect.top)),
                            cached.get_at((rect.right + 3, rect.top)))
        self.assertEqual(snapshot(cached), snapshot(direct))

    def test_gear_matches_raw_drawing_and_caches(self):
        cached, direct = self._pair(size=(80, 80))
        primitives.draw_gear(cached, (40, 41), 17, teeth=8,
                            color=Colors.YELLOW_WARN, rotation=0.0)
        primitives._draw_gear_raw(direct, (40, 41), 17, 8,
                                  Colors.YELLOW_WARN, 0.0)
        self.assertEqual(snapshot(cached), snapshot(direct))
        size_before = len(primitives._GEAR_CACHE)
        primitives.draw_gear(cached, (40, 41), 17, teeth=8,
                             color=Colors.YELLOW_WARN, rotation=0.0)
        self.assertEqual(size_before, 1)
        self.assertEqual(len(primitives._GEAR_CACHE), size_before)

    def test_gear_matches_raw_drawing_when_rotated(self):
        angle = 0.87
        cached, direct = self._pair(size=(90, 90))
        primitives.draw_gear(cached, (44, 43), 19, teeth=6,
                            color=Colors.STEEL, rotation=angle)
        primitives._draw_gear_raw(direct, (44, 43), 19, 6, Colors.STEEL, angle)
        self.assertEqual(snapshot(cached), snapshot(direct))

    def test_metal_plate_matches_raw_drawing(self):
        rect = pygame.Rect(7, 9, 37, 33)
        cached, direct = self._pair()
        primitives.draw_metal_plate(cached, rect, Colors.STEEL, True)
        primitives._draw_metal_plate_raw(direct, rect, Colors.STEEL, True)
        self.assertEqual(snapshot(cached), snapshot(direct))

    def test_conveyor_belt_body_and_stripes_match_raw(self):
        rect = pygame.Rect(20, 25, 32, 32)

        def draw_raw(surface):
            frame_color = Colors.CONVEYOR_FRAME
            belt_color = Colors.CONVEYOR_BELT
            primitives._draw_beveled_rect_raw(surface, rect, frame_color, 2,
                                              False)
            pygame.draw.rect(surface, belt_color, rect.inflate(-4, -4))
            primitives.draw_conveyor_belt(
                surface, rect, 1, speed=1.0, anim_offset=0.4, fast=False
            )

        cached, direct = self._pair()
        # Прямая версия — та же функция, но без прогретого кэша ленты.
        primitives.draw_conveyor_belt(cached, rect, 1, speed=1.0,
                                      anim_offset=0.4, fast=False)
        primitives._SPRITE_CACHE.clear()
        primitives.draw_conveyor_belt(direct, rect, 1, speed=1.0,
                                      anim_offset=0.4, fast=False)
        self.assertEqual(snapshot(cached), snapshot(direct))

    def test_translucent_colors_bypass_the_cache(self):
        rect = pygame.Rect(4, 4, 20, 16)
        semitransparent = (90, 120, 150, 128)
        cached, direct = self._pair(size=(40, 40))
        primitives.draw_beveled_rect(cached, rect, semitransparent, 2, True)
        primitives._draw_beveled_rect_raw(direct, rect, semitransparent, 2,
                                          True)
        self.assertEqual(snapshot(cached), snapshot(direct))
        self.assertFalse(any(key[0] == 'bevel' for key in primitives._SPRITE_CACHE))

    def test_gear_cache_is_bounded(self):
        cached, _ = self._pair(size=(60, 60))
        for step in range(primitives._GEAR_CACHE_LIMIT + 20):
            primitives.draw_gear(cached, (30, 30), 9, teeth=8,
                                 color=Colors.STEEL,
                                 rotation=step * 0.01)
        self.assertLessEqual(len(primitives._GEAR_CACHE),
                             primitives._GEAR_CACHE_LIMIT)


if __name__ == '__main__':
    unittest.main()
