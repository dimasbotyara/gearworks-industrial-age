"""
entities/vehicle_sprites.py — Спрайты автомобиля и танка, вид сверху.

Спрайт рисуется один раз с запасом по разрешению носом вправо, затем
поворачивается и уменьшается: края получаются гладкими под любым углом.
Готовые повороты живут в общем LRU-кэше рендера.
"""
import math

import pygame

from config import Colors, ItemType
from renderer.primitives import _cache_sprite

# Во сколько раз исходник крупнее мировых пикселей.
SUPERSAMPLE = 4
# Шаг поворота: на глаз движение плавное, а кэш остаётся небольшим.
ANGLE_STEP = 3
# Кадров в анимации гусениц.
TRACK_FRAMES = 3
TRACK_LINK = 6

_OUTLINE = (22, 24, 22)


class _Pen:
    """Рисование в мировых пикселях с началом координат в центре спрайта."""

    def __init__(self, width, height):
        self.half_w, self.half_h = width / 2, height / 2
        self.surface = pygame.Surface(
            (width * SUPERSAMPLE, height * SUPERSAMPLE), pygame.SRCALPHA)

    def point(self, x, y):
        return (round((x + self.half_w) * SUPERSAMPLE),
                round((y + self.half_h) * SUPERSAMPLE))

    def rect(self, color, x, y, w, h, radius=0):
        """Прямоугольник по левому верхнему углу."""
        left, top = self.point(x, y)
        pygame.draw.rect(
            self.surface, color,
            (left, top, round(w * SUPERSAMPLE), round(h * SUPERSAMPLE)),
            border_radius=round(radius * SUPERSAMPLE))

    def boxed(self, color, x, y, w, h, radius=0, line=1.0, outline=_OUTLINE):
        """Прямоугольник с тёмным контуром."""
        self.rect(outline, x, y, w, h, radius)
        self.rect(color, x + line, y + line, w - line * 2, h - line * 2,
                  max(0, radius - line))

    def poly(self, color, points, line=0.0, outline=_OUTLINE):
        pixels = [self.point(x, y) for x, y in points]
        pygame.draw.polygon(self.surface, color, pixels)
        if line:
            pygame.draw.polygon(self.surface, outline, pixels,
                                max(1, round(line * SUPERSAMPLE)))

    def line(self, color, start, end, width=1.0):
        pygame.draw.line(self.surface, color, self.point(*start),
                         self.point(*end), max(1, round(width * SUPERSAMPLE)))

    def circle(self, color, x, y, radius, line=0.0):
        pygame.draw.circle(self.surface, color, self.point(x, y),
                           max(1, round(radius * SUPERSAMPLE)),
                           round(line * SUPERSAMPLE))


def _car_body(_frame):
    pen = _Pen(76, 56)
    red, red_light, red_dark = (178, 52, 36), (214, 84, 58), (126, 34, 26)

    # Мосты и колёса выступают за кузов — читается как багги
    for x in (-19, 19):
        pen.rect((52, 54, 58), x - 1.5, -21, 3, 42)
        for y in (-25, 15):
            pen.boxed((36, 36, 40), x - 9, y, 18, 10, 3)
            for tread in range(-6, 8, 4):
                pen.rect((62, 62, 68), x + tread, y + 1.5, 1.4, 7)
    # Бамперы
    pen.boxed(Colors.STEEL_DARK, 28, -15, 6, 30, 2)
    pen.boxed(Colors.STEEL_DARK, -34, -14, 5, 28, 2)
    # Кузов: капот сужается к носу
    hull = [(-30, -14), (-25, -17), (8, -17), (28, -13), (31, -8),
            (31, 8), (28, 13), (8, 17), (-25, 17), (-30, 14)]
    pen.poly(red, hull, 1.2)
    pen.poly(red_light, [(-25, -15.5), (8, -15.5), (27, -11.7),
                         (27, -9.7), (8, -13), (-25, -13)])
    pen.poly(red_dark, [(-25, 15.5), (8, 15.5), (27, 11.7),
                        (27, 9.7), (8, 13), (-25, 13)])
    # Капот: рёбра и воздухозаборник
    pen.line(red_dark, (13, -9), (29, -6), 1)
    pen.line(red_dark, (13, 9), (29, 6), 1)
    pen.boxed((58, 60, 64), 17, -4, 8, 8, 1.5)
    for y in (-1.8, 0.4, 2.6):
        pen.line((112, 116, 120), (18.5, y), (23.5, y), 0.7)
    # Салон: стёкла вокруг крыши
    pen.poly((30, 40, 50), [(-16, -12), (6, -13), (13, -10), (13, 10),
                            (6, 13), (-16, 12)], 1)
    pen.poly((112, 164, 188), [(6, -10.5), (11.5, -8.5), (11.5, 8.5),
                               (6, 10.5)])
    pen.line((208, 234, 242), (7.4, -7.5), (10.2, -2), 1.1)
    pen.rect((78, 118, 138), -15, -9, 3, 18, 1)
    pen.boxed(red, -11, -11, 16, 22, 3)
    pen.rect(red_light, -9, -9.5, 12, 2, 1)
    # Багажник с запаской и канистрой
    pen.circle(_OUTLINE, -23, -5, 6)
    pen.circle((58, 58, 64), -23, -5, 5)
    pen.circle(Colors.STEEL, -23, -5, 2)
    pen.boxed((92, 104, 58), -28, 4, 9, 7, 1)
    pen.line((60, 70, 36), (-26, 6), (-21, 9), 0.9)
    # Фары и стоп-сигналы
    for y in (-10.5, 7):
        pen.boxed((255, 236, 158), 27.5, y, 4, 4, 1, 0.7)
        pen.boxed((222, 40, 30), -31.5, y, 3, 4, 1, 0.7)
    return pen.surface


def _car_gun(_frame):
    pen = _Pen(52, 52)
    pen.boxed((72, 76, 80), 3, -1.8, 19, 3.6, 1, 0.8)
    pen.boxed((44, 46, 50), 18, -2.4, 6, 4.8, 1, 0.8)
    pen.boxed((92, 98, 70), -4, 3, 7, 5, 1, 0.8)
    pen.circle(_OUTLINE, 0, 0, 6)
    pen.circle((86, 92, 96), 0, 0, 5)
    pen.boxed((112, 118, 122), -4, -2.6, 10, 5.2, 1.4, 0.8)
    return pen.surface


def _tank_body(frame):
    pen = _Pen(108, 92)
    green, light, dark = (74, 96, 58), (104, 128, 80), (48, 64, 40)

    # Гусеницы: звенья сдвигаются с кадром, поэтому лента «едет»
    for y in (-40, 23):
        pen.boxed((44, 45, 42), -48, y, 96, 17, 6, 1.4)
        offset = frame * TRACK_LINK / TRACK_FRAMES
        x = -46 + offset
        while x < 45:
            pen.rect((88, 88, 80), x, y + 2, 2.6, 13, 0.6)
            pen.rect((64, 65, 60), x + 2.6, y + 3, 1.2, 11)
            x += TRACK_LINK
    # Корпус со скошенным носом
    pen.poly(green, [(-45, -26), (32, -26), (46, -17), (46, 17), (32, 26),
                     (-45, 26)], 1.5)
    # Надгусеничные полки
    for y, tone in ((-29, light), (23.5, dark)):
        pen.boxed(tone, -43, y, 74, 5.5, 1.2, 0.9)
        for x in (-26, -8, 10):
            pen.line(_OUTLINE, (x, y + 0.8), (x, y + 4.6), 0.7)
    # Лобовой лист
    pen.poly(light, [(31, -22), (44, -14.5), (44, 14.5), (31, 22)])
    pen.line(dark, (31, -22), (31, 22), 1.2)
    for y in (-17.5, 17.5):
        pen.circle(_OUTLINE, 36, y, 3.2)
        pen.circle((250, 228, 150), 36, y, 2.2)
    pen.boxed((60, 64, 58), 34, -8, 6, 16, 1.5, 0.9)
    # Моторный отсек: решётки и выхлоп
    pen.boxed(dark, -42, -17, 17, 34, 2)
    for y in range(-14, 15, 4):
        pen.rect((26, 32, 24), -40, y, 13, 2)
    for y in (-22.5, 18):
        pen.boxed((96, 72, 54), -47, y, 10, 4.5, 1.6, 0.8)
        pen.circle((20, 18, 16), -45, y + 2.2, 1.3)
    # Заклёпки по кромке
    for x in range(-20, 30, 8):
        for y in (-20.5, 20.5):
            pen.circle((128, 150, 104), x, y, 0.9)
    return pen.surface


def _tank_turret(_frame):
    pen = _Pen(132, 60)
    green, light, dark = (82, 106, 64), (118, 144, 92), (52, 70, 44)

    # Ствол с эжектором и дульным тормозом
    pen.boxed((84, 92, 78), 16, -3, 38, 6, 1, 1)
    pen.rect((132, 142, 122), 18, -1.8, 34, 1.2)
    pen.boxed((66, 74, 60), 32, -4.2, 9, 8.4, 2, 1)
    pen.boxed((54, 58, 52), 51, -5, 9, 10, 1.6, 1)
    pen.rect((20, 22, 20), 54, -4, 1.6, 8)
    # Спаренный пулемёт
    pen.boxed((56, 60, 56), 16, 6.5, 15, 2.8, 0.8, 0.7)
    # Башня
    pen.poly(green, [(-18, -15), (6, -18), (19, -10), (22, -5), (22, 5),
                     (19, 10), (6, 18), (-18, 15), (-23, 8), (-23, -8)], 1.5)
    pen.poly(light, [(-17, -13), (5, -16), (17, -9), (15, -7), (5, -12.5),
                     (-17, -10)])
    pen.poly(dark, [(-17, 13), (5, 16), (17, 9), (15, 7), (5, 12.5),
                    (-17, 10)])
    # Ящик на корме башни
    pen.boxed((96, 90, 62), -28, -9, 7, 18, 1.2, 1)
    pen.line((60, 56, 38), (-27, 0), (-22.5, 0), 0.8)
    # Командирский люк и люк заряжающего
    pen.circle(_OUTLINE, -5, -5, 6.6)
    pen.circle((98, 124, 78), -5, -5, 5.6)
    pen.circle(dark, -5, -5, 3.4, 0.9)
    pen.rect((168, 196, 200), -0.8, -6.6, 1.6, 3.2)
    pen.boxed(light, -11, 4, 10, 7.5, 1.6, 0.9)
    pen.line(dark, (-9, 7.7), (-3, 7.7), 0.8)
    # Опознавательный знак
    star = []
    for index in range(10):
        radius = 3.6 if index % 2 == 0 else 1.5
        angle = -math.pi / 2 + index * math.pi / 5
        star.append((9 + math.cos(angle) * radius, math.sin(angle) * radius))
    pen.poly((206, 66, 46), star)
    # Антенна
    pen.line((30, 32, 30), (-16, -11), (-27, -17), 0.6)
    return pen.surface


_PARTS = {
    'car_body': _car_body, 'car_gun': _car_gun,
    'tank_body': _tank_body, 'tank_turret': _tank_turret,
}


def _part(name, angle, zoom, frame=0, shadow=False):
    """Повёрнутая и отмасштабированная деталь из кэша."""
    degrees = round(math.degrees(angle) / ANGLE_STEP) * ANGLE_STEP % 360
    zoom_key = max(1, round(zoom * 32))

    def make():
        source = _cache_sprite(('vehicle-source', name, frame),
                               lambda: _PARTS[name](frame))
        rotated = pygame.transform.rotate(source, -degrees)
        if shadow:
            rotated.fill((0, 0, 0, 90), special_flags=pygame.BLEND_RGBA_MULT)
        scale = zoom_key / 32 / SUPERSAMPLE
        size = (max(1, round(rotated.get_width() * scale)),
                max(1, round(rotated.get_height() * scale)))
        return pygame.transform.smoothscale(rotated, size)

    return _cache_sprite(
        ('vehicle', name, frame, degrees, zoom_key, shadow), make)


def _blit(surface, sprite, x, y):
    surface.blit(sprite, sprite.get_rect(center=(round(x), round(y))))


def draw_vehicle(surface, item_type, sx, sy, angle, weapon_angle, zoom,
                 track_offset=0.0):
    """Нарисовать транспорт с центром в точке экрана (sx, sy)."""
    if item_type == ItemType.TANK:
        frame = int(track_offset / TRACK_LINK * TRACK_FRAMES) % TRACK_FRAMES
        _blit(surface, _part('tank_body', angle, zoom, 0, True),
              sx + 4 * zoom, sy + 5 * zoom)
        _blit(surface, _part('tank_body', angle, zoom, frame), sx, sy)
        _blit(surface, _part('tank_turret', weapon_angle, zoom, 0, True),
              sx + 2 * zoom, sy + 3 * zoom)
        _blit(surface, _part('tank_turret', weapon_angle, zoom), sx, sy)
        return
    _blit(surface, _part('car_body', angle, zoom, 0, True),
          sx + 3 * zoom, sy + 4 * zoom)
    _blit(surface, _part('car_body', angle, zoom), sx, sy)
    # Пулемёт стоит на крыше, чуть позади центра машины.
    _blit(surface, _part('car_gun', weapon_angle, zoom),
          sx - math.cos(angle) * 3 * zoom, sy - math.sin(angle) * 3 * zoom)
