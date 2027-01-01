"""
entities/vehicles.py — Транспорт: Автомобиль и Танк.
Физика поворота, разгон/торможение, потребление топлива,
встроенное оружие, давление кусак/деревьев.
"""
import math
import uuid

import pygame
from config import (
    Colors, Direction, ItemType, TILE_SIZE, VEHICLE_FUEL_PER_COAL,
    CAR_SPEED, CAR_HEALTH, CAR_FUEL_CONSUMPTION,
    TANK_SPEED, TANK_HEALTH, TANK_FUEL_CONSUMPTION,
    TANK_CANNON_DAMAGE, TANK_CRUSH_DAMAGE, TANK_SHELL_SPEED, TANK_SHELL_RADIUS
)
from entities.vehicle_sprites import draw_vehicle
from utils import clamp, distance_sq


class Vehicle:
    """
    Базовый класс транспорта.
    Физика: скорость, поворот, инерция, коллизии.
    """

    # Гусеничная машина разворачивается на месте, колёсная — нет.
    can_pivot = False

    def __init__(self, x: float, y: float, item_type: str):
        # Общий для всех игроков номер машины в сетевой игре
        self.vid = uuid.uuid4().hex[:12]
        # Позиция и движение
        self.x = x
        self.y = y
        self.angle = 0.0           # Радианы, направление корпуса
        self.velocity = 0.0        # Текущая скорость (пикс/сек)
        self.max_speed = 200.0
        self.acceleration = 300.0  # Пикс/сек²
        self.brake_force = 500.0
        self.friction = 100.0      # Естественное замедление
        self.turn_speed = 2.5      # Радиан/сек

        # Свойства
        self.item_type = item_type
        self.health = 100.0
        self.max_health = 100.0
        self.alive = True

        # Топливо
        self.fuel = 0.0
        self.fuel_max = 20.0
        self.fuel_consumption = 0.5  # Единиц угля в секунду

        # Водитель
        self.driver = None  # Ссылка на Player
        # Номер другого игрока, который сидит за рулём (сетевая игра)
        self.remote_driver = None
        self._net_target = None

        # Инвентарь (багажник)
        from entities.inventory import Inventory
        self.inventory = Inventory(20)

        # Оружие
        self.weapon_cooldown = 0.0
        self.weapon_timer = 0.0
        self.weapon_damage = 0.0

        # Размер для коллизий
        self.width = 2 * TILE_SIZE    # Пикселей
        self.height = 1.5 * TILE_SIZE
        self.collision_radius = max(self.width, self.height) / 2

        # Давление (кусаки/деревья)
        self.crush_damage = 0.0
        self.crush_slowdown = 0.3  # Множитель скорости при давлении

        # Визуал
        self._exhaust_timer = 0.0
        self.turret_angle = 0.0    # Направление оружия
        self.track_offset = 0.0
        self.pickup_progress = 0.0  # 0..1, пока игрок забирает машину

    @property
    def occupied(self) -> bool:
        """Сидит ли кто-нибудь за рулём — здесь или на другом компьютере."""
        return self.driver is not None or self.remote_driver is not None

    def face(self, rotation: int):
        """Повернуть машину по направлению постройки (R)."""
        dx, dy = Direction.DELTA[rotation]
        self.angle = self.turret_angle = math.atan2(dy, dx)

    def update(self, dt: float, keys: dict, grid=None,
               mouse_world_pos=None):
        """
        Обновление транспорта.
        keys: {'up', 'down', 'left', 'right'}
        """
        if not self.alive:
            return

        if self.remote_driver is not None:
            self._follow_remote_driver(dt)
            return

        # Баки доливаются сами: уголь берётся из багажника или у водителя.
        if (self.driver is not None
                and self.fuel <= self.fuel_max - VEHICLE_FUEL_PER_COAL):
            self.refuel_from_inventory()

        if self.driver is None:
            # Без водителя — просто тормозим
            self._apply_friction(dt)
            self._move(dt, grid)
            return

        # Проверяем топливо
        if self.fuel <= 0:
            self._apply_friction(dt)
            self._move(dt, grid)
            return

        # Управление
        throttle = 0.0
        if keys.get('up'):
            throttle = 1.0
        elif keys.get('down'):
            throttle = -0.6  # Задний ход медленнее

        # Поворот (только при движении)
        turn = 0.0
        if keys.get('left'):
            turn = -1.0
        elif keys.get('right'):
            turn = 1.0
        if abs(self.velocity) > 10:
            # Скорость поворота зависит от скорости движения
            speed_factor = clamp(abs(self.velocity) / self.max_speed, 0.3, 1.0)
            self.angle += turn * self.turn_speed * speed_factor * dt

            # Задний ход — инвертированный поворот
            if self.velocity < 0:
                self.angle -= turn * self.turn_speed * speed_factor * dt * 2
        elif self.can_pivot and turn:
            self.angle += turn * self.turn_speed * 0.6 * dt
            self.track_offset += self.turn_speed * 12 * dt
            self.fuel = max(0, self.fuel - self.fuel_consumption * 0.5 * dt)

        # Ускорение/торможение
        if throttle != 0:
            braking = throttle * self.velocity < 0
            force = self.brake_force if braking else self.acceleration
            self.velocity += throttle * force * dt
            self.fuel -= self.fuel_consumption * abs(throttle) * dt
            self.fuel = max(0, self.fuel)
        else:
            self._apply_friction(dt)

        # Ограничение скорости
        self.velocity = clamp(self.velocity, -self.max_speed * 0.4,
                              self.max_speed)

        # Движение
        self._move(dt, grid)

        # Выхлоп
        if abs(self.velocity) > 20:
            self._exhaust_timer += dt

    def _apply_friction(self, dt):
        """Естественное замедление."""
        if self.velocity > 0:
            self.velocity = max(0, self.velocity - self.friction * dt)
        elif self.velocity < 0:
            self.velocity = min(0, self.velocity + self.friction * dt)

    def _move(self, dt, grid):
        """Перемещение с коллизиями."""
        if abs(self.velocity) < 0.5:
            self.velocity = 0
            return

        dx = math.cos(self.angle) * self.velocity * dt
        dy = math.sin(self.angle) * self.velocity * dt

        new_x = self.x + dx
        new_y = self.y + dy

        # Коллизии с непроходимыми тайлами
        if grid:
            new_x, new_y = self._check_grid_collision(new_x, new_y, grid)

        self.track_offset += math.copysign(
            math.hypot(new_x - self.x, new_y - self.y), self.velocity)
        self.x = new_x
        self.y = new_y

    def _check_grid_collision(self, new_x, new_y, grid):
        """Проверка коллизий с сеткой."""
        can_move_x = self._area_is_free(new_x, self.y, grid)
        can_move_y = self._area_is_free(self.x, new_y, grid)

        result_x = new_x if can_move_x else self.x
        result_y = new_y if can_move_y else self.y

        # Если упёрлись — потеря скорости
        if not can_move_x or not can_move_y:
            self.velocity *= 0.5

        return result_x, result_y

    def _area_is_free(self, x, y, grid) -> bool:
        """Свободны ли все клетки под корпусом, а не только под углами.

        Танк шире тайла: по одним углам он наезжал на столб или трубу,
        попавшую ровно посередине борта.
        """
        r = self.collision_radius * 0.7
        return all(
            grid.is_passable(tx, ty)
            for ty in range(int((y - r) // TILE_SIZE),
                            int((y + r) // TILE_SIZE) + 1)
            for tx in range(int((x - r) // TILE_SIZE),
                            int((x + r) // TILE_SIZE) + 1)
        )

    def check_crush(self, entities: list, dt: float) -> list:
        """
        Проверить давление кусак/деревьев при движении.
        Возвращает список раздавленных сущностей.
        """
        if abs(self.velocity) < 30 or self.crush_damage <= 0:
            return []

        crushed = []
        r_sq = (self.collision_radius * 1.2) ** 2
        speed_factor = abs(self.velocity) / self.max_speed

        for entity in entities:
            if not getattr(entity, 'alive', True):
                continue
            ex = getattr(entity, 'x', getattr(entity, 'wx', 0))
            ey = getattr(entity, 'y', getattr(entity, 'wy', 0))
            d_sq = distance_sq(self.x, self.y, ex, ey)

            if d_sq < r_sq:
                damage = self.crush_damage * speed_factor
                if hasattr(entity, 'take_damage'):
                    entity.take_damage(damage)
                    crushed.append(entity)
                    # Замедление при давлении
                    self.velocity *= self.crush_slowdown
                    # Урон транспорту
                    self.take_damage(damage * 0.1)

        return crushed

    def add_fuel(self, amount: float):
        """Добавить топливо."""
        self.fuel = min(self.fuel_max, self.fuel + amount)

    def _supplies(self) -> list:
        """Откуда машина берёт уголь и снаряды: багажник, затем водитель."""
        inventories = [self.inventory]
        if self.driver is not None:
            inventories.append(self.driver.inventory)
        return inventories

    def count_supply(self, item_type: str) -> int:
        return sum(inventory.count_item(item_type)
                   for inventory in self._supplies())

    def _take_supply(self, item_type: str) -> bool:
        return any(inventory.remove_item(item_type, 1) > 0
                   for inventory in self._supplies())

    def refuel_from_inventory(self) -> bool:
        """Сжечь один уголь из багажника или инвентаря водителя."""
        if self.fuel >= self.fuel_max or not self._take_supply(ItemType.COAL):
            return False
        self.add_fuel(VEHICLE_FUEL_PER_COAL)
        return True

    def take_damage(self, amount: float, source=None):
        """Получить урон."""
        self.health -= amount
        if self.health <= 0:
            self.health = 0
            self.alive = False
            # Выкидываем водителя
            if self.driver:
                self.driver.exit_vehicle()

    def repair(self, amount: float):
        self.health = min(self.max_health, self.health + amount)

    def shoot(self, target_x: float, target_y: float) -> dict:
        """
        Выстрел встроенного оружия.
        Возвращает данные снаряда или None.
        """
        return None  # Переопределяется

    def shoot_secondary(self, target_x: float, target_y: float) -> dict:
        """Второе оружие; у машины с одним стволом — то же самое."""
        return self.shoot(target_x, target_y)

    def _aim_at(self, mouse_world_pos):
        return math.atan2(mouse_world_pos[1] - self.y,
                          mouse_world_pos[0] - self.x)

    def _machine_gun_bullet(self, target_x, target_y, damage) -> dict:
        angle = self._aim_at((target_x, target_y))
        return {
            'x': self.x + math.cos(angle) * self.collision_radius,
            'y': self.y + math.sin(angle) * self.collision_radius,
            'angle': angle,
            'damage': damage,
            'speed': 800,
            'owner': 'vehicle',
        }

    def get_tile_pos(self):
        return int(self.x // TILE_SIZE), int(self.y // TILE_SIZE)

    def render(self, surface: pygame.Surface, camera):
        if not self.alive:
            return
        sx, sy = camera.world_to_screen(self.x, self.y)
        margin = self.width * camera.zoom
        if not (-margin < sx < surface.get_width() + margin and
                -margin < sy < surface.get_height() + margin):
            return
        draw_vehicle(surface, self.item_type, sx, sy, self.angle,
                     self.turret_angle, camera.zoom, self.track_offset)

        bar_width = self.width * 0.8 * camera.zoom
        self._render_health_bar(surface, camera, sx, sy, bar_width)
        if self.driver is not None:
            self._render_fuel_bar(surface, camera, sx, sy, bar_width)
        if self.pickup_progress > 0:
            from utils import draw_progress_bar
            draw_progress_bar(surface, int(sx - bar_width / 2), int(sy) - 3,
                              int(bar_width), 6, min(1, self.pickup_progress),
                              Colors.UI_HIGHLIGHT)

    def _render_health_bar(self, surface, camera, sx, sy, w):
        """Полоска здоровья."""
        if self.health >= self.max_health:
            return
        bar_w = int(w)
        bar_h = max(2, int(3 * camera.zoom))
        from utils import draw_progress_bar
        frac = self.health / self.max_health
        color = Colors.UI_HEALTH_GREEN if frac > 0.3 else Colors.UI_HEALTH_RED
        draw_progress_bar(surface, int(sx) - bar_w // 2,
                          int(sy) - int(self.collision_radius * camera.zoom) - bar_h - 4,
                          bar_w, bar_h, frac, color)

    def _render_fuel_bar(self, surface, camera, sx, sy, w):
        """Полоска топлива."""
        bar_w = int(w)
        bar_h = max(2, int(2 * camera.zoom))
        from utils import draw_progress_bar
        frac = self.fuel / self.fuel_max if self.fuel_max > 0 else 0
        draw_progress_bar(surface, int(sx) - bar_w // 2,
                          int(sy) + int(self.collision_radius * camera.zoom) + 2,
                          bar_w, bar_h, frac, Colors.ORANGE_GLOW)

    # ---- Сетевая игра: машиной управляет компьютер её водителя ----
    def to_net(self, with_inventory: bool) -> dict:
        """Снимок для других игроков; багажник шлём только при остановке."""
        data = self.to_dict()
        if not with_inventory:
            data.pop('inventory')
        return data

    def apply_net(self, data: dict, driver_id):
        """Принять снимок от того, кто управляет машиной."""
        target = (float(data['x']), float(data['y']),
                  float(data.get('angle', 0.0)),
                  float(data.get('turret_angle', 0.0)))
        was_moving = self._net_target is not None
        self.velocity = 0.0
        self.health = float(data.get('health', self.health))
        self.fuel = float(data.get('fuel', self.fuel))
        if isinstance(data.get('inventory'), dict):
            self.inventory.load_from_dict(data['inventory'])
        self.remote_driver = driver_id
        self._net_target = target if driver_id is not None else None
        if driver_id is None or not was_moving:
            self.x, self.y, self.angle, self.turret_angle = target

    def _follow_remote_driver(self, dt: float):
        """Плавно догонять присланное положение между снимками."""
        if self._net_target is None:
            return
        x, y, angle, turret = self._net_target
        t = min(1.0, 10.0 * dt)
        self.track_offset += math.hypot(x - self.x, y - self.y) * t
        self.x += (x - self.x) * t
        self.y += (y - self.y) * t
        self.angle += math.remainder(angle - self.angle, math.tau) * t
        self.turret_angle += math.remainder(
            turret - self.turret_angle, math.tau) * t

    def to_dict(self) -> dict:
        return {
            'vid': self.vid,
            'type': self.item_type,
            'x': round(self.x, 1),
            'y': round(self.y, 1),
            'angle': round(self.angle, 3),
            'turret_angle': round(self.turret_angle, 3),
            'velocity': round(self.velocity, 1),
            'health': round(self.health, 1),
            'fuel': round(self.fuel, 2),
            'inventory': self.inventory.to_dict(),
            'alive': self.alive,
        }

    def load_from_dict(self, data: dict):
        if not isinstance(data, dict):
            return
        from utils import safe_float
        self.vid = str(data.get('vid') or self.vid)
        self.turret_angle = safe_float(
            data.get('turret_angle', data.get('angle', 0.0)), 0.0)
        self.x = safe_float(data.get('x', self.x), self.x)
        self.y = safe_float(data.get('y', self.y), self.y)
        self.angle = safe_float(data.get('angle', 0.0), 0.0)
        self.velocity = safe_float(data.get('velocity', 0.0), 0.0)
        self.health = max(0.0, min(
            float(self.max_health),
            safe_float(data.get('health', self.max_health), self.max_health)))
        self.fuel = max(0.0, safe_float(data.get('fuel', 0.0), 0.0))
        self.alive = bool(data.get('alive', True))
        inv = data.get('inventory')
        if inv is not None:
            self.inventory.load_from_dict(inv)


class Car(Vehicle):
    """
    Автомобиль 2x2. Быстрый, хрупкий, встроенный пулемёт.
    """

    def __init__(self, x: float, y: float):
        super().__init__(x, y, ItemType.CAR)
        self.max_speed = CAR_SPEED
        self.max_health = CAR_HEALTH
        self.health = CAR_HEALTH
        self.fuel_consumption = CAR_FUEL_CONSUMPTION
        self.fuel_max = 15.0

        self.acceleration = 350.0
        self.turn_speed = 3.0
        self.friction = 150.0

        self.width = 2 * TILE_SIZE
        self.height = 1.5 * TILE_SIZE
        self.collision_radius = 24

        # Пулемёт
        self.weapon_cooldown = 0.15
        self.weapon_timer = 0.0
        self.weapon_damage = 8

        self.crush_damage = 15
        self.crush_slowdown = 0.7

    def update(self, dt, keys, grid=None, mouse_world_pos=None):
        super().update(dt, keys, grid, mouse_world_pos)
        if self.weapon_timer > 0:
            self.weapon_timer -= dt
        if mouse_world_pos and self.driver:
            self.turret_angle = self._aim_at(mouse_world_pos)

    def shoot(self, target_x: float, target_y: float) -> dict:
        """Пулемёт автомобиля."""
        if self.weapon_timer > 0:
            return None
        if not self.driver:
            return None

        if not self._take_supply(ItemType.AMMO_NORMAL):
            return None
        self.weapon_timer = self.weapon_cooldown
        return self._machine_gun_bullet(target_x, target_y, self.weapon_damage)


class Tank(Vehicle):
    """
    Танк 3x3. Медленный, бронированный. Пушка + давление.
    """
    can_pivot = True

    def __init__(self, x: float, y: float):
        super().__init__(x, y, ItemType.TANK)
        self.max_speed = TANK_SPEED
        self.max_health = TANK_HEALTH
        self.health = TANK_HEALTH
        self.fuel_consumption = TANK_FUEL_CONSUMPTION
        self.fuel_max = 30.0

        self.acceleration = 200.0
        self.turn_speed = 1.8
        self.friction = 120.0

        self.width = 3 * TILE_SIZE
        self.height = 2.5 * TILE_SIZE
        self.collision_radius = 40

        # Пушка
        self.weapon_cooldown = 2.0
        self.weapon_timer = 0.0
        self.weapon_damage = TANK_CANNON_DAMAGE

        # Пулемёт (вторичное оружие)
        self.mg_cooldown = 0.12
        self.mg_timer = 0.0
        self.mg_damage = 6

        # Башня поворачивается отдельно от корпуса
        self.turret_turn_speed = 3.0

        self.crush_damage = TANK_CRUSH_DAMAGE
        self.crush_slowdown = 0.85  # Танк почти не замедляется

        from entities.inventory import Inventory
        self.inventory = Inventory(40)

    def update(self, dt, keys, grid=None, mouse_world_pos=None):
        super().update(dt, keys, grid, mouse_world_pos)

        if self.weapon_timer > 0:
            self.weapon_timer -= dt
        if self.mg_timer > 0:
            self.mg_timer -= dt

        # Башня поворачивается к мыши
        if mouse_world_pos and self.driver:
            diff = math.remainder(
                self._aim_at(mouse_world_pos) - self.turret_angle, math.tau)
            turn = clamp(diff, -self.turret_turn_speed * dt,
                         self.turret_turn_speed * dt)
            self.turret_angle += turn

    def shoot(self, target_x: float, target_y: float) -> dict:
        """Выстрел пушки танка."""
        if self.weapon_timer > 0:
            return None
        if not self.driver:
            return None

        if not self._take_supply(ItemType.TANK_SHELL):
            return None

        self.weapon_timer = self.weapon_cooldown

        return {
            'x': self.x + math.cos(self.turret_angle) * self.collision_radius,
            'y': self.y + math.sin(self.turret_angle) * self.collision_radius,
            'angle': self.turret_angle,
            'damage': self.weapon_damage,
            'speed': TANK_SHELL_SPEED,
            'explosive': True,
            'explosion_radius': TANK_SHELL_RADIUS,
            'owner': 'vehicle',
        }

    def shoot_secondary(self, target_x: float, target_y: float) -> dict:
        """Пулемёт танка (Пробел)."""
        if self.mg_timer > 0:
            return None
        if not self.driver:
            return None

        if not self._take_supply(ItemType.AMMO_NORMAL):
            return None
        self.mg_timer = self.mg_cooldown
        return self._machine_gun_bullet(target_x, target_y, self.mg_damage)


VEHICLE_CLASSES = {ItemType.CAR: Car, ItemType.TANK: Tank}


class VehicleManager:
    """
    Менеджер всех транспортных средств в мире.
    """

    def __init__(self):
        self.vehicles: list = []

    def add_vehicle(self, vehicle: Vehicle):
        self.vehicles.append(vehicle)

    def remove_vehicle(self, vehicle: Vehicle):
        if vehicle in self.vehicles:
            self.vehicles.remove(vehicle)

    def find(self, vid: str):
        return next((v for v in self.vehicles if v.vid == vid), None)

    def get_reachable(self, wx: float, wy: float, reach: float):
        """Ближайшая свободная машина: расстояние считается до борта."""
        free = [v for v in self.vehicles if v.alive and not v.occupied]
        nearest = min(free, default=None, key=lambda v: (
            math.hypot(wx - v.x, wy - v.y) - v.collision_radius))
        if (nearest is None or math.hypot(wx - nearest.x, wy - nearest.y)
                > reach + nearest.collision_radius):
            return None
        return nearest

    def apply_net(self, data: dict, driver_id, gone: bool = False):
        """Применить сообщение о машине от другого игрока."""
        vehicle = self.find(str(data.get('vid', '')))
        if vehicle is not None and vehicle.driver is not None:
            return  # За рулём местный игрок: он и решает, где машина
        if gone:
            if vehicle is not None:
                self.remove_vehicle(vehicle)
            return
        if vehicle is None:
            vehicle_class = VEHICLE_CLASSES.get(data.get('type'))
            if vehicle_class is None:
                return
            vehicle = vehicle_class(float(data['x']), float(data['y']))
            vehicle.vid = str(data['vid'])
            self.add_vehicle(vehicle)
        vehicle.apply_net(data, driver_id)

    def release_driver(self, driver_id):
        """Игрок отключился: его машина остаётся стоять пустой."""
        for vehicle in self.vehicles:
            if vehicle.remote_driver == driver_id:
                vehicle.remote_driver = None
                vehicle._net_target = None

    def update(self, dt, grid=None, skip=None) -> list:
        """Обновить машины и вернуть уничтоженные."""
        dead = []
        for v in self.vehicles:
            if not v.alive:
                dead.append(v)
                continue
            if v is skip:
                continue
            keys = {}
            mouse_pos = None
            v.update(dt, keys, grid, mouse_pos)

        for v in dead:
            self.remove_vehicle(v)
        return dead

    def get_vehicle_at(self, wx: float, wy: float,
                       radius: float = 40) -> Vehicle:
        """Найти ближайший транспорт."""
        r_sq = radius * radius
        best = None
        best_d = float('inf')
        for v in self.vehicles:
            if not v.alive:
                continue
            d = distance_sq(wx, wy, v.x, v.y)
            if d < r_sq and d < best_d:
                best = v
                best_d = d
        return best

    def render(self, surface, camera):
        for v in self.vehicles:
            v.render(surface, camera)

    def to_dict(self) -> list:
        return [v.to_dict() for v in self.vehicles if v.alive]

    def load_from_dict(self, data: list):
        self.vehicles.clear()
        if not isinstance(data, (list, tuple)):
            return
        from utils import safe_float
        for vd in data:
            if not isinstance(vd, dict):
                continue
            vtype = vd.get('type')
            if vtype not in VEHICLE_CLASSES:
                continue
            v = VEHICLE_CLASSES[vtype](safe_float(vd.get('x', 0), 0.0),
                                       safe_float(vd.get('y', 0), 0.0))
            v.load_from_dict(vd)
            self.vehicles.append(v)
