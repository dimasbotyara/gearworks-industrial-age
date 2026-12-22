"""
buildings/pipes.py — Трубы для жидкостей.
Вода, пар, нефть, мазут, газ и т.д. передаются по трубам.
"""
import pygame
from config import Colors, Direction, ItemType, TILE_SIZE
from buildings.building_base import Building


class FluidType:
    """Типы жидкостей."""
    NONE = "none"
    WATER = "water"
    STEAM = "steam"
    CRUDE_OIL = "crude_oil"
    HEAVY_OIL = "heavy_oil"
    LIGHT_OIL = "light_oil"
    PETROLEUM_GAS = "petro_gas"
    SULFURIC_ACID = "sulfuric_acid"
    LUBRICANT = "lubricant"


FLUID_COLORS = {
    FluidType.NONE: Colors.STEEL_DARK,
    FluidType.WATER: Colors.WATER,
    FluidType.STEAM: Colors.STEAM,
    FluidType.CRUDE_OIL: Colors.CRUDE_OIL,
    FluidType.HEAVY_OIL: Colors.HEAVY_OIL,
    FluidType.LIGHT_OIL: Colors.LIGHT_OIL,
    FluidType.PETROLEUM_GAS: Colors.PETRO_GAS,
    FluidType.SULFURIC_ACID: (200, 200, 30),
    FluidType.LUBRICANT: (50, 180, 50),
}


class Pipe(Building):
    """
    Труба 1x1. Передаёт жидкость между зданиями.
    Автоматически соединяется с соседними трубами.
    """

    CAPACITY = 100.0  # Максимум жидкости в трубе

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.PIPE, tx, ty, rotation)
        self.max_health = 50.0
        self.health = 50.0

        # Жидкость
        self.fluid_type = FluidType.NONE
        self.fluid_amount = 0.0
        self.fluid_capacity = self.CAPACITY

        # Соединения с соседями (кэш)
        self.connections = []  # Список (direction, Pipe/Building)
        self._connections_valid = False

        # Визуальное
        self._flow_offset = 0.0

    def set_fluid(self, fluid_type: str, amount: float):
        """Установить тип и количество жидкости."""
        if self.fluid_type != FluidType.NONE and self.fluid_type != fluid_type:
            return  # Нельзя смешивать
        self.fluid_type = fluid_type
        self.fluid_amount = min(self.fluid_capacity, self.fluid_amount + amount)

    def can_accept_fluid(self, fluid_type: str) -> bool:
        """Может ли принять жидкость данного типа."""
        if self.fluid_amount >= self.fluid_capacity:
            return False
        if self.fluid_type == FluidType.NONE:
            return True
        return self.fluid_type == fluid_type

    def add_fluid(self, fluid_type: str, amount: float) -> float:
        """
        Добавить жидкость. Возвращает сколько реально добавлено.
        """
        if not self.can_accept_fluid(fluid_type):
            return 0.0
        if self.fluid_type == FluidType.NONE:
            self.fluid_type = fluid_type
        space = self.fluid_capacity - self.fluid_amount
        actual = min(amount, space)
        self.fluid_amount += actual
        return actual

    def take_fluid(self, amount: float) -> tuple:
        """
        Забрать жидкость. Возвращает (fluid_type, actual_amount).
        """
        if self.fluid_amount <= 0:
            return FluidType.NONE, 0.0
        actual = min(amount, self.fluid_amount)
        self.fluid_amount -= actual
        ft = self.fluid_type
        if self.fluid_amount <= 0:
            self.fluid_type = FluidType.NONE
            self.fluid_amount = 0.0
        return ft, actual

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.is_working = self.fluid_amount > 0
        self._flow_offset += dt * 30

        # Балансировка жидкости с соседями
        self.ensure_connections(grid)

        if self.fluid_amount > 0:
            self._balance_fluid(dt)

    def _find_connections(self, grid):
        """Найти соседние трубы и здания с жидкостными портами."""
        self.connections.clear()
        for d in range(4):
            dx, dy = Direction.DELTA[d]
            ntx, nty = self.tx + dx, self.ty + dy
            neighbor = grid.get_building_at(ntx, nty)
            if neighbor is not None:
                if isinstance(neighbor, Pipe):
                    self.connections.append((d, neighbor))
                elif (hasattr(neighbor, 'fluid_input') or
                      hasattr(neighbor, 'fluid_output') or
                      hasattr(neighbor, 'add_fluid')):
                    self.connections.append((d, neighbor))

    def _balance_fluid(self, dt):
        """
        Балансировка: жидкость перетекает к соседям с меньшим уровнем.
        """
        if not self.connections or self.fluid_amount <= 0:
            return

        flow_rate = 10.0 * dt  # Единиц жидкости в секунду

        for direction, neighbor in self.connections:
            if not neighbor.alive:
                continue
            if not isinstance(neighbor, Pipe):
                # Потребители (бойлер, турбина, НПЗ, огнемёт...) сами жидкость
                # не забирают — без этого вода и пар навсегда оставались в трубах.
                if self._feed_consumer(neighbor, flow_rate):
                    break
                continue

            # Течёт от большего к меньшему
            diff = self.fluid_amount - neighbor.fluid_amount
            if diff > 1.0:
                transfer = min(diff * 0.3 * dt * 60, flow_rate,
                               self.fluid_amount)
                if neighbor.can_accept_fluid(self.fluid_type):
                    actual = neighbor.add_fluid(self.fluid_type, transfer)
                    self.fluid_amount -= actual
                    if self.fluid_amount <= 1e-9:
                        self.fluid_amount = 0.0
                        self.fluid_type = FluidType.NONE
                        break

    def _feed_consumer(self, consumer, flow_rate) -> bool:
        """Отдать жидкость зданию-потребителю. True — труба опустела."""
        can_accept = getattr(consumer, 'can_accept_fluid', None)
        if can_accept is None or not can_accept(self.fluid_type):
            return False
        accepted = consumer.add_fluid(self.fluid_type,
                                      min(flow_rate, self.fluid_amount))
        self.fluid_amount -= accepted
        if self.fluid_amount > 1e-9:
            return False
        self.fluid_amount = 0.0
        self.fluid_type = FluidType.NONE
        return True

    def ensure_connections(self, grid):
        """Обновить список соседей, если кэш сброшен."""
        if not self._connections_valid and grid:
            self._find_connections(grid)
            self._connections_valid = True

    def invalidate_cache(self):
        self._connections_valid = False
        self.connections.clear()

    def on_removed(self):
        super().on_removed()
        self.fluid_amount = 0
        self.fluid_type = FluidType.NONE

    def render_building(self, surface, camera):
        px = self.tx * TILE_SIZE
        py = self.ty * TILE_SIZE
        sx, sy = camera.world_to_screen(px, py)
        s = int(TILE_SIZE * camera.zoom)
        isx, isy = int(sx), int(sy)

        if s < 4:
            color = FLUID_COLORS.get(self.fluid_type, Colors.STEEL_DARK)
            pygame.draw.rect(surface, color, (isx, isy, s, s))
            return

        # Труба — серый корпус с цветной жидкостью внутри
        pipe_margin = max(1, s // 6)
        inner_margin = pipe_margin + max(1, s // 8)

        # Внешняя оболочка
        pygame.draw.rect(surface, Colors.STEEL_DARK,
                         (isx + pipe_margin, isy + pipe_margin,
                          s - pipe_margin * 2, s - pipe_margin * 2))

        # Жидкость внутри
        if self.fluid_amount > 0:
            fill_frac = self.fluid_amount / self.fluid_capacity
            fluid_color = FLUID_COLORS.get(self.fluid_type, Colors.WATER)
            inner_w = s - inner_margin * 2
            inner_h = int((s - inner_margin * 2) * fill_frac)
            if inner_w > 0 and inner_h > 0:
                pygame.draw.rect(surface, fluid_color,
                                 (isx + inner_margin,
                                  isy + s - inner_margin - inner_h,
                                  inner_w, inner_h))

        # Соединения с соседями (утолщения труб)
        for direction, _ in self.connections:
            dx, dy = Direction.DELTA[direction]
            conn_w = max(1, s // 4)
            if dx != 0:
                cx = isx + (s if dx > 0 else 0) - conn_w // 2
                cy = isy + s // 2 - conn_w // 2
                pygame.draw.rect(surface, Colors.STEEL,
                                 (cx, cy, conn_w, conn_w))
            else:
                cx = isx + s // 2 - conn_w // 2
                cy = isy + (s if dy > 0 else 0) - conn_w // 2
                pygame.draw.rect(surface, Colors.STEEL,
                                 (cx, cy, conn_w, conn_w))

        # Рамка
        pygame.draw.rect(surface, Colors.STEEL,
                         (isx + pipe_margin, isy + pipe_margin,
                          s - pipe_margin * 2, s - pipe_margin * 2),
                         max(1, int(camera.zoom)))

    def to_dict(self):
        d = super().to_dict()
        d['fluid_type'] = self.fluid_type
        d['fluid_amount'] = round(self.fluid_amount, 2)
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.fluid_type = data.get('fluid_type', FluidType.NONE)
        self.fluid_amount = data.get('fluid_amount', 0.0)