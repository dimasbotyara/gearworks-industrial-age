"""
utils.py — Общие утилиты: математика, хелперы, Безье-кривые, перлин и т.д.
"""
import logging
import math
import os
import platform
import random
import pygame
from config import TILE_SIZE, CHUNK_SIZE
from paths import resource_path


def _numpy_disabled_reason(env_value=None, machine=None, system=None,
                           cpu_flags=None):
    """Skip optional SIMD acceleration on CPUs too old for common wheels.

    x86-64 Core 2 processors can run the game, but do not implement SSE4.2.
    Some locally built scientific wheels dispatch instructions too eagerly on
    such old CPUs; keeping NumPy out of the startup import path lets the
    existing scalar world-generation fallback run instead.
    """
    if env_value is None:
        env_value = os.environ.get('GEARWORKS_DISABLE_NUMPY', '')
    if str(env_value).strip().lower() in {'1', 'true', 'yes', 'on'}:
        return 'disabled by GEARWORKS_DISABLE_NUMPY'

    system = system or platform.system()
    machine = (machine or platform.machine()).lower()
    x86_machines = {'x86_64', 'amd64', 'i386', 'i486', 'i586', 'i686'}
    if system != 'Linux' or machine not in x86_machines:
        return None

    if cpu_flags is None:
        try:
            with open('/proc/cpuinfo', encoding='ascii', errors='ignore') as info:
                for line in info:
                    label, separator, value = line.partition(':')
                    if separator and label.strip().lower() in ('flags', 'features'):
                        cpu_flags = value.lower().replace('.', '_').split()
                        break
        except OSError:
            return None
    if cpu_flags is None:
        return None
    normalized_flags = {str(flag).lower().replace('.', '_')
                        for flag in cpu_flags}
    if 'sse4_2' not in normalized_flags:
        return 'CPU has no SSE4.2; using the compatible scalar path'
    return None


NUMPY_DISABLED_REASON = _numpy_disabled_reason()
if NUMPY_DISABLED_REASON:
    _np = None
else:
    try:  # Необязательное ускорение: без numpy игра работает как раньше.
        import numpy as _np
    except Exception as exc:  # pragma: no cover - окружение без numpy
        _np = None
        NUMPY_DISABLED_REASON = f'NumPy unavailable: {exc}'

NUMPY_AVAILABLE = _np is not None
NUMPY_VERSION = _np.__version__ if _np is not None else None

logger = logging.getLogger("gearworks.fonts")

FONT_DIR = resource_path("assets/fonts")

FONT_PATHS = {
    'regular': os.path.join(FONT_DIR, "FiraCode-Regular.ttf"),
    'bold': os.path.join(FONT_DIR, "FiraCode-Bold.ttf"),
    'medium': os.path.join(FONT_DIR, "FiraCode-Medium.ttf"),
    'semibold': os.path.join(FONT_DIR, "FiraCode-SemiBold.ttf"),
    'light': os.path.join(FONT_DIR, "FiraCode-Light.ttf"),
    'retina': os.path.join(FONT_DIR, "FiraCode-Retina.ttf"),
}

# Кэш загруженных шрифтов
_font_cache = {}

def world_to_tile(wx, wy):
    """Мировые координаты (пиксели) -> координаты тайла."""
    return int(wx // TILE_SIZE), int(wy // TILE_SIZE)


def tile_to_world(tx, ty):
    """Координаты тайла -> левый верхний угол в мировых пикселях."""
    return tx * TILE_SIZE, ty * TILE_SIZE


def tile_to_world_center(tx, ty):
    """Координаты тайла -> центр в мировых пикселях."""
    return tx * TILE_SIZE + TILE_SIZE // 2, ty * TILE_SIZE + TILE_SIZE // 2


def tile_to_chunk(tx, ty):
    """Координаты тайла -> координаты чанка."""
    return tx // CHUNK_SIZE, ty // CHUNK_SIZE


def chunk_to_tile(cx, cy):
    """Координаты чанка -> координаты левого верхнего тайла."""
    return cx * CHUNK_SIZE, cy * CHUNK_SIZE


def distance(x1, y1, x2, y2):
    """Евклидово расстояние."""
    return math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)


def distance_sq(x1, y1, x2, y2):
    """Квадрат расстояния (для сравнений без sqrt)."""
    return (x2 - x1) ** 2 + (y2 - y1) ** 2


def distance_tile(tx1, ty1, tx2, ty2):
    """Расстояние между тайлами (в тайлах)."""
    return math.sqrt((tx2 - tx1) ** 2 + (ty2 - ty1) ** 2)


def manhattan_distance(x1, y1, x2, y2):
    """Манхэттенское расстояние."""
    return abs(x2 - x1) + abs(y2 - y1)


def clamp(value, min_val, max_val):
    """Ограничить значение в пределах."""
    return max(min_val, min(max_val, value))


def safe_float(value, default=0.0):
    """Число с fallback: bool/мусор/NaN/inf превращаются в ``default``.

    Используется загрузчиками сейвов и сетевых снимков: JSON и msgpack
    могут принести строки, ``NaN``/``Infinity`` (их пропускает обычный
    ``json.load``) или значения чужого типа, и игра не должна падать на них.
    """
    fallback = default
    if isinstance(fallback, bool) or not isinstance(fallback, (int, float)):
        fallback = 0.0
    elif isinstance(fallback, float) and not math.isfinite(fallback):
        fallback = 0.0
    if isinstance(value, bool):
        return float(fallback)
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return float(fallback)
    return result if math.isfinite(result) else float(fallback)


def safe_int(value, default=0):
    """Целое с fallback: bool/мусор/NaN/inf превращаются в ``default``.

    Строки с числом и дробные числа (``"5"``, ``5.0``) принимаются —
    ручная правка сейва не должна ронять загрузку.
    """
    if isinstance(default, bool):
        fallback = 0
    elif isinstance(default, int):
        fallback = default
    elif isinstance(default, float) and math.isfinite(default):
        fallback = int(default)
    else:
        fallback = 0
    if isinstance(value, bool):
        return fallback
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if math.isfinite(value) else fallback
    if isinstance(value, str):
        try:
            return int(value.strip(), 10)
        except ValueError:
            number = safe_float(value, fallback)
            return int(number)
    return fallback


def lerp(a, b, t):
    """Линейная интерполяция."""
    return a + (b - a) * t


def normalize(x, y):
    """Нормализовать вектор."""
    length = math.sqrt(x * x + y * y)
    if length == 0:
        return 0.0, 0.0
    return x / length, y / length


def angle_to(x1, y1, x2, y2):
    """Угол от точки 1 к точке 2 в радианах."""
    return math.atan2(y2 - y1, x2 - x1)


def direction_vector(angle):
    """Вектор направления из угла (радианы)."""
    return math.cos(angle), math.sin(angle)


def point_in_rect(px, py, rx, ry, rw, rh):
    """Проверка: точка внутри прямоугольника."""
    return rx <= px < rx + rw and ry <= py < ry + rh


def rect_overlap(r1, r2):
    """Проверка пересечения двух pygame.Rect."""
    return r1.colliderect(r2)


# ============================================================
# КРИВАЯ БЕЗЬЕ ДЛЯ ПРОВОДОВ ЛЭП
# ============================================================
def catenary_points(x1, y1, x2, y2, sag=15, segments=12):
    """
    Генерирует точки провисающей кривой (катенарной/цепной линии)
    между двумя точками для визуализации проводов ЛЭП.

    sag: величина провисания в пикселях
    segments: количество сегментов
    """
    points = []
    dx = x2 - x1
    dy = y2 - y1

    for i in range(segments + 1):
        t = i / segments
        # Линейная интерполяция
        x = x1 + dx * t
        y = y1 + dy * t
        # Добавляем провисание (парабола)
        sag_amount = sag * (4 * t * (1 - t))
        # Провисание всегда вниз (по оси Y)
        y += sag_amount
        points.append((int(x), int(y)))

    return points


def bezier_quadratic(p0, p1, p2, segments=10):
    """Квадратичная кривая Безье через 3 точки."""
    points = []
    for i in range(segments + 1):
        t = i / segments
        t2 = t * t
        mt = 1 - t
        mt2 = mt * mt
        x = mt2 * p0[0] + 2 * mt * t * p1[0] + t2 * p2[0]
        y = mt2 * p0[1] + 2 * mt * t * p1[1] + t2 * p2[1]
        points.append((int(x), int(y)))
    return points


# ============================================================
# ПРОСТОЙ ШУМ ПЕРЛИНА (для генерации мира без внешних зависимостей)
# ============================================================
# Знаки градиентов для четырёх «направлений» хеша. Умножение на ±1.0 и
# сложение дают ровно те же значения, что и прежние ветки x + y / -x + y / ...
_GRAD_SIGN_X = (1.0, -1.0, 1.0, -1.0)
_GRAD_SIGN_Y = (1.0, 1.0, -1.0, -1.0)


class SimpleNoise:
    """Простая реализация шума для генерации мира.
    Используется как fallback, если модуль noise не установлен.

    Значения детерминированы зерном: горячий путь (``noise2d``,
    ``octave_noise``) написан без промежуточных вызовов, но повторяет ту же
    арифметику в том же порядке, поэтому карта мира для данного seed
    остаётся бит в бит прежней — просто строится заметно быстрее.
    """

    def __init__(self, seed=None):
        if seed is not None:
            random.seed(seed)
        self.perm = list(range(256))
        random.shuffle(self.perm)
        self.perm += self.perm  # Удваиваем для обработки переполнения

    def _fade(self, t):
        return t * t * t * (t * (t * 6 - 15) + 10)

    def _grad(self, hash_val, x, y):
        h = hash_val & 3
        if h == 0:
            return x + y
        elif h == 1:
            return -x + y
        elif h == 2:
            return x - y
        else:
            return -x - y

    def noise2d(self, x, y):
        """Возвращает значение шума в диапазоне примерно [-1, 1]."""
        perm = self.perm
        floor = math.floor
        grid_x = floor(x)
        grid_y = floor(y)
        # math.floor уже возвращает int, поэтому int() не нужен.
        X = grid_x & 255
        Y = grid_y & 255
        x -= grid_x
        y -= grid_y
        # _fade() и _grad() встроены: на миллионах вызовов именно накладные
        # расходы на вызовы функций, а не сама арифметика, съедали время.
        u = x * x * x * (x * (x * 6 - 15) + 10)
        v = y * y * y * (y * (y * 6 - 15) + 10)
        A = perm[X] + Y
        B = perm[X + 1] + Y
        x_next = x - 1.0
        y_next = y - 1.0
        sign_x = _GRAD_SIGN_X
        sign_y = _GRAD_SIGN_Y
        h = perm[A] & 3
        g00 = sign_x[h] * x + sign_y[h] * y
        h = perm[B] & 3
        g10 = sign_x[h] * x_next + sign_y[h] * y
        h = perm[A + 1] & 3
        g01 = sign_x[h] * x + sign_y[h] * y_next
        h = perm[B + 1] & 3
        g11 = sign_x[h] * x_next + sign_y[h] * y_next
        top = g00 + (g10 - g00) * u
        bottom = g01 + (g11 - g01) * u
        return top + (bottom - top) * v

    def octave_noise(self, x, y, octaves=4, persistence=0.5, lacunarity=2.0):
        """Шум с октавами для более натуральных форм."""
        noise2d = self.noise2d
        total = 0.0
        amplitude = 1.0
        frequency = 1.0
        max_val = 0.0
        for _ in range(octaves):
            total += noise2d(x * frequency, y * frequency) * amplitude
            max_val += amplitude
            amplitude *= persistence
            frequency *= lacunarity
        return total / max_val


# ============================================================
# ВЕКТОРИЗОВАННЫЙ ШУМ (numpy, необязательно)
# ============================================================
_NP_SIGN_X = None
_NP_SIGN_Y = None


def numpy_noise2d(noise):
    """Векторизованная копия ``SimpleNoise.noise2d`` над массивами numpy.

    Возвращает функцию ``f(x, y)``, которая принимает массивы float64 и
    считает ровно ту же арифметику в том же порядке, что и скалярный
    ``noise2d``: значения совпадают бит в бит, поэтому сгенерированный мир
    не меняется. Если numpy не установлен, возвращается ``None`` и
    generator использует обычный скалярный путь.
    """
    global _NP_SIGN_X, _NP_SIGN_Y
    if _np is None:
        return None
    if _NP_SIGN_X is None:
        _NP_SIGN_X = _np.array(_GRAD_SIGN_X, dtype=_np.float64)
        _NP_SIGN_Y = _np.array(_GRAD_SIGN_Y, dtype=_np.float64)
    perm = _np.array(noise.perm, dtype=_np.int64)
    sign_x = _NP_SIGN_X
    sign_y = _NP_SIGN_Y
    floor = _np.floor

    def noise2d(x, y):
        grid_x = floor(x)
        grid_y = floor(y)
        cell_x = grid_x.astype(_np.int64)
        cell_y = grid_y.astype(_np.int64)
        xs = x - grid_x
        ys = y - grid_y
        u = xs * xs * xs * (xs * (xs * 6 - 15) + 10)
        v = ys * ys * ys * (ys * (ys * 6 - 15) + 10)
        ix = cell_x & 255
        a = perm[ix] + (cell_y & 255)
        b = perm[ix + 1] + (cell_y & 255)
        x_next = xs - 1.0
        y_next = ys - 1.0
        h = perm[a] & 3
        g00 = sign_x[h] * xs + sign_y[h] * ys
        h = perm[b] & 3
        g10 = sign_x[h] * x_next + sign_y[h] * ys
        h = perm[a + 1] & 3
        g01 = sign_x[h] * xs + sign_y[h] * y_next
        h = perm[b + 1] & 3
        g11 = sign_x[h] * x_next + sign_y[h] * y_next
        top = g00 + (g10 - g00) * u
        bottom = g01 + (g11 - g01) * u
        return top + (bottom - top) * v

    return noise2d


# ============================================================
# ПУЛЛ ОБЪЕКТОВ (Object Pool) для оптимизации
# ============================================================
class ObjectPool:
    """Пул объектов для переиспользования (пули, частицы и т.д.)."""

    def __init__(self, factory, initial_size=50):
        self._factory = factory
        self._pool = [factory() for _ in range(initial_size)]
        self._active = []

    def acquire(self):
        """Получить объект из пула."""
        if self._pool:
            obj = self._pool.pop()
        else:
            obj = self._factory()
        self._active.append(obj)
        return obj

    def release(self, obj):
        """Вернуть объект в пул."""
        if obj in self._active:
            self._active.remove(obj)
            self._pool.append(obj)

    def get_active(self):
        """Получить список активных объектов."""
        return self._active

    def release_all(self):
        """Вернуть все объекты в пул."""
        self._pool.extend(self._active)
        self._active.clear()


# ============================================================
# SPATIAL HASH для оптимизации коллизий
# ============================================================
class SpatialHash:
    """Пространственный хэш для быстрого поиска объектов по координатам."""

    def __init__(self, cell_size=64):
        self.cell_size = cell_size
        self.cells = {}

    def _key(self, x, y):
        return (int(x // self.cell_size), int(y // self.cell_size))

    def clear(self):
        self.cells.clear()

    def insert(self, obj, x, y):
        """Вставить объект в хэш."""
        key = self._key(x, y)
        if key not in self.cells:
            self.cells[key] = []
        self.cells[key].append(obj)

    def insert_rect(self, obj, x, y, w, h):
        """Вставить объект, покрывающий прямоугольную область."""
        x1, y1 = self._key(x, y)
        x2, y2 = self._key(x + w, y + h)
        for cx in range(x1, x2 + 1):
            for cy in range(y1, y2 + 1):
                key = (cx, cy)
                if key not in self.cells:
                    self.cells[key] = []
                self.cells[key].append(obj)

    def query(self, x, y):
        """Получить все объекты в ячейке."""
        key = self._key(x, y)
        return self.cells.get(key, [])

    def query_radius(self, x, y, radius):
        """Получить все объекты в радиусе."""
        results = set()
        x1, y1 = self._key(x - radius, y - radius)
        x2, y2 = self._key(x + radius, y + radius)
        r_sq = radius * radius
        for cx in range(x1, x2 + 1):
            for cy in range(y1, y2 + 1):
                for obj in self.cells.get((cx, cy), []):
                    if hasattr(obj, 'x') and hasattr(obj, 'y'):
                        if distance_sq(x, y, obj.x, obj.y) <= r_sq:
                            results.add(obj)
                    else:
                        results.add(obj)
        return list(results)

    def query_rect(self, x, y, w, h):
        """Получить все объекты в прямоугольнике."""
        results = set()
        x1, y1 = self._key(x, y)
        x2, y2 = self._key(x + w, y + h)
        for cx in range(x1, x2 + 1):
            for cy in range(y1, y2 + 1):
                for obj in self.cells.get((cx, cy), []):
                    results.add(obj)
        return list(results)


# ============================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ОТРИСОВКИ
# ============================================================
def draw_rect_with_border(surface, color, rect, border_color=None, border_width=1):
    """Нарисовать прямоугольник с опциональной рамкой."""
    pygame.draw.rect(surface, color, rect)
    if border_color:
        pygame.draw.rect(surface, border_color, rect, border_width)


def draw_progress_bar(surface, x, y, w, h, progress, color_fill, color_bg=(30, 30, 30)):
    """Нарисовать полоску прогресса."""
    pygame.draw.rect(surface, color_bg, (x, y, w, h))
    fill_width = int(w * clamp(progress, 0, 1))
    if fill_width > 0:
        pygame.draw.rect(surface, color_fill, (x, y, fill_width, h))
    pygame.draw.rect(surface, (80, 80, 80), (x, y, w, h), 1)


_text_cache: dict = {}
_TEXT_CACHE_LIMIT = 512


def draw_text(surface, text, x, y, font, color=(220, 215, 200), anchor="topleft"):
    """Нарисовать текст с якорем.

    Отрисованные строки кэшируются: HUD и подписи каждый кадр рисуют одни и
    те же строки, а font.render — самая дорогая часть.
    """
    key = (font, str(text), tuple(color))
    rendered = _text_cache.get(key)
    if rendered is None:
        rendered = font.render(str(text), True, color)
        if len(_text_cache) >= _TEXT_CACHE_LIMIT:
            _text_cache.clear()
        _text_cache[key] = rendered
    rect = rendered.get_rect()
    setattr(rect, anchor, (x, y))
    surface.blit(rendered, rect)
    return rect


def create_font(size, bold=False):
    """Создать шрифт с автоматическим масштабированием."""
    from config import UI_SCALE
    scaled_size = max(8, int(size * UI_SCALE))

    key = (scaled_size, bold)
    font = _font_cache.get(key)
    if font is not None:
        # Шрифтовой модуль мог быть перезапущен (pygame.quit/init) —
        # тогда закэшированный шрифт больше недействителен.
        try:
            font.render(" ", True, (0, 0, 0))
            return font
        except Exception:
            _font_cache.pop(key, None)

    font = None
    if bold:
        path = FONT_PATHS.get('bold')
    else:
        path = FONT_PATHS.get('regular')

    if path and os.path.exists(path):
        try:
            font = pygame.font.Font(path, scaled_size)
        except Exception as exc:
            logger.warning("Could not load font '%s': %s", path, exc)

    if font is None:
        try:
            font = pygame.font.SysFont("consolas", scaled_size, bold=bold)
        except Exception:
            font = pygame.font.Font(None, scaled_size)
            font.set_bold(bold)

    _font_cache[key] = font
    return font


def scale_ui(value):
    """Масштабировать любое UI значение (размеры кнопок, слотов и т.д.)."""
    from config import UI_SCALE
    return int(value * UI_SCALE)


# ============================================================
# ПРОСТОЙ A* ПАТФАЙНДИНГ (для кусак)
# ============================================================
def astar(start, goal, walkable_fn, max_iterations=1000):
    """
    A* поиск пути на сетке.

    start: (tx, ty) — начальная позиция
    goal: (tx, ty) — цель
    walkable_fn: функция (tx, ty) -> bool, проходима ли клетка
    max_iterations: максимум итераций (защита от зависания)

    Возвращает: список [(tx, ty), ...] путь, или None если не найден.
    """
    import heapq

    open_set = []
    heapq.heappush(open_set, (0, start))
    came_from = {}
    g_score = {start: 0}
    f_score = {start: manhattan_distance(start[0], start[1], goal[0], goal[1])}
    closed_set = set()
    iterations = 0

    while open_set and iterations < max_iterations:
        iterations += 1
        _, current = heapq.heappop(open_set)

        if current == goal:
            # Восстанавливаем путь
            path = [current]
            while current in came_from:
                current = came_from[current]
                path.append(current)
            path.reverse()
            return path

        closed_set.add(current)
        cx, cy = current

        # 4 направления (можно добавить диагонали)
        for dx, dy in [(0, -1), (1, 0), (0, 1), (-1, 0)]:
            neighbor = (cx + dx, cy + dy)
            if neighbor in closed_set:
                continue
            if not walkable_fn(neighbor[0], neighbor[1]):
                continue

            tentative_g = g_score[current] + 1

            if tentative_g < g_score.get(neighbor, float('inf')):
                came_from[neighbor] = current
                g_score[neighbor] = tentative_g
                f = tentative_g + manhattan_distance(
                    neighbor[0], neighbor[1], goal[0], goal[1]
                )
                f_score[neighbor] = f
                heapq.heappush(open_set, (f, neighbor))

    return None  # Путь не найден


def astar_simplified(start, goal, walkable_fn, max_iterations=500):
    """
    Упрощённый A* для больших расстояний:
    ищет путь с шагом в 4 тайла для скорости, потом интерполирует.
    """
    step = 4
    s = (start[0] // step, start[1] // step)
    g = (goal[0] // step, goal[1] // step)

    def coarse_walkable(tx, ty):
        rx, ry = tx * step, ty * step
        return walkable_fn(rx, ry)

    coarse_path = astar(s, g, coarse_walkable, max_iterations)
    if coarse_path is None:
        return None

    # Расширяем грубый путь обратно
    fine_path = []
    for px, py in coarse_path:
        fine_path.append((px * step, py * step))
    return fine_path