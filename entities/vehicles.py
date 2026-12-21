"""
entities/vehicles.py — Транспорт: Автомобиль и Танк.
Физика поворота, разгон/торможение, потребление топлива,
встроенное оружие, давление кусак/деревьев.
"""
import math
import pygame
from config import (
    Colors, ItemType, TILE_SIZE,
    CAR_SPEED, CAR_HEALTH, CAR_FUEL_CONSUMPTION,
    TANK_SPEED, TANK_HEALTH, TANK_FUEL_CONSUMPTION,
    TANK_CANNON_DAMAGE, TANK_CRUSH_DAMAGE
)
from utils import normalize, clamp, distance_sq


class Vehicle:
    """
    Базовый класс транспорта.
    Физика: скорость, поворот, инерция, коллизии.
    """

    def __init__(self, x: float, y: float, item_type: str):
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

    def update(self, dt: float, keys: dict, grid=None,
               mouse_world_pos=None):
        """
        Обновление транспорта.
        keys: {'up', 'down', 'left', 'right'}
        """
        if not self.alive:
            return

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
        if abs(self.velocity) > 10:
            if keys.get('left'):
                turn = -1.0
            elif keys.get('right'):
                turn = 1.0

            # Скорость поворота зависит от скорости движения
            speed_factor = clamp(abs(self.velocity) / self.max_speed, 0.3, 1.0)
            self.angle += turn * self.turn_speed * speed_factor * dt

            # Задний ход — инвертированный поворот
            if self.velocity < 0:
                self.angle -= turn * self.turn_speed * speed_factor * dt * 2

        # Ускорение/торможение
        if throttle != 0:
            self.velocity += throttle * self.acceleration * dt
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

        self.x = new_x
        self.y = new_y

    def _check_grid_collision(self, new_x, new_y, grid):
        """Проверка коллизий с сеткой."""
        r = self.collision_radius * 0.7
        x_corners = [
            (new_x - r, self.y - r),
            (new_x + r, self.y - r),
            (new_x - r, self.y + r),
            (new_x + r, self.y + r),
        ]
        y_corners = [
            (self.x - r, new_y - r),
            (self.x + r, new_y - r),
            (self.x - r, new_y + r),
            (self.x + r, new_y + r),
        ]

        can_move_x = True
        can_move_y = True

        for cx, cy in x_corners:
            tx = int(cx // TILE_SIZE)
            ty = int(cy // TILE_SIZE)
            if not grid.is_passable(tx, ty):
                can_move_x = False
                break

        for cx, cy in y_corners:
            tx = int(cx // TILE_SIZE)
            ty = int(cy // TILE_SIZE)
            if not grid.is_passable(tx, ty):
                can_move_y = False
                break

        result_x = new_x if can_move_x else self.x
        result_y = new_y if can_move_y else self.y

        # Если упёрлись — потеря скорости
        if not can_move_x or not can_move_y:
            self.velocity *= 0.5

        return result_x, result_y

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

    def refuel_from_inventory(self):
        """Заправиться углём из собственного инвентаря."""
        if self.fuel < self.fuel_max:
            coal = self.inventory.remove_item(ItemType.COAL, 1)
            if coal > 0:
                self.fuel = min(self.fuel_max, self.fuel + 1.0)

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

    def get_tile_pos(self):
        return int(self.x // TILE_SIZE), int(self.y // TILE_SIZE)

    def render(self, surface: pygame.Surface, camera):
        """Базовая отрисовка."""
        pass  # Переопределяется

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

    def to_dict(self) -> dict:
        return {
            'type': self.item_type,
            'x': round(self.x, 1),
            'y': round(self.y, 1),
            'angle': round(self.angle, 3),
            'velocity': round(self.velocity, 1),
            'health': round(self.health, 1),
            'fuel': round(self.fuel, 2),
            'inventory': self.inventory.to_dict(),
            'alive': self.alive,
        }

    def load_from_dict(self, data: dict):
        self.x = data.get('x', self.x)
        self.y = data.get('y', self.y)
        self.angle = data.get('angle', 0.0)
        self.velocity = data.get('velocity', 0.0)
        self.health = data.get('health', self.max_health)
        self.fuel = data.get('fuel', 0.0)
        self.alive = data.get('alive', True)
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
        # Авто-заправка
        if self.fuel < 2:
            self.refuel_from_inventory()

    def shoot(self, target_x: float, target_y: float) -> dict:
        """Пулемёт автомобиля."""
        if self.weapon_timer > 0:
            return None
        if not self.driver:
            return None

        # Проверяем патроны в инвентаре машины
        has_ammo = self.inventory.has_item(ItemType.AMMO_NORMAL)
        if not has_ammo and self.driver:
            has_ammo = self.driver.inventory.has_item(ItemType.AMMO_NORMAL)
            if has_ammo:
                self.driver.inventory.remove_item(ItemType.AMMO_NORMAL, 1)
        else:
            if has_ammo:
                self.inventory.remove_item(ItemType.AMMO_NORMAL, 1)

        if not has_ammo:
            return None

        self.weapon_timer = self.weapon_cooldown
        angle = math.atan2(target_y - self.y, target_x - self.x)

        return {
            'x': self.x + math.cos(angle) * self.collision_radius,
            'y': self.y + math.sin(angle) * self.collision_radius,
            'angle': angle,
            'damage': self.weapon_damage,
            'speed': 800,
            'owner': 'vehicle',
        }

    def render(self, surface, camera):
        if not self.alive:
            return

        sx, sy = camera.world_to_screen(self.x, self.y)
        if not (-100 < sx < surface.get_width() + 100 and
                -100 < sy < surface.get_height() + 100):
            return

        zoom = camera.zoom
        half_w = max(3, int(self.width * 0.5 * zoom))
        half_h = max(2, int(self.height * 0.5 * zoom))

        # Вращаем 4 угла корпуса
        corners_local = [
            (-half_w, -half_h),
            (half_w, -half_h),
            (half_w, half_h),
            (-half_w, half_h),
        ]

        cos_a = math.cos(self.angle)
        sin_a = math.sin(self.angle)
        corners = []
        for lx, ly in corners_local:
            rx = lx * cos_a - ly * sin_a + sx
            ry = lx * sin_a + ly * cos_a + sy
            corners.append((int(rx), int(ry)))

        # Корпус
        pygame.draw.polygon(surface, (200, 60, 40), corners)
        pygame.draw.polygon(surface, (220, 80, 50), corners, max(1, int(zoom)))

        # Лобовое стекло
        front_mid = (
            (corners[0][0] + corners[1][0]) // 2,
            (corners[0][1] + corners[1][1]) // 2,
        )
        windshield_w = max(2, half_h)
        ws_corners = [
            (int(front_mid[0] - sin_a * windshield_w * 0.4),
             int(front_mid[1] + cos_a * windshield_w * 0.4)),
            (int(front_mid[0] + sin_a * windshield_w * 0.4),
             int(front_mid[1] - cos_a * windshield_w * 0.4)),
            (int(front_mid[0] + sin_a * windshield_w * 0.4 - cos_a * half_w * 0.3),
             int(front_mid[1] - cos_a * windshield_w * 0.4 - sin_a * half_w * 0.3)),
            (int(front_mid[0] - sin_a * windshield_w * 0.4 - cos_a * half_w * 0.3),
             int(front_mid[1] + cos_a * windshield_w * 0.4 - sin_a * half_w * 0.3)),
        ]
        pygame.draw.polygon(surface, (100, 150, 200), ws_corners)

        # Фары
        for sign in [-1, 1]:
            fx = int(front_mid[0] + sin_a * half_h * 0.7 * sign)
            fy = int(front_mid[1] - cos_a * half_h * 0.7 * sign)
            pygame.draw.circle(surface, Colors.YELLOW_WARN,
                               (fx, fy), max(1, int(2 * zoom)))

        # HUD
        self._render_health_bar(surface, camera, sx, sy, half_w * 2)
        self._render_fuel_bar(surface, camera, sx, sy, half_w * 2)


class Tank(Vehicle):
    """
    Танк 3x3. Медленный, бронированный. Пушка + давление.
    """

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

        # Башня (отдельный угол)
        self.turret_angle = 0.0
        self.turret_turn_speed = 2.0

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
            target_angle = math.atan2(
                mouse_world_pos[1] - self.y,
                mouse_world_pos[0] - self.x
            )
            # Плавный поворот башни
            diff = target_angle - self.turret_angle
            while diff > math.pi:
                diff -= 2 * math.pi
            while diff < -math.pi:
                diff += 2 * math.pi
            turn = clamp(diff, -self.turret_turn_speed * dt,
                         self.turret_turn_speed * dt)
            self.turret_angle += turn

        if self.fuel < 3:
            self.refuel_from_inventory()

    def shoot(self, target_x: float, target_y: float) -> dict:
        """Выстрел пушки танка."""
        if self.weapon_timer > 0:
            return None
        if not self.driver:
            return None

        # Снаряды из инвентаря
        has_shell = self.inventory.has_item(ItemType.TANK_SHELL)
        if not has_shell and self.driver:
            has_shell = self.driver.inventory.has_item(ItemType.TANK_SHELL)
            if has_shell:
                self.driver.inventory.remove_item(ItemType.TANK_SHELL, 1)
        else:
            if has_shell:
                self.inventory.remove_item(ItemType.TANK_SHELL, 1)

        if not has_shell:
            return None

        self.weapon_timer = self.weapon_cooldown

        return {
            'x': self.x + math.cos(self.turret_angle) * self.collision_radius,
            'y': self.y + math.sin(self.turret_angle) * self.collision_radius,
            'angle': self.turret_angle,
            'damage': self.weapon_damage,
            'speed': 500,
            'explosive': True,
            'explosion_radius': 3 * TILE_SIZE,
            'owner': 'vehicle',
        }

    def shoot_mg(self, target_x: float, target_y: float) -> dict:
        """Пулемёт танка (ЛКМ)."""
        if self.mg_timer > 0:
            return None
        if not self.driver:
            return None

        has_ammo = self.inventory.has_item(ItemType.AMMO_NORMAL)
        if not has_ammo and self.driver:
            has_ammo = self.driver.inventory.has_item(ItemType.AMMO_NORMAL)
            if has_ammo:
                self.driver.inventory.remove_item(ItemType.AMMO_NORMAL, 1)
        else:
            if has_ammo:
                self.inventory.remove_item(ItemType.AMMO_NORMAL, 1)

        if not has_ammo:
            return None

        self.mg_timer = self.mg_cooldown
        angle = math.atan2(target_y - self.y, target_x - self.x)

        return {
            'x': self.x + math.cos(angle) * self.collision_radius,
            'y': self.y + math.sin(angle) * self.collision_radius,
            'angle': angle,
            'damage': self.mg_damage,
            'speed': 800,
            'owner': 'vehicle',
        }

    def render(self, surface, camera):
        if not self.alive:
            return

        sx, sy = camera.world_to_screen(self.x, self.y)
        if not (-150 < sx < surface.get_width() + 150 and
                -150 < sy < surface.get_height() + 150):
            return

        zoom = camera.zoom
        half_w = max(4, int(self.width * 0.5 * zoom))
        half_h = max(3, int(self.height * 0.5 * zoom))

        cos_a = math.cos(self.angle)
        sin_a = math.sin(self.angle)

        # Корпус — большой прямоугольник (повёрнутый)
        body_corners = []
        for lx, ly in [(-half_w, -half_h), (half_w, -half_h),
                        (half_w, half_h), (-half_w, half_h)]:
            rx = lx * cos_a - ly * sin_a + sx
            ry = lx * sin_a + ly * cos_a + sy
            body_corners.append((int(rx), int(ry)))

        pygame.draw.polygon(surface, Colors.DARK_GREEN, body_corners)

        # Гусеницы (две полоски по бокам)
        track_w = max(1, int(half_h * 0.2))
        for sign in [-1, 1]:
            track_corners = []
            for lx, ly in [(-half_w, sign * half_h),
                            (half_w, sign * half_h),
                            (half_w, sign * (half_h - track_w)),
                            (-half_w, sign * (half_h - track_w))]:
                rx = lx * cos_a - ly * sin_a + sx
                ry = lx * sin_a + ly * cos_a + sy
                track_corners.append((int(rx), int(ry)))
            pygame.draw.polygon(surface, (40, 50, 35), track_corners)

        # Башня (отдельный поворот)
        turret_cos = math.cos(self.turret_angle)
        turret_sin = math.sin(self.turret_angle)
        turret_r = max(3, int(half_w * 0.35))

        pygame.draw.circle(surface, Colors.DARK_GREEN_LIGHT,
                           (int(sx), int(sy)), turret_r)

        # Ствол пушки
        barrel_len = max(5, int(half_w * 0.7))
        barrel_w = max(1, int(3 * zoom))
        bx = int(sx + turret_cos * barrel_len)
        by = int(sy + turret_sin * barrel_len)
        pygame.draw.line(surface, Colors.STEEL_DARK,
                         (int(sx), int(sy)), (bx, by), barrel_w)

        # Дульный тормоз
        pygame.draw.circle(surface, Colors.STEEL,
                           (bx, by), max(1, barrel_w))

        # Рамка корпуса
        pygame.draw.polygon(surface, Colors.DARK_GREEN_LIGHT,
                            body_corners, max(1, int(zoom)))

        # Звёздочка на башне (декор)
        if turret_r > 5:
            star_r = max(1, turret_r // 3)
            pygame.draw.circle(surface, Colors.RED_WARN,
                               (int(sx), int(sy)), star_r)

        # Бары
        self._render_health_bar(surface, camera, sx, sy, half_w * 2)
        self._render_fuel_bar(surface, camera, sx, sy, half_w * 2)

    def to_dict(self):
        d = super().to_dict()
        d['turret_angle'] = round(self.turret_angle, 3)
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.turret_angle = data.get('turret_angle', 0.0)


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

    def update(self, dt, grid=None, skip=None):
        dead = []
        for v in self.vehicles:
            if not v.alive:
                dead.append(v)
                continue
            if v is skip:
                continue
            keys = {}
            mouse_pos = None
            if v.driver:
                # Ввод берётся из Game через driver
                pass
            v.update(dt, keys, grid, mouse_pos)

        for v in dead:
            self.remove_vehicle(v)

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
        for vd in data:
            vtype = vd.get('type')
            if vtype == ItemType.CAR:
                v = Car(vd.get('x', 0), vd.get('y', 0))
            elif vtype == ItemType.TANK:
                v = Tank(vd.get('x', 0), vd.get('y', 0))
            else:
                continue
            v.load_from_dict(vd)
            self.vehicles.append(v)