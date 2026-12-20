"""
renderer/primitives.py — Библиотека графических примитивов для детализированной отрисовки.
Градиенты, тени, свечение, 3D-эффекты, детали машин.
"""
import pygame
import math
from collections import OrderedDict
from typing import Tuple, List
from config import Colors


# ============================================================
# БАЗОВЫЕ ПРИМИТИВЫ С ГРАДИЕНТАМИ
# ============================================================

def draw_gradient_rect(surface: pygame.Surface, rect: pygame.Rect,
                       color_top: Tuple[int, int, int],
                       color_bottom: Tuple[int, int, int],
                       alpha: int = 255):
    """Прямоугольник с вертикальным градиентом."""
    if rect.height <= 0:
        return

    def make():
        temp_surf = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
        for y in range(rect.height):
            ratio = y / rect.height
            r = int(color_top[0] * (1 - ratio) + color_bottom[0] * ratio)
            g = int(color_top[1] * (1 - ratio) + color_bottom[1] * ratio)
            b = int(color_top[2] * (1 - ratio) + color_bottom[2] * ratio)
            pygame.draw.line(temp_surf, (r, g, b, alpha), (0, y), (rect.width, y))
        return temp_surf

    # Градиент зависит только от размера и цветов — строим его один раз.
    key = ('grad', rect.width, rect.height, tuple(color_top),
           tuple(color_bottom), alpha)
    surface.blit(_cache_sprite(key, make), rect.topleft)


def draw_gradient_circle(surface: pygame.Surface, center: Tuple[int, int],
                         radius: int, color_center: Tuple[int, int, int],
                         color_edge: Tuple[int, int, int], alpha: int = 255):
    """Круг с радиальным градиентом."""
    if radius <= 0:
        return

    # Store the exact original pixels, without quantizing colours or alpha.
    # The shared cache is bounded by both entry count and surface memory.
    key = ('gradient_circle', radius, tuple(color_center), tuple(color_edge), alpha)

    def make_sprite():
        size = radius * 2
        sprite = pygame.Surface((size, size), pygame.SRCALPHA)
        for r in range(radius, 0, -1):
            ratio = r / radius
            red = int(color_center[0] * (1 - ratio) + color_edge[0] * ratio)
            green = int(color_center[1] * (1 - ratio) + color_edge[1] * ratio)
            blue = int(color_center[2] * (1 - ratio) + color_edge[2] * ratio)
            pygame.draw.circle(sprite, (red, green, blue, alpha),
                               (radius, radius), r)
        return sprite

    surface.blit(_cache_sprite(key, make_sprite),
                 (center[0] - radius, center[1] - radius))


# Кэш готовых SRCALPHA-спрайтов. Частицы, пар и свечение рисуются десятки раз
# за кадр; раньше каждый вызов создавал новую поверхность (аллокация + заливка
# на каждый кадр и каждую частицу). Ключи квантуются, чтобы кэш оставался мал.
_SPRITE_CACHE_LIMIT = 4096
# Бюджет памяти: крупные спрайты (здания при зуме 3x) весят сотни КБ.
_SPRITE_CACHE_BYTES_LIMIT = 48 * 1024 * 1024
_sprite_cache_bytes = 0


class _SpriteCache(OrderedDict):
    """Кэш спрайтов с вытеснением самых старых записей (LRU).

    Раньше при переполнении кэш очищался целиком. Дым работающей буровой
    добавляет сотни новых ключей (размер/оттенок/прозрачность), выбивал кэш
    за лимит, и тогда ВСЕ здания заново строили свои пластины, фаски и тени —
    кадр мог просесть в разы. Теперь вытесняются только давно не
    использованные спрайты, а горячие (пластины зданий, тени, фаски) остаются.
    """

    def clear(self):
        global _sprite_cache_bytes
        super().clear()
        _sprite_cache_bytes = 0


_SPRITE_CACHE: '_SpriteCache' = _SpriteCache()


def _cache_sprite(key, factory):
    global _sprite_cache_bytes
    surf = _SPRITE_CACHE.get(key)
    if surf is not None:
        _SPRITE_CACHE.move_to_end(key)
        return surf

    surf = factory()
    size_bytes = surf.get_width() * surf.get_height() * 4
    while _SPRITE_CACHE and (
            len(_SPRITE_CACHE) >= _SPRITE_CACHE_LIMIT or
            _sprite_cache_bytes + size_bytes > _SPRITE_CACHE_BYTES_LIMIT):
        _, evicted = _SPRITE_CACHE.popitem(last=False)
        _sprite_cache_bytes -= evicted.get_width() * evicted.get_height() * 4
    _SPRITE_CACHE[key] = surf
    _sprite_cache_bytes += size_bytes
    return surf


def get_alpha_circle(radius: int, color: Tuple[int, int, int],
                     alpha: int) -> pygame.Surface:
    """Кэшированный круг заданного цвета и прозрачности (радиус в пикселях).

    Прозрачность квантуется до шага 8: для дыма и пара это незаметно.
    """
    radius = max(1, int(radius))
    alpha_q = max(0, min(255, int(alpha))) & ~7

    def make():
        surf = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
        pygame.draw.circle(surf, (*color, alpha_q), (radius, radius), radius)
        return surf

    return _cache_sprite(('circle', radius, tuple(color), alpha_q), make)


def _glow_sprite(radius: int, color: Tuple[int, int, int],
                 intensity: float) -> pygame.Surface:
    steps = 5
    key_i = max(0, min(32, int(round(intensity * 32))))

    def make():
        size = radius * 2
        glow_surf = pygame.Surface((size, size), pygame.SRCALPHA)
        inten = key_i / 32.0
        for i in range(steps):
            r = radius - (i * radius // steps)
            alpha = int(255 * inten * (1 - i / steps))
            pygame.draw.circle(glow_surf, (*color, alpha), (radius, radius), r)
        return glow_surf

    return _cache_sprite(('glow', radius, tuple(color), key_i), make)


def draw_glow(surface: pygame.Surface, center: Tuple[int, int],
              radius: int, color: Tuple[int, int, int], intensity: float = 0.5):
    """Эффект свечения (мягкое размытие)."""
    if radius <= 0:
        return

    glow_surf = _glow_sprite(int(radius), color, intensity)
    surface.blit(glow_surf, (center[0] - radius, center[1] - radius))


def draw_shadow(surface: pygame.Surface, rect: pygame.Rect,
                offset: Tuple[int, int] = (2, 2), blur: int = 4,
                alpha: int = 80):
    """Мягкая тень под объектом."""
    def make():
        shadow_surf = pygame.Surface(
            (rect.width + blur * 2, rect.height + blur * 2), pygame.SRCALPHA)
        shadow_rect = pygame.Rect(blur, blur, rect.width, rect.height)
        for i in range(blur):
            a = int(alpha * (1 - i / blur))
            pygame.draw.rect(shadow_surf, (0, 0, 0, a),
                             shadow_rect.inflate(i * 2, i * 2))
        return shadow_surf

    shadow_surf = _cache_sprite(('shadow', rect.width, rect.height, blur, alpha),
                                make)
    surface.blit(shadow_surf, (rect.x + offset[0] - blur,
                               rect.y + offset[1] - blur))


def draw_beveled_rect(surface: pygame.Surface, rect: pygame.Rect,
                      color: Tuple[int, int, int], bevel_size: int = 2,
                      raised: bool = True):
    """Прямоугольник с 3D-фаской (как в Factorio)."""
    if rect.width <= 0 or rect.height <= 0 or len(color) != 3:
        _draw_beveled_rect_raw(surface, rect, color, bevel_size, raised)
        return

    # Фаски одинакового размера и цвета рисуются десятки раз за кадр
    # (каждое здание — на каждом кадре). Готовый спрайт живёт в кэше.
    width, height = rect.width, rect.height
    key = ('bevel', width, height, tuple(color), bevel_size, raised)

    def make():
        # Кадр на пиксель больше: полигоны фаски заходят в правый/нижний
        # край прямоугольника (rect.right, rect.bottom), как и раньше.
        sprite = pygame.Surface((width + 1, height + 1), pygame.SRCALPHA)
        _draw_beveled_rect_raw(sprite, pygame.Rect(0, 0, width, height),
                               color, bevel_size, raised)
        return sprite

    surface.blit(_cache_sprite(key, make), rect.topleft)


def _draw_beveled_rect_raw(surface: pygame.Surface, rect: pygame.Rect,
                           color: Tuple[int, int, int], bevel_size: int = 2,
                           raised: bool = True):
    """Прямая отрисовка фаски (используется кэшем и прозрачными цветами)."""
    pygame.draw.rect(surface, color, rect)

    # Светлые грани (верх, лево)
    light = tuple(min(255, c + 40) for c in color)
    dark = tuple(max(0, c - 40) for c in color)

    top_color = light if raised else dark
    bottom_color = dark if raised else light

    # Верхняя грань
    points_top = [
        rect.topleft,
        (rect.right, rect.top),
        (rect.right - bevel_size, rect.top + bevel_size),
        (rect.left + bevel_size, rect.top + bevel_size),
    ]
    pygame.draw.polygon(surface, top_color, points_top)

    # Левая грань
    points_left = [
        rect.topleft,
        (rect.left + bevel_size, rect.top + bevel_size),
        (rect.left + bevel_size, rect.bottom - bevel_size),
        (rect.left, rect.bottom),
    ]
    pygame.draw.polygon(surface, top_color, points_left)

    # Нижняя грань
    points_bottom = [
        (rect.left, rect.bottom),
        (rect.left + bevel_size, rect.bottom - bevel_size),
        (rect.right - bevel_size, rect.bottom - bevel_size),
        (rect.right, rect.bottom),
    ]
    pygame.draw.polygon(surface, bottom_color, points_bottom)

    # Правая грань
    points_right = [
        (rect.right, rect.top),
        (rect.right, rect.bottom),
        (rect.right - bevel_size, rect.bottom - bevel_size),
        (rect.right - bevel_size, rect.top + bevel_size),
    ]
    pygame.draw.polygon(surface, bottom_color, points_right)


# ============================================================
# ДЕТАЛИ МАШИН
# ============================================================

def draw_metal_plate(surface: pygame.Surface, rect: pygame.Rect,
                     color: Tuple[int, int, int] = Colors.STEEL,
                     rivets: bool = True):
    """Металлическая пластина с заклёпками."""
    if rect.width <= 0 or rect.height <= 0 or len(color) != 3:
        _draw_metal_plate_raw(surface, rect, color, rivets)
        return

    width, height = rect.width, rect.height
    key = ('metal_plate', width, height, tuple(color), rivets)

    def make():
        sprite = pygame.Surface((width, height), pygame.SRCALPHA)
        _draw_metal_plate_raw(sprite, pygame.Rect(0, 0, width, height),
                              color, rivets)
        return sprite

    surface.blit(_cache_sprite(key, make), rect.topleft)


def _draw_metal_plate_raw(surface: pygame.Surface, rect: pygame.Rect,
                          color: Tuple[int, int, int] = Colors.STEEL,
                          rivets: bool = True):
    """Прямая отрисовка пластины (используется кэшем)."""
    # Градиент металла
    light = tuple(min(255, c + 30) for c in color)
    dark = tuple(max(0, c - 30) for c in color)
    draw_gradient_rect(surface, rect, light, dark)

    # Рамка
    pygame.draw.rect(surface, Colors.STEEL_DARK, rect, 1)

    # Заклёпки по углам
    if rivets and rect.width >= 8 and rect.height >= 8:
        rivet_color = tuple(max(0, c - 50) for c in color)
        rivet_r = max(1, min(rect.width, rect.height) // 10)

        corners = [
            (rect.left + rivet_r * 2, rect.top + rivet_r * 2),
            (rect.right - rivet_r * 2, rect.top + rivet_r * 2),
            (rect.left + rivet_r * 2, rect.bottom - rivet_r * 2),
            (rect.right - rivet_r * 2, rect.bottom - rivet_r * 2),
        ]

        for cx, cy in corners:
            pygame.draw.circle(surface, rivet_color, (cx, cy), rivet_r)
            pygame.draw.circle(surface, color, (cx, cy), rivet_r, 1)


# Кэш шестерён. Раньше ключом было точное значение угла: у работающей буровой
# или цеха угол менялся каждый кадр, спрайт строился заново каждый кадр, а
# кэш на 96 записей при этом сбрасывался целиком. Угол квантуется, поэтому
# вращающаяся шестерня переиспользует готовые спрайты.
_GEAR_CACHE: 'OrderedDict' = OrderedDict()
# Вращение квантуется на 128 шагов: шаг 2.8°, при вращении бура/сборщика
# незаметно, зато вместо новой поверхности каждый кадр спрайт переиспользуется.
_GEAR_ROTATION_STEPS = 128
# 128 шагов на каждую форму шестерни — лимит должен быть выше, иначе кэш
# вытеснял бы сам себя и снова строил спрайт в каждом кадре.
_GEAR_CACHE_LIMIT = 512


def _gear_rotation_bucket(rotation: float) -> int:
    return int(round((rotation % math.tau) / math.tau * _GEAR_ROTATION_STEPS)
               ) % _GEAR_ROTATION_STEPS


def draw_gear(surface: pygame.Surface, center: Tuple[int, int],
              radius: int, teeth: int = 8, color: Tuple[int, int, int] = Colors.STEEL,
              rotation: float = 0.0):
    """Шестерня (для механизмов)."""
    if radius <= 0 or len(color) != 3:
        _draw_gear_raw(surface, center, radius, teeth, color, rotation)
        return

    bucket = _gear_rotation_bucket(rotation)
    key = (radius, teeth, tuple(color), bucket)
    sprite = _GEAR_CACHE.get(key)
    if sprite is None:
        size = radius * 2 + 4
        sprite = pygame.Surface((size, size), pygame.SRCALPHA)
        _draw_gear_raw(sprite, (size // 2, size // 2), radius, teeth, color,
                       bucket / _GEAR_ROTATION_STEPS * math.tau)
        while len(_GEAR_CACHE) >= _GEAR_CACHE_LIMIT:
            _GEAR_CACHE.popitem(last=False)
        _GEAR_CACHE[key] = sprite
    else:
        _GEAR_CACHE.move_to_end(key)

    # Центр спрайта совпадает с центром шестерни, поэтому блит сдвигаем ровно
    # на половину размера — координаты остаются целыми и пиксели не «плывут».
    half = sprite.get_width() // 2
    surface.blit(sprite, (center[0] - half, center[1] - half))


def _draw_gear_raw(surface: pygame.Surface, center: Tuple[int, int],
                   radius: int, teeth: int = 8,
                   color: Tuple[int, int, int] = Colors.STEEL,
                   rotation: float = 0.0):
    """Прямая отрисовка шестерни (используется кэшем)."""
    inner_r = int(radius * 0.6)

    # Основной круг
    pygame.draw.circle(surface, color, center, inner_r)
    pygame.draw.circle(surface, Colors.STEEL_DARK, center, inner_r, 2)

    # Зубья
    angle_step = (2 * math.pi) / teeth
    for i in range(teeth):
        angle = rotation + i * angle_step

        # Внешняя точка зуба
        x1 = center[0] + int(math.cos(angle) * radius)
        y1 = center[1] + int(math.sin(angle) * radius)

        # Внутренние точки зуба
        angle_left = angle - angle_step * 0.2
        angle_right = angle + angle_step * 0.2

        x2 = center[0] + int(math.cos(angle_left) * inner_r)
        y2 = center[1] + int(math.sin(angle_left) * inner_r)
        x3 = center[0] + int(math.cos(angle_right) * inner_r)
        y3 = center[1] + int(math.sin(angle_right) * inner_r)

        pygame.draw.polygon(surface, color, [(x1, y1), (x2, y2), (x3, y3)])
        pygame.draw.polygon(surface, Colors.STEEL_DARK, [(x1, y1), (x2, y2), (x3, y3)], 1)

    # Центральная ось
    center_r = max(2, radius // 5)
    pygame.draw.circle(surface, Colors.STEEL_DARK, center, center_r)


def draw_pipe_segment(surface: pygame.Surface, start: Tuple[int, int],
                      end: Tuple[int, int], width: int,
                      color: Tuple[int, int, int] = Colors.STEEL,
                      fluid_color: Tuple[int, int, int] = None,
                      flow: float = 0.0):
    """Труба с жидкостью внутри."""
    # Внешняя труба
    pygame.draw.line(surface, Colors.STEEL_DARK, start, end, width + 2)
    pygame.draw.line(surface, color, start, end, width)

    # Жидкость внутри (анимация flow 0..1)
    if fluid_color and flow > 0:
        fluid_width = max(1, width - 4)

        # Рисуем сегменты жидкости
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        length = math.sqrt(dx * dx + dy * dy)

        if length > 0:
            segments = max(1, int(length / 10))
            for i in range(segments):
                t = (i / segments + flow) % 1.0
                x = int(start[0] + dx * t)
                y = int(start[1] + dy * t)

                x2 = int(start[0] + dx * min(1.0, t + 0.3))
                y2 = int(start[1] + dy * min(1.0, t + 0.3))

                alpha = int(200 * (1 - abs(t - 0.5) * 2))
                temp = pygame.Surface((abs(x2 - x) + fluid_width,
                                       abs(y2 - y) + fluid_width),
                                      pygame.SRCALPHA)
                pygame.draw.line(temp, (*fluid_color, alpha),
                                 (0, 0), (x2 - x, y2 - y), fluid_width)
                surface.blit(temp, (min(x, x2), min(y, y2)))


def draw_electric_arc(surface: pygame.Surface, start: Tuple[int, int],
                      end: Tuple[int, int], color: Tuple[int, int, int] = Colors.ELECTRICITY_SPARK,
                      segments: int = 5, chaos: float = 0.3):
    """Электрическая дуга (молния)."""
    import random

    points = [start]
    dx = (end[0] - start[0]) / segments
    dy = (end[1] - start[1]) / segments

    for i in range(1, segments):
        x = start[0] + dx * i + random.uniform(-chaos * dx, chaos * dx)
        y = start[1] + dy * i + random.uniform(-chaos * dy, chaos * dy)
        points.append((int(x), int(y)))

    points.append(end)

    # Свечение
    for i in range(len(points) - 1):
        pygame.draw.line(surface, (*color, 100), points[i], points[i + 1], 4)

    # Основная линия
    pygame.draw.lines(surface, color, False, points, 2)


def draw_conveyor_belt(surface: pygame.Surface, rect: pygame.Rect,
                       direction: int, speed: float = 1.0,
                       anim_offset: float = 0.0,
                       fast: bool = False):
    """Анимированная конвейерная лента."""
    frame_color = Colors.CONVEYOR_FAST_FRAME if fast else Colors.CONVEYOR_FRAME
    belt_color = Colors.CONVEYOR_FAST_BELT if fast else Colors.CONVEYOR_BELT

    # Рамка и лента не зависят от анимации: держим их одним спрайтом,
    # а поверх рисуем только бегущие полосы.
    width, height = rect.width, rect.height
    if width > 0 and height > 0:
        def make():
            sprite = pygame.Surface((width + 1, height + 1), pygame.SRCALPHA)
            local = pygame.Rect(0, 0, width, height)
            draw_beveled_rect(sprite, local, frame_color, 2, raised=False)
            pygame.draw.rect(sprite, belt_color, local.inflate(-4, -4))
            return sprite

        key = ('conveyor_belt', width, height, fast)
        surface.blit(_cache_sprite(key, make), rect.topleft)
    else:  # на всякий случай — прежнее поведение
        draw_beveled_rect(surface, rect, frame_color, 2, raised=False)
        pygame.draw.rect(surface, belt_color, rect.inflate(-4, -4))

    # Стрелки/линии движения
    stripe_color = tuple(min(255, c + 20) for c in belt_color)

    # Направление: 0=север, 1=восток, 2=юг, 3=запад
    from config import Direction

    stripe_spacing = 8
    num_stripes = max(rect.width, rect.height) // stripe_spacing + 2

    for i in range(num_stripes):
        offset = (i * stripe_spacing + int(anim_offset * stripe_spacing)) % (stripe_spacing * num_stripes)

        if direction in (Direction.NORTH, Direction.SOUTH):
            # Вертикальные полосы
            y = rect.top + offset if direction == Direction.SOUTH else rect.bottom - offset
            if rect.top <= y <= rect.bottom:
                pygame.draw.line(surface, stripe_color,
                                 (rect.left + 2, y), (rect.right - 2, y), 1)
        else:
            # Горизонтальные полосы
            x = rect.left + offset if direction == Direction.EAST else rect.right - offset
            if rect.left <= x <= rect.right:
                pygame.draw.line(surface, stripe_color,
                                 (x, rect.top + 2), (x, rect.bottom - 2), 1)


def draw_inserter_arm(surface: pygame.Surface, base_pos: Tuple[int, int],
                      arm_length: int, angle: float, extension: float = 0.5,
                      color: Tuple[int, int, int] = Colors.YELLOW_WARN):
    """Манипулятор (рука-захват)."""
    # Основание
    base_r = max(3, arm_length // 4)
    pygame.draw.circle(surface, Colors.STEEL_DARK, base_pos, base_r + 1)
    pygame.draw.circle(surface, Colors.STEEL, base_pos, base_r)

    # Рука (два сегмента)
    segment1_len = int(arm_length * 0.6 * extension)
    segment2_len = int(arm_length * 0.4 * extension)

    x1 = base_pos[0] + int(math.cos(angle) * segment1_len)
    y1 = base_pos[1] + int(math.sin(angle) * segment1_len)

    x2 = x1 + int(math.cos(angle) * segment2_len)
    y2 = y1 + int(math.sin(angle) * segment2_len)

    # Тело руки
    pygame.draw.line(surface, Colors.STEEL_DARK, base_pos, (x1, y1), base_r)
    pygame.draw.line(surface, color, base_pos, (x1, y1), base_r - 2)

    pygame.draw.line(surface, Colors.STEEL_DARK, (x1, y1), (x2, y2), base_r - 1)
    pygame.draw.line(surface, color, (x1, y1), (x2, y2), base_r - 3)

    # Захват (клешня)
    gripper_r = max(2, base_r - 1)
    pygame.draw.circle(surface, Colors.STEEL, (x2, y2), gripper_r)
    pygame.draw.circle(surface, color, (x2, y2), gripper_r, 1)


def draw_drill_head(surface: pygame.Surface, center: Tuple[int, int],
                    radius: int, rotation: float = 0.0,
                    active: bool = False):
    """Бур (головка дрели)."""
    # Внешний корпус
    pygame.draw.circle(surface, Colors.STEEL, center, radius)
    pygame.draw.circle(surface, Colors.STEEL_DARK, center, radius, 2)

    # Вращающаяся шестерня
    if active:
        draw_gear(surface, center, int(radius * 0.8), teeth=6,
                  color=Colors.RUST, rotation=rotation)
    else:
        draw_gear(surface, center, int(radius * 0.8), teeth=6,
                  color=Colors.STEEL_DARK, rotation=rotation)

    # Центральный вал
    shaft_r = max(2, radius // 6)
    pygame.draw.circle(surface, Colors.STEEL_DARK, center, shaft_r)

    # Искры при работе
    if active:
        import random
        for _ in range(3):
            angle = random.uniform(0, 2 * math.pi)
            dist = radius + random.randint(2, 8)
            x = center[0] + int(math.cos(angle) * dist)
            y = center[1] + int(math.sin(angle) * dist)
            pygame.draw.circle(surface, Colors.ELECTRICITY_SPARK, (x, y), 1)


def draw_furnace_fire(surface: pygame.Surface, rect: pygame.Rect,
                      intensity: float = 1.0, anim: float = 0.0):
    """Пламя в печи."""
    import random

    fire_rect = rect.inflate(-rect.width // 3, -rect.height // 3)

    # Жёлтое ядро
    core_color = Colors.FIRE_TIP
    glow_color = Colors.FIRE

    # Пульсация
    pulse = 0.8 + 0.2 * math.sin(anim * 10)
    glow_radius = int(min(fire_rect.width, fire_rect.height) * 0.6 * pulse * intensity)

    if glow_radius > 0:
        draw_glow(surface, fire_rect.center, glow_radius, glow_color, intensity * 0.7)
        draw_gradient_circle(surface, fire_rect.center, glow_radius // 2,
                             core_color, glow_color, int(255 * intensity))


def draw_laser_beam(surface: pygame.Surface, start: Tuple[int, int],
                    end: Tuple[int, int], color: Tuple[int, int, int] = Colors.LASER_BEAM,
                    width: int = 3):
    """Лазерный луч с свечением."""
    # Внешнее свечение
    glow_color = (*color, 60)
    temp = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    pygame.draw.line(temp, glow_color, start, end, width * 3)
    surface.blit(temp, (0, 0))

    # Основной луч
    pygame.draw.line(surface, color, start, end, width)

    # Яркое ядро
    core_color = tuple(min(255, c + 100) for c in color)
    pygame.draw.line(surface, core_color, start, end, max(1, width // 2))


# ============================================================
# ИНДИКАТОРЫ И UI ЭЛЕМЕНТЫ
# ============================================================

def draw_progress_ring(surface: pygame.Surface, center: Tuple[int, int],
                       radius: int, progress: float, thickness: int = 3,
                       color: Tuple[int, int, int] = Colors.UI_ENERGY_YELLOW,
                       bg_color: Tuple[int, int, int] = Colors.UI_BG):
    """Круговой прогресс-бар."""
    # Фон
    pygame.draw.circle(surface, bg_color, center, radius, thickness)

    # Прогресс
    if progress > 0:
        angle = int(360 * min(1.0, progress))
        rect = pygame.Rect(center[0] - radius, center[1] - radius,
                           radius * 2, radius * 2)
        pygame.draw.arc(surface, color, rect, math.radians(90),
                        math.radians(90 - angle), thickness)


def draw_led_indicator(surface: pygame.Surface, pos: Tuple[int, int],
                       radius: int, on: bool = True,
                       color_on: Tuple[int, int, int] = (50, 255, 50),
                       color_off: Tuple[int, int, int] = (50, 50, 50)):
    """Светодиодный индикатор."""
    color = color_on if on else color_off

    # Тень
    pygame.draw.circle(surface, (0, 0, 0, 80),
                       (pos[0] + 1, pos[1] + 1), radius)

    # Корпус
    pygame.draw.circle(surface, Colors.STEEL_DARK, pos, radius + 1)

    # Свечение
    if on:
        draw_glow(surface, pos, radius * 2, color, 0.5)

    # Центр
    pygame.draw.circle(surface, color, pos, radius)