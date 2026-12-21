"""
buildings/inserter.py — Манипуляторы: обычный и фильтрующий.
Берёт предмет из здания/конвейера сзади, кладёт в здание/конвейер впереди.
"""
import math
import pygame
from config import (
    Colors, Direction, ItemType, TILE_SIZE
)
from buildings.building_base import Building


class Inserter(Building):
    """
    Манипулятор 1x1.
    Забирает предмет из здания/конвейера СЗАДИ (opposite rotation),
    кладёт в здание/конвейер ВПЕРЕДИ (rotation).
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH, is_filter=False):
        item_type = ItemType.FILTER_INSERTER if is_filter else ItemType.INSERTER
        super().__init__(item_type, tx, ty, rotation)

        self.is_filter = is_filter
        self.filter_item = None      # Только для фильтрующего: какой item_type пропускать
        self.max_health = 60.0
        self.health = 60.0

        # Энергопотребление
        self.power_consumption = 13.0  # kW

        # Скорость работы
        self.swing_time = 0.8     # Секунд на один цикл (взять -> положить)
        self.swing_progress = 0.0
        self.phase = 'idle'       # 'idle', 'pickup', 'deliver'

        # Текущий предмет в "руке"
        self.held_item = None

        # Кэш соседей
        self.source = None   # Откуда берёт (здание сзади)
        self.target = None   # Куда кладёт (здание впереди)
        self._cache_valid = False

        # Визуальный угол руки
        self.arm_angle = 0.0

    def set_filter(self, item_type: str):
        """Установить фильтр (только для фильтрующего)."""
        if self.is_filter:
            self.filter_item = item_type

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        if self.power_consumption > 0 and self.power_satisfaction < 0.1:
            self.is_working = False
            self.warning = "Нет электричества"
            return

        self.warning = ""

        # Находим соседей
        if not self._cache_valid and grid:
            self._find_neighbors(grid)
            self._cache_valid = True

        # Скорость с учётом энергоснабжения
        effective_speed = dt * self.power_satisfaction

        if self.phase == 'idle':
            # Попытка взять предмет из источника
            if self.source is not None:
                item = self._try_pickup()
                if item:
                    self.held_item = item
                    self.phase = 'pickup'
                    self.swing_progress = 0.0
                    self.is_working = True

        elif self.phase == 'pickup':
            # Анимация подъёма
            self.swing_progress += effective_speed / (self.swing_time / 2)
            self.arm_angle = self.swing_progress * math.pi  # От 0 до π

            if self.swing_progress >= 1.0:
                self.phase = 'deliver'
                self.swing_progress = 0.0

        elif self.phase == 'deliver':
            # Анимация доставки
            self.swing_progress += effective_speed / (self.swing_time / 2)
            self.arm_angle = math.pi + self.swing_progress * math.pi

            if self.swing_progress >= 1.0:
                # Попытка положить предмет
                if self._try_deliver():
                    self.held_item = None
                    self.phase = 'idle'
                    self.is_working = False
                else:
                    # Некуда положить — ждём
                    self.swing_progress = 1.0
                    self.warning = "Выход заблокирован"

    def _find_neighbors(self, grid):
        """Найти источник (сзади) и цель (впереди)."""
        dx, dy = Direction.DELTA[self.rotation]

        # Впереди
        front_tx = self.tx + dx
        front_ty = self.ty + dy
        self.target = grid.get_building_at(front_tx, front_ty)

        # Сзади (противоположное направление)
        back_tx = self.tx - dx
        back_ty = self.ty - dy
        self.source = grid.get_building_at(back_tx, back_ty)

    def _try_pickup(self) -> str:
        """Попытаться взять предмет из источника."""
        source = self.source
        if source is None or not getattr(source, 'alive', True):
            self.source = None
            return None

        # Из конвейера
        if hasattr(source, 'take_item'):
            if self.is_filter and self.filter_item:
                return source.take_item(self.filter_item)
            return source.take_item()

        # Из здания с выходным буфером
        if hasattr(source, 'output_buffer'):
            buf = source.output_buffer
            if buf:
                if self.is_filter and self.filter_item:
                    for i, item in enumerate(buf):
                        if item == self.filter_item:
                            return buf.pop(i)
                    return None
                return buf.pop(0)

        # Из инвентаря здания
        if hasattr(source, 'inventory'):
            if getattr(source, '_authority_client', False):
                return None
            lock = getattr(source, '_lock', None)
            def _take_from_inv():
                items = source.inventory.get_all_items()
                for item_type in items:
                    if self.is_filter and self.filter_item:
                        if item_type != self.filter_item:
                            continue
                    removed = source.inventory.remove_item(item_type, 1)
                    if removed > 0:
                        if hasattr(source, 'mark_inventory_changed'):
                            source.mark_inventory_changed()
                        return item_type
                return None
            if lock is not None:
                with lock:
                    return _take_from_inv()
            return _take_from_inv()

        return None

    def _try_deliver(self) -> bool:
        """Попытаться положить предмет в цель."""
        target = self.target
        if target is None or self.held_item is None:
            return False
        if not getattr(target, 'alive', True):
            self.target = None
            return False

        # На конвейер
        if hasattr(target, 'accept_item'):
            return target.accept_item(self.held_item)

        # В здание, принимающее вход
        if hasattr(target, 'accept_input'):
            return target.accept_input(self.held_item)

        # В инвентарь здания
        if hasattr(target, 'inventory'):
            overflow = target.inventory.add_item(self.held_item, 1)
            return overflow == 0

        return False

    def invalidate_cache(self):
        self._cache_valid = False
        self.source = None
        self.target = None

    def on_removed(self):
        super().on_removed()
        self.held_item = None

    def render_building(self, surface, camera):
        px = self.tx * TILE_SIZE
        py = self.ty * TILE_SIZE
        sx, sy = camera.world_to_screen(px, py)
        s = int(TILE_SIZE * camera.zoom)
        isx, isy = int(sx), int(sy)

        if s < 4:
            color = (100, 80, 200) if self.is_filter else Colors.YELLOW_WARN
            pygame.draw.rect(surface, color, (isx, isy, s, s))
            return

        # Основание
        base_color = (90, 70, 170) if self.is_filter else (180, 170, 50)
        base_size = max(2, s // 3)
        base_x = isx + s // 2 - base_size // 2
        base_y = isy + s // 2 - base_size // 2
        pygame.draw.rect(surface, base_color,
                         (base_x, base_y, base_size, base_size))

        # Рука (вращающаяся линия)
        cx = isx + s // 2
        cy = isy + s // 2
        arm_len = s // 2

        # Рука вращается от source к target
        # Угол руки зависит от rotation + swing
        base_angle = [math.pi / 2, 0, -math.pi / 2, math.pi][self.rotation]
        visual_angle = base_angle + self.arm_angle

        end_x = int(cx + math.cos(visual_angle) * arm_len)
        end_y = int(cy - math.sin(visual_angle) * arm_len)

        arm_color = Colors.STEEL_LIGHT if self.is_working else Colors.STEEL_DARK
        pygame.draw.line(surface, arm_color, (cx, cy), (end_x, end_y),
                         max(1, int(2 * camera.zoom)))

        # Предмет в руке
        if self.held_item:
            from entities.items import ITEM_ICON_COLORS
            item_color = ITEM_ICON_COLORS.get(self.held_item, (150, 150, 150))
            item_r = max(2, int(3 * camera.zoom))
            pygame.draw.circle(surface, item_color, (end_x, end_y), item_r)

        # Рамка с цветом фильтра
        border_color = base_color
        pygame.draw.rect(surface, border_color, (isx, isy, s, s),
                         max(1, int(camera.zoom)))

    def to_dict(self):
        d = super().to_dict()
        d['is_filter'] = self.is_filter
        d['filter_item'] = self.filter_item
        d['held_item'] = self.held_item
        d['phase'] = self.phase
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.is_filter = data.get('is_filter', False)
        self.filter_item = data.get('filter_item')
        self.held_item = data.get('held_item')
        self.phase = data.get('phase', 'idle')