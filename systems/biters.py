"""
systems/biters.py — Кусаки: гнёзда, ИИ, эволюция, спавн, осада.
"""
import math
import random
import pygame
from config import (
    Colors, TILE_SIZE, BITER_STATS, BITER_SPAWN_COOLDOWN,
    NEST_POLLUTION_THRESHOLD
)
from utils import distance_sq, distance, normalize, astar_simplified, clamp


class Biter:
    """
    Одна кусака. Имеет HP, скорость, урон, тип (size).
    ИИ: идёт к источнику загрязнения, атакует преграды.
    """
    __slots__ = (
        'x', 'y', 'vx', 'vy', 'health', 'max_health',
        'speed', 'damage', 'size_type', 'alive',
        'target', 'target_x', 'target_y',
        'path', 'path_index', 'path_timer',
        'attack_timer', 'attack_cooldown',
        'color', 'body_radius',
        '_anim_timer', '_leg_offset',
    )

    def __init__(self, x: float, y: float, size_type: str = "small"):
        self.x = x
        self.y = y
        self.vx = 0.0
        self.vy = 0.0
        self.size_type = size_type
        self.alive = True

        stats = BITER_STATS.get(size_type, BITER_STATS["small"])
        self.health = float(stats["hp"])
        self.max_health = float(stats["hp"])
        self.speed = float(stats["speed"])
        self.damage = float(stats["damage"])

        # Цель (Building или Player)
        self.target = None
        self.target_x = 0.0
        self.target_y = 0.0

        # Патфайндинг
        self.path = None
        self.path_index = 0
        self.path_timer = 0.0

        # Атака
        self.attack_timer = 0.0
        self.attack_cooldown = 1.0

        # Визуал
        color_map = {
            "small": Colors.BITER_SMALL,
            "medium": Colors.BITER_MEDIUM,
            "big": Colors.BITER_BIG,
            "behemoth": Colors.BITER_BEHEMOTH,
        }
        self.color = color_map.get(size_type, Colors.BITER_SMALL)
        radius_map = {"small": 6, "medium": 9, "big": 13, "behemoth": 18}
        self.body_radius = radius_map.get(size_type, 6)

        self._anim_timer = random.uniform(0, math.pi * 2)
        self._leg_offset = 0.0

    def update(self, dt: float, grid=None):
        """Обновление логики кусаки."""
        if not self.alive:
            return

        self._anim_timer += dt * 5
        self.attack_timer = max(0, self.attack_timer - dt)

        # Если есть цель — идём к ней
        if self.target is not None:
            if not getattr(self.target, 'alive', True):
                self.target = None
                return

            tx = getattr(self.target, 'x',
                         getattr(self.target, 'tx', 0) * TILE_SIZE + TILE_SIZE // 2)
            ty = getattr(self.target, 'y',
                         getattr(self.target, 'ty', 0) * TILE_SIZE + TILE_SIZE // 2)
            self.target_x = tx
            self.target_y = ty
        elif self.target_x == 0 and self.target_y == 0:
            return

        # Расстояние до цели
        dx = self.target_x - self.x
        dy = self.target_y - self.y
        dist = math.sqrt(dx * dx + dy * dy)

        # В радиусе атаки?
        attack_range = self.body_radius + TILE_SIZE * 0.8
        if dist < attack_range:
            self.vx = 0
            self.vy = 0
            self._try_attack()
            return

        # Движемся к цели (простое преследование)
        if dist > 1:
            nx, ny = dx / dist, dy / dist
            self.vx = nx * self.speed
            self.vy = ny * self.speed
            self._leg_offset += self.speed * dt * 0.3

            new_x = self.x + self.vx * dt
            new_y = self.y + self.vy * dt

            # Простая коллизия
            if grid:
                can_x = True
                can_y = True
                ttx = int(new_x // TILE_SIZE)
                tty = int(self.y // TILE_SIZE)
                if not grid.is_passable_for_biter(ttx, tty):
                    can_x = False
                    # Атакуем преграду
                    building = grid.get_building_at(ttx, tty)
                    if building:
                        self.target = building
                        self.target_x = building.tx * TILE_SIZE + TILE_SIZE // 2
                        self.target_y = building.ty * TILE_SIZE + TILE_SIZE // 2

                ttx = int(self.x // TILE_SIZE)
                tty = int(new_y // TILE_SIZE)
                if not grid.is_passable_for_biter(ttx, tty):
                    can_y = False
                    building = grid.get_building_at(ttx, tty)
                    if building:
                        self.target = building

                if can_x:
                    self.x = new_x
                if can_y:
                    self.y = new_y
            else:
                self.x = new_x
                self.y = new_y

    def _try_attack(self):
        """Попытка атаковать цель."""
        if self.attack_timer > 0:
            return
        if self.target is None:
            return
        if not getattr(self.target, 'alive', True):
            self.target = None
            return

        self.attack_timer = self.attack_cooldown
        self.target.take_damage(self.damage, source=self)

    def take_damage(self, amount: float, source=None):
        self.health -= amount
        if self.health <= 0:
            self.health = 0
            self.alive = False

    def set_target_pos(self, x: float, y: float):
        """Установить целевые координаты."""
        self.target = None
        self.target_x = x
        self.target_y = y

    def render(self, surface: pygame.Surface, camera):
        if not self.alive:
            return

        sx, sy = camera.world_to_screen(self.x, self.y)
        if not (-30 <= sx <= surface.get_width() + 30 and
                -30 <= sy <= surface.get_height() + 30):
            return

        isx, isy = int(sx), int(sy)
        r = max(2, int(self.body_radius * camera.zoom))

        # Тело (овал)
        body_w = int(r * 1.4)
        body_h = r
        body_rect = pygame.Rect(isx - body_w, isy - body_h, body_w * 2, body_h * 2)
        pygame.draw.ellipse(surface, self.color, body_rect)

        # Глаза (маленькие красные точки)
        if r > 3:
            eye_offset = max(1, r // 3)
            eye_r = max(1, r // 5)
            # Направление взгляда
            if self.vx != 0 or self.vy != 0:
                angle = math.atan2(self.vy, self.vx)
            else:
                angle = 0
            for side in [-1, 1]:
                ex = int(isx + math.cos(angle) * eye_offset +
                         math.cos(angle + math.pi / 2) * eye_offset * 0.5 * side)
                ey = int(isy + math.sin(angle) * eye_offset +
                         math.sin(angle + math.pi / 2) * eye_offset * 0.5 * side)
                pygame.draw.circle(surface, (220, 40, 30), (ex, ey), eye_r)

        # Ножки (анимированные)
        if r > 4:
            num_legs = 3
            for i in range(num_legs):
                leg_angle = self._anim_timer + i * 2.094
                for side in [-1, 1]:
                    lx = int(isx + math.cos(leg_angle + side * 0.3) * r * 1.3)
                    ly = int(isy + math.sin(leg_angle + side * 0.3) * r * 0.8)
                    leg_color = (
                        max(0, self.color[0] - 30),
                        max(0, self.color[1] - 30),
                        max(0, self.color[2] - 30),
                    )
                    pygame.draw.line(surface, leg_color,
                                     (isx, isy), (lx, ly),
                                     max(1, int(camera.zoom)))

        # Полоска здоровья
        if self.health < self.max_health and r > 3:
            bar_w = r * 2
            bar_h = max(1, int(2 * camera.zoom))
            bar_x = isx - bar_w // 2
            bar_y = isy - r - bar_h - 2
            from utils import draw_progress_bar
            frac = self.health / self.max_health
            color = Colors.UI_HEALTH_GREEN if frac > 0.3 else Colors.UI_HEALTH_RED
            draw_progress_bar(surface, bar_x, bar_y, bar_w, bar_h, frac, color)


class BiterNest:
    """
    Гнездо кусак. Спавнит кусак при загрязнении.
    """

    def __init__(self, tx: int, ty: int):
        self.tx = tx
        self.ty = ty
        self.x = tx * TILE_SIZE + TILE_SIZE // 2
        self.y = ty * TILE_SIZE + TILE_SIZE // 2
        self.health = 500.0
        self.max_health = 500.0
        self.alive = True

        self.spawn_timer = 0.0
        self.spawn_cooldown = BITER_SPAWN_COOLDOWN
        self.pollution_absorbed = 0.0

        self.radius = 20

        self._pulse_timer = 0.0

    def update(self, dt, pollution_level: float, evolution: float):
        if not self.alive:
            return

        self._pulse_timer += dt

        # Поглощаем загрязнение
        self.pollution_absorbed += pollution_level * dt * 0.1

        self.spawn_timer += dt

    def should_spawn(self, pollution_level: float) -> bool:
        """Нужно ли спавнить кусаку."""
        if not self.alive:
            return False
        if self.spawn_timer < self.spawn_cooldown:
            return False
        return pollution_level >= NEST_POLLUTION_THRESHOLD

    def spawn_biter(self, evolution: float) -> Biter:
        """Спавнить кусаку с учётом эволюции."""
        self.spawn_timer = 0.0

        # Выбираем тип по эволюции
        size_type = "small"
        roll = random.random()

        if evolution >= 0.8 and roll < 0.2:
            size_type = "behemoth"
        elif evolution >= 0.5 and roll < 0.4:
            size_type = "big"
        elif evolution >= 0.2 and roll < 0.6:
            size_type = "medium"

        # Спавним рядом с гнездом
        angle = random.uniform(0, math.pi * 2)
        spawn_r = self.radius + random.uniform(10, 30)
        bx = self.x + math.cos(angle) * spawn_r
        by = self.y + math.sin(angle) * spawn_r

        return Biter(bx, by, size_type)

    def take_damage(self, amount, source=None):
        self.health -= amount
        if self.health <= 0:
            self.health = 0
            self.alive = False

    def render(self, surface, camera):
        if not self.alive:
            return

        sx, sy = camera.world_to_screen(self.x, self.y)
        if not (-50 <= sx <= surface.get_width() + 50 and
                -50 <= sy <= surface.get_height() + 50):
            return

        isx, isy = int(sx), int(sy)
        r = max(5, int(self.radius * camera.zoom))

        # Пульсация
        pulse = 1.0 + 0.1 * math.sin(self._pulse_timer * 2)
        pr = int(r * pulse)

        # Основа гнезда (органическая масса)
        pygame.draw.circle(surface, Colors.BITER_NEST, (isx, isy), pr)

        # Свечение
        glow_r = int(pr * 1.3)
        glow_surf = pygame.Surface((glow_r * 2, glow_r * 2), pygame.SRCALPHA)
        glow_alpha = int(40 + 20 * math.sin(self._pulse_timer * 3))
        pygame.draw.circle(glow_surf,
                           (*Colors.BITER_NEST_GLOW, glow_alpha),
                           (glow_r, glow_r), glow_r)
        surface.blit(glow_surf, (isx - glow_r, isy - glow_r))

        # Щупальца/наросты
        if r > 8:
            for i in range(6):
                angle = i * 1.047 + self._pulse_timer * 0.5
                tx = int(isx + math.cos(angle) * pr * 0.9)
                ty = int(isy + math.sin(angle) * pr * 0.9)
                tr = max(2, pr // 4)
                pygame.draw.circle(surface, Colors.BITER_NEST_GLOW,
                                   (tx, ty), tr)

        # HP бар
        if self.health < self.max_health:
            bar_w = r * 2
            bar_h = max(2, int(3 * camera.zoom))
            from utils import draw_progress_bar
            draw_progress_bar(surface, isx - bar_w // 2, isy - r - bar_h - 4,
                              bar_w, bar_h, self.health / self.max_health,
                              Colors.UI_HEALTH_RED)

    def to_dict(self):
        return {
            'tx': self.tx, 'ty': self.ty,
            'health': round(self.health, 1),
            'alive': self.alive,
            'absorbed': round(self.pollution_absorbed, 1),
        }


class BiterManager:
    """
    Менеджер всех кусак и гнёзд.
    Управляет спавном, ИИ-целями, режимом осады.
    """

    def __init__(self, grid, pollution_system):
        self.grid = grid
        self.pollution = pollution_system
        self.biters: list = []
        self.nests: list = []

        # Лимиты
        self.max_biters = 500
        self.max_biters_rendered = 200

        # Режим осады (ракета)
        self.siege_mode = False
        self.siege_target = None  # Ракетная шахта
        self.siege_spawn_multiplier = 1.0

        # Таймер обновления ИИ (не каждый кадр)
        self._ai_timer = 0.0
        self._ai_interval = 1.0
        self._spawn_timer = 0.0
        self._spawn_interval = 2.0

    def create_nests_from_data(self, nests_data: list):
        for nd in nests_data:
            nest = BiterNest(nd['tx'], nd['ty'])
            self.nests.append(nest)

    def activate_siege(self, target_building):
        """Активировать режим осады (ракетная шахта запущена!)."""
        self.siege_mode = True
        self.siege_target = target_building
        self.siege_spawn_multiplier = 5.0

    def deactivate_siege(self):
        self.siege_mode = False
        self.siege_target = None
        self.siege_spawn_multiplier = 1.0

    def update(self, dt: float):
        """Главное обновление."""
        self._ai_timer += dt
        self._spawn_timer += dt

        # Обновляем кусак
        dead = []
        for biter in self.biters:
            biter.update(dt, self.grid)
            if not biter.alive:
                dead.append(biter)
                self.pollution.on_biter_killed()

        for b in dead:
            self.biters.remove(b)

        # Обновляем гнёзда и спавним кусак
        if self._spawn_timer >= self._spawn_interval:
            self._spawn_timer = 0.0
            self._do_spawning()

        # Обновляем цели ИИ
        if self._ai_timer >= self._ai_interval:
            self._ai_timer = 0.0
            self._update_ai_targets()

        # Обновляем гнёзда
        for nest in self.nests:
            if not nest.alive:
                continue
            pollution = self.grid.get_pollution_at(nest.tx, nest.ty)
            nest.update(dt, pollution, self.pollution.evolution)

        # Убираем мёртвые гнёзда
        self.nests = [n for n in self.nests if n.alive]

    def _do_spawning(self):
        """Спавн кусак из гнёзд."""
        if len(self.biters) >= self.max_biters:
            return

        evolution = self.pollution.evolution
        if self.siege_mode:
            evolution = 1.0  # Максимальная эволюция в осаде

        for nest in self.nests:
            if not nest.alive:
                continue
            if len(self.biters) >= self.max_biters:
                break

            pollution = self.grid.get_pollution_at(nest.tx, nest.ty)

            # В режиме осады спавним больше
            spawn_count = 1
            if self.siege_mode:
                spawn_count = int(3 * self.siege_spawn_multiplier)
                pollution = NEST_POLLUTION_THRESHOLD + 100  # Гарантированный спавн

            if nest.should_spawn(pollution):
                for _ in range(spawn_count):
                    if len(self.biters) >= self.max_biters:
                        break
                    biter = nest.spawn_biter(evolution)
                    self.biters.append(biter)

    def _update_ai_targets(self):
        """Обновить цели для кусак."""
        if self.siege_mode and self.siege_target:
            # Все идут к ракетной шахте
            tx = self.siege_target.tx * TILE_SIZE + TILE_SIZE * 2.5
            ty = self.siege_target.ty * TILE_SIZE + TILE_SIZE * 2.5
            for biter in self.biters:
                if biter.target is None or not getattr(biter.target, 'alive', True):
                    biter.set_target_pos(tx, ty)
                    biter.target = self.siege_target
            return

        # Обычный режим: идут к самому загрязнённому месту
        most_polluted = self.grid.get_most_polluted_chunk()
        if most_polluted is None:
            return

        target_wx = most_polluted.world_x + TILE_SIZE * CHUNK_SIZE // 2
        target_wy = most_polluted.world_y + TILE_SIZE * CHUNK_SIZE // 2

        # Находим ближайшее здание в том чанке
        target_building = None
        best_pollution = 0
        for building in most_polluted.buildings:
            if getattr(building, 'pollution_rate', 0) > best_pollution:
                best_pollution = building.pollution_rate
                target_building = building

        for biter in self.biters:
            if biter.target is not None and getattr(biter.target, 'alive', False):
                continue  # Уже имеет живую цель

            if target_building:
                biter.target = target_building
                bx, by = target_building.get_center_world()
                biter.target_x = bx
                biter.target_y = by
            else:
                biter.set_target_pos(target_wx, target_wy)

    def get_biters_in_range(self, x: float, y: float, radius: float) -> list:
        """Кусаки в радиусе (для турелей)."""
        r_sq = radius * radius
        result = []
        for biter in self.biters:
            if not biter.alive:
                continue
            if distance_sq(x, y, biter.x, biter.y) <= r_sq:
                result.append(biter)
        return result

    def render(self, surface, camera):
        """Отрисовка кусак и гнёзд."""
        # Гнёзда
        for nest in self.nests:
            nest.render(surface, camera)

        # Кусаки (с лимитом рендера)
        rendered = 0
        for biter in self.biters:
            if rendered >= self.max_biters_rendered:
                break
            if camera.is_visible(biter.x, biter.y, margin=30):
                biter.render(surface, camera)
                rendered += 1

    def get_all_enemies(self) -> list:
        """Все живые враги (для турелей и коллизий)."""
        enemies = [b for b in self.biters if b.alive]
        enemies.extend(n for n in self.nests if n.alive)
        return enemies

    def to_dict(self) -> dict:
        return {
            'nests': [n.to_dict() for n in self.nests],
            'biters': len(self.biters),  # Не сохраняем всех (пересозадутся)
            'siege': self.siege_mode,
        }

    def load_from_dict(self, data: dict):
        self.nests.clear()
        for nd in data.get('nests', []):
            nest = BiterNest(nd['tx'], nd['ty'])
            nest.health = nd.get('health', 500)
            nest.alive = nd.get('alive', True)
            nest.pollution_absorbed = nd.get('absorbed', 0)
            self.nests.append(nest)
        self.siege_mode = data.get('siege', False)


# Нужен импорт для _update_ai_targets
from config import CHUNK_SIZE