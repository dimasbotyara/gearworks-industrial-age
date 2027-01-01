"""
buildings/conveyor.py — Конвейеры, быстрые конвейеры, сплиттеры.
Конвейер перемещает предметы в направлении rotation.
Оптимизация: предметы на конвейерах обрабатываются группами по цепочкам.
"""
import math
import pygame
from config import (
    Colors, Direction, ItemType, TILE_SIZE,
    CONVEYOR_SPEED, CONVEYOR_FAST_SPEED
)
from buildings.building_base import Building


class ConveyorItem:
    """
    Предмет, едущий по конвейеру.
    Позиция задаётся в пикселях относительно тайла [0..TILE_SIZE].
    """
    __slots__ = ('item_type', 'progress', 'lane')

    def __init__(self, item_type: str, progress: float = 0.0, lane: int = 0):
        self.item_type = item_type
        self.progress = progress  # 0.0 = начало тайла, 1.0 = конец
        self.lane = lane          # 0 = центр (упрощённо, без двух полос)

    def to_dict(self):
        return {'type': self.item_type, 'progress': round(self.progress, 3)}

    @classmethod
    def from_dict(cls, data):
        """Собрать предмет с ленты; битая запись даёт ``None`` (пропустить)."""
        if not isinstance(data, dict):
            return None
        item_type = data.get('type')
        if not isinstance(item_type, str) or not item_type:
            return None
        from utils import safe_float
        progress = max(0.0, safe_float(data.get('progress', 0.0), 0.0))
        return cls(item_type, progress)


class Conveyor(Building):
    """
    Обычный конвейер 1x1.
    Перемещает предметы в направлении self.rotation.
    """

    MAX_ITEMS = 4  # Максимум предметов на одном тайле конвейера

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH, fast=False):
        item_type = ItemType.CONVEYOR_FAST if fast else ItemType.CONVEYOR
        super().__init__(item_type, tx, ty, rotation)

        self.fast = fast
        self.speed = CONVEYOR_FAST_SPEED if fast else CONVEYOR_SPEED
        self.max_health = 80.0
        self.health = 80.0

        # Предметы на этом конвейере
        self.items: list = []  # [ConveyorItem, ...]

        # Ссылки на соседей (кэшируются)
        self.next_conveyor = None   # Куда едут предметы
        self.prev_conveyors = []    # Откуда приходят предметы

        # Анимация ленты
        self._belt_offset = 0.0

    def update(self, dt: float, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.is_working = len(self.items) > 0

        # Анимация ленты (визуальная)
        self._belt_offset = (self._belt_offset + self.speed * dt) % TILE_SIZE

        # Двигаем предметы
        speed_dt = (self.speed / TILE_SIZE) * dt  # Прогресс за кадр

        # Обновляем от конца к началу (чтобы не было наложений)
        for i in range(len(self.items) - 1, -1, -1):
            item = self.items[i]
            item.progress += speed_dt

            if item.progress >= 1.0:
                # Предмет дошёл до конца тайла — попытка передать дальше
                if self._try_transfer(item, grid):
                    self.items.pop(i)
                else:
                    item.progress = 1.0  # Застрял — ждёт

            # Предотвращаем наложение
            if i < len(self.items) - 1:
                next_item = self.items[i + 1]
                min_gap = 0.25
                if item.progress > next_item.progress - min_gap:
                    item.progress = next_item.progress - min_gap

    def _try_transfer(self, item: ConveyorItem, grid) -> bool:
        """Попытаться передать предмет на следующий конвейер/здание."""
        if self.next_conveyor is None or not getattr(self.next_conveyor, 'alive', True):
            self.next_conveyor = None
            self._find_next(grid)

        if self.next_conveyor is not None:
            if hasattr(self.next_conveyor, 'accept_item'):
                return self.next_conveyor.accept_item(item.item_type)
            elif hasattr(self.next_conveyor, 'accept_input'):
                # Здание, которое принимает ввод (печь, сборщик и т.д.)
                return self.next_conveyor.accept_input(item.item_type)

        return False  # Некуда передать

    def _find_next(self, grid):
        """Найти следующий конвейер/здание по направлению."""
        if grid is None:
            return
        dx, dy = Direction.DELTA[self.rotation]
        next_tx = self.tx + dx
        next_ty = self.ty + dy
        building = grid.get_building_at(next_tx, next_ty)
        self.next_conveyor = building

    def accept_item(self, item_type: str) -> bool:
        """Принять предмет с предыдущего конвейера."""
        if len(self.items) >= self.MAX_ITEMS:
            return False
        # Проверяем, нет ли предмета в начале
        if self.items and self.items[0].progress < 0.25:
            return False
        self.items.insert(0, ConveyorItem(item_type, 0.0))
        return True

    def add_item(self, item_type: str) -> bool:
        """Добавить предмет на конвейер (от манипулятора/бура)."""
        return self.accept_item(item_type)

    def peek_item(self) -> str:
        """Посмотреть, какой предмет на конце конвейера (для манипуляторов)."""
        for item in reversed(self.items):
            if item.progress >= 0.8:
                return item.item_type
        return None

    def take_item(self, item_type: str = None) -> str:
        """Забрать предмет с конца конвейера. Возвращает item_type или None."""
        for i in range(len(self.items) - 1, -1, -1):
            item = self.items[i]
            if item.progress >= 0.8:
                if item_type is None or item.item_type == item_type:
                    self.items.pop(i)
                    return item.item_type
        return None

    def invalidate_cache(self):
        """Сбросить кэш соседей (при постройке/сносе)."""
        self.next_conveyor = None
        self.prev_conveyors.clear()

    def on_removed(self):
        super().on_removed()
        self.items.clear()

    def render_building(self, surface: pygame.Surface, camera):
        """Отрисовка конвейера геометрией."""
        px = self.tx * TILE_SIZE
        py = self.ty * TILE_SIZE
        sx, sy = camera.world_to_screen(px, py)
        s = int(TILE_SIZE * camera.zoom)

        if s < 4:
            # Слишком далеко — просто квадрат
            color = Colors.CONVEYOR_FAST_FRAME if self.fast else Colors.CONVEYOR_FRAME
            pygame.draw.rect(surface, color, (int(sx), int(sy), s, s))
            return

        isx, isy = int(sx), int(sy)

        # Рамка конвейера
        frame_color = Colors.CONVEYOR_FAST_FRAME if self.fast else Colors.CONVEYOR_FRAME
        belt_color = Colors.CONVEYOR_FAST_BELT if self.fast else Colors.CONVEYOR_BELT

        # Фон ленты
        pygame.draw.rect(surface, belt_color, (isx + 1, isy + 1, s - 2, s - 2))

        # Анимированные полоски на ленте (показывают направление)
        self._draw_belt_lines(surface, isx, isy, s)

        # Рамка
        pygame.draw.rect(surface, frame_color, (isx, isy, s, s), max(1, int(camera.zoom)))

        # Стрелка направления
        self._draw_direction_arrow(surface, isx, isy, s, camera)

        # Предметы на конвейере
        self._draw_items(surface, camera)

    def _draw_belt_lines(self, surface, sx, sy, s):
        """Анимированные полоски на ленте."""
        num_lines = 3
        spacing = s / (num_lines + 1)
        offset = (self._belt_offset / TILE_SIZE) * spacing

        dx, dy = Direction.DELTA[self.rotation]

        for i in range(num_lines + 2):
            # Позиция линии с учётом анимации
            t = ((i * spacing + offset) % s)

            line_color = (
                min(255, Colors.CONVEYOR_BELT[0] + 25),
                min(255, Colors.CONVEYOR_BELT[1] + 25),
                min(255, Colors.CONVEYOR_BELT[2] + 25),
            )

            if abs(dx) > 0:
                # Горизонтальное движение — вертикальные линии
                lx = int(sx + t)
                if sx < lx < sx + s:
                    pygame.draw.line(surface, line_color,
                                     (lx, sy + 2), (lx, sy + s - 2), 1)
            else:
                # Вертикальное движение — горизонтальные линии
                ly = int(sy + t)
                if sy < ly < sy + s:
                    pygame.draw.line(surface, line_color,
                                     (sx + 2, ly), (sx + s - 2, ly), 1)

    def _draw_direction_arrow(self, surface, sx, sy, s, camera):
        """Маленькая стрелка направления."""
        cx = sx + s // 2
        cy = sy + s // 2
        arrow_len = s // 3

        dx, dy = Direction.DELTA[self.rotation]
        end_x = cx + dx * arrow_len
        end_y = cy + dy * arrow_len

        arrow_color = Colors.YELLOW_WARN if self.fast else (180, 180, 160)
        pygame.draw.line(surface, arrow_color,
                         (cx, cy), (int(end_x), int(end_y)),
                         max(1, int(camera.zoom)))

    def _draw_items(self, surface, camera):
        """Отрисовка предметов, едущих по конвейеру."""
        if not self.items:
            return

        dx, dy = Direction.DELTA[self.rotation]

        for item in self.items:
            # Позиция предмета в мировых координатах
            item_wx = (self.tx + 0.5 + dx * (item.progress - 0.5)) * TILE_SIZE
            item_wy = (self.ty + 0.5 + dy * (item.progress - 0.5)) * TILE_SIZE

            isx, isy = camera.world_to_screen(item_wx, item_wy)
            item_size = max(2, int(6 * camera.zoom))

            # Цвет предмета
            from entities.items import ITEM_ICON_COLORS
            color = ITEM_ICON_COLORS.get(item.item_type, (150, 150, 150))
            pygame.draw.rect(surface, color,
                             (int(isx) - item_size // 2,
                              int(isy) - item_size // 2,
                              item_size, item_size))

    def to_dict(self):
        d = super().to_dict()
        d['fast'] = self.fast
        d['items'] = [item.to_dict() for item in self.items]
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        if not isinstance(data, dict):
            return
        self.fast = bool(data.get('fast', False))
        self.speed = CONVEYOR_FAST_SPEED if self.fast else CONVEYOR_SPEED
        raw_items = data.get('items', [])
        self.items = [item for item in (
            ConveyorItem.from_dict(d)
            for d in (raw_items if isinstance(raw_items, list) else [])
        ) if item is not None][:self.MAX_ITEMS]


class Splitter(Building):
    """
    Разделитель конвейера (2x1).
    Принимает предметы с одной стороны, делит 50/50 на два выхода.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.SPLITTER, tx, ty, rotation)
        self.max_health = 120.0
        self.health = 120.0

        # Буфер входящих предметов
        self.input_buffer = []

        # Два выхода: левый и правый
        self.output_left = None   # Building ref
        self.output_right = None  # Building ref
        self._output_toggle = False  # Чередование: лево/право

        self._timer = 0.0
        self._transfer_interval = 0.1  # Секунд между передачами

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self._timer += dt
        if self._timer < self._transfer_interval:
            return
        self._timer = 0.0

        if not self.input_buffer:
            self.is_working = False
            return

        self.is_working = True

        # Находим выходы если не найдены или были уничтожены
        if self.output_left is not None and not getattr(self.output_left, 'alive', True):
            self.output_left = None
        if self.output_right is not None and not getattr(self.output_right, 'alive', True):
            self.output_right = None
        if self.output_left is None or self.output_right is None:
            self._find_outputs(grid)

        # Берём предмет из буфера
        item_type = self.input_buffer[0]

        # Пытаемся передать в чередующийся выход
        if self._output_toggle:
            targets = [self.output_left, self.output_right]
        else:
            targets = [self.output_right, self.output_left]

        for target in targets:
            if target is not None and hasattr(target, 'accept_item'):
                if target.accept_item(item_type):
                    self.input_buffer.pop(0)
                    self._output_toggle = not self._output_toggle
                    break
            elif target is not None and hasattr(target, 'accept_input'):
                if target.accept_input(item_type):
                    self.input_buffer.pop(0)
                    self._output_toggle = not self._output_toggle
                    break

    def _find_outputs(self, grid):
        """Найти два выхода: по одному перед каждой клеткой разделителя."""
        if grid is None:
            return

        dx, dy = Direction.DELTA[self.rotation]
        # Корпус занимает клетки (0, +1), а не (-1, +1) от tx/ty.
        if dx != 0:
            self.output_left = grid.get_building_at(self.tx + dx, self.ty)
            self.output_right = grid.get_building_at(self.tx + dx, self.ty + 1)
        else:
            self.output_left = grid.get_building_at(self.tx, self.ty + dy)
            self.output_right = grid.get_building_at(self.tx + 1, self.ty + dy)

    def accept_item(self, item_type: str) -> bool:
        """Принять предмет на вход."""
        if len(self.input_buffer) >= 8:
            return False
        self.input_buffer.append(item_type)
        return True

    def invalidate_cache(self):
        """Сбросить кэш выходов (при постройке/сносе соседей)."""
        self.output_left = None
        self.output_right = None

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)

        # Корпус
        screen_rect = pygame.Rect(int(sx), int(sy), sw, sh)
        pygame.draw.rect(surface, Colors.CONVEYOR_FRAME, screen_rect)
        pygame.draw.rect(surface, Colors.STEEL_LIGHT, screen_rect,
                         max(1, int(2 * camera.zoom)))

        # Разделительная линия посередине
        cx = int(sx + sw // 2)
        cy = int(sy + sh // 2)
        dx, dy = Direction.DELTA[self.rotation]
        if abs(dx) > 0:
            pygame.draw.line(surface, Colors.YELLOW_WARN,
                             (cx, int(sy) + 2), (cx, int(sy) + sh - 2),
                             max(1, int(camera.zoom)))
        else:
            pygame.draw.line(surface, Colors.YELLOW_WARN,
                             (int(sx) + 2, cy), (int(sx) + sw - 2, cy),
                             max(1, int(camera.zoom)))

        # Две стрелки
        arrow_len = min(sw, sh) // 4
        if abs(dx) > 0:
            # Стрелки вверх и вниз
            pygame.draw.line(surface, Colors.YELLOW_WARN,
                             (cx, cy), (cx, cy - arrow_len), max(1, int(camera.zoom)))
            pygame.draw.line(surface, Colors.YELLOW_WARN,
                             (cx, cy), (cx, cy + arrow_len), max(1, int(camera.zoom)))
        else:
            pygame.draw.line(surface, Colors.YELLOW_WARN,
                             (cx, cy), (cx - arrow_len, cy), max(1, int(camera.zoom)))
            pygame.draw.line(surface, Colors.YELLOW_WARN,
                             (cx, cy), (cx + arrow_len, cy), max(1, int(camera.zoom)))

    def to_dict(self):
        d = super().to_dict()
        d['buffer'] = self.input_buffer.copy()
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        if not isinstance(data, dict):
            return
        buffer = data.get('buffer', [])
        # В буфере могут лежать только типы предметов (строки); мусор
        # иначе ломает логику сплиттера и отрисовку ленты.
        self.input_buffer = [item for item in buffer
                             if isinstance(item, str)] \
            if isinstance(buffer, list) else []