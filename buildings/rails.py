"""
buildings/rails.py — Рельсы (1x1), станции (3x2), локомотивы и грузовые вагоны.
Упрощённая версия: только прямые рельсы по горизонтали/вертикали.
"""
import math
import pygame
from config import (
    Colors, Direction, ItemType, TILE_SIZE, TRAIN_SPEED, TRAIN_HEALTH
)
from buildings.building_base import Building
from entities.inventory import Inventory


class Rail(Building):
    """Рельс 1x1. Горизонтальный или вертикальный."""

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.RAIL, tx, ty, rotation)
        self.max_health = 80.0
        self.health = 80.0
        self.horizontal = rotation in (Direction.EAST, Direction.WEST)

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.horizontal = self.rotation in (Direction.EAST, Direction.WEST)

    def render_building(self, surface, camera):
        px = self.tx * TILE_SIZE
        py = self.ty * TILE_SIZE
        sx, sy = camera.world_to_screen(px, py)
        s = int(TILE_SIZE * camera.zoom)
        isx, isy = int(sx), int(sy)

        if s < 3:
            pygame.draw.rect(surface, (120, 110, 100), (isx, isy, s, s))
            return

        # Шпалы
        tie_color = (90, 70, 45)
        rail_color = (160, 155, 145)
        if self.horizontal:
            # Горизонтальные рельсы, вертикальные шпалы
            tie_w = max(1, s // 6)
            for i in range(0, s, max(3, s // 4)):
                pygame.draw.rect(surface, tie_color,
                                 (isx + i, isy + s // 4, tie_w, s // 2))
            # Две рельсины
            rail_h = max(1, int(2 * camera.zoom))
            pygame.draw.rect(surface, rail_color,
                             (isx, isy + s // 3, s, rail_h))
            pygame.draw.rect(surface, rail_color,
                             (isx, isy + s * 2 // 3, s, rail_h))
        else:
            # Вертикальные рельсы
            tie_h = max(1, s // 6)
            for i in range(0, s, max(3, s // 4)):
                pygame.draw.rect(surface, tie_color,
                                 (isx + s // 4, isy + i, s // 2, tie_h))
            rail_w = max(1, int(2 * camera.zoom))
            pygame.draw.rect(surface, rail_color,
                             (isx + s // 3, isy, rail_w, s))
            pygame.draw.rect(surface, rail_color,
                             (isx + s * 2 // 3, isy, rail_w, s))


class TrainStation(Building):
    """Ж/Д станция 3x2."""

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.TRAIN_STATION, tx, ty, rotation)
        self.max_health = 300.0
        self.health = 300.0
        self.name = "Станция"
        self.train_at_station = None

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 8:
            pygame.draw.rect(surface, Colors.STEEL, (isx, isy, sw, sh))
            return

        # Платформа
        pygame.draw.rect(surface, (100, 95, 85),
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        # Крыша (козырёк)
        roof_h = max(2, sh // 4)
        pygame.draw.rect(surface, Colors.STEEL_DARK,
                         (isx, isy, sw, roof_h))

        # Табличка с названием
        if sw > 20:
            from utils import create_font, draw_text
            font = create_font(max(6, int(8 * camera.zoom)))
            draw_text(surface, self.name,
                      isx + sw // 2, isy + roof_h + 2,
                      font, Colors.UI_TEXT, anchor="midtop")

        # Рамка
        pygame.draw.rect(surface, Colors.STEEL,
                         (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

    def to_dict(self):
        d = super().to_dict()
        d['station_name'] = self.name
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.name = data.get('station_name', 'Станция')


class Train:
    """
    Поезд: локомотив + вагоны. Движется по рельсам.
    Упрощённо: координаты на сетке, движется по прямой.
    """

    def __init__(self, x: float, y: float):
        self.x = x
        self.y = y
        self.velocity = 0.0
        self.max_speed = TRAIN_SPEED
        self.acceleration = 100.0
        self.direction = Direction.NORTH
        self.health = TRAIN_HEALTH
        self.max_health = TRAIN_HEALTH
        self.alive = True

        # Топливо
        self.fuel = 0.0
        self.fuel_max = 20.0
        self.fuel_consumption = 0.5

        # Вагоны
        self.wagons = []  # Список CargoWagon

        # Остановка
        self.target_station = None
        self.is_stopped = False
        self.driver = None

        self.inventory = Inventory(10)

    def add_wagon(self, wagon):
        self.wagons.append(wagon)

    def update(self, dt, grid=None, keys=None):
        if not self.alive:
            return

        if self.driver is None:
            self.velocity *= 0.95
            return

        if self.fuel <= 0:
            self.velocity *= 0.95
            return

        if keys:
            if keys.get('up'):
                self.velocity += self.acceleration * dt
                self.fuel -= self.fuel_consumption * dt
            elif keys.get('down'):
                self.velocity -= self.acceleration * dt * 0.5
                self.fuel -= self.fuel_consumption * dt * 0.3

        self.velocity = max(-self.max_speed * 0.3,
                            min(self.max_speed, self.velocity))

        # Движение
        dx, dy = Direction.DELTA[self.direction]
        self.x += dx * self.velocity * dt
        self.y += dy * self.velocity * dt

        # Проверяем, стоим ли на рельсах
        if grid:
            tx = int(self.x // TILE_SIZE)
            ty = int(self.y // TILE_SIZE)
            building = grid.get_building_at(tx, ty)
            if not isinstance(building, (Rail, TrainStation)):
                self.velocity *= 0.5

        # Авто-заправка
        if self.fuel < 2:
            coal = self.inventory.remove_item(ItemType.COAL, 1)
            if coal:
                self.fuel += 1.0

    def take_damage(self, amount):
        self.health -= amount
        if self.health <= 0:
            self.alive = False

    def render(self, surface, camera):
        if not self.alive:
            return

        sx, sy = camera.world_to_screen(self.x, self.y)
        zoom = camera.zoom
        loco_w = max(4, int(TILE_SIZE * 2 * zoom))
        loco_h = max(3, int(TILE_SIZE * 1.2 * zoom))

        isx, isy = int(sx), int(sy)

        # Корпус локомотива
        pygame.draw.rect(surface, (60, 60, 70),
                         (isx - loco_w // 2, isy - loco_h // 2,
                          loco_w, loco_h))

        # Передняя часть (более яркая)
        dx, dy = Direction.DELTA[self.direction]
        front_w = max(2, loco_w // 4)
        if abs(dx) > 0:
            fx = isx + (loco_w // 2 - front_w if dx > 0 else -loco_w // 2)
            pygame.draw.rect(surface, Colors.YELLOW_WARN,
                             (fx, isy - loco_h // 2, front_w, loco_h))
        else:
            fy = isy + (loco_h // 2 - front_w if dy > 0 else -loco_h // 2)
            pygame.draw.rect(surface, Colors.YELLOW_WARN,
                             (isx - loco_w // 2, fy, loco_w, front_w))

        # Рамка
        pygame.draw.rect(surface, Colors.STEEL,
                         (isx - loco_w // 2, isy - loco_h // 2,
                          loco_w, loco_h),
                         max(1, int(zoom)))

        # Вагоны
        wagon_offset = loco_w + max(2, int(4 * zoom))
        for i, wagon in enumerate(self.wagons):
            wsx = isx - dx * (wagon_offset + i * wagon_offset)
            wsy = isy - dy * (wagon_offset + i * wagon_offset)
            wagon.render(surface, camera, int(wsx), int(wsy),
                         loco_w * 4 // 5, loco_h)

    def to_dict(self):
        return {
            'x': round(self.x, 1),
            'y': round(self.y, 1),
            'velocity': round(self.velocity, 1),
            'direction': self.direction,
            'health': round(self.health, 1),
            'fuel': round(self.fuel, 2),
            'inventory': self.inventory.to_dict(),
            'wagons': [w.to_dict() for w in self.wagons],
            'alive': self.alive,
        }


class CargoWagon:
    """Грузовой вагон. Огромный инвентарь."""

    def __init__(self):
        self.inventory = Inventory(80)
        self.health = 300.0
        self.max_health = 300.0
        self.alive = True

    def render(self, surface, camera, sx, sy, w, h):
        pygame.draw.rect(surface, Colors.RUST_DARK,
                         (sx - w // 2, sy - h // 2, w, h))
        pygame.draw.rect(surface, Colors.RUST,
                         (sx - w // 2, sy - h // 2, w, h),
                         max(1, int(camera.zoom)))

    def to_dict(self):
        return {
            'inventory': self.inventory.to_dict(),
            'health': round(self.health, 1),
        }