"""
world/trees.py — Деревья: поглощение загрязнения, болезнь, пожары, рубка.
Каждое дерево — отдельный объект с состоянием и визуалом.
"""
import math
import random
from collections import OrderedDict
import pygame
from config import (
    Colors, TILE_SIZE, TREE_POLLUTION_ABSORB,
    TREE_DEATH_THRESHOLD, TREE_FIRE_SPREAD_CHANCE, ItemType,
    TREE_MANUAL_STUMP_CHANCE, TREE_BURN_STUMP_CHANCE,
    TREE_BURN_STUMP_IGNITE_CHANCE,
    TREE_STUMP_NO_WOOD_CHANCE, TREE_STUMP_BURN_DURATION,
    TREE_ROOTS_DURATION,
)
from utils import distance_sq


# Bounded independently of the building/effects sprite cache. Tree sprites
# are exact rasterizations, not a simplified LOD; burning remains animated.
_TREE_SPRITE_LIMIT = 8192
_TREE_SPRITE_BYTES_LIMIT = 12 * 1024 * 1024
_tree_sprites = OrderedDict()
_tree_sprite_bytes = 0


def _tree_sprite(tree, radius):
    global _tree_sprite_bytes
    key = (tree, radius, tree.shape, tree._color_trunk, tree._color_crown,
           tree._color_crown_light, tree.light_var, tuple(tree.blobs))
    sprite = _tree_sprites.get(key)
    if sprite is not None:
        _tree_sprites.move_to_end(key)
        return sprite

    # Geometry extends beyond the nominal radius (especially pine tips).
    pad = radius * 3 + 8
    sprite = pygame.Surface((pad * 2, pad * 2), pygame.SRCALPHA)
    if tree.shape == tree.SHAPE_PINE:
        tree._draw_pine(sprite, pad, pad, radius)
    else:
        tree._draw_leafy(sprite, pad, pad, radius)
    size = sprite.get_pitch() * sprite.get_height()
    if size <= _TREE_SPRITE_BYTES_LIMIT:
        while _tree_sprites and (len(_tree_sprites) >= _TREE_SPRITE_LIMIT or
                                 _tree_sprite_bytes + size > _TREE_SPRITE_BYTES_LIMIT):
            _, old = _tree_sprites.popitem(last=False)
            _tree_sprite_bytes -= old.get_pitch() * old.get_height()
        _tree_sprites[key] = sprite
        _tree_sprite_bytes += size
    return sprite


class TreeState:
    """Состояния дерева."""
    HEALTHY = 0
    SICK = 1       # Начинает болеть от загрязнения
    DEAD = 2       # Высохло, почти не поглощает
    BURNING = 3    # Горит
    STUMP = 4      # Visible, mineable stump
    ROOTS = 5      # Temporary roots after a stump is destroyed


class Tree:
    """
    Объект дерева в мире.

    wx, wy       — мировые координаты (пиксели, центр кроны)
    radius       — радиус кроны (визуальный)
    state        — текущее состояние (TreeState.*)
    health       — здоровье (рубка/стрельба)
    pollution_absorbed — сколько загрязнения впитало (накопитель для болезни)
    burn_timer   — таймер горения
    """

    __slots__ = (
        'wx', 'wy', 'radius', 'state', 'health', 'max_health',
        'pollution_absorbed', 'burn_timer', 'burn_duration',
        'green_var', 'sway_offset', 'alive',
        'shape', 'seed', 'blobs', 'light_var',
        'stump_radius', 'stump_variant', 'stump_burning',
        'stump_burn_timer', 'stump_burn_duration',
        'roots_timer', 'roots_duration',
        '_color_trunk', '_color_crown', '_color_crown_light',
    )

    # Формы кроны: 0 — широколиственное, 1 — хвойное, 2 — куст, 3 — высокое овальное
    SHAPE_BROADLEAF = 0
    SHAPE_PINE = 1
    SHAPE_BUSH = 2
    SHAPE_TALL = 3

    def __init__(self, wx: float, wy: float, radius: int = 12,
                 green_var: int = 0, initial_stump: bool = False):
        self.wx = wx
        self.wy = wy
        self.radius = radius
        self.state = TreeState.HEALTHY
        self.health = 50.0
        self.max_health = 50.0
        self.pollution_absorbed = 0.0
        self.burn_timer = 0.0
        self.burn_duration = 4.0  # Секунд до полного сгорания
        self.green_var = green_var  # Variation of green shade
        self.alive = True

        # Stump/root state is independent from the crown radius. This keeps
        # collision and rendering in sync when a tree burns down.
        self.stump_radius = max(7, int(radius * 0.5))
        self.stump_variant = 0
        self.stump_burning = False
        self.stump_burn_timer = 0.0
        self.stump_burn_duration = TREE_STUMP_BURN_DURATION
        self.roots_timer = 0.0
        self.roots_duration = TREE_ROOTS_DURATION

        # Детерминированный «семя» вида: дерево всегда выглядит одинаково,
        # даже после сохранения/загрузки (seed зависит от позиции и радиуса).
        seed = (int(wx) * 73856093) ^ (int(wy) * 19349663) ^ (int(radius) * 83492791)
        seed &= 0x7FFFFFFF
        self.seed = seed
        rng = random.Random(seed)

        self.sway_offset = rng.uniform(0, math.pi * 2)  # Для покачивания/огня
        self.light_var = rng.randint(-14, 14)           # Лёгкая вариация яркости
        self.stump_variant = rng.randrange(3)

        # Форма дерева: хвойные и высокие — реже, кусты — иногда
        roll = rng.random()
        if roll < 0.45:
            self.shape = self.SHAPE_BROADLEAF
        elif roll < 0.70:
            self.shape = self.SHAPE_PINE
        elif roll < 0.85:
            self.shape = self.SHAPE_BUSH
        else:
            self.shape = self.SHAPE_TALL

        # Смещения сегментов кроны (в единицах радиуса), генерируются один раз
        self.blobs = self._make_blobs(rng)

        self._update_colors()
        if initial_stump:
            self.make_stump()

    def _make_blobs(self, rng: random.Random) -> list:
        """Сегменты кроны: (dx, dy, r_mult, shade) в единицах радиуса."""
        blobs = []
        if self.shape == self.SHAPE_BROADLEAF:
            count = rng.randint(4, 6)
            for _ in range(count):
                blobs.append((
                    rng.uniform(-0.45, 0.45),
                    rng.uniform(-0.55, 0.25),
                    rng.uniform(0.42, 0.62),
                    rng.randint(-14, 14),
                ))
        elif self.shape == self.SHAPE_PINE:
            # Три яруса хвои (пирамидкой)
            for i, (dy, rm) in enumerate(((-0.45, 0.42), (-0.10, 0.62), (0.25, 0.8))):
                blobs.append((
                    rng.uniform(-0.06, 0.06), dy, rm,
                    rng.randint(-10, 10) + i * 4,
                ))
        elif self.shape == self.SHAPE_BUSH:
            count = rng.randint(3, 5)
            for _ in range(count):
                blobs.append((
                    rng.uniform(-0.55, 0.55),
                    rng.uniform(-0.15, 0.35),
                    rng.uniform(0.38, 0.55),
                    rng.randint(-12, 12),
                ))
        else:  # SHAPE_TALL — вытянутая колонна
            count = rng.randint(3, 4)
            for i in range(count):
                t = i / max(1, count - 1)
                blobs.append((
                    rng.uniform(-0.16, 0.16),
                    -0.5 + t * 0.85,
                    0.36 + t * 0.12,
                    rng.randint(-10, 10),
                ))
        return blobs

    def _update_colors(self):
        """Пересчитать цвета на основе состояния."""
        if self.state == TreeState.HEALTHY:
            g = max(0, min(255, 120 + self.green_var))
            self._color_crown = (40, g, 50)
            self._color_crown_light = (55, min(255, g + 30), 65)
            self._color_trunk = Colors.TREE_TRUNK
        elif self.state == TreeState.SICK:
            # Желтеет
            progress = min(1.0, self.pollution_absorbed / TREE_DEATH_THRESHOLD)
            g = int(120 * (1 - progress) + 110 * progress)
            r = int(40 * (1 - progress) + 100 * progress)
            b = int(50 * (1 - progress) + 60 * progress)
            self._color_crown = (r, g, b)
            self._color_crown_light = (
                min(255, r + 15), min(255, g + 10), min(255, b + 10)
            )
            self._color_trunk = (
                int(80 * (1 - progress) + 70 * progress),
                int(55 * (1 - progress) + 55 * progress),
                int(30 * (1 - progress) + 40 * progress),
            )
        elif self.state == TreeState.DEAD:
            self._color_crown = Colors.TREE_DEAD
            self._color_crown_light = (100, 90, 75)
            self._color_trunk = (60, 50, 40)
        elif self.state == TreeState.BURNING:
            self._color_crown = Colors.FIRE
            self._color_crown_light = Colors.FIRE_TIP
            self._color_trunk = (50, 30, 10)
        elif self.state == TreeState.STUMP:
            # Brown bark with a deterministic per-tree variation.
            shade = (self.stump_variant - 1) * 8
            self._color_crown = (
                max(25, 72 + shade), max(18, 46 + shade), max(12, 24 + shade)
            )
            self._color_crown_light = (
                max(35, 116 + shade), max(25, 74 + shade), max(15, 35 + shade)
            )
            self._color_trunk = (
                max(20, 58 + shade), max(14, 36 + shade), max(10, 18 + shade)
            )
        elif self.state == TreeState.ROOTS:
            self._color_crown = (66, 42, 24)
            self._color_crown_light = (105, 68, 34)
            self._color_trunk = (45, 28, 18)


    def update(self, dt: float, grid, all_trees: list = None):
        """
        Обновление логики дерева каждый кадр.
        grid — ссылка на Grid для чтения загрязнения.
        all_trees — для распространения огня.
        """
        if not self.alive:
            return

        # Roots are a visual trace only: no collision, mining or fire.
        if self.state == TreeState.ROOTS:
            self.roots_timer -= dt
            if self.roots_timer <= 0:
                self.roots_timer = 0.0
                self.alive = False
            return

        # A stump remains visible and solid until it is destroyed.
        if self.state == TreeState.STUMP:
            if self.stump_burning:
                self.stump_burn_timer += dt
                tx = int(self.wx // TILE_SIZE)
                ty = int(self.wy // TILE_SIZE)
                grid.add_pollution(tx, ty, 3.0 * dt)
                if self.stump_burn_timer >= self.stump_burn_duration:
                    self._leave_roots()
            return

        # Получаем загрязнение на тайле дерева
        tx = int(self.wx // TILE_SIZE)
        ty = int(self.wy // TILE_SIZE)
        tile = grid.get_tile(tx, ty)
        if tile is None:
            return

        pollution = tile.pollution

        # ---- ГОРЕНИЕ ----
        if self.state == TreeState.BURNING:
            self.burn_timer += dt

            # Огонь создаёт загрязнение
            grid.add_pollution(tx, ty, 5.0 * dt)

            # Распространение огня на соседние деревья
            if all_trees and self.burn_timer > 0.5:
                spread_range_sq = (TILE_SIZE * 2.5) ** 2
                for other in all_trees:
                    if other is self or not other.alive:
                        continue
                    if other.state in (TreeState.BURNING, TreeState.STUMP,
                                        TreeState.ROOTS):
                        continue
                    d_sq = distance_sq(self.wx, self.wy, other.wx, other.wy)
                    if d_sq < spread_range_sq:
                        if random.random() < TREE_FIRE_SPREAD_CHANCE * dt:
                            other.ignite()

            # Most fires leave no stump; the configured chance leaves one.
            if self.burn_timer >= self.burn_duration:
                if random.random() < TREE_BURN_STUMP_CHANCE:
                    self.make_stump()
                    if random.random() < TREE_BURN_STUMP_IGNITE_CHANCE:
                        self.ignite_stump()
                else:
                    self.alive = False
                    self.state = TreeState.DEAD
            return

        # ---- ПОГЛОЩЕНИЕ ЗАГРЯЗНЕНИЯ ----
        if pollution > 0 and self.state in (TreeState.HEALTHY, TreeState.SICK):
            absorb_rate = TREE_POLLUTION_ABSORB
            if self.state == TreeState.DEAD:
                absorb_rate *= 0.2  # Мёртвые деревья плохо фильтруют
            elif self.state == TreeState.SICK:
                absorb_rate *= 0.5

            absorbed = min(pollution, absorb_rate * dt * 60)
            tile.pollution = max(0, tile.pollution - absorbed)
            self.pollution_absorbed += absorbed

        # ---- БОЛЕЗНЬ ОТ ЗАГРЯЗНЕНИЯ ----
        if self.state == TreeState.HEALTHY:
            if self.pollution_absorbed > TREE_DEATH_THRESHOLD * 0.3:
                self.state = TreeState.SICK
                self._update_colors()

        elif self.state == TreeState.SICK:
            if self.pollution_absorbed > TREE_DEATH_THRESHOLD:
                self.state = TreeState.DEAD
                self._update_colors()
            else:
                # Обновляем цвет по прогрессу болезни
                self._update_colors()

    def make_stump(self):
        """Convert the tree into a visible, mineable stump."""
        self.state = TreeState.STUMP
        self.alive = True
        self.burn_timer = 0.0
        self.stump_burning = False
        self.stump_burn_timer = 0.0
        self.stump_radius = max(7, int(self.radius * 0.5))
        self.health = max(10.0, self.stump_radius * 2.0)
        self.max_health = self.health
        self._update_colors()

    def ignite_stump(self):
        """Start the short burn phase of a stump."""
        if (self.state != TreeState.STUMP or not self.alive or
                self.stump_burning):
            return
        self.stump_burning = True
        self.stump_burn_timer = 0.0
        self._update_colors()

    def _leave_roots(self):
        """Replace a destroyed stump with fading, non-solid roots."""
        self.state = TreeState.ROOTS
        self.alive = True
        self.health = 0.0
        self.stump_burning = False
        self.stump_burn_timer = 0.0
        self.roots_duration = TREE_ROOTS_DURATION
        self.roots_timer = self.roots_duration
        self._update_colors()

    def is_collidable(self) -> bool:
        return self.alive and self.state != TreeState.ROOTS

    def is_mineable(self) -> bool:
        return self.alive and self.state != TreeState.ROOTS

    def get_collision_radius(self) -> float:
        """Return the collision radius of the currently visible object."""
        if self.state == TreeState.STUMP:
            return max(4.0, self.stump_radius * 0.72)
        if self.state == TreeState.ROOTS or not self.alive:
            return 0.0
        return max(4.0, self.radius * 0.4)

    def get_hit_radius(self) -> float:
        """Return the projectile hit radius of the visible object."""
        if not self.is_collidable():
            return 0.0
        if self.state == TreeState.STUMP:
            return max(5.0, self.stump_radius * 1.05 + 2.0)
        return max(5.0, self.radius * 0.85 + 2.0)

    def finish_manual_chop(self) -> int:
        """Complete one manual chop and return the wood amount."""
        if not self.is_mineable():
            return 0

        self.health = 0.0
        if self.state == TreeState.STUMP:
            # Exactly one wood or nothing, according to the 80/20 rule.
            wood = 0 if random.random() < TREE_STUMP_NO_WOOD_CHANCE else 1
            self._leave_roots()
            return wood

        wood = random.randint(1, max(1, self.radius // 5))
        if (self.state != TreeState.BURNING and
                random.random() < TREE_MANUAL_STUMP_CHANCE):
            self.make_stump()
        else:
            self.alive = False
            self.state = TreeState.DEAD
        return wood

    def ignite(self):
        """Ignite a tree or an already existing stump."""
        if not self.alive or self.state == TreeState.ROOTS:
            return
        if self.state == TreeState.STUMP:
            self.ignite_stump()
            return
        if self.state == TreeState.BURNING:
            return
        self.state = TreeState.BURNING
        self.burn_timer = 0.0
        self._update_colors()

    def take_damage(self, amount: float, manual: bool = False) -> float:
        """
        Apply damage and return the wood dropped by the object.
        """
        if not self.alive or self.state == TreeState.ROOTS:
            return 0.0

        self.health -= amount
        if self.health <= 0:
            self.health = 0
            if self.state == TreeState.STUMP:
                wood = (
                    0 if random.random() < TREE_STUMP_NO_WOOD_CHANCE
                    else 1
                )
                self._leave_roots()
                return wood

            # Projectiles and vehicles keep the old behavior: an ordinary
            # tree is removed directly, while a burning tree gives no wood.
            wood = 0.0 if self.state == TreeState.BURNING else 1.0
            if (manual and self.state != TreeState.BURNING and
                    random.random() < TREE_MANUAL_STUMP_CHANCE):
                self.make_stump()
            else:
                self.alive = False
                self.state = TreeState.DEAD
            return wood
        return 0.0

    def chop(self, dt: float, mining_speed: float = 1.0) -> float:
        """Apply one tick of manual chopping damage."""
        damage = mining_speed * dt * 20
        return self.take_damage(damage, manual=True)

    def get_absorb_rate(self) -> float:
        """Текущая скорость поглощения загрязнения."""
        if self.state == TreeState.HEALTHY:
            return TREE_POLLUTION_ABSORB
        elif self.state == TreeState.SICK:
            return TREE_POLLUTION_ABSORB * 0.5
        elif self.state == TreeState.DEAD:
            return TREE_POLLUTION_ABSORB * 0.2
        return 0.0

    def render(self, surface: pygame.Surface, camera):
        """Render a tree, a readable stump, or fading roots."""
        if not self.alive and self.state not in (TreeState.STUMP, TreeState.ROOTS):
            return
        if self.state == TreeState.ROOTS and self.roots_timer <= 0:
            return

        sx, sy = camera.world_to_screen(self.wx, self.wy)
        if self.state == TreeState.STUMP:
            visual_r = max(4, int(self.stump_radius * camera.zoom * 1.35))
        elif self.state == TreeState.ROOTS:
            visual_r = max(5, int(self.stump_radius * camera.zoom * 1.8))
        else:
            visual_r = max(2, int(self.radius * camera.zoom))

        if (sx + visual_r < 0 or sx - visual_r > surface.get_width() or
                sy + visual_r < 0 or sy - visual_r > surface.get_height()):
            return

        isx, isy = int(sx), int(sy)
        if self.state == TreeState.ROOTS:
            self._draw_roots(surface, isx, isy, visual_r)
            return
        if self.state == TreeState.STUMP:
            self._draw_stump(surface, isx, isy,
                             max(3, int(self.stump_radius * camera.zoom)))
            if self.stump_burning:
                self._draw_fire(surface, isx, isy,
                                max(4, int(self.stump_radius * camera.zoom)))
            return

        if camera.zoom <= 0.5:
            sprite = _tree_sprite(self, visual_r)
            pad = visual_r * 3 + 8
            surface.blit(sprite, (isx - pad, isy - pad))
        elif self.shape == self.SHAPE_PINE:
            self._draw_pine(surface, isx, isy, visual_r)
        else:
            self._draw_leafy(surface, isx, isy, visual_r)

        if self.state == TreeState.BURNING:
            self._draw_fire(surface, isx, isy, visual_r)

    def _draw_stump(self, surface, isx, isy, stump_r):
        """Draw bark, a light cut surface, rings and deterministic details."""
        side_r = max(3, int(stump_r * 0.88))
        top_y = isy - max(1, int(stump_r * 0.25))
        shadow = self._shade(self._color_trunk, -12)
        pygame.draw.ellipse(
            surface, (18, 14, 10),
            (isx - side_r - 1, isy - stump_r // 2 + 2,
             side_r * 2 + 2, max(3, stump_r + 3))
        )
        pygame.draw.ellipse(
            surface, shadow,
            (isx - side_r, isy - stump_r // 2,
             side_r * 2, max(3, stump_r + 2))
        )
        pygame.draw.rect(
            surface, self._color_crown,
            (isx - side_r, top_y, side_r * 2, max(2, stump_r // 2))
        )

        cut = (
            max(70, min(220, 156 + self.light_var)),
            max(48, min(180, 102 + self.light_var // 2)),
            max(24, min(110, 48 + self.light_var // 3)),
        )
        cut_rect = (isx - side_r, top_y - max(1, stump_r // 5),
                    side_r * 2, max(3, int(stump_r * 0.62)))
        pygame.draw.ellipse(surface, cut, cut_rect)
        pygame.draw.ellipse(
            surface, self._color_trunk, cut_rect, max(1, stump_r // 8)
        )

        if stump_r >= 4:
            inner = max(2, int(stump_r * 0.48))
            ring = self._shade(self._color_trunk, 18)
            ring_rect = (isx - inner, top_y - max(1, stump_r // 10),
                         inner * 2, max(2, int(inner * 0.72)))
            pygame.draw.ellipse(surface, ring, ring_rect, 1)
            if self.stump_variant == 0:
                pygame.draw.line(surface, self._color_trunk,
                                 (isx - inner // 2, top_y),
                                 (isx + inner // 3, top_y + inner // 2), 1)
            elif self.stump_variant == 1:
                pygame.draw.line(surface, self._color_trunk,
                                 (isx, top_y - 1),
                                 (isx - inner // 2, top_y + inner), 1)
                pygame.draw.line(surface, self._color_trunk,
                                 (isx + inner // 3, top_y + 1),
                                 (isx + inner, top_y + inner // 2), 1)
            else:
                pygame.draw.circle(surface, (32, 22, 15),
                                   (isx + inner // 3, top_y + inner // 3),
                                   max(1, inner // 4))

        root_color = self._shade(self._color_trunk, -5)
        pygame.draw.line(surface, root_color,
                         (isx - side_r // 2, isy + stump_r // 3),
                         (isx - side_r - max(1, stump_r // 4),
                          isy + stump_r // 2), 1)
        pygame.draw.line(surface, root_color,
                         (isx + side_r // 3, isy + stump_r // 3),
                         (isx + side_r + max(1, stump_r // 4),
                          isy + stump_r // 2), 1)

    def _draw_roots(self, surface, isx, isy, visual_r):
        """Draw thin, irregular roots with tapered-looking highlights."""
        fade = max(0.0, min(1.0, self.roots_timer / self.roots_duration))
        if fade <= 0:
            return

        # Keep the geometry deterministic: roots do not jump while their
        # alpha fades, but every stump gets its own directions and branches.
        rng = random.Random(
            (self.seed ^ 0x4F1BBCDC ^ (self.stump_variant * 7919))
            & 0xFFFFFFFF
        )
        size = max(int(visual_r * 1.55) + 10, 16)
        roots = pygame.Surface((size * 2, size * 2), pygame.SRCALPHA)
        cx = cy = size
        alpha = int(205 * fade)
        dark_color = (*self._color_trunk, int(alpha * 0.82))
        light_color = (*self._color_crown_light, int(alpha * 0.78))
        main_width = max(1, int(round(visual_r * 0.085)))
        highlight_width = max(1, int(round(visual_r * 0.04)))
        branch_width = max(1, int(round(visual_r * 0.045)))
        root_count = 5 + self.stump_variant

        for index in range(root_count):
            base_angle = self.sway_offset + index * (math.pi * 2 / root_count)
            angle = base_angle + rng.uniform(-0.20, 0.20)
            length = visual_r * rng.uniform(0.80, 1.34)
            bend = rng.uniform(-0.30, 0.30)
            start = (
                cx + int(math.cos(angle) * visual_r * 0.06),
                cy + int(math.sin(angle) * visual_r * 0.06),
            )
            mid_angle = angle + bend
            mid = (
                cx + int(math.cos(mid_angle) * length * rng.uniform(0.42, 0.58)),
                cy + int(math.sin(mid_angle) * length * rng.uniform(0.42, 0.58)),
            )
            end = (
                cx + int(math.cos(mid_angle + bend * 0.35) * length),
                cy + int(math.sin(mid_angle + bend * 0.35) * length),
            )
            points = [start, mid, end]
            pygame.draw.lines(roots, dark_color, False, points, main_width)
            pygame.draw.lines(roots, light_color, False, [mid, end],
                              highlight_width)

            # Short side roots make the silhouette organic instead of a
            # regular five-point star.
            if rng.random() < 0.82:
                branch_angle = mid_angle + rng.choice((-1, 1)) * rng.uniform(0.45, 0.85)
                branch_start = (
                    int(mid[0] * 0.55 + end[0] * 0.45),
                    int(mid[1] * 0.55 + end[1] * 0.45),
                )
                branch_length = length * rng.uniform(0.18, 0.34)
                branch_mid = (
                    branch_start[0] + int(math.cos(branch_angle) * branch_length * 0.45),
                    branch_start[1] + int(math.sin(branch_angle) * branch_length * 0.45),
                )
                branch_end = (
                    branch_start[0] + int(math.cos(branch_angle) * branch_length),
                    branch_start[1] + int(math.sin(branch_angle) * branch_length),
                )
                pygame.draw.lines(
                    roots, dark_color, False,
                    [branch_start, branch_mid, branch_end], branch_width
                )

        # Root crown/soil plate, kept small so it does not become a blob.
        plate_r = max(2, int(visual_r * 0.22))
        pygame.draw.ellipse(
            roots, (*self._color_trunk, int(alpha * 0.68)),
            (cx - plate_r, cy - max(1, plate_r // 2),
             plate_r * 2, max(2, plate_r)),
        )
        surface.blit(roots, (isx - size, isy - size))

    @staticmethod
    def _shade(color, delta):
        """Сдвинуть яркость цвета."""
        return (
            max(0, min(255, color[0] + delta)),
            max(0, min(255, color[1] + delta)),
            max(0, min(255, color[2] + delta)),
        )

    def _draw_trunk(self, surface, isx, isy, scaled_r, tall=False):
        """Ствол с лёгким сужением кверху."""
        trunk_h = max(3, int(scaled_r * (0.9 if tall else 0.65)))
        top_w = max(1, int(scaled_r * 0.16))
        bot_w = max(2, int(scaled_r * 0.3))
        base_y = isy + int(scaled_r * 0.5)
        top_y = base_y - trunk_h
        pts = [
            (isx - bot_w // 2, base_y),
            (isx + bot_w // 2, base_y),
            (isx + top_w // 2, top_y),
            (isx - top_w // 2, top_y),
        ]
        pygame.draw.polygon(surface, self._color_trunk, pts)
        # Светлая грань ствола
        edge = self._shade(self._color_trunk, 20)
        pygame.draw.line(surface, edge,
                         (isx - top_w // 2, top_y),
                         (isx - bot_w // 2, base_y), 1)

    def _draw_leafy(self, surface, isx, isy, scaled_r):
        """Широколиственное дерево / куст / высокое — крона из сегментов."""
        tall = self.shape == self.SHAPE_TALL
        bush = self.shape == self.SHAPE_BUSH
        self._draw_trunk(surface, isx, isy, scaled_r, tall=tall)

        crown_y = isy - int(scaled_r * (0.5 if tall else 0.05 if bush else 0.22))
        base = self._color_crown
        light = self._color_crown_light

        # Тень под кроной (объём)
        shadow = self._shade(base, -28)
        pygame.draw.circle(surface, shadow,
                           (isx + int(scaled_r * 0.12),
                            crown_y + int(scaled_r * 0.2)),
                           max(2, int(scaled_r * 0.72)))

        # Сегменты кроны
        for dx, dy, rm, shade in self.blobs:
            bx = isx + int(dx * scaled_r)
            by = crown_y + int(dy * scaled_r)
            br = max(2, int(rm * scaled_r))
            pygame.draw.circle(
                surface, self._shade(base, shade + self.light_var),
                (bx, by), br)

        # Световые пятна (верх-лево)
        for dx, dy, rm, shade in self.blobs[:2]:
            bx = isx + int((dx - 0.12) * scaled_r)
            by = crown_y + int((dy - 0.16) * scaled_r)
            br = max(1, int(rm * scaled_r * 0.45))
            pygame.draw.circle(surface, self._shade(light, shade),
                               (bx, by), br)

    def _draw_pine(self, surface, isx, isy, scaled_r):
        """Хвойное дерево — ярусная пирамида."""
        self._draw_trunk(surface, isx, isy, scaled_r)
        base = self._color_crown
        light = self._color_crown_light

        for dx, dy, rm, shade in self.blobs:
            cx = isx + int(dx * scaled_r)
            cy = isy + int(dy * scaled_r)
            half_w = max(2, int(rm * scaled_r))
            layer_h = max(3, int(scaled_r * 0.8))
            apex = (cx, cy - layer_h)
            left = (cx - half_w, cy + int(layer_h * 0.3))
            right = (cx + half_w, cy + int(layer_h * 0.3))
            pygame.draw.polygon(
                surface, self._shade(base, shade + self.light_var),
                [apex, left, right])
            # Светлая кромка слева
            pygame.draw.line(surface, self._shade(light, shade),
                             apex, left, 1)

    def _draw_fire(self, surface, sx, sy, scaled_r):
        """Рисуем анимированные языки пламени."""
        import time
        t = time.time() * 5 + self.sway_offset

        for i in range(4):
            angle = t + i * 1.57
            fx = int(sx + math.cos(angle) * scaled_r * 0.5)
            fy = int(sy - scaled_r // 2 + math.sin(angle * 1.3) * scaled_r * 0.4)
            fire_r = max(2, int(scaled_r * 0.4 + math.sin(angle * 2) * 2))

            # Ядро огня
            pygame.draw.circle(surface, Colors.FIRE, (fx, fy), fire_r)
            # Кончик
            tip_r = max(1, fire_r // 2)
            pygame.draw.circle(surface, Colors.FIRE_TIP,
                               (fx, fy - fire_r // 2), tip_r)

    def to_dict(self) -> dict:
        return {
            'wx': round(self.wx, 1),
            'wy': round(self.wy, 1),
            'radius': self.radius,
            'state': self.state,
            'health': round(self.health, 1),
            'max_health': round(self.max_health, 1),
            'pollution': round(self.pollution_absorbed, 1),
            'green_var': self.green_var,
            'alive': self.alive,
            'burn_timer': round(self.burn_timer, 3),
            'burn_duration': round(self.burn_duration, 3),
            'stump_radius': self.stump_radius,
            'stump_variant': self.stump_variant,
            'stump_burning': self.stump_burning,
            'stump_burn_timer': round(self.stump_burn_timer, 3),
            'stump_burn_duration': round(self.stump_burn_duration, 3),
            'roots_timer': round(self.roots_timer, 3),
            'roots_duration': round(self.roots_duration, 3),
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'Tree':
        # Every new field has a safe default so older saves remain loadable.
        # Битые значения (строки, NaN, состояние вне 0..5) заменяются
        # дефолтами: иначе дерево падало ещё в конструкторе или навсегда
        # замирало в несуществующем состоянии.
        if not isinstance(data, dict):
            data = {}
        from utils import safe_float, safe_int
        radius = max(1, safe_int(data.get('radius', 12), 12))
        t = cls(safe_float(data.get('wx', 0), 0.0),
                safe_float(data.get('wy', 0), 0.0),
                radius, safe_int(data.get('green_var', 0), 0))
        state = safe_int(data.get('state', TreeState.HEALTHY),
                         TreeState.HEALTHY)
        t.state = state if TreeState.HEALTHY <= state <= TreeState.ROOTS \
            else TreeState.HEALTHY
        t.health = safe_float(data.get('health', 50.0), 50.0)
        t.max_health = safe_float(data.get('max_health', t.health), t.health)
        if t.max_health <= 0:
            t.max_health = 50.0
        t.health = max(0.0, min(t.max_health, t.health))
        t.pollution_absorbed = max(
            0.0, safe_float(data.get('pollution', 0.0), 0.0))
        t.alive = bool(data.get('alive', True))
        t.burn_timer = max(0.0, safe_float(data.get('burn_timer', 0.0), 0.0))
        t.burn_duration = max(
            0.0, safe_float(data.get('burn_duration', t.burn_duration),
                            t.burn_duration))
        t.stump_radius = max(1, safe_int(
            data.get('stump_radius', max(7, int(t.radius * 0.5))),
            max(7, int(t.radius * 0.5))))
        t.stump_variant = safe_int(data.get('stump_variant', t.stump_variant),
                                   t.stump_variant)
        t.stump_burning = bool(data.get('stump_burning', False))
        t.stump_burn_timer = max(
            0.0, safe_float(data.get('stump_burn_timer', 0.0), 0.0))
        t.stump_burn_duration = max(0.0, safe_float(data.get(
            'stump_burn_duration', TREE_STUMP_BURN_DURATION),
            TREE_STUMP_BURN_DURATION))
        t.roots_duration = max(0.0, safe_float(
            data.get('roots_duration', TREE_ROOTS_DURATION),
            TREE_ROOTS_DURATION))
        t.roots_timer = max(
            0.0, safe_float(data.get('roots_timer', 0.0), 0.0))
        t._update_colors()
        return t


class TreeManager:
    """
    Менеджер всех деревьев в мире.
    Оптимизирован: обновляются только деревья в активных чанках.
    """

    def __init__(self, grid):
        self.grid = grid
        self.trees: list = []  # Все деревья
        self._chunk_trees: dict = {}  # (cx, cy) -> [Tree, ...]
        # Корни пней — единственные деревья, которые нужно тикать вне
        # активных чанков. Индекс не даёт обходить весь мир каждый кадр.
        self._roots: set = set()

    def create_trees_from_data(self, trees_data: list):
        """Create trees from generated or legacy world data.

        Свежесозданные деревья заведомо уникальны, поэтому регистрируем их
        без проверки ``tree in self.trees``: на 13 тысячах деревьев эта
        проверка давала квадратичный рост и заметную задержку загрузки.
        """
        for td in trees_data:
            tree = Tree(
                td['wx'], td['wy'], td['radius'],
                td.get('green_var', 0),
                initial_stump=td.get('initial_stump', False),
            )
            self._register_tree(tree)

    def add_tree(self, tree: Tree):
        """Add a tree to the manager and grid indexes."""
        if tree in self.trees:
            return
        self._register_tree(tree)

    def _register_tree(self, tree: Tree):
        """Fast path: append the tree to every index without deduplication."""
        self.trees.append(tree)
        cx = int(tree.wx // (16 * TILE_SIZE))
        cy = int(tree.wy // (16 * TILE_SIZE))
        key = (cx, cy)
        if key not in self._chunk_trees:
            self._chunk_trees[key] = []
        self._chunk_trees[key].append(tree)
        if tree.state == TreeState.ROOTS:
            self._roots.add(tree)
        self.grid.add_tree(tree)

    def remove_tree(self, tree: Tree):
        """Remove a tree from all manager/grid indexes."""
        if tree in self.trees:
            self.trees.remove(tree)
        self._roots.discard(tree)
        cx = int(tree.wx // (16 * TILE_SIZE))
        cy = int(tree.wy // (16 * TILE_SIZE))
        key = (cx, cy)
        if key in self._chunk_trees and tree in self._chunk_trees[key]:
            self._chunk_trees[key].remove(tree)
        self.grid.remove_tree(tree)

    def _nearby_trees(self, tree: Tree) -> list:
        """Деревья из 3x3 чанков вокруг дерева (радиус огня << размера чанка)."""
        cx = int(tree.wx // (16 * TILE_SIZE))
        cy = int(tree.wy // (16 * TILE_SIZE))
        nearby = []
        for dcx in (-1, 0, 1):
            for dcy in (-1, 0, 1):
                nearby.extend(self._chunk_trees.get((cx + dcx, cy + dcy), ()))
        return nearby

    def update(self, dt: float, active_chunks: list):
        """Update trees in active chunks."""
        active_keys = {(chunk.cx, chunk.cy) for chunk in active_chunks}
        dead_trees = []
        for key in active_keys:
            chunk_trees = self._chunk_trees.get(key, [])
            for tree in chunk_trees[:]:
                if not tree.alive:
                    dead_trees.append(tree)
                    continue
                # Огонь ищет цели только рядом, поэтому не сканируем весь мир.
                burning = tree.state == TreeState.BURNING
                tree.update(dt, self.grid,
                            self._nearby_trees(tree) if burning else None)
                if tree.state == TreeState.ROOTS and tree.alive:
                    self._roots.add(tree)
                if not tree.alive:
                    dead_trees.append(tree)

        # Roots are short-lived visual traces. Advance them even when their
        # chunk is outside the active simulation radius, so "30 seconds"
        # remains a real world-time duration rather than a screen-time one.
        # Only the root index is walked here, not every tree in the world.
        for tree in list(self._roots):
            if not tree.alive:
                dead_trees.append(tree)
                continue
            key = (int(tree.wx // (16 * TILE_SIZE)),
                   int(tree.wy // (16 * TILE_SIZE)))
            if key not in active_keys:
                tree.update(dt, self.grid, None)
                if not tree.alive:
                    dead_trees.append(tree)

        for tree in dead_trees:
            self.remove_tree(tree)

    def render(self, surface: pygame.Surface, camera):
        """Render visible trees and their temporary remains."""
        min_cx, min_cy, max_cx, max_cy = camera.get_visible_chunk_range()
        for cy in range(min_cy, max_cy):
            for cx in range(min_cx, max_cx):
                for tree in self._chunk_trees.get((cx, cy), []):
                    tree.render(surface, camera)

    def get_tree_at(self, wx: float, wy: float, radius: float = 16) -> Tree:
        """Find a nearby mineable tree/stump, never roots."""
        r_sq = radius * radius
        best = None
        best_dist = float('inf')
        cx = int(wx // (16 * TILE_SIZE))
        cy = int(wy // (16 * TILE_SIZE))
        span = int(radius // (16 * TILE_SIZE)) + 1
        for dcx in range(-span, span + 1):
            for dcy in range(-span, span + 1):
                for tree in self._chunk_trees.get((cx + dcx, cy + dcy), []):
                    if not tree.is_mineable():
                        continue
                    d = distance_sq(wx, wy, tree.wx, tree.wy)
                    if d < r_sq and d < best_dist:
                        best = tree
                        best_dist = d
        return best

    def get_tree_hit(self, wx: float, wy: float) -> Tree:
        """Find the visible tree/stump hit by a projectile."""
        best = None
        best_dist = float('inf')
        cx = int(wx // (16 * TILE_SIZE))
        cy = int(wy // (16 * TILE_SIZE))
        for dcx in range(-1, 2):
            for dcy in range(-1, 2):
                for tree in self._chunk_trees.get((cx + dcx, cy + dcy), []):
                    hit_r = tree.get_hit_radius()
                    if hit_r <= 0:
                        continue
                    d = distance_sq(wx, wy, tree.wx, tree.wy)
                    if d < hit_r * hit_r and d < best_dist:
                        best = tree
                        best_dist = d
        return best

    def get_trees_in_radius(self, wx: float, wy: float,
                            radius: float) -> list:
        """Return solid trees/stumps in a radius, excluding roots."""
        r_sq = radius * radius
        result = []
        cx = int(wx // (16 * TILE_SIZE))
        cy = int(wy // (16 * TILE_SIZE))
        for dcx in range(-1, 2):
            for dcy in range(-1, 2):
                for tree in self._chunk_trees.get((cx + dcx, cy + dcy), []):
                    if not tree.is_collidable():
                        continue
                    if distance_sq(wx, wy, tree.wx, tree.wy) <= r_sq:
                        result.append(tree)
        return result

    def to_dict(self) -> list:
        return [t.to_dict() for t in self.trees
                if t.alive or t.state == TreeState.STUMP]

    def load_from_dict(self, data: list):
        # A manager can be reused; clear stale grid indexes first.
        for tree in self.trees[:]:
            self.grid.remove_tree(tree)
        self.trees.clear()
        self._chunk_trees.clear()
        self._roots.clear()
        if not isinstance(data, (list, tuple)):
            return
        for td in data:
            if not isinstance(td, dict):
                continue
            tree = Tree.from_dict(td)
            if tree.alive:
                self.add_tree(tree)
