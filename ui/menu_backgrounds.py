"""
ui/menu_backgrounds.py — Анимированные фоны главного меню.

Каждый фон — чистая функция от времени: никаких внутренних
состояний и случайности на кадр, поэтому переходы между ними
(кроссфейд в ui/menu.py) выглядят плавно, а сами фоны можно
рисовать на отдельную поверхность любого размера.

Ротация и взвешенный выбор — в функциях ниже; в интерфейсе
никаких подписей, настроек и горячих клавиш для фонов нет.
"""
import math
import random

import pygame

from config import Colors
from utils import scale_ui


# Сколько секунд показывается один фон, прежде чем начнётся
# плавный переход к следующему.
SWITCH_INTERVAL = 7.0

# Длительность кроссфейда между фонами.
FADE_DURATION = 1.6

# Веса взвешенного выбора: ещё не показанные фоны получают
# заметно больший шанс, чем уже виденные в текущем цикле.
UNSEEN_WEIGHT = 5.0
SEEN_WEIGHT = 1.0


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
def background_weight(index, seen):
    """Вес фона: не показанные в текущем цикле — выше."""
    return SEEN_WEIGHT if index in (seen or ()) else UNSEEN_WEIGHT


def pick_next_background(current, seen, rng=None, count=None):
    """Взвешенный выбор следующего фона.

    - текущий фон никогда не выбирается повторно подряд;
    - ещё не показанные (нет в ``seen``) получают UNSEEN_WEIGHT,
      уже показанные — SEEN_WEIGHT;
    - если все остальные уже показаны, веса выравниваются
      (вызывающий код при этом сбрасывает цикл).

    ``rng`` — объект с методом ``random()`` (например
    ``random.Random``) или None для глобального random.
    """
    total_count = count if count is not None else BACKGROUND_COUNT
    if total_count <= 1:
        return 0
    candidates = [i for i in range(total_count) if i != current]
    if not candidates:
        return 0
    seen_set = set(seen or ())
    if all(i in seen_set for i in candidates):
        seen_set = set()
    weights = [background_weight(i, seen_set) for i in candidates]
    total = sum(weights)
    roll = (rng.random() if rng is not None else random.random()) * total
    acc = 0.0
    for cand, w in zip(candidates, weights):
        acc += w
        if roll < acc:
            return cand
    return candidates[-1]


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
)

BACKGROUND_COUNT = len(BACKGROUND_DRAWERS)


def draw_background(surface, index, t, sw=None, sh=None):
    """Нарисовать фон ``index`` на поверхность (полностью заливает её)."""
    if sw is None or sh is None:
        sw, sh = surface.get_size()
    idx = int(index) % BACKGROUND_COUNT
    BACKGROUND_DRAWERS[idx](surface, int(sw), int(sh), float(t))
