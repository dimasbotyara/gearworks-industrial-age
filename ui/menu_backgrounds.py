"""
ui/menu_backgrounds.py — Анимированные фоны главного меню.

Каждый фон — чистая функция от времени: никаких внутренних
состояний и случайности на кадр, поэтому переходы между ними
(кроссфейд в ui/menu.py) выглядят плавно, а сами фоны можно
рисовать на отдельную поверхность любого размера.

Ротация — в функциях ниже: первый фон выбирается случайно, а дальше
сцены перемешиваются в «мешок» цикла, поэтому сначала показываются те,
которых в текущем цикле ещё не было. Какие сцены участвуют в ротации,
как часто она переключается и включена ли она вообще, задаётся
настройками (Настройки → Графика → «Фоны меню»).
"""
import math
import random
from typing import NamedTuple

import pygame

from config import Colors
from utils import scale_ui


# Длительность кроссфейда между фонами.
FADE_DURATION = 1.6

# Один цикл ротации — это все сцены по одному разу: они перемешиваются
# в «мешок» и показываются подряд, так что новый фон всегда приходит
# раньше уже виденного, а повторов подряд не бывает даже на стыке циклов.

# Интервал смены фона в секундах: значение по умолчанию (его можно менять
# в настройках), допустимые границы и шаги кнопки «−/+».
DEFAULT_INTERVAL = 7.0
# Историческое имя интервала по умолчанию.
SWITCH_INTERVAL = DEFAULT_INTERVAL
MIN_INTERVAL = 2.0
MAX_INTERVAL = 60.0
INTERVAL_STEPS = (2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 10.0, 12.0,
                  15.0, 20.0, 25.0, 30.0, 40.0, 50.0, 60.0)


# ============================================================
# УТИЛИТЫ
# ============================================================
def _lerp_color(a, b, t):
    t = max(0.0, min(1.0, t))
    return (
        int(a[0] + (b[0] - a[0]) * t),
        int(a[1] + (b[1] - a[1]) * t),
        int(a[2] + (b[2] - a[2]) * t),
    )


def _hash01(n):
    """Детерминированный псевдослучайный 0..1 по целому зерну."""
    x = math.sin(n * 127.1 + 311.7) * 43758.5453123
    return x - math.floor(x)


def _pulse(t, speed=1.0, phase=0.0):
    return 0.5 + 0.5 * math.sin(t * speed + phase)


def _frac(x):
    return x - math.floor(x)


def _fill_gradient(surface, sw, sh, top, bottom, steps=16):
    """Вертикальный градиент на всю поверхность (без полос)."""
    if sw <= 0 or sh <= 0:
        return
    steps = max(2, steps)
    grad = pygame.Surface((1, steps))
    for i in range(steps):
        grad.set_at((0, i), _lerp_color(top, bottom, i / (steps - 1)))
    surface.blit(pygame.transform.smoothscale(grad, (sw, sh)), (0, 0))


def _draw_gear(surface, cx, cy, r, angle, color, teeth=10):
    """Стилизованная шестерня-контур."""
    r = max(4, int(r))
    ring_w = max(2, r // 12)
    pygame.draw.circle(surface, color, (cx, cy), r, ring_w)
    pygame.draw.circle(surface, color, (cx, cy), max(2, r // 5), ring_w)
    for j in range(teeth):
        a = angle + j * (2 * math.pi / teeth)
        gx = int(cx + math.cos(a) * r)
        gy = int(cy + math.sin(a) * r)
        ix = int(cx + math.cos(a) * (r - ring_w * 2.2))
        iy = int(cy + math.sin(a) * (r - ring_w * 2.2))
        pygame.draw.line(surface, color, (ix, iy), (gx, gy), ring_w)


def smoothstep(t):
    """Плавкое нарастание 0..1 (smootherstep) для кроссфейда."""
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6 - 15) + 10)


# ============================================================
# ВЫБОР СЛЕДУЮЩЕГО
# ============================================================
def _valid_scene(index, count):
    """Индекс сцены, приведённый к диапазону 0..count-1 (None → 0)."""
    try:
        return int(index) % int(count)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0


def _scene_pool(scenes, count):
    """Список допустимых сцен: ``scenes`` или все сцены по умолчанию."""
    if scenes is None:
        return list(range(count))
    pool = []
    for index in scenes:
        if index is None or isinstance(index, bool):
            continue
        try:
            value = int(index)
        except (TypeError, ValueError):
            continue
        if value not in pool:
            value %= count
            if value not in pool:
                pool.append(value)
    return pool


def normalize_interval(value, default=DEFAULT_INTERVAL):
    """Интервал смены фона в допустимых пределах (по умолчанию — 7 с)."""
    try:
        interval = float(value)
    except (TypeError, ValueError):
        return float(default)
    if interval != interval:  # NaN
        return float(default)
    return max(MIN_INTERVAL, min(MAX_INTERVAL, interval))


def step_interval(value, direction):
    """Следующий/предыдущий шаг интервала (кнопки «−» и «+»)."""
    current = normalize_interval(value)
    steps = INTERVAL_STEPS
    if direction > 0:
        for step in steps:
            if step > current + 1e-6:
                return float(step)
        return float(steps[-1])
    for step in reversed(steps):
        if step < current - 1e-6:
            return float(step)
    return float(steps[0])


def scenes_from_setting(value):
    """Набор сцен из настроек: None — все, список — только перечисленные.

    Пустой список — осознанный выбор «ничего не показывать» (чёрный фон),
    поэтому он остаётся пустым, а не превращается обратно в «все сцены».
    """
    if isinstance(value, (list, tuple, set, frozenset)):
        return tuple(sorted(_scene_pool(value, BACKGROUND_COUNT)))
    return tuple(range(BACKGROUND_COUNT))


class BackgroundOptions(NamedTuple):
    """Настройки фонов главного меню в нормализованном виде."""

    mode: str            # "random" | "single"
    scene: int           # сцена для режима "single"
    scenes: tuple        # допустимые сцены для рандома (пусто = чёрный фон)
    interval: float      # секунды между сменами в рандоме

    @property
    def random(self):
        return self.mode == "random"

    @property
    def blank(self):
        """Рандом включён, но ни одна сцена не выбрана — чёрный фон."""
        return self.mode == "random" and not self.scenes


def read_background_options(settings):
    """Прочитать настройки фонов из словаря игры (с нормализацией)."""
    settings = settings or {}
    mode = settings.get("menu_bg_mode", "random")
    if mode not in ("random", "single"):
        mode = "random"
    return BackgroundOptions(
        mode=mode,
        scene=_valid_scene(settings.get("menu_bg_scene", 0), BACKGROUND_COUNT),
        scenes=scenes_from_setting(settings.get("menu_bg_scenes")),
        interval=normalize_interval(settings.get("menu_bg_interval")),
    )


def _roll_index(pool, rng):
    """Случайный элемент ``pool`` (по умолчанию — глобальный random)."""
    roll = rng.random() if rng is not None else random.random()
    index = int(roll * len(pool))
    return pool[len(pool) - 1 if index >= len(pool) else max(0, index)]


def pick_starting_background(rng=None, count=None, scenes=None):
    """Случайная стартовая сцена: первым может оказаться любой фон."""
    total_count = count if count is not None else BACKGROUND_COUNT
    if total_count <= 1:
        return 0
    pool = _scene_pool(scenes, total_count)
    if not pool:
        return 0
    return _roll_index(pool, rng)


def build_background_cycle(current=None, recent=(), rng=None, count=None,
                           scenes=None):
    """Перемешать полный цикл сцен («мешок»).

    Возвращается список сцен в случайном порядке: за цикл каждая сцена
    показывается ровно один раз, поэтому новые фоны всегда идут раньше
    уже виденных, а один и тот же фон не повторяется, пока не пройдут все
    остальные.

    ``scenes`` ограничивает набор сцен (например, выбранными в настройках);
    пустой набор — это чёрный фон, для него возвращается пустой список.

    В начале списка не оказываются ``current`` и сцены из ``recent``
    (то, что было на экране перед этим), так что новый цикл не начинается
    с только что показанной сцены. ``None`` и индексы вне диапазона
    в ``recent`` игнорируются.

    ``rng`` — объект с методом ``shuffle`` (например ``random.Random``)
    или None для глобального random.
    """
    total_count = count if count is not None else BACKGROUND_COUNT
    deck = _scene_pool(scenes, total_count)
    if len(deck) <= 1:
        return deck
    if rng is not None:
        rng.shuffle(deck)
    else:
        random.shuffle(deck)

    blocked = set()
    if current is not None:
        blocked.add(_valid_scene(current, total_count))
    for index in (recent or ()):
        if index is None or isinstance(index, bool):
            continue
        try:
            blocked.add(int(index) % total_count)
        except (TypeError, ValueError):
            continue
    # Уводим только что показанные сцены из начала цикла.
    for position in range(min(len(blocked), len(deck) - 1)):
        if deck[position] not in blocked:
            continue
        for other in range(position + 1, len(deck)):
            if deck[other] not in blocked:
                deck[position], deck[other] = deck[other], deck[position]
                break
    return deck


# ============================================================
# ФОНЫ (каждый полностью заливает поверхность)
# ============================================================
def _draw_gears(surface, sw, sh, t):
    _fill_gradient(surface, sw, sh, (47, 45, 43), Colors.UI_BG)
    gears = (
        (0.10, 0.82, scale_ui(70), 0.20),
        (0.30, 0.92, scale_ui(95), -0.14),
        (0.55, 0.84, scale_ui(120), 0.10),
        (0.78, 0.90, scale_ui(150), -0.08),
        (1.02, 0.80, scale_ui(190), 0.06),
    )
    for i, (fx, fy, r, speed) in enumerate(gears):
        color = (48 + i * 4, 43 + i * 3, 38 + i * 2)
        _draw_gear(surface, int(sw * fx), int(sh * fy), r, t * speed, color)


def _draw_conveyors(surface, sw, sh, t):
    _fill_gradient(surface, sw, sh, (44, 42, 40), (30, 28, 26))
    belts = (
        (0.58, 26, 55.0, 1.0),
        (0.74, 34, 38.0, -1.0),
        (0.90, 26, 70.0, 1.0),
    )
    frame = (72, 70, 68)
    belt_col = (52, 50, 48)
    rail = (96, 92, 86)
    for bi, (fy, h, speed, direction) in enumerate(belts):
        h = max(10, scale_ui(h))
        y = int(sh * fy)
        # Рама и лента
        pygame.draw.rect(surface, frame, (0, y, sw, h))
        pygame.draw.rect(surface, belt_col, (0, y + 3, sw, h - 6))
        pygame.draw.rect(surface, rail, (0, y, sw, 3))
        pygame.draw.rect(surface, rail, (0, y + h - 3, sw, 3))
        # Ролики: движутся вдоль ленты, спицы вращаются
        spacing = max(24, scale_ui(38))
        offset = (t * speed * direction) % spacing
        roller_r = max(4, h // 2 - 4)
        x = -spacing + offset
        while x < sw + spacing:
            cx = int(x)
            cy = y + h // 2
            pygame.draw.circle(surface, (88, 84, 78), (cx, cy), roller_r, 2)
            a = t * speed * direction * 0.35 + bi
            ex = int(cx + math.cos(a) * roller_r)
            ey = int(cy + math.sin(a) * roller_r)
            pygame.draw.line(surface, (88, 84, 78), (cx, cy), (ex, ey), 2)
            x += spacing
        # Груз на ленте: ящики едут по кругу
        item_w = max(18, scale_ui(30))
        item_h = max(12, h - 10)
        for k in range(4):
            phase = _hash01(bi * 17 + k * 31)
            travel = _frac(phase + t * speed * direction / max(1, sw))
            ix = int(travel * (sw + item_w * 2) - item_w)
            iy = y + 5
            col = ((150, 95, 50), (130, 135, 140), (135, 65, 35),
                   (115, 120, 125))[(bi + k) % 4]
            pygame.draw.rect(surface, col, (ix, iy, item_w, item_h),
                             border_radius=2)
            pygame.draw.rect(surface, (40, 38, 36), (ix, iy, item_w, item_h),
                             width=1, border_radius=2)


def _draw_stacks(surface, sw, sh, t):
    _fill_gradient(surface, sw, sh, (50, 39, 32), (28, 24, 22))
    base_y = int(sh * 0.80)
    body = (36, 31, 28)
    body_dark = (28, 24, 22)
    # Корпус завода
    pygame.draw.rect(surface, body, (0, base_y, sw, sh - base_y))
    pygame.draw.rect(surface, body_dark, (0, base_y, sw, 4))
    stacks = (
        (0.18, 0.34, 46), (0.42, 0.46, 36), (0.68, 0.30, 54),
        (0.88, 0.42, 38),
    )
    stack_tops = []
    for si, (fx, top_fy, w) in enumerate(stacks):
        w = max(14, scale_ui(w))
        x = int(sw * fx) - w // 2
        top_y = int(sh * top_fy)
        pygame.draw.rect(surface, body_dark, (x, top_y, w, base_y - top_y))
        pygame.draw.rect(surface, (52, 46, 40), (x, top_y, w, 5))
        stack_tops.append((int(sw * fx), top_y))
        # Мигающий огоньок на вершине
        blink = _pulse(t, 2.2 + si * 0.3, si * 1.7)
        if blink > 0.55:
            col = _lerp_color((90, 40, 36), (255, 80, 60), blink)
            pygame.draw.circle(surface, col, (int(sw * fx), top_y - 4), 3)
    # Дым: кольца поднимаются, расширяются и растворяются
    for si, (cx, top_y) in enumerate(stack_tops):
        for k in range(7):
            cycle = _frac(t * 0.16 + k / 7.0 + si * 0.23)
            rise = cycle * sh * 0.34
            cy = int(top_y - rise)
            cxk = int(cx + math.sin(cycle * 5.0 + si) * scale_ui(14)
                      + cycle * scale_ui(30))
            r = int(scale_ui(8) + cycle * scale_ui(34))
            col = _lerp_color((96, 90, 82), (44, 40, 38), cycle)
            pygame.draw.circle(surface, col, (cxk, cy), max(2, r))
    # Окна: часть светится и мерцает
    cols = max(4, sw // max(40, scale_ui(56)))
    rows = 3
    for gx in range(cols):
        for gy in range(rows):
            wx = int((gx + 0.5) * sw / cols)
            wy = int(base_y + scale_ui(16) + gy * scale_ui(22))
            if wy >= sh - 6:
                continue
            flicker = _hash01(gx * 13 + gy * 29 + 7)
            glow = _pulse(t, 0.7 + flicker, flicker * 6.0)
            if flicker > 0.45:
                col = _lerp_color((70, 58, 34), (250, 189, 47), glow * 0.8)
            else:
                col = (52, 46, 40)
            pygame.draw.rect(surface, col, (wx, wy, scale_ui(10), scale_ui(8)))


def _draw_power_grid(surface, sw, sh, t):
    _fill_gradient(surface, sw, sh, (38, 41, 44), (26, 27, 30))
    cols, rows = 5, 3
    nodes = []
    for gy in range(rows):
        for gx in range(cols):
            nx = int((gx + 0.5) * sw / cols)
            ny = int(sh * (0.28 + 0.22 * gy))
            nodes.append((nx, ny))
    # Провода: горизонтали, вертикали и пара диагоналей
    wires = []
    for gy in range(rows):
        for gx in range(cols - 1):
            wires.append((gy * cols + gx, gy * cols + gx + 1))
    for gx in range(cols):
        for gy in range(rows - 1):
            wires.append((gy * cols + gx, (gy + 1) * cols + gx))
    wires += [(0, 6), (4, 8), (6, 12), (8, 14)]
    wire_col = (66, 70, 74)
    for a, b in wires:
        pygame.draw.line(surface, wire_col, nodes[a], nodes[b], 2)
    # Импульсы бегут по проводам
    for wi, (a, b) in enumerate(wires):
        speed = 0.25 + _hash01(wi * 7 + 3) * 0.3
        pos = _frac(t * speed + _hash01(wi * 11 + 5))
        x = int(nodes[a][0] + (nodes[b][0] - nodes[a][0]) * pos)
        y = int(nodes[a][1] + (nodes[b][1] - nodes[a][1]) * pos)
        glow = _pulse(t, 3.0, wi)
        col = _lerp_color((131, 165, 152), (250, 189, 47), glow)
        pygame.draw.circle(surface, col, (x, y), max(2, scale_ui(3)))
    # Узлы пульсируют и расходятся кольцами
    for ni, (nx, ny) in enumerate(nodes):
        pulse = _pulse(t, 1.4, ni * 0.9)
        r = max(5, scale_ui(9))
        pygame.draw.circle(surface, (96, 100, 104), (nx, ny), r, 2)
        inner = _lerp_color((60, 64, 68), (250, 189, 47), pulse * 0.7)
        pygame.draw.circle(surface, inner, (nx, ny), max(2, r // 2))
        ring_cycle = _frac(t * 0.4 + ni * 0.13)
        ring_r = int(r + ring_cycle * scale_ui(22))
        ring_col = _lerp_color((96, 100, 104), (38, 41, 44), ring_cycle)
        pygame.draw.circle(surface, ring_col, (nx, ny), max(2, ring_r), 1)


def _draw_furnace(surface, sw, sh, t):
    _fill_gradient(surface, sw, sh, (38, 30, 27), (22, 16, 14))
    glow = _pulse(t, 1.1, 0.0)
    # Тёплое свечение снизу
    glow_h = int(sh * 0.30)
    glow_col = _lerp_color((120, 52, 22), (190, 84, 28), glow)
    pygame.draw.rect(surface, _lerp_color((52, 26, 18), glow_col, 0.35),
                     (0, sh - glow_h, sw, glow_h))
    pygame.draw.ellipse(surface, glow_col,
                        (int(sw * 0.15), sh - glow_h - scale_ui(30),
                         int(sw * 0.70), glow_h + scale_ui(60)))
    # Печи: тёмные арки с раскалённым нутром
    for fi, fx in enumerate((0.22, 0.50, 0.78)):
        fw = max(40, scale_ui(90))
        fh = max(40, scale_ui(110))
        x = int(sw * fx) - fw // 2
        y = sh - fh
        pygame.draw.rect(surface, (30, 24, 22), (x, y, fw, fh))
        mouth_w = fw // 2
        mouth_h = fh // 2
        mouth = (x + (fw - mouth_w) // 2, y + fh - mouth_h, mouth_w, mouth_h)
        inner_glow = _pulse(t, 2.0 + fi * 0.4, fi * 2.1)
        pygame.draw.rect(surface, _lerp_color((150, 60, 20), (255, 170, 50),
                                              inner_glow), mouth)
        pygame.draw.rect(surface, (20, 14, 12), mouth, 3)
    # Искры и угли поднимаются с покачиванием
    for i in range(42):
        seed = i * 17 + 3
        cycle = _frac(t * (0.10 + _hash01(seed) * 0.14) + _hash01(seed + 1))
        base_x = _hash01(seed + 2) * sw
        sway = math.sin(cycle * 6.0 + _hash01(seed + 3) * 6.28) * scale_ui(18)
        x = int(base_x + sway)
        y = int(sh - cycle * sh * 0.82)
        size = max(1, int(scale_ui(2) + _hash01(seed + 4) * scale_ui(3)))
        col = _lerp_color((255, 190, 70), (120, 40, 18), cycle)
        pygame.draw.circle(surface, col, (x, y), size)
        if cycle > 0.75:
            pygame.draw.line(surface, col, (x, y), (x, y + size * 3), 1)


def _draw_steam(surface, sw, sh, t):
    _fill_gradient(surface, sw, sh, (46, 45, 43), (32, 31, 30))
    pipes = ((0.34, 16), (0.56, 20), (0.78, 16))
    pipe_col = (78, 76, 72)
    pipe_hi = (110, 106, 100)
    valve_points = []
    for pi, (fy, thick) in enumerate(pipes):
        thick = max(8, scale_ui(thick))
        y = int(sh * fy)
        pygame.draw.rect(surface, pipe_col, (0, y, sw, thick))
        pygame.draw.rect(surface, pipe_hi, (0, y, sw, 3))
        pygame.draw.rect(surface, (52, 50, 48), (0, y + thick - 3, sw, 3))
        # Фланцы
        flange_step = max(90, scale_ui(150))
        x = flange_step // 2
        while x < sw:
            pygame.draw.rect(surface, (64, 62, 60),
                             (x, y - 3, 6, thick + 6))
            x += flange_step
        # Вентили с медленно вращающимся маховиком
        for vi, fx in enumerate((0.20, 0.52, 0.84)):
            if (pi + vi) % 2 == 1:
                continue
            vx = int(sw * fx)
            vy = y + thick // 2
            valve_points.append((vx, vy - thick // 2))
            pygame.draw.line(surface, (96, 92, 86), (vx, vy), (vx, vy - thick),
                             3)
            wheel_r = max(8, scale_ui(14))
            pygame.draw.circle(surface, (150, 95, 50), (vx, vy - thick),
                               wheel_r, 3)
            a = t * 0.5 + pi + vi
            for k in range(3):
                ang = a + k * (2 * math.pi / 3)
                ex = int(vx + math.cos(ang) * wheel_r)
                ey = int(vy - thick + math.sin(ang) * wheel_r)
                pygame.draw.line(surface, (150, 95, 50), (vx, vy - thick),
                                 (ex, ey), 2)
        # Манометр: стрелка качается
        gx = int(sw * (0.36 + pi * 0.14))
        gy = y + thick // 2
        gr = max(10, scale_ui(18))
        pygame.draw.circle(surface, (235, 219, 178), (gx, gy), gr)
        pygame.draw.circle(surface, (80, 73, 66), (gx, gy), gr, 2)
        pygame.draw.arc(surface, (251, 73, 52), (gx - gr + 3, gy - gr + 3,
                                                 (gr - 3) * 2, (gr - 3) * 2),
                        math.pi * 1.2, math.pi * 1.7, 2)
        needle_a = -math.pi * 0.75 + _pulse(t, 0.9, pi) * math.pi * 0.9
        ex = int(gx + math.cos(needle_a) * (gr - 4))
        ey = int(gy + math.sin(needle_a) * (gr - 4))
        pygame.draw.line(surface, (40, 40, 40), (gx, gy), (ex, ey), 2)
    # Пар: облачка поднимаются и сносятся вправо
    for i in range(26):
        seed = i * 23 + 9
        cycle = _frac(t * 0.12 + _hash01(seed))
        src = valve_points[i % len(valve_points)] if valve_points else (sw // 2, int(sh * 0.3))
        x = int(src[0] + cycle * scale_ui(90) + math.sin(cycle * 4.0 + seed) * scale_ui(10))
        y = int(src[1] - cycle * sh * 0.30)
        r = int(scale_ui(10) + cycle * scale_ui(38))
        col = _lerp_color((150, 146, 138), (52, 50, 48), cycle)
        pygame.draw.circle(surface, col, (x, y), max(2, r))


def _draw_night(surface, sw, sh, t):
    _fill_gradient(surface, sw, sh, (24, 28, 40), (34, 30, 34))
    # Звёзды мерцают
    for i in range(60):
        seed = i * 31 + 4
        x = int(_hash01(seed) * sw)
        y = int(_hash01(seed + 1) * sh * 0.62)
        tw = _pulse(t, 0.8 + _hash01(seed + 2) * 1.6, _hash01(seed + 3) * 6.28)
        size = 1 if _hash01(seed + 4) < 0.7 else 2
        col = _lerp_color((70, 74, 90), (235, 219, 178), tw)
        pygame.draw.circle(surface, col, (x, y), size)
    # Луна
    mx, my = int(sw * 0.78), int(sh * 0.22)
    mr = max(14, scale_ui(30))
    pygame.draw.circle(surface, (196, 190, 168), (mx, my), mr)
    pygame.draw.circle(surface, (168, 162, 140), (mx - mr // 3, my - mr // 4),
                       max(3, mr // 4))
    pygame.draw.circle(surface, (168, 162, 140), (mx + mr // 4, my + mr // 3),
                       max(2, mr // 5))
    # Падающая звезда раз в ~12 секунд
    shoot = _frac(t * 0.08)
    if shoot < 0.08:
        p = shoot / 0.08
        sx = int(sw * (0.15 + p * 0.35))
        sy = int(sh * (0.10 + p * 0.18))
        pygame.draw.line(surface, (235, 219, 178), (sx, sy),
                         (sx - scale_ui(40), sy - scale_ui(14)), 2)
    # Дальний силуэт завода с тёплыми окнами
    base_y = int(sh * 0.84)
    pygame.draw.rect(surface, (20, 20, 26), (0, base_y, sw, sh - base_y))
    for bx, bw, bh in ((0.08, 0.16, 0.10), (0.30, 0.12, 0.16),
                       (0.55, 0.20, 0.09), (0.82, 0.14, 0.13)):
        x = int(sw * bx)
        w = int(sw * bw)
        h = int(sh * bh)
        pygame.draw.rect(surface, (22, 22, 28), (x, base_y - h, w, h))
        for wx in range(x + 6, x + w - 8, max(12, scale_ui(18))):
            for wy in range(base_y - h + 6, base_y - 8, max(12, scale_ui(18))):
                seed = wx * 3 + wy
                if _hash01(seed) > 0.55:
                    glow = _pulse(t, 0.5, _hash01(seed + 1) * 6.28)
                    col = _lerp_color((80, 64, 36), (250, 189, 47), glow * 0.7)
                    pygame.draw.rect(surface, col, (wx, wy, 5, 6))
    # Медленно сканирующий луч прожектора
    beam_a = math.sin(t * 0.25) * 0.5
    ox, oy = int(sw * 0.55), base_y - int(sh * 0.09)
    length = int(sh * 0.55)
    ex = int(ox + math.sin(beam_a) * length)
    ey = int(oy - math.cos(beam_a) * length)
    spread = scale_ui(26)
    px, py = -math.cos(beam_a), -math.sin(beam_a)
    poly = [(ox, oy), (int(ex + px * spread), int(ey + py * spread)),
            (int(ex - px * spread), int(ey - py * spread))]
    pygame.draw.polygon(surface, (52, 58, 74), poly)


def _draw_biomass(surface, sw, sh, t):
    _fill_gradient(surface, sw, sh, (40, 30, 38), (26, 20, 28))
    flesh = (122, 46, 82)
    flesh_light = (196, 78, 129)
    vein_col = (150, 60, 105)
    # Пульсирующие жилки от низа к центру
    veins = (
        ((0.05, 1.0), (0.30, 0.55), (0.42, 0.62)),
        ((0.95, 1.0), (0.70, 0.50), (0.58, 0.60)),
        ((0.50, 1.0), (0.50, 0.68), (0.50, 0.58)),
        ((0.20, 1.0), (0.18, 0.72), (0.30, 0.78)),
        ((0.80, 1.0), (0.82, 0.70), (0.70, 0.80)),
    )
    for vi, (p0, p1, p2) in enumerate(veins):
        pts = []
        for s in range(21):
            u = s / 20
            x = (1 - u) ** 2 * p0[0] + 2 * (1 - u) * u * p1[0] + u ** 2 * p2[0]
            y = (1 - u) ** 2 * p0[1] + 2 * (1 - u) * u * p1[1] + u ** 2 * p2[1]
            pts.append((int(x * sw), int(y * sh)))
        pulse = _pulse(t, 1.2, vi * 1.3)
        col = _lerp_color(vein_col, flesh_light, pulse * 0.6)
        pygame.draw.lines(surface, col, False, pts, max(2, scale_ui(4)))
        # Ядро на конце жилки
        ex, ey = pts[-1]
        r = int(scale_ui(12) + pulse * scale_ui(8))
        pygame.draw.circle(surface, flesh, (ex, ey), r)
        pygame.draw.circle(surface, _lerp_color(flesh, flesh_light, pulse),
                           (ex, ey), max(3, r // 2))
    # Пятна биомассы у земли
    for i, fx in enumerate((0.12, 0.38, 0.62, 0.88)):
        w = int(sw * 0.16)
        h = max(10, scale_ui(22))
        pulse = _pulse(t, 0.9, i * 1.1)
        col = _lerp_color((76, 31, 57), (122, 46, 82), pulse)
        pygame.draw.ellipse(surface, col,
                            (int(sw * fx) - w // 2, sh - h, w, h * 2))
    # Споры дрейфуют вверх
    for i in range(30):
        seed = i * 19 + 6
        cycle = _frac(t * (0.05 + _hash01(seed) * 0.06) + _hash01(seed + 1))
        x = int(_hash01(seed + 2) * sw + math.sin(t * 0.4 + seed) * scale_ui(20))
        y = int(sh - cycle * sh * 0.9)
        size = max(1, int(scale_ui(2) + _hash01(seed + 3) * scale_ui(2)))
        col = _lerp_color(flesh_light, (40, 30, 38), cycle)
        pygame.draw.circle(surface, col, (x, y), size)


def _draw_pumpjacks(surface, sw, sh, t):
    _fill_gradient(surface, sw, sh, (48, 40, 34), (30, 26, 24))
    ground_y = int(sh * 0.84)
    pygame.draw.rect(surface, (36, 30, 26), (0, ground_y, sw, sh - ground_y))
    pygame.draw.rect(surface, (52, 44, 36), (0, ground_y, sw, 3))
    # Дальняя вышка
    tx = int(sw * 0.88)
    tw = max(24, scale_ui(44))
    th = int(sh * 0.34)
    pygame.draw.rect(surface, (40, 34, 30), (tx, ground_y - th, tw, th))
    for lvl in range(4):
        ly = ground_y - th + lvl * th // 4
        pygame.draw.line(surface, (58, 50, 44), (tx, ly), (tx + tw, ly), 2)
    blink = _pulse(t, 2.5, 0.0)
    if blink > 0.5:
        pygame.draw.circle(surface, (255, 80, 60), (tx + tw // 2, ground_y - th - 4), 3)
    # Качалки
    for pi, fx in enumerate((0.24, 0.58)):
        cx = int(sw * fx)
        phase = pi * 1.9
        rock = math.sin(t * 0.85 + phase)
        # Основание и А-образная опора
        pygame.draw.rect(surface, (44, 38, 34), (cx - scale_ui(46), ground_y - scale_ui(10),
                                                 scale_ui(92), scale_ui(10)))
        apex_y = ground_y - scale_ui(86)
        pygame.draw.line(surface, (96, 90, 82), (cx - scale_ui(30), ground_y),
                         (cx, apex_y), 4)
        pygame.draw.line(surface, (96, 90, 82), (cx + scale_ui(30), ground_y),
                         (cx, apex_y), 4)
        # Качающийся балансир
        beam_len = scale_ui(78)
        ang = rock * 0.28
        hx = int(cx + math.cos(ang) * beam_len)
        hy = int(apex_y + math.sin(ang) * beam_len)
        tx2 = int(cx - math.cos(ang) * beam_len * 0.55)
        ty2 = int(apex_y - math.sin(ang) * beam_len * 0.55)
        pygame.draw.line(surface, (130, 125, 118), (tx2, ty2), (hx, hy), 5)
        pygame.draw.circle(surface, (150, 95, 50), (tx2, ty2), max(6, scale_ui(12)))
        pygame.draw.circle(surface, (96, 90, 82), (cx, apex_y), max(4, scale_ui(7)))
        # Головка качалки и штанга к скважине
        pygame.draw.circle(surface, (130, 125, 118), (hx, hy), max(5, scale_ui(9)))
        well_x = int(hx + scale_ui(14))
        pygame.draw.line(surface, (130, 125, 118), (hx, hy), (well_x, hy + scale_ui(10)), 3)
        pygame.draw.rect(surface, (64, 58, 52), (well_x - 4, ground_y - scale_ui(16), 8,
                                                 scale_ui(16)))
        # Капли у скважины в такт качанию
        if rock > 0.6:
            pygame.draw.circle(surface, (60, 20, 80), (well_x, ground_y - scale_ui(20)), 3)
    # Низкая пыль ползёт по земле
    for i in range(10):
        seed = i * 13 + 2
        x = int(_frac(_hash01(seed) + t * 0.03) * (sw + 200) - 100)
        y = int(ground_y + scale_ui(10) + math.sin(t * 0.6 + seed) * scale_ui(4))
        pygame.draw.ellipse(surface, (58, 50, 44),
                            (x, y, scale_ui(60), scale_ui(10)))


def _draw_ashfall(surface, sw, sh, t):
    _fill_gradient(surface, sw, sh, (44, 41, 38), (30, 28, 26))
    wind = math.sin(t * 0.45) * scale_ui(30)
    # Снежные/пепельные хлопья падают с порывами ветра
    for i in range(70):
        seed = i * 29 + 11
        speed = 0.06 + _hash01(seed) * 0.12
        cycle = _frac(t * speed + _hash01(seed + 1))
        base_x = _hash01(seed + 2) * (sw + 80) - 40
        x = int(base_x + wind * cycle + math.sin(t * 1.2 + seed) * scale_ui(8))
        y = int(cycle * sh)
        size = max(1, int(scale_ui(1) + _hash01(seed + 3) * scale_ui(3)))
        shade = _hash01(seed + 4)
        col = _lerp_color((110, 104, 96), (210, 204, 190), shade)
        pygame.draw.circle(surface, col, (x, y), size)
    # Намёты внизу с волнистым верхом
    drift = []
    for gx in range(0, sw + 40, 40):
        gy = sh - int(scale_ui(18) + _pulse(t, 0.3, gx * 0.01) * scale_ui(8)
                      + math.sin(gx * 0.02) * scale_ui(6))
        drift.append((gx, gy))
    drift += [(sw, sh), (0, sh)]
    pygame.draw.polygon(surface, (96, 92, 86), drift)
    # Голые столбы качаются на ветру
    for i, fx in enumerate((0.16, 0.44, 0.72, 0.92)):
        x = int(sw * fx)
        h = int(sh * (0.16 + _hash01(i * 7) * 0.08))
        sway = int(math.sin(t * 0.8 + i) * scale_ui(4))
        pygame.draw.line(surface, (40, 36, 32), (x, sh), (x + sway, sh - h), 3)
        pygame.draw.line(surface, (40, 36, 32), (x + sway, sh - h),
                         (x + sway + scale_ui(14), sh - h - scale_ui(10)), 2)


def _draw_train(surface, sw, sh, t):
    """Ночной переезд: бесконечная вереница вагонов с горящими окнами."""
    _fill_gradient(surface, sw, sh, (40, 40, 44), (78, 58, 46))
    # Звёзды в верхней части неба
    for i in range(34):
        seed = i * 29 + 11
        sx = int(_hash01(seed) * sw)
        sy = int(_hash01(seed + 1) * sh * 0.34)
        tw = _pulse(t, 0.9 + _hash01(seed + 2) * 1.4, _hash01(seed + 3) * 6.28)
        col = _lerp_color((64, 62, 66), (226, 222, 210), tw)
        pygame.draw.circle(surface, col, (sx, sy), 1)
    # Дальний лес у горизонта: ели из нескольких ярусов
    horizon = int(sh * 0.56)
    for i in range(16):
        fx = i / 15.0
        bh = int(sh * (0.06 + _hash01(i * 17 + 5) * 0.10))
        half = max(7, int(sw * 0.035))
        bx = int(sw * fx)
        for tier in range(3):
            tier_w = int(half * (1.0 - tier * 0.28))
            tier_h = int(bh * 0.48)
            base_y = horizon - int(bh * tier * 0.30)
            pygame.draw.polygon(surface, (30, 31, 29), [
                (bx - tier_w, base_y), (bx, base_y - tier_h),
                (bx + tier_w, base_y),
            ])
    # Насыпь
    ballast_y = int(sh * 0.80)
    pygame.draw.rect(surface, (40, 35, 32), (0, ballast_y, sw, sh - ballast_y))
    pygame.draw.rect(surface, (56, 48, 42), (0, ballast_y, sw, max(2, scale_ui(3))))
    # Шпалы бегут навстречу составу
    sleeper = max(14, scale_ui(24))
    step = max(3, sleeper // 3)
    offset = (t * 260.0) % sleeper
    x = -sleeper + offset
    while x < sw + sleeper:
        pygame.draw.rect(surface, (62, 50, 40),
                         (int(x), ballast_y - 2, step, max(5, scale_ui(7))))
        x += sleeper
    # Гравий насыпи
    for i in range(40):
        seed = i * 13 + 5
        gx = int(_hash01(seed) * sw)
        gy = ballast_y + max(4, scale_ui(8)) + int(_hash01(seed + 1) * (sh - ballast_y - 10))
        pygame.draw.circle(surface, (54, 47, 42), (gx, gy), 1)
    rail_h = max(2, scale_ui(3))
    rail_y = ballast_y - 5
    pygame.draw.rect(surface, (136, 132, 124), (0, rail_y, sw, rail_h))
    pygame.draw.rect(surface, (90, 86, 80), (0, rail_y + rail_h, sw, 1))

    body_h = max(16, scale_ui(30))
    body_y = rail_y - body_h - 3
    car_w = max(48, scale_ui(92))
    gap = max(6, scale_ui(11))
    pitch = car_w + gap
    count = max(4, int(sw / pitch) + 3)
    loop = count * pitch
    steel = (76, 80, 86)
    steel_dark = (50, 53, 58)
    rust = (140, 68, 36)
    wheel_r = max(3, scale_ui(5))
    for k in range(count):
        cx = int(_frac(t * 0.055 + k / float(count)) * loop - car_w)
        if cx > sw or cx + car_w < 0:
            continue
        is_loco = (k == 0)
        body = rust if is_loco else steel
        pygame.draw.rect(surface, body, (cx, body_y, car_w, body_h),
                         border_radius=max(2, scale_ui(3)))
        pygame.draw.rect(surface, steel_dark, (cx, body_y, car_w, body_h),
                         width=1, border_radius=max(2, scale_ui(3)))
        pygame.draw.rect(surface, steel_dark,
                         (cx, body_y, car_w, max(3, body_h // 3)))
        # Окна
        win_w = max(5, car_w // 7)
        win_h = max(4, body_h // 3)
        for wi in range(3):
            wx = cx + win_w + wi * (win_w + max(3, car_w // 14))
            glow = _pulse(t, 0.7, wi + k * 1.7)
            col = _lerp_color((126, 100, 48), (250, 202, 120), glow)
            pygame.draw.rect(surface, col,
                             (wx, body_y + max(4, body_h // 3), win_w, win_h))
        # Колёса
        for wi in range(2):
            wx = cx + int(car_w * (0.24 + wi * 0.5))
            pygame.draw.circle(surface, (28, 28, 32), (wx, rail_y),
                               wheel_r + 1)
            ang = t * 7.0
            pygame.draw.line(surface, (118, 114, 106), (wx, rail_y),
                             (int(wx + math.cos(ang) * wheel_r),
                              int(rail_y + math.sin(ang) * wheel_r)), 1)
        if is_loco:
            # Труба, фара и дым локомотива
            stack_x = cx + int(car_w * 0.68)
            stack_h = max(6, scale_ui(11))
            pygame.draw.rect(surface, steel_dark,
                             (stack_x - max(3, scale_ui(5)),
                              body_y - stack_h, max(6, scale_ui(10)),
                              stack_h))
            hx = cx + car_w
            hy = body_y + body_h // 2
            cone_len = max(40, scale_ui(90))
            spread = max(10, scale_ui(24))
            cone = [(hx, hy), (hx + cone_len, hy - spread),
                    (hx + cone_len, hy + spread)]
            pygame.draw.polygon(surface, (82, 74, 50), cone)
            pygame.draw.circle(surface, (255, 230, 158), (hx, hy),
                               max(2, scale_ui(4)))
            for k2 in range(6):
                cycle = _frac(t * 0.6 + k2 / 6.0)
                px = int(stack_x + cycle * scale_ui(70)
                         + math.sin(cycle * 6.28) * scale_ui(6))
                py = int(body_y - stack_h - cycle * sh * 0.34)
                r = int(scale_ui(4) + cycle * scale_ui(20))
                col = _lerp_color((132, 126, 116), (46, 42, 40), cycle)
                pygame.draw.circle(surface, col, (px, py), max(2, r))

def _draw_drill_field(surface, sw, sh, t):
    """Рудный участок: буровые вышки, пыль и общая лента с рудой."""
    _fill_gradient(surface, sw, sh, (92, 74, 56), (44, 36, 30))
    # Низкое солнце и дымка
    sun_x, sun_y = int(sw * 0.78), int(sh * 0.36)
    sun_r = max(14, scale_ui(28))
    for k in range(3):
        pygame.draw.circle(surface, _lerp_color((120, 96, 70), (92, 74, 56), k / 3.0),
                           (sun_x, sun_y), sun_r + max(8, scale_ui(16)) * (k + 1))
    pygame.draw.circle(surface, (250, 216, 158), (sun_x, sun_y), sun_r)
    # Два слоя дальних гор
    for layer, (base, amp, color) in enumerate((
            (0.50, 0.10, (72, 62, 52)),
            (0.58, 0.07, (56, 48, 41)),
    )):
        pts = [(0, sh)]
        for gx in range(0, sw + 50, 50):
            gy = int(sh * base
                     - math.sin(gx * 0.0045 + layer * 2.1) * sh * amp
                     - math.sin(gx * 0.012 + layer) * sh * amp * 0.45)
            pts.append((gx, gy))
        pts += [(sw, sh)]
        pygame.draw.polygon(surface, color, pts)

    ground_y = int(sh * 0.72)
    pygame.draw.rect(surface, (44, 37, 31), (0, ground_y, sw, sh - ground_y))
    pygame.draw.rect(surface, (86, 72, 56), (0, ground_y, sw, max(2, scale_ui(4))))
    # Россыпь руды: кластеры мелких камней
    ore_cols = ((96, 68, 46), (84, 86, 92), (108, 74, 46))
    for cluster in range(9):
        seed = cluster * 37 + 5
        cx = int(_hash01(seed) * sw)
        cy = int(ground_y + max(6, scale_ui(10))
                 + _hash01(seed + 1) * (sh - ground_y) * 0.55)
        for stone in range(5):
            s_seed = seed + stone * 7
            ox = int((_hash01(s_seed + 2) - 0.5) * scale_ui(46))
            oy = int((_hash01(s_seed + 3) - 0.5) * scale_ui(22))
            r = max(3, int(scale_ui(4) + _hash01(s_seed + 4) * scale_ui(6)))
            pygame.draw.circle(surface, ore_cols[cluster % 3], (cx + ox, cy + oy), r)
            pygame.draw.circle(surface, (40, 34, 29), (cx + ox, cy + oy), r, 1)

    # Буровые вышки
    for di, fx in enumerate((0.20, 0.50, 0.80)):
        cx = int(sw * fx)
        tower_h = int(sh * (0.32 + _hash01(di * 7 + 1) * 0.08))
        top_y = ground_y - tower_h
        half_w = max(16, scale_ui(34))
        # Опоры
        for side in (-1, 1):
            pygame.draw.line(surface, (128, 116, 100),
                             (cx + side * half_w, ground_y),
                             (cx, top_y), max(2, scale_ui(5)))
        # Раскосы и перекладины
        for lvl in range(4):
            u0 = lvl / 4.0
            u1 = (lvl + 1) / 4.0
            y0 = int(ground_y - u0 * tower_h)
            y1 = int(ground_y - u1 * tower_h)
            w0 = int(half_w * (1 - u0)) + 2
            w1 = int(half_w * (1 - u1)) + 2
            pygame.draw.line(surface, (96, 86, 74), (cx - w0, y0), (cx + w0, y0), 2)
            pygame.draw.line(surface, (96, 86, 74), (cx - w0, y0), (cx + w1, y1), 1)
        # Площадка и барабан лебёдки
        pygame.draw.rect(surface, (146, 132, 112),
                         (cx - max(10, scale_ui(18)), top_y - max(4, scale_ui(6)),
                          max(20, scale_ui(36)), max(5, scale_ui(8))))
        # Вращающийся патрон и качающаяся головка
        bob = math.sin(t * 2.6 + di * 1.9)
        head_y = int(top_y + max(4, scale_ui(9)) + bob * max(3, scale_ui(9)))
        pygame.draw.rect(surface, (168, 156, 138),
                         (cx - max(8, scale_ui(15)), head_y,
                          max(16, scale_ui(30)), max(6, scale_ui(11))),
                         border_radius=2)
        spin = t * 5.0 + di
        pygame.draw.line(surface, (110, 100, 86), (cx, head_y),
                         (int(cx + math.cos(spin) * max(5, scale_ui(11))),
                          int(head_y + math.sin(spin) * max(4, scale_ui(7)))),
                         max(2, scale_ui(4)))
        # Штанга вниз к забою
        pygame.draw.rect(surface, (104, 96, 84),
                         (cx - 2, head_y, max(3, scale_ui(5)), tower_h),
                         border_radius=1)
        # Мотор и ящики у основания
        pygame.draw.rect(surface, (64, 58, 50),
                         (cx - max(14, scale_ui(28)), ground_y - max(9, scale_ui(16)),
                          max(28, scale_ui(56)), max(9, scale_ui(16))),
                         border_radius=2)
        pygame.draw.rect(surface, (86, 76, 64),
                         (cx - max(22, scale_ui(46)), ground_y - max(14, scale_ui(24)),
                          max(10, scale_ui(18)), max(10, scale_ui(18))))
        pygame.draw.rect(surface, (58, 50, 42),
                         (cx - max(22, scale_ui(46)), ground_y - max(14, scale_ui(24)),
                          max(10, scale_ui(18)), max(10, scale_ui(18))), 1)
        # Пыль у забоя
        for k in range(5):
            cycle = _frac(t * 0.8 + k / 5.0 + di * 0.3)
            px = int(cx + math.sin(cycle * 6.28 + di) * scale_ui(32))
            py = int(ground_y - max(4, scale_ui(8)) - cycle * scale_ui(32))
            r = int(scale_ui(5) + cycle * scale_ui(12))
            col = _lerp_color((132, 118, 100), (44, 37, 31), cycle)
            pygame.draw.circle(surface, col, (px, py), max(2, r))
        # Фонарь
        if _pulse(t, 2.0, di) > 0.35:
            pygame.draw.circle(surface, (250, 132, 76),
                               (cx, top_y - max(6, scale_ui(12))),
                               max(2, scale_ui(5)))

    # Накатанная колея и ящики у вышек
    track_y = int(ground_y + (sh - ground_y) * 0.34)
    dash = max(14, scale_ui(26))
    offset = (t * 22.0) % (dash * 2)
    x = -dash + offset
    while x < sw + dash:
        for ty in (track_y, track_y + max(6, scale_ui(11))):
            pygame.draw.rect(surface, (52, 44, 36),
                             (int(x), ty, dash, max(2, scale_ui(3))))
        x += dash * 2
    for i, fx in enumerate((0.09, 0.63, 0.93)):
        bx = int(sw * fx)
        by = int(ground_y + (sh - ground_y) * 0.52)
        crate = max(12, scale_ui(24))
        pygame.draw.rect(surface, (104, 78, 48), (bx, by, crate, crate))
        pygame.draw.rect(surface, (70, 52, 34), (bx, by, crate, crate), 2)
        pygame.draw.line(surface, (70, 52, 34), (bx, by), (bx + crate, by + crate), 1)
        if i != 1:
            barrel_w = max(8, scale_ui(14))
            pygame.draw.rect(surface, (78, 82, 86),
                             (bx + crate + 4, by + crate // 3,
                              barrel_w, crate - crate // 3),
                             border_radius=2)

    # Нижняя лента с рудой
    belt_h = max(10, scale_ui(18))
    belt_y = sh - belt_h - max(4, scale_ui(8))
    pygame.draw.rect(surface, (60, 58, 56), (0, belt_y, sw, belt_h))
    pygame.draw.rect(surface, (116, 110, 100), (0, belt_y, sw, 2))
    pygame.draw.rect(surface, (36, 34, 32), (0, belt_y + belt_h - 2, sw, 2))
    item_w = max(8, scale_ui(16))
    for k in range(14):
        cycle = _frac(t * 0.20 + k / 14.0)
        ix = int(cycle * (sw + item_w * 2) - item_w)
        col = ((164, 104, 56), (138, 144, 150), (146, 72, 38))[k % 3]
        pygame.draw.rect(surface, col,
                         (ix, belt_y + 2, item_w, max(4, belt_h - 5)),
                         border_radius=2)

def _draw_wind_farm(surface, sw, sh, t):
    """Ветряки на холмах под медленно плывущими облаками."""
    _fill_gradient(surface, sw, sh, (58, 66, 74), (96, 92, 78))
    # Облака
    for i in range(6):
        seed = i * 23 + 7
        speed = 0.012 + _hash01(seed) * 0.012
        cx = int(_frac(_hash01(seed + 1) + t * speed) * (sw + 120) - 60)
        cy = int(sh * (0.10 + _hash01(seed + 2) * 0.28))
        r = int(scale_ui(16) + _hash01(seed + 3) * scale_ui(26))
        col = (78, 84, 90)
        pygame.draw.ellipse(surface, col, (cx - r, cy - r // 2, r * 2, r))
        pygame.draw.ellipse(surface, col,
                            (cx - r // 2, cy - r, r, r))
    # Холмы
    for layer, (base, height, color) in enumerate((
            (0.70, 0.10, (58, 62, 52)),
            (0.78, 0.08, (46, 50, 42)),
    )):
        pts = [(0, sh)]
        for gx in range(0, sw + 40, 40):
            gy = int(sh * base - math.sin(gx * 0.006 + layer * 1.7) * sh * height)
            pts.append((gx, gy))
        pts += [(sw, sh)]
        pygame.draw.polygon(surface, color, pts)
    # Ветряки
    for wi, fx in enumerate((0.20, 0.48, 0.76)):
        cx = int(sw * fx)
        hub_y = int(sh * (0.44 + _hash01(wi * 11 + 2) * 0.08))
        tower_w = max(4, scale_ui(7))
        base_y = int(sh * 0.74)
        pygame.draw.polygon(surface, (208, 206, 198), [
            (cx - tower_w, base_y), (cx + tower_w, base_y),
            (cx + max(2, tower_w // 2), hub_y), (cx - max(2, tower_w // 2), hub_y),
        ])
        blade_len = int(scale_ui(38) + _hash01(wi * 5) * scale_ui(16))
        ang = t * (0.9 + wi * 0.15) + wi
        for b in range(3):
            a = ang + b * (2 * math.pi / 3)
            ex = int(cx + math.cos(a) * blade_len)
            ey = int(hub_y + math.sin(a) * blade_len)
            pygame.draw.line(surface, (222, 220, 212), (cx, hub_y), (ex, ey),
                             max(2, scale_ui(4)))
        pygame.draw.circle(surface, (150, 148, 142), (cx, hub_y),
                           max(3, scale_ui(5)))
        if _pulse(t, 1.6, wi) > 0.5:
            pygame.draw.circle(surface, (250, 90, 70), (cx, hub_y - 2),
                               max(2, scale_ui(3)))
    # Трава, качающаяся на ветру
    for i in range(26):
        seed = i * 31 + 9
        gx = int(_hash01(seed) * sw)
        gy = int(sh * (0.80 + _hash01(seed + 1) * 0.16))
        sway = math.sin(t * 1.4 + seed) * max(2, scale_ui(4))
        pygame.draw.line(surface, (58, 68, 48), (gx, gy),
                         (gx + int(sway), gy - max(4, scale_ui(8))), 2)


def _draw_lab(surface, sw, sh, t):
    """Лаборатория: стенд с колбами, монитор с графиком и пар."""
    _fill_gradient(surface, sw, sh, (40, 46, 54), (24, 28, 34))
    # Трубы под потолком
    pipe_y = int(sh * 0.06)
    pygame.draw.rect(surface, (58, 64, 70), (0, pipe_y, sw, max(5, scale_ui(9))))
    pygame.draw.rect(surface, (86, 92, 98), (0, pipe_y, sw, 2))
    for i in range(4):
        vx = int(sw * (0.14 + i * 0.26))
        pygame.draw.circle(surface, (120, 96, 60), (vx, pipe_y + max(2, scale_ui(4))),
                           max(6, scale_ui(11)), max(2, scale_ui(3)))
        pygame.draw.line(surface, (120, 96, 60), (vx, pipe_y),
                         (vx, pipe_y - max(8, scale_ui(14))), max(2, scale_ui(3)))
    # Окна с ночным небом
    for i in range(2):
        wx = int(sw * (0.06 + i * 0.20))
        wy = int(sh * 0.14)
        ww = int(sw * 0.15)
        wh = int(sh * 0.20)
        pygame.draw.rect(surface, (22, 30, 40), (wx, wy, ww, wh), border_radius=3)
        for st in range(6):
            sx = wx + int(_hash01(st * 7 + i * 13) * (ww - 6)) + 3
            sy = wy + int(_hash01(st * 11 + i) * (wh - 6)) + 3
            tw = _pulse(t, 1.1 + st * 0.2, st + i)
            pygame.draw.circle(surface, _lerp_color((60, 74, 92), (220, 230, 240), tw),
                               (sx, sy), 1)
        pygame.draw.circle(surface, (200, 206, 200),
                           (wx + int(ww * 0.7), wy + int(wh * 0.3)),
                           max(4, scale_ui(9)))
        pygame.draw.rect(surface, (74, 82, 90), (wx, wy, ww, wh), 2, border_radius=3)
        pygame.draw.line(surface, (74, 82, 90), (wx + ww // 2, wy),
                         (wx + ww // 2, wy + wh), 2)
    # Полка с бутылями
    shelf_y = int(sh * 0.42)
    pygame.draw.rect(surface, (58, 52, 46), (int(sw * 0.03), shelf_y,
                                             int(sw * 0.30), max(4, scale_ui(7))))
    bottle_cols = ((96, 150, 120), (150, 110, 70), (120, 140, 170), (160, 120, 150))
    for i in range(5):
        bx = int(sw * 0.05) + i * int(sw * 0.055)
        bw = max(6, scale_ui(12))
        bh = max(12, scale_ui(24)) - (i % 2) * max(3, scale_ui(5))
        pygame.draw.rect(surface, bottle_cols[i % 4],
                         (bx, shelf_y - bh, bw, bh), border_radius=2)
        pygame.draw.rect(surface, (40, 36, 32), (bx, shelf_y - bh - max(3, scale_ui(5)),
                                                 bw, max(3, scale_ui(5))))
    # Монитор с графиком
    mon_w = int(sw * 0.32)
    mon_h = int(sh * 0.26)
    mon_x = int(sw * 0.58)
    mon_y = int(sh * 0.14)
    pygame.draw.rect(surface, (16, 22, 20), (mon_x, mon_y, mon_w, mon_h),
                     border_radius=4)
    pygame.draw.rect(surface, (78, 86, 82), (mon_x, mon_y, mon_w, mon_h), 2,
                     border_radius=4)
    for gy in range(mon_y + 10, mon_y + mon_h - 8, max(8, mon_h // 5)):
        pygame.draw.line(surface, (30, 46, 36), (mon_x + 6, gy),
                         (mon_x + mon_w - 6, gy), 1)
    pts = []
    for gx in range(8, mon_w - 8, 3):
        yy = (mon_h // 2
              + math.sin(gx * 0.09 + t * 2.4) * mon_h * 0.30
              + math.sin(gx * 0.03 - t * 1.2) * mon_h * 0.12)
        pts.append((mon_x + gx, int(mon_y + yy)))
    if len(pts) > 1:
        pygame.draw.lines(surface, (118, 236, 152), False, pts, 2)
    # Пол в перспективе
    floor_y = int(sh * 0.72)
    pygame.draw.rect(surface, (32, 34, 38), (0, floor_y, sw, sh - floor_y))
    for i in range(6):
        y = floor_y + int((sh - floor_y) * (i / 5.0) ** 1.6)
        pygame.draw.line(surface, (40, 43, 48), (0, y), (sw, y), 1)
    for i in range(9):
        x_top = int(sw * (i / 8.0))
        pygame.draw.line(surface, (40, 43, 48),
                         (int(sw * 0.5 + (x_top - sw * 0.5) * 0.55), floor_y),
                         (x_top, sh), 1)
    # Стенд
    bench_y = floor_y - max(10, scale_ui(18))
    bench_h = max(10, scale_ui(18))
    pygame.draw.rect(surface, (66, 58, 50), (0, bench_y, sw, bench_h))
    pygame.draw.rect(surface, (104, 94, 82), (0, bench_y, sw, max(2, scale_ui(3))))
    for i in range(6):
        dx = int(sw * (0.04 + i * 0.14))
        pygame.draw.rect(surface, (58, 52, 46),
                         (dx, bench_y + bench_h, int(sw * 0.10),
                          max(6, scale_ui(13))), 1)
    # Колбы
    flask_w = max(34, scale_ui(84))
    flask_h = max(48, scale_ui(136))
    liquids = ((120, 220, 200), (240, 180, 90), (200, 120, 220))
    for fi, fx in enumerate((0.10, 0.26, 0.42)):
        base_x = int(sw * fx)
        neck_w = max(8, flask_w // 3)
        top_y = bench_y - flask_h
        pygame.draw.polygon(surface, (86, 98, 106), [
            (base_x - flask_w // 2, bench_y),
            (base_x + flask_w // 2, bench_y),
            (base_x + neck_w // 2, top_y),
            (base_x - neck_w // 2, top_y),
        ], 3)
        level = 0.45 + 0.20 * _pulse(t, 0.9 + fi * 0.25, fi * 1.5)
        fill_top = int(bench_y - (flask_h * 0.60) * level)
        half = int(flask_w * 0.42 * level)
        pygame.draw.polygon(surface, liquids[fi], [
            (base_x - flask_w // 2 + 2, bench_y - 2),
            (base_x + flask_w // 2 - 2, bench_y - 2),
            (base_x + half, fill_top),
            (base_x - half, fill_top),
        ])
        for k in range(6):
            cycle = _frac(t * (0.35 + fi * 0.07) + k / 6.0)
            bx = base_x + int(math.sin(cycle * 9.0 + k) * flask_w * 0.24)
            by = int(bench_y - 4 - cycle * (bench_y - fill_top) * 1.05)
            pygame.draw.circle(surface, (238, 248, 244), (bx, by),
                               max(1, int(scale_ui(2))))
    # Микроскоп
    mx = int(sw * 0.80)
    pygame.draw.rect(surface, (70, 76, 82),
                     (mx - max(16, scale_ui(28)), bench_y - max(6, scale_ui(10)),
                      max(32, scale_ui(56)), max(6, scale_ui(10))),
                     border_radius=2)
    pygame.draw.line(surface, (118, 124, 130), (mx, bench_y - max(6, scale_ui(10))),
                     (mx - max(6, scale_ui(12)), bench_y - max(46, scale_ui(88))),
                     max(3, scale_ui(6)))
    pygame.draw.line(surface, (118, 124, 130),
                     (mx - max(6, scale_ui(12)), bench_y - max(46, scale_ui(88))),
                     (mx + max(10, scale_ui(20)), bench_y - max(38, scale_ui(70))),
                     max(2, scale_ui(5)))
    pygame.draw.circle(surface, (166, 172, 176),
                       (mx - max(6, scale_ui(12)), bench_y - max(46, scale_ui(88))),
                       max(3, scale_ui(6)))
    # Пар поднимается над колбами
    for i in range(12):
        seed = i * 19 + 5
        cycle = _frac(t * 0.16 + _hash01(seed))
        px = int(sw * (0.06 + _hash01(seed + 1) * 0.42)
                 + math.sin(cycle * 5.0 + seed) * scale_ui(12))
        py = int(bench_y - scale_ui(26) - cycle * sh * 0.30)
        r = int(scale_ui(6) + cycle * scale_ui(16))
        col = _lerp_color((66, 74, 82), (38, 44, 50), cycle)
        pygame.draw.circle(surface, col, (px, py), max(2, r))

def _draw_rocket_pad(surface, sw, sh, t):
    """Стартовый стол: ракета, пламя и клубы пара."""
    _fill_gradient(surface, sw, sh, (22, 26, 38), (40, 34, 32))
    # Звёзды
    for i in range(40):
        seed = i * 29 + 3
        x = int(_hash01(seed) * sw)
        y = int(_hash01(seed + 1) * sh * 0.55)
        tw = _pulse(t, 1.2 + _hash01(seed + 2), _hash01(seed + 3) * 6.28)
        col = _lerp_color((60, 66, 84), (230, 226, 210), tw)
        pygame.draw.circle(surface, col, (x, y), 1)
    ground_y = int(sh * 0.80)
    pygame.draw.rect(surface, (30, 28, 28), (0, ground_y, sw, sh - ground_y))
    pygame.draw.rect(surface, (56, 52, 48), (0, ground_y, sw, 3))
    # Бетонная площадка и отбойный желоб
    pad_w = int(sw * 0.20)
    pad_x = int(sw * 0.26) - pad_w // 2
    pygame.draw.rect(surface, (70, 68, 64), (pad_x, ground_y - max(3, scale_ui(5)),
                                             pad_w, max(6, scale_ui(10))))
    pygame.draw.rect(surface, (46, 44, 42),
                     (pad_x + pad_w // 3, ground_y, pad_w // 3,
                      sh - ground_y))
    # Стартовый стол (слева от центра: центр занимает панель меню)
    rocket_x = int(sw * 0.26)
    rocket_h = int(sh * 0.52)
    rocket_w = max(18, scale_ui(34))
    base_y = ground_y - max(6, scale_ui(10))
    # Ферма обслуживания
    for side in (-1, 1):
        tx = rocket_x + side * max(30, scale_ui(58))
        pygame.draw.line(surface, (92, 88, 82), (tx, ground_y),
                         (tx, ground_y - rocket_h * 0.8), max(2, scale_ui(3)))
        pygame.draw.line(surface, (70, 66, 62), (tx, ground_y - rocket_h * 0.55),
                         (rocket_x + side * rocket_w, ground_y - rocket_h * 0.45),
                         2)
    # Корпус ракеты
    body_top = base_y - rocket_h
    pygame.draw.rect(surface, (206, 204, 196),
                     (rocket_x - rocket_w // 2, body_top, rocket_w, rocket_h),
                     border_radius=max(3, scale_ui(4)))
    pygame.draw.polygon(surface, (188, 60, 52), [
        (rocket_x - rocket_w // 2, body_top + rocket_h * 0.10),
        (rocket_x, body_top - max(14, scale_ui(30))),
        (rocket_x + rocket_w // 2, body_top + rocket_h * 0.10),
    ])
    pygame.draw.rect(surface, (86, 100, 118),
                     (rocket_x - rocket_w // 2, body_top + rocket_h * 0.45,
                      rocket_w, max(4, rocket_h * 0.06)))
    # Сопла и пламя
    for side in (-1, 1):
        nx = rocket_x + side * rocket_w // 3
        pygame.draw.polygon(surface, (72, 68, 64), [
            (nx - max(4, scale_ui(7)), base_y),
            (nx + max(4, scale_ui(7)), base_y),
            (nx, base_y + max(5, scale_ui(9))),
        ])
    flicker = 0.75 + 0.25 * _pulse(t, 9.0, 0.0)
    flame_h = int(scale_ui(54) * flicker)
    flame_top = base_y + max(4, scale_ui(8))
    # Тёплое зарево под соплами
    pygame.draw.ellipse(surface, (120, 62, 26),
                        (rocket_x - rocket_w, flame_top,
                         rocket_w * 2, max(8, flame_h // 2)))
    for k, col in enumerate(((255, 240, 186), (252, 180, 66), (224, 96, 42))):
        w = max(5, int(rocket_w * (0.62 - k * 0.14)))
        pygame.draw.polygon(surface, col, [
            (rocket_x - w, flame_top),
            (rocket_x + w, flame_top),
            (rocket_x + int(w * 0.3), flame_top + flame_h),
            (rocket_x - int(w * 0.3), flame_top + flame_h - k * 3),
        ])
    # Пар расходится по площадке
    for i in range(14):
        seed = i * 13 + 11
        cycle = _frac(t * 0.24 + _hash01(seed))
        side = -1 if i % 2 else 1
        px = int(rocket_x + side * (scale_ui(40) + cycle * sw * 0.30))
        py = int(ground_y - cycle * sh * 0.08 + _hash01(seed + 4) * scale_ui(6))
        r = int(scale_ui(8) + cycle * scale_ui(24))
        col = _lerp_color((158, 154, 146), (44, 40, 38), cycle)
        pygame.draw.circle(surface, col, (px, py), max(2, r))
    # Маяки
    for i, fx in enumerate((0.12, 0.88)):
        lx = int(sw * fx)
        if _pulse(t, 1.8, i * 2.0) > 0.35:
            pygame.draw.circle(surface, (250, 90, 70),
                               (lx, ground_y - max(8, scale_ui(14))),
                               max(3, scale_ui(4)))


def _draw_rain_refinery(surface, sw, sh, t):
    """Нефтезавод под дождём: градирни, пар и блики в лужах."""
    _fill_gradient(surface, sw, sh, (38, 42, 46), (26, 28, 30))
    ground_y = int(sh * 0.80)
    # Градирни
    for i, fx in enumerate((0.18, 0.46, 0.74)):
        cx = int(sw * fx)
        tower_w = max(28, scale_ui(64))
        tower_h = int(sh * (0.34 + _hash01(i * 9) * 0.10))
        top_y = ground_y - tower_h
        pygame.draw.polygon(surface, (44, 42, 40), [
            (cx - tower_w // 2, ground_y),
            (cx + tower_w // 2, ground_y),
            (cx + tower_w // 3, top_y),
            (cx - tower_w // 3, top_y),
        ])
        pygame.draw.line(surface, (62, 60, 56), (cx - tower_w // 3, top_y),
                         (cx + tower_w // 3, top_y), 3)
        # Пар
        for k in range(5):
            cycle = _frac(t * 0.16 + k / 5.0 + i * 0.2)
            px = int(cx + math.sin(cycle * 4.0 + i) * scale_ui(18)
                     + cycle * scale_ui(26))
            py = int(top_y - cycle * sh * 0.30)
            r = int(scale_ui(10) + cycle * scale_ui(34))
            col = _lerp_color((92, 96, 100), (36, 40, 44), cycle)
            pygame.draw.circle(surface, col, (px, py), max(2, r))
    # Трубы и резервуары
    pygame.draw.rect(surface, (34, 32, 30), (0, ground_y, sw, sh - ground_y))
    for i, fx in enumerate((0.90, 0.96)):
        cx = int(sw * fx)
        tank_w = max(14, scale_ui(28))
        pygame.draw.rect(surface, (52, 56, 58), (cx - tank_w // 2,
                                                 ground_y - tank_w,
                                                 tank_w, tank_w),
                         border_radius=2)
        pygame.draw.ellipse(surface, (68, 72, 74),
                            (cx - tank_w // 2, ground_y - tank_w - 4,
                             tank_w, max(3, tank_w // 4)))
    # Дождь
    rain_col = (118, 128, 136)
    for i in range(110):
        seed = i * 37 + 7
        speed = 2.4 + _hash01(seed) * 1.6
        cycle = _frac(t * speed * 0.35 + _hash01(seed + 1))
        x = int(_hash01(seed + 2) * (sw + 80) - 40 + cycle * 26)
        y = int(cycle * sh)
        length = max(4, int(scale_ui(6) + _hash01(seed + 3) * scale_ui(8)))
        pygame.draw.line(surface, rain_col, (x, y), (x - 4, y + length), 1)
    # Лужи с бликами
    for i in range(7):
        seed = i * 23 + 1
        px = int(_hash01(seed) * sw)
        pw = max(20, int(scale_ui(46) + _hash01(seed + 1) * scale_ui(40)))
        py = int(ground_y + max(6, scale_ui(12)) + _hash01(seed + 2) * (sh - ground_y - 16))
        pygame.draw.ellipse(surface, (46, 50, 56), (px, py, pw, max(5, pw // 4)))
        shimmer = _pulse(t, 1.6, i)
        pygame.draw.ellipse(surface, _lerp_color((46, 52, 58), (86, 96, 104), shimmer),
                            (px + pw // 4, py + 2, max(6, pw // 3), max(2, pw // 10)))


def _draw_blueprint(surface, sw, sh, t):
    """Чертёж: схема завода рисует себя сама под сканирующей линией."""
    _fill_gradient(surface, sw, sh, (22, 38, 58), (14, 24, 38))
    grid = max(16, scale_ui(28))
    line_col = (34, 58, 86)
    for gx in range(0, sw, grid):
        pygame.draw.line(surface, line_col, (gx, 0), (gx, sh), 1)
    for gy in range(0, sh, grid):
        pygame.draw.line(surface, line_col, (0, gy), (sw, gy), 1)
    cyan = (150, 220, 235)
    reveal = _frac(t * 0.30)
    # Каркас будущего завода
    blocks = (
        (0.16, 0.30, 0.22, 0.16), (0.44, 0.22, 0.18, 0.24),
        (0.68, 0.34, 0.20, 0.14), (0.30, 0.62, 0.28, 0.12),
    )
    for bi, (bx, by, bw, bh) in enumerate(blocks):
        rect = pygame.Rect(int(sw * bx), int(sh * by),
                           int(sw * bw), int(sh * bh))
        progress = max(0.0, min(1.0, (reveal - bi * 0.09) / 0.20))
        if progress <= 0.0:
            continue
        pygame.draw.rect(surface, cyan, rect, 2)
        # Внутренние линии «рисунка»: ряды секций и ось
        inner_w = int(rect.w * progress)
        if inner_w > 12:
            for row in range(1, 3):
                ly = rect.y + rect.h * row // 3
                pygame.draw.line(surface, (60, 96, 120),
                                 (rect.x + 3, ly), (rect.x + inner_w - 3, ly), 1)
            pygame.draw.line(surface, _lerp_color((60, 96, 120), cyan, progress),
                             (rect.x + 4, rect.centery),
                             (rect.x + 4 + inner_w - 8, rect.centery), 1)
            # Штриховка по краю
            for hatch in range(3):
                hx = rect.x + 8 + hatch * 10
                if hx < rect.x + inner_w - 8:
                    pygame.draw.line(surface, (54, 88, 112),
                                     (hx, rect.bottom - 4), (hx + 5, rect.bottom - 9), 1)
    # Соединительные магистрали
    pipe_progress = max(0.0, min(1.0, (reveal - 0.30) / 0.45))
    if pipe_progress > 0.0:
        pts = [(int(sw * 0.30), int(sh * 0.38)), (int(sw * 0.52), int(sh * 0.38)),
               (int(sw * 0.52), int(sh * 0.68)), (int(sw * 0.72), int(sh * 0.68))]
        drawn = [pts[0]]
        remaining = pipe_progress * 3.0
        for k in range(3):
            if remaining <= 0:
                break
            u = min(1.0, remaining)
            x0, y0 = pts[k]
            x1, y1 = pts[k + 1]
            drawn.append((int(x0 + (x1 - x0) * u), int(y0 + (y1 - y0) * u)))
            remaining -= 1.0
        if len(drawn) > 1:
            pygame.draw.lines(surface, cyan, False, drawn, 2)
    # Вращающаяся шестерня-штамп
    _draw_gear(surface, int(sw * 0.86), int(sh * 0.70),
               scale_ui(58), t * 0.7, (82, 132, 164), teeth=11)
    # Штамп чертежа
    stamp = pygame.Rect(int(sw * 0.72), int(sh * 0.84), int(sw * 0.22), int(sh * 0.10))
    pygame.draw.rect(surface, (44, 78, 104), stamp, 1)
    for row in range(1, 3):
        ly = stamp.y + stamp.h * row // 3
        pygame.draw.line(surface, (44, 78, 104), (stamp.x, ly),
                         (stamp.right, ly), 1)
    pygame.draw.line(surface, (44, 78, 104),
                     (stamp.x + stamp.w // 2, stamp.y),
                     (stamp.x + stamp.w // 2, stamp.bottom), 1)
    # Размерные линии
    pygame.draw.line(surface, (58, 96, 124), (int(sw * 0.16), int(sh * 0.90)),
                     (int(sw * 0.60), int(sh * 0.90)), 1)
    for fx in (0.16, 0.60):
        x = int(sw * fx)
        pygame.draw.line(surface, (58, 96, 124), (x, int(sh * 0.88)),
                         (x, int(sh * 0.92)), 1)
    # Сканирующая линия
    scan_y = int(_frac(t * 0.18) * sh)
    pygame.draw.rect(surface, (86, 150, 186), (0, scan_y, sw, 2))
    glow = pygame.Surface((sw, max(8, scale_ui(14))), pygame.SRCALPHA)
    glow.fill((70, 140, 180, 40))
    surface.blit(glow, (0, scan_y + 2))


def _draw_hive(surface, sw, sh, t):
    """Пещера мицелидов: пульсирующий улей, отростки и споры."""
    _fill_gradient(surface, sw, sh, (38, 22, 32), (18, 11, 16))
    flesh = (128, 44, 84)
    flesh_light = (206, 92, 138)
    flesh_dark = (74, 26, 50)
    # Свод пещеры
    for i in range(11):
        seed = i * 17 + 5
        cx = int(sw * (i / 10.0))
        r = int(scale_ui(34) + _hash01(seed) * scale_ui(56))
        pygame.draw.circle(surface, (28, 17, 24), (cx, -r // 3), r)
    # Сеть жил по стенам
    for vi in range(7):
        seed = vi * 31 + 3
        x0 = int(_hash01(seed) * sw)
        pts = []
        for s in range(14):
            u = s / 13.0
            pts.append((int(x0 + math.sin(u * 6.0 + vi) * scale_ui(26)),
                        int(sh * 0.62 * u)))
        pygame.draw.lines(surface, _lerp_color(flesh_dark, (96, 34, 62),
                                               _pulse(t, 0.7, vi)), False, pts,
                          max(2, scale_ui(4)))
    # Центральный улей
    core_x = int(sw * 0.28)
    core_y = int(sh * 0.52)
    core_r = int(min(sw, sh) * 0.20)
    pulse = _pulse(t, 0.9, 0.0)
    for ring in range(4):
        rr = int(core_r * (0.55 + ring * 0.20)
                 + (pulse - 0.5) * scale_ui(6))
        pygame.draw.circle(surface, _lerp_color(flesh_dark, flesh, ring / 3.0),
                           (core_x, core_y), max(6, rr), max(3, scale_ui(6)))
    pygame.draw.circle(surface, flesh, (core_x, core_y), int(core_r * 0.6))
    pygame.draw.circle(surface, _lerp_color(flesh_light, (255, 226, 240), pulse),
                       (core_x, core_y), max(5, int(core_r * 0.28)))
    # Коконы на полу
    ground_y = int(sh * 0.80)
    pygame.draw.ellipse(surface, (26, 14, 20), (-sw // 5, ground_y, sw * 1.4, sh))
    for i, fx in enumerate((0.14, 0.30, 0.70, 0.86)):
        cx = int(sw * fx)
        p = _pulse(t, 0.8 + i * 0.16, i * 1.4)
        r = int(scale_ui(20) + p * scale_ui(8))
        cy = int(ground_y + max(4, scale_ui(12)))
        pygame.draw.circle(surface, flesh_dark, (cx, cy), r + max(3, scale_ui(4)))
        pygame.draw.circle(surface, flesh, (cx, cy), r)
        pygame.draw.circle(surface, _lerp_color(flesh, flesh_light, p),
                           (cx, cy), max(3, r // 2))
        pygame.draw.circle(surface, _lerp_color(flesh_light, (255, 230, 244), p),
                           (cx, cy), max(2, r // 5))
    # Отростки тянутся вверх
    for vi, fx in enumerate((0.08, 0.24, 0.44, 0.62, 0.78, 0.94)):
        base_x = int(sw * fx)
        pts = []
        for s in range(14):
            u = s / 13.0
            sway = math.sin(t * 1.2 + vi * 1.7 + u * 3.6) * scale_ui(18) * u
            pts.append((int(base_x + sway), int(sh - u * sh * (0.34 + 0.09 * (vi % 3)))))
        pygame.draw.lines(surface, _lerp_color((88, 30, 60), (156, 62, 104),
                                               _pulse(t, 0.9, vi)), False,
                          pts, max(3, scale_ui(7)))
        pygame.draw.circle(surface, flesh_light, pts[-1], max(2, scale_ui(4)))
    # Споры
    for i in range(46):
        seed = i * 29 + 13
        cycle = _frac(t * (0.05 + _hash01(seed) * 0.07) + _hash01(seed + 1))
        px = int(_hash01(seed + 2) * sw + math.sin(t * 0.7 + seed) * scale_ui(18))
        py = int(sh - cycle * sh * 0.9)
        size = max(1, int(scale_ui(2) + _hash01(seed + 3) * scale_ui(2)))
        pygame.draw.circle(surface, _lerp_color(flesh_light, (30, 16, 24), cycle),
                           (px, py), size)

def _draw_smelter_pour(surface, sw, sh, t):
    """Литейный цех: ковш льёт расплав в изложницы, летят искры."""
    _fill_gradient(surface, sw, sh, (48, 34, 28), (24, 17, 15))
    # Кирпичная стена
    brick_h = max(12, scale_ui(26))
    for row in range(int(sh * 0.62) // brick_h):
        y = row * brick_h
        offset = (row % 2) * brick_h
        x = -offset
        while x < sw:
            pygame.draw.rect(surface, (56, 36, 28),
                             (int(x), y, brick_h * 2 - 2, brick_h - 2))
            x += brick_h * 2
    for i in range(3):
        bx = int(sw * (0.06 + i * 0.44))
        pygame.draw.rect(surface, (34, 25, 21),
                         (bx, 0, max(8, scale_ui(14)), int(sh * 0.62)))
    floor_y = int(sh * 0.78)
    pygame.draw.rect(surface, (32, 24, 21), (0, floor_y, sw, sh - floor_y))
    heat = _pulse(t, 1.3, 0.0)
    pygame.draw.rect(surface, _lerp_color((64, 32, 20), (108, 50, 24), heat),
                     (0, floor_y, sw, max(8, scale_ui(16))))
    # Печь с арочным устьем
    fx0 = int(sw * 0.05)
    fw = int(sw * 0.26)
    fh = int(sh * 0.34)
    f_top = floor_y - fh
    pygame.draw.rect(surface, (44, 32, 27), (fx0, f_top, fw, fh))
    pygame.draw.rect(surface, (70, 52, 42), (fx0, f_top, fw, max(4, scale_ui(9))))
    arch_w = int(fw * 0.66)
    arch_h = int(fh * 0.62)
    arch_x = fx0 + (fw - arch_w) // 2
    inner = _pulse(t, 2.4, 0.7)
    glow_col = _lerp_color((178, 74, 26), (255, 200, 96), inner)
    # Арочное устье: полукруг сверху и прямоугольник до пола.
    pygame.draw.rect(surface, (24, 16, 13),
                     (arch_x - 4, floor_y - arch_h, arch_w + 8, arch_h + 4))
    pygame.draw.ellipse(surface, (24, 16, 13),
                        (arch_x - 4, floor_y - arch_h - 10, arch_w + 8, 24))
    pygame.draw.rect(surface, glow_col,
                     (arch_x, floor_y - arch_h // 2, arch_w, arch_h // 2))
    pygame.draw.ellipse(surface, glow_col,
                        (arch_x, floor_y - arch_h, arch_w, arch_h))
    # Яркое ядро горна
    pygame.draw.ellipse(surface, _lerp_color(glow_col, (255, 246, 210), 0.55),
                        (arch_x + arch_w // 5, floor_y - int(arch_h * 0.7),
                         int(arch_w * 0.6), int(arch_h * 0.55)))
    pygame.draw.ellipse(surface, (150, 58, 22),
                        (arch_x, floor_y - arch_h, arch_w, arch_h), 3)
    # Тёплый отсвет на полу под устьем
    pygame.draw.ellipse(surface, _lerp_color((64, 32, 20), (150, 78, 36), inner),
                        (arch_x - arch_w // 3, floor_y,
                         arch_w + arch_w // 2, max(6, scale_ui(14))))
    # Кран-балка и ковш
    pour_x = int(sw * 0.60)
    ladle_y = int(sh * 0.42)
    beam_y = int(sh * 0.05)
    pygame.draw.rect(surface, (58, 54, 50), (0, beam_y, sw, max(6, scale_ui(11))))
    pygame.draw.rect(surface, (86, 80, 74), (0, beam_y, sw, 2))
    hook_x = pour_x + int(math.sin(t * 0.9) * scale_ui(18))
    pygame.draw.line(surface, (70, 66, 62), (hook_x, beam_y), (hook_x, ladle_y), 2)
    pygame.draw.circle(surface, (110, 104, 96), (hook_x, beam_y + 4),
                       max(3, scale_ui(6)), 2)
    tilt = math.sin(t * 1.1) * 0.18
    ladle_w = max(38, scale_ui(78))
    ladle_h = max(26, scale_ui(50))
    lx = pour_x
    pygame.draw.polygon(surface, (92, 86, 78), [
        (lx - ladle_w // 2, ladle_y),
        (lx + ladle_w // 2, ladle_y),
        (lx + int(ladle_w * 0.32) + int(tilt * 70), ladle_y + ladle_h),
        (lx - int(ladle_w * 0.32) + int(tilt * 70), ladle_y + ladle_h),
    ])
    pygame.draw.polygon(surface, (255, 204, 118), [
        (lx - ladle_w // 2 + 5, ladle_y + 4),
        (lx + ladle_w // 2 - 5, ladle_y + 4),
        (lx + int(ladle_w * 0.28), ladle_y + ladle_h - 4),
        (lx - int(ladle_w * 0.28), ladle_y + ladle_h - 4),
    ])
    # Струя металла
    mold_y = floor_y + max(4, scale_ui(8))
    stream_x = lx + int(tilt * 70)
    stream_w = max(5, scale_ui(9))
    pygame.draw.polygon(surface, (255, 214, 132), [
        (stream_x - stream_w, ladle_y + ladle_h),
        (stream_x + stream_w, ladle_y + ladle_h),
        (stream_x + stream_w // 2, mold_y),
        (stream_x - stream_w // 2, mold_y),
    ])
    # Изложницы в ряд
    for i, fx in enumerate((0.32, 0.52, 0.72, 0.90)):
        cx = int(sw * fx)
        mw = max(44, scale_ui(90))
        mh = max(20, scale_ui(40))
        pygame.draw.rect(surface, (52, 44, 38), (cx - mw // 2, mold_y, mw, mh),
                         border_radius=3)
        pygame.draw.rect(surface, (26, 21, 19), (cx - mw // 2, mold_y, mw, mh),
                         2, border_radius=3)
        hot = _pulse(t, 1.2 + i * 0.2, i * 1.5)
        pygame.draw.rect(surface, _lerp_color((156, 74, 28), (255, 200, 100), hot),
                         (cx - mw // 2 + 5, mold_y + 4, mw - 10, mh - 10),
                         border_radius=2)
        # Слиток рядом
        ingot_y = mold_y + mh + max(3, scale_ui(6))
        if ingot_y + max(8, scale_ui(14)) < sh:
            pygame.draw.rect(surface, (168, 122, 66),
                             (cx - max(10, scale_ui(20)), ingot_y,
                              max(20, scale_ui(40)), max(8, scale_ui(14))),
                             border_radius=2)
    # Лампы на балке
    for i in range(3):
        lx = int(sw * (0.22 + i * 0.30))
        pygame.draw.line(surface, (70, 66, 62), (lx, beam_y),
                         (lx, beam_y + max(8, scale_ui(16))), 2)
        shade = max(8, scale_ui(15))
        pygame.draw.polygon(surface, (56, 52, 48), [
            (lx - shade, beam_y + max(8, scale_ui(16))),
            (lx + shade, beam_y + max(8, scale_ui(16))),
            (lx + shade // 3, beam_y + max(2, scale_ui(5)) + max(8, scale_ui(16))),
            (lx - shade // 3, beam_y + max(2, scale_ui(5)) + max(8, scale_ui(16))),
        ])
        if _pulse(t, 1.6, i * 1.7) > 0.2:
            pygame.draw.circle(surface, (252, 216, 150),
                               (lx, beam_y + max(10, scale_ui(20))),
                               max(2, scale_ui(4)))
    # Штабель слитков у печи
    ingot_w = max(16, scale_ui(32))
    ingot_h = max(7, scale_ui(12))
    for i in range(3):
        pygame.draw.rect(surface, (176, 128, 70),
                         (int(sw * 0.30), floor_y + max(10, scale_ui(18)) + i * ingot_h,
                          ingot_w - i * 4, ingot_h - 2), border_radius=2)
    # Искры
    for i in range(52):
        seed = i * 23 + 7
        cycle = _frac(t * (0.5 + _hash01(seed) * 0.9) + _hash01(seed + 1))
        px = int(stream_x + math.sin(cycle * 7.0 + seed) * scale_ui(46)
                 - cycle * scale_ui(24))
        py = int(mold_y - cycle * sh * 0.50)
        size = max(1, int(scale_ui(2) + _hash01(seed + 2) * scale_ui(3)))
        col = _lerp_color((255, 236, 170), (150, 46, 18), cycle)
        pygame.draw.circle(surface, col, (px, py), size)
    # Дым под потолком
    for i in range(12):
        seed = i * 31 + 3
        cycle = _frac(t * 0.11 + _hash01(seed))
        px = int(_hash01(seed + 1) * sw)
        py = int(sh * 0.12 * (1.0 + cycle) + cycle * sh * 0.10)
        r = int(scale_ui(14) + cycle * scale_ui(32))
        pygame.draw.circle(surface, _lerp_color((110, 92, 78), (62, 46, 38), cycle),
                           (px, py), max(2, r))

def _draw_radar(surface, sw, sh, t):
    """Экран радара: луч обметает сектор, вокруг вспыхивают метки."""
    _fill_gradient(surface, sw, sh, (14, 32, 26), (8, 18, 15))
    cx, cy = int(sw * 0.30), int(sh * 0.56)
    radius = int(min(sw, sh) * 0.44)
    green = (120, 235, 160)
    dim = (36, 82, 62)
    # Сетка
    for k in range(1, 4):
        pygame.draw.circle(surface, dim, (cx, cy), int(radius * k / 3.0), 1)
    pygame.draw.line(surface, dim, (cx - radius, cy), (cx + radius, cy), 1)
    pygame.draw.line(surface, dim, (cx, cy - radius), (cx, cy + radius), 1)
    # Сектор развёртки: гребёнка лучей с плавным затуханием
    sweep = (t * 1.1) % (2 * math.pi)
    # Полупрозрачный клин рисуем только на маленькой поверхности луча,
    # чтобы не выделять полноэкранный SRCALPHA-слой каждый кадр.
    for k in range(30):
        a = sweep - k * 0.026
        col = _lerp_color(green, (16, 36, 30), k / 30.0)
        pygame.draw.line(surface, col, (cx, cy),
                         (int(cx + math.cos(a) * radius),
                          int(cy + math.sin(a) * radius)), 2)
    pygame.draw.circle(surface, (8, 18, 15), (cx, cy), max(2, scale_ui(3)))
    # Метки
    for i in range(14):
        seed = i * 41 + 5
        br = radius * (0.25 + _hash01(seed) * 0.72)
        angle = _hash01(seed + 1) * 2 * math.pi
        bx = int(cx + math.cos(angle) * br)
        by = int(cy + math.sin(angle) * br)
        # Яркость зависит от того, насколько недавно луч прошёл мимо метки
        delta = (sweep - angle) % (2 * math.pi)
        glow = max(0.0, 1.0 - delta / 1.4)
        if glow <= 0.05:
            continue
        r = max(2, int(scale_ui(2) + glow * scale_ui(4)))
        pygame.draw.circle(surface, _lerp_color((30, 60, 48), (200, 255, 210), glow),
                           (bx, by), r)
    # Рамка и подписи
    pygame.draw.rect(surface, dim, (6, 6, sw - 12, sh - 12), 2)
    for i in range(9):
        gx = int(12 + (sw - 24) * i / 8.0)
        pygame.draw.line(surface, dim, (gx, sh - 14), (gx, sh - 8), 1)
    # Мерцание экрана
    if _pulse(t, 7.0, 0.0) > 0.93:
        flash = pygame.Surface((sw, sh), pygame.SRCALPHA)
        flash.fill((120, 235, 160, 12))
        surface.blit(flash, (0, 0))


def _draw_solar_dawn(surface, sw, sh, t):
    """Рассвет над полем солнечных панелей."""
    rise = _pulse(t, 0.10, 0.0)
    sky_top = _lerp_color((38, 34, 58), (64, 52, 76), rise)
    sky_bottom = _lerp_color((128, 84, 74), (196, 128, 84), rise)
    _fill_gradient(surface, sw, sh, sky_top, sky_bottom)
    sun_x = int(sw * 0.70)
    sun_y = int(sh * (0.60 - rise * 0.10))
    sun_r = max(16, scale_ui(34))
    # Лучи
    for k in range(12):
        a = k * (math.pi / 6) + t * 0.06
        r0 = sun_r + max(6, scale_ui(10))
        r1 = r0 + max(10, scale_ui(26)) + _pulse(t, 1.2, k) * scale_ui(8)
        pygame.draw.line(surface, (232, 176, 116),
                         (int(sun_x + math.cos(a) * r0), int(sun_y + math.sin(a) * r0)),
                         (int(sun_x + math.cos(a) * r1), int(sun_y + math.sin(a) * r1)),
                         2)
    pygame.draw.circle(surface, (255, 198, 128), (sun_x, sun_y), sun_r)
    pygame.draw.circle(surface, (255, 232, 176), (sun_x, sun_y),
                       max(6, sun_r // 2))
    # Облака
    for i in range(4):
        seed = i * 29 + 5
        cx = int(_frac(_hash01(seed) + t * 0.010) * (sw + 200) - 100)
        cy = int(sh * (0.14 + _hash01(seed + 1) * 0.22))
        r = int(scale_ui(18) + _hash01(seed + 2) * scale_ui(24))
        col = (104, 84, 96)
        for dx, dy, rr in ((0, 0, r), (-r, r // 4, int(r * 0.7)),
                           (r, r // 5, int(r * 0.8))):
            pygame.draw.ellipse(surface, col,
                                (cx + dx - rr, cy + dy - rr // 2, rr * 2, rr))
    # Горизонт и дальний завод
    horizon = int(sh * 0.62)
    pygame.draw.rect(surface, (46, 38, 36), (0, horizon, sw, sh - horizon))
    for bx, bw, bh in ((0.06, 0.10, 0.05), (0.20, 0.06, 0.08),
                       (0.30, 0.12, 0.04), (0.86, 0.09, 0.06)):
        x = int(sw * bx)
        w = int(sw * bw)
        h = int(sh * bh)
        pygame.draw.rect(surface, (36, 30, 30), (x, horizon - h, w, h))
        for wx in range(x + 3, x + w - 4, max(5, w // 4)):
            pygame.draw.rect(surface, (150, 120, 74), (wx, horizon - h + 3, 2, 2))
    # Ряды панелей
    rows = 3
    cols = 4
    for row in range(rows):
        base_y = int(horizon + (sh - horizon) * (0.26 + row * 0.26))
        panel_h = int((sh - horizon) * (0.10 + row * 0.035))
        panel_w = int(sw * (0.16 + row * 0.03))
        for col in range(cols):
            x = int(sw * (col * 0.26 - 0.04) + row * sw * 0.05)
            y = base_y - panel_h
            # Ножки
            pygame.draw.line(surface, (60, 54, 50), (x + panel_w // 2, base_y),
                             (x + panel_w // 2, base_y + panel_h), 2)
            panel = [(x, base_y), (x + panel_w, base_y),
                     (x + panel_w - max(3, panel_h // 3), y),
                     (x + max(3, panel_h // 3), y)]
            pygame.draw.polygon(surface, (32, 44, 62), panel)
            pygame.draw.polygon(surface, (58, 74, 96), panel, 1)
            # Бегущий блик
            sweep = _frac(t * 0.18 - row * 0.09 - col * 0.05)
            if sweep < 0.5:
                sx = x + int(panel_w * (sweep / 0.5))
                pygame.draw.line(surface, (156, 184, 208),
                                 (sx, base_y - 1), (sx + max(2, panel_h // 6), y + 1), 2)
    # Птицы
    for i in range(5):
        seed = i * 13 + 3
        bx = int(_frac(t * 0.028 + _hash01(seed)) * (sw + 60) - 30)
        by = int(sh * (0.12 + _hash01(seed + 1) * 0.26)
                 + math.sin(t * 0.9 + seed) * scale_ui(6))
        wing = math.sin(t * 3.2 + seed) * max(2, scale_ui(4))
        pygame.draw.lines(surface, (38, 32, 34), False, [
            (bx - max(3, scale_ui(5)), by + int(wing)),
            (bx, by),
            (bx + max(3, scale_ui(5)), by + int(wing)),
        ], 2)

def _draw_solid_gear(surface, cx, cy, r, angle, body, rim, teeth=12):
    """Залитая шестерня: диск, обод, зубья и спицы."""
    r = max(8, int(r))
    pygame.draw.circle(surface, body, (cx, cy), r)
    pygame.draw.circle(surface, rim, (cx, cy), r, max(2, r // 14))
    tooth_w = max(2, r // 7)
    for j in range(teeth):
        a = angle + j * (2 * math.pi / teeth)
        ox = int(cx + math.cos(a) * r)
        oy = int(cy + math.sin(a) * r)
        ix = int(cx + math.cos(a) * (r - tooth_w * 1.4))
        iy = int(cy + math.sin(a) * (r - tooth_w * 1.4))
        pygame.draw.line(surface, rim, (ix, iy), (ox, oy), tooth_w)
    pygame.draw.circle(surface, rim, (cx, cy), max(3, r // 5), max(2, r // 16))
    for j in range(4):
        a = angle + j * (math.pi / 2)
        pygame.draw.line(surface, body,
                         (int(cx + math.cos(a) * r * 0.22),
                          int(cy + math.sin(a) * r * 0.22)),
                         (int(cx + math.cos(a) * r * 0.92),
                          int(cy + math.sin(a) * r * 0.92)),
                         max(2, r // 8))


def _draw_clockwork(surface, sw, sh, t):
    """Часовой механизм: шестерни в зацеплении, анкер и маятник."""
    _fill_gradient(surface, sw, sh, (52, 42, 32), (26, 21, 17))
    brass_dark = (86, 62, 30)
    brass = (150, 110, 52)
    brass_light = (204, 162, 88)
    # Латунная «плата» с заклёпками
    plate = pygame.Rect(int(sw * 0.06), int(sh * 0.08),
                        int(sw * 0.88), int(sh * 0.84))
    pygame.draw.rect(surface, (58, 44, 30), plate, border_radius=max(6, scale_ui(10)))
    pygame.draw.rect(surface, brass_dark, plate, 3,
                     border_radius=max(6, scale_ui(10)))
    for i in range(10):
        rx = plate.x + int(plate.w * (0.04 + 0.10 * i))
        pygame.draw.circle(surface, brass, (rx, plate.y + 8), max(2, scale_ui(3)))
        pygame.draw.circle(surface, brass, (rx, plate.bottom - 8), max(2, scale_ui(3)))
    # Главная пружина
    spring_cx, spring_cy = plate.centerx, int(sh * 0.52)
    spiral = []
    for s in range(90):
        u = s / 89.0
        a = u * 6.0 * math.pi + t * 0.25
        rr = (0.10 + u * 0.9) * plate.w * 0.20
        spiral.append((int(spring_cx + math.cos(a) * rr),
                       int(spring_cy + math.sin(a) * rr * 0.85)))
    if len(spiral) > 1:
        pygame.draw.lines(surface, brass_dark, False, spiral, 2)
    # Шестерни
    _draw_solid_gear(surface, int(sw * 0.30), int(sh * 0.46), scale_ui(92),
                     t * 0.30, brass_dark, brass, teeth=16)
    _draw_solid_gear(surface, int(sw * 0.52), int(sh * 0.28), scale_ui(46),
                     -t * 0.60 + 0.2, (70, 52, 26), brass_light, teeth=10)
    _draw_solid_gear(surface, int(sw * 0.62), int(sh * 0.62), scale_ui(58),
                     t * 0.48, (70, 52, 26), brass, teeth=12)
    _draw_solid_gear(surface, int(sw * 0.82), int(sh * 0.40), scale_ui(32),
                     -t * 0.86, brass_dark, brass_light, teeth=8)
    # Маятник
    pivot = (int(sw * 0.30), int(sh * 0.46))
    swing = math.sin(t * 1.5) * 0.26
    length = int(sh * 0.36)
    bx = int(pivot[0] + math.sin(swing) * length)
    by = int(pivot[1] + math.cos(swing) * length)
    pygame.draw.line(surface, (170, 168, 160), pivot, (bx, by), max(2, scale_ui(3)))
    pygame.draw.circle(surface, brass_light, (bx, by), max(7, scale_ui(15)))
    pygame.draw.circle(surface, brass_dark, (bx, by), max(7, scale_ui(15)), 2)
    # Анкер: тикает ступенчато
    tick = _frac(t * 1.5)
    arm = -1 if tick < 0.5 else 1
    ax0 = pivot[0]
    ay0 = pivot[1] - int(sh * 0.05)
    pygame.draw.line(surface, (170, 168, 160), (ax0, ay0),
                     (ax0 + arm * int(scale_ui(40)), ay0 + int(sh * 0.05)),
                     max(2, scale_ui(4)))
    pygame.draw.circle(surface, brass, (ax0 + arm * int(scale_ui(40)),
                                        ay0 + int(sh * 0.05)),
                       max(3, scale_ui(6)))
    # Циферблат
    cx, cy = int(sw * 0.86), int(sh * 0.82)
    r = max(18, scale_ui(34))
    pygame.draw.circle(surface, brass_dark, (cx, cy), r)
    pygame.draw.circle(surface, brass_light, (cx, cy), r, 2)
    for k in range(12):
        a = k * (math.pi / 6) - math.pi / 2
        r0 = r - max(4, r // 5)
        pygame.draw.line(surface, brass,
                         (int(cx + math.cos(a) * r0), int(cy + math.sin(a) * r0)),
                         (int(cx + math.cos(a) * r), int(cy + math.sin(a) * r)), 2)
    hand = t * 0.7 - math.pi / 2
    pygame.draw.line(surface, (236, 206, 140), (cx, cy),
                     (int(cx + math.cos(hand) * (r - max(4, r // 4))),
                      int(cy + math.sin(hand) * (r - max(4, r // 4)))),
                     max(2, scale_ui(3)))
    # Пылинки
    for i in range(26):
        seed = i * 19 + 9
        cycle = _frac(t * (0.05 + _hash01(seed) * 0.05) + _hash01(seed + 1))
        px = int(_hash01(seed + 2) * sw + math.sin(t * 0.5 + seed) * scale_ui(10))
        py = int(sh - cycle * sh)
        pygame.draw.circle(surface, (108, 90, 62), (px, py), 1)

BACKGROUND_DRAWERS = (
    _draw_gears,
    _draw_conveyors,
    _draw_stacks,
    _draw_power_grid,
    _draw_furnace,
    _draw_steam,
    _draw_night,
    _draw_biomass,
    _draw_pumpjacks,
    _draw_ashfall,
    _draw_train,
    _draw_drill_field,
    _draw_wind_farm,
    _draw_lab,
    _draw_rocket_pad,
    _draw_rain_refinery,
    _draw_blueprint,
    _draw_hive,
    _draw_smelter_pour,
    _draw_radar,
    _draw_solar_dawn,
    _draw_clockwork,
)

BACKGROUND_COUNT = len(BACKGROUND_DRAWERS)

# Ключи переводов с названиями сцен — для выбора фонов в настройках.
BACKGROUND_NAMES = (
    "bg_scene_gears",
    "bg_scene_conveyors",
    "bg_scene_stacks",
    "bg_scene_power_grid",
    "bg_scene_furnace",
    "bg_scene_steam",
    "bg_scene_night",
    "bg_scene_biomass",
    "bg_scene_pumpjacks",
    "bg_scene_ashfall",
    "bg_scene_train",
    "bg_scene_drill_field",
    "bg_scene_wind_farm",
    "bg_scene_lab",
    "bg_scene_rocket_pad",
    "bg_scene_rain_refinery",
    "bg_scene_blueprint",
    "bg_scene_hive",
    "bg_scene_smelter_pour",
    "bg_scene_radar",
    "bg_scene_solar_dawn",
    "bg_scene_clockwork",
)


def draw_background(surface, index, t, sw=None, sh=None):
    """Нарисовать фон ``index`` на поверхность (полностью заливает её)."""
    if sw is None or sh is None:
        sw, sh = surface.get_size()
    idx = int(index) % BACKGROUND_COUNT
    BACKGROUND_DRAWERS[idx](surface, int(sw), int(sh), float(t))
