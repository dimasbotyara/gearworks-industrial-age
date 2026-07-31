"""
world/trees.py — Деревья: поглощение загрязнения, болезнь, пожары, рубка.
Каждое дерево — отдельный объект с состоянием и визуалом.
"""
import math
import random
import pygame
from config import (
    Colors, TILE_SIZE, TREE_POLLUTION_ABSORB,
    TREE_DEATH_THRESHOLD, TREE_FIRE_SPREAD_CHANCE, ItemType
)
from utils import distance_sq


class TreeState:
    """Состояния дерева."""
    HEALTHY = 0
    SICK = 1       # Начинает болеть от загрязнения
    DEAD = 2       # Высохло, почти не поглощает
    BURNING = 3    # Горит
    STUMP = 4      # Обугленный пенёк (не исчезает, но бесполезен)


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
        '_color_trunk', '_color_crown', '_color_crown_light',
    )

    def __init__(self, wx: float, wy: float, radius: int = 12,
                 green_var: int = 0):
        self.wx = wx
        self.wy = wy
        self.radius = radius
        self.state = TreeState.HEALTHY
        self.health = 50.0
        self.max_health = 50.0
        self.pollution_absorbed = 0.0
        self.burn_timer = 0.0
        self.burn_duration = 4.0  # Секунд до полного сгорания
        self.green_var = green_var  # Вариация зелёного оттенка
        self.sway_offset = random.uniform(0, math.pi * 2)  # Для покачивания
        self.alive = True

        self._update_colors()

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
            self._color_crown = (50, 40, 30)
            self._color_crown_light = (60, 50, 40)
            self._color_trunk = (40, 30, 20)

    def update(self, dt: float, grid, all_trees: list = None):
        """
        Обновление логики дерева каждый кадр.
        grid — ссылка на Grid для чтения загрязнения.
        all_trees — для распространения огня.
        """
        if not self.alive:
            return

        if self.state == TreeState.STUMP:
            return  # Пень ничего не делает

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
                    if other.state in (TreeState.BURNING, TreeState.STUMP):
                        continue
                    d_sq = distance_sq(self.wx, self.wy, other.wx, other.wy)
                    if d_sq < spread_range_sq:
                        if random.random() < TREE_FIRE_SPREAD_CHANCE * dt:
                            other.ignite()

            # Сгорело
            if self.burn_timer >= self.burn_duration:
                self.state = TreeState.STUMP
                self.radius = max(3, self.radius // 3)
                self._update_colors()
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

    def ignite(self):
        """Поджечь дерево."""
        if self.state in (TreeState.BURNING, TreeState.STUMP):
            return
        self.state = TreeState.BURNING
        self.burn_timer = 0.0
        self._update_colors()

    def take_damage(self, amount: float) -> float:
        """
        Нанести урон дереву (рубка, стрельба, взрыв).
        Возвращает количество дерева (Wood), которое выпало.
        """
        if not self.alive or self.state == TreeState.STUMP:
            return 0.0

        self.health -= amount
        if self.health <= 0:
            self.health = 0
            wood = 1.0  # Количество древесины
            if self.state == TreeState.BURNING:
                wood = 0.0  # Горящее дерево не даёт древесину
            self.alive = False
            return wood
        return 0.0

    def chop(self, dt: float, mining_speed: float = 1.0) -> float:
        """
        Рубить дерево (зажатие клавиши рядом).
        Возвращает количество добытой древесины (может быть дробным).
        """
        damage = mining_speed * dt * 20  # 20 урона в секунду
        return self.take_damage(damage)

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
        """Отрисовка дерева."""
        if not self.alive and self.state != TreeState.STUMP:
            return

        sx, sy = camera.world_to_screen(self.wx, self.wy)
        scaled_r = max(2, int(self.radius * camera.zoom))

        # Проверяем видимость
        if (sx + scaled_r < 0 or sx - scaled_r > surface.get_width() or
                sy + scaled_r < 0 or sy - scaled_r > surface.get_height()):
            return

        isx, isy = int(sx), int(sy)

        if self.state == TreeState.STUMP:
            # Пенёк — маленький тёмный круг
            stump_r = max(2, scaled_r)
            pygame.draw.circle(surface, self._color_trunk,
                               (isx, isy), stump_r)
            pygame.draw.circle(surface, self._color_crown,
                               (isx, isy), max(1, stump_r - 1))
            return

        # Ствол
        trunk_h = max(2, int(scaled_r * 0.6))
        trunk_w = max(1, int(scaled_r * 0.25))
        pygame.draw.rect(surface, self._color_trunk,
                         (isx - trunk_w // 2, isy, trunk_w, trunk_h))

        # Крона (несколько кругов для объёма)
        pygame.draw.circle(surface, self._color_crown,
                           (isx, isy - scaled_r // 4), scaled_r)

        # Световое пятно (верхняя часть кроны)
        highlight_r = max(1, scaled_r * 2 // 3)
        pygame.draw.circle(surface, self._color_crown_light,
                           (isx - scaled_r // 4, isy - scaled_r // 2),
                           highlight_r)

        # Огонь — дополнительные "языки пламени"
        if self.state == TreeState.BURNING:
            self._draw_fire(surface, isx, isy, scaled_r)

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
            'pollution': round(self.pollution_absorbed, 1),
            'green_var': self.green_var,
            'alive': self.alive,
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'Tree':
        t = cls(data['wx'], data['wy'], data.get('radius', 12),
                data.get('green_var', 0))
        t.state = data.get('state', TreeState.HEALTHY)
        t.health = data.get('health', 50.0)
        t.pollution_absorbed = data.get('pollution', 0.0)
        t.alive = data.get('alive', True)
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

    def create_trees_from_data(self, trees_data: list):
        """Создать деревья из данных генератора."""
        for td in trees_data:
            tree = Tree(td['wx'], td['wy'], td['radius'],
                        td.get('green_var', 0))
            self.add_tree(tree)

    def add_tree(self, tree: Tree):
        """Добавить дерево."""
        self.trees.append(tree)
        cx = int(tree.wx // (16 * TILE_SIZE))
        cy = int(tree.wy // (16 * TILE_SIZE))
        key = (cx, cy)
        if key not in self._chunk_trees:
            self._chunk_trees[key] = []
        self._chunk_trees[key].append(tree)
        self.grid.add_tree(tree)

    def remove_tree(self, tree: Tree):
        """Удалить дерево из менеджера."""
        if tree in self.trees:
            self.trees.remove(tree)
        cx = int(tree.wx // (16 * TILE_SIZE))
        cy = int(tree.wy // (16 * TILE_SIZE))
        key = (cx, cy)
        if key in self._chunk_trees and tree in self._chunk_trees[key]:
            self._chunk_trees[key].remove(tree)
        self.grid.remove_tree(tree)

    def update(self, dt: float, active_chunks: list):
        """
        Обновить деревья в активных чанках.
        """
        active_keys = set()
        for chunk in active_chunks:
            active_keys.add((chunk.cx, chunk.cy))

        dead_trees = []
        for key in active_keys:
            chunk_trees = self._chunk_trees.get(key, [])
            for tree in chunk_trees:
                if not tree.alive and tree.state != TreeState.STUMP:
                    dead_trees.append(tree)
                    continue
                tree.update(dt, self.grid, chunk_trees)

        for tree in dead_trees:
            self.remove_tree(tree)

    def render(self, surface: pygame.Surface, camera):
        """Отрисовка видимых деревьев."""
        min_cx, min_cy, max_cx, max_cy = camera.get_visible_chunk_range()

        for cy in range(min_cy, max_cy):
            for cx in range(min_cx, max_cx):
                for tree in self._chunk_trees.get((cx, cy), []):
                    tree.render(surface, camera)

    def get_tree_at(self, wx: float, wy: float, radius: float = 16) -> Tree:
        """Найти ближайшее дерево к мировой точке."""
        r_sq = radius * radius
        best = None
        best_dist = float('inf')
        for tree in self.trees:
            if not tree.alive:
                continue
            d = distance_sq(wx, wy, tree.wx, tree.wy)
            if d < r_sq and d < best_dist:
                best = tree
                best_dist = d
        return best

    def get_trees_in_radius(self, wx: float, wy: float,
                            radius: float) -> list:
        """Все деревья в радиусе."""
        r_sq = radius * radius
        result = []
        cx = int(wx // (16 * TILE_SIZE))
        cy = int(wy // (16 * TILE_SIZE))
        # Проверяем соседние чанки
        for dcx in range(-1, 2):
            for dcy in range(-1, 2):
                for tree in self._chunk_trees.get(
                        (cx + dcx, cy + dcy), []):
                    if not tree.alive:
                        continue
                    if distance_sq(wx, wy, tree.wx, tree.wy) <= r_sq:
                        result.append(tree)
        return result

    def to_dict(self) -> list:
        return [t.to_dict() for t in self.trees
                if t.alive or t.state == TreeState.STUMP]

    def load_from_dict(self, data: list):
        self.trees.clear()
        self._chunk_trees.clear()
        for td in data:
            tree = Tree.from_dict(td)
            self.add_tree(tree)