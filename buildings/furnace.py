"""
buildings/furnace.py — Печи: каменная (2x2, на угле) и электрическая (3x3).
Переплавляют руду в пластины.
"""
import math
import pygame
from config import (
    Colors, Direction, ItemType, TILE_SIZE, MAX_STACK_SIZE,
    FURNACE_STONE_SPEED, FURNACE_ELECTRIC_SPEED, FURNACE_ELECTRIC_POWER
)
from buildings.building_base import Building


# Рецепты печи: вход -> выход
FURNACE_RECIPES = {
    ItemType.IRON_ORE: ItemType.IRON_PLATE,
    ItemType.COPPER_ORE: ItemType.COPPER_PLATE,
    ItemType.IRON_PLATE: ItemType.STEEL_PLATE,  # 5 пластин -> 1 сталь (упрощённо)
}

FURNACE_INPUT_COUNTS = {
    ItemType.IRON_ORE: 1,
    ItemType.COPPER_ORE: 1,
    ItemType.IRON_PLATE: 5,
}


def _next_smelt_input(input_buffer):
    """Первый вид сырья, которого уже хватает на плавку (или None).

    Неполная порция в начале очереди (например, 1 из 5 железных пластин
    на сталь) не должна блокировать руду, лежащую за ней.
    """
    for item_type in dict.fromkeys(input_buffer):
        if (item_type in FURNACE_RECIPES and input_buffer.count(item_type)
                >= FURNACE_INPUT_COUNTS.get(item_type, 1)):
            return item_type
    return None


class FurnaceStone(Building):
    """
    Каменная печь 2x2. Потребляет уголь как топливо.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.FURNACE_STONE, tx, ty, rotation)
        self.max_health = 200.0
        self.health = 200.0
        self.smelt_time = FURNACE_STONE_SPEED
        self.pollution_rate = 3.0

        # Буферы
        self.input_buffer = []      # Руда
        self.input_max = MAX_STACK_SIZE
        self.output_buffer = []     # Готовые пластины
        self.output_max = MAX_STACK_SIZE
        self.fuel = 0.0             # Остаток горящего топлива
        self.fuel_max = MAX_STACK_SIZE
        self.fuel_buffer = []        # Топливо, ожидающее подходящей плавки
        self.burning_fuel_type = None
        self.fuel_burn_rate = 0.15  # Единиц топлива в секунду

        # Плавка
        self.smelt_progress = 0.0
        self.current_recipe = None   # (input_type, output_type)

        # Визуальное пламя
        self._flame_timer = 0.0

    def accept_input(self, item_type: str) -> bool:
        """Accept ore or a coal/wood fuel item into its input buffer."""
        if item_type in (ItemType.COAL, ItemType.WOOD):
            if len(self.fuel_buffer) < self.fuel_max:
                self.fuel_buffer.append(item_type)
                return True
            return False

        if item_type in FURNACE_RECIPES:
            if len(self.input_buffer) < self.input_max:
                self.input_buffer.append(item_type)
                return True
        return False

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""
        self._flame_timer += dt

        # Nothing burns until a complete smelting target is available. This
        # leaves both queued fuel and the current burn reserve untouched.
        if self.current_recipe is None:
            if not self.input_buffer:
                self.is_working = False
                self.warning = "Нет руды"
                return

            input_type = _next_smelt_input(self.input_buffer)
            output_type = FURNACE_RECIPES.get(input_type)
            needed = FURNACE_INPUT_COUNTS.get(input_type, 1)
            if not output_type:
                self.is_working = False
                self.warning = "Нет руды"
                return
            if len(self.output_buffer) >= self.output_max:
                self.is_working = False
                self.warning = "Выход заполнен"
                return
            if self.fuel <= 0:
                if not self.fuel_buffer:
                    self.is_working = False
                    self.warning = "Нет топлива"
                    return
                self.burning_fuel_type = self.fuel_buffer.pop(0)
                self.fuel = 1.0

            for _ in range(needed):
                self.input_buffer.remove(input_type)
            self.current_recipe = (input_type, output_type)
            self.smelt_progress = 0.0

        if len(self.output_buffer) >= self.output_max:
            self.is_working = False
            self.warning = "Выход заполнен"
            return

        # A long job can consume one fuel item and resume from the next queued
        # item. Remaining burn is kept for the following target, even while the
        # input buffer is empty.
        if self.fuel <= 0:
            if not self.fuel_buffer:
                self.is_working = False
                self.warning = "Нет топлива"
                return
            self.burning_fuel_type = self.fuel_buffer.pop(0)
            self.fuel = 1.0

        self.is_working = True
        self.fuel = max(0.0, self.fuel - self.fuel_burn_rate * dt)
        self.smelt_progress += dt / self.smelt_time
        self.work_progress = self.smelt_progress

        if self.smelt_progress >= 1.0:
            _, output_type = self.current_recipe
            self.output_buffer.append(output_type)
            self.current_recipe = None
            self.smelt_progress = 0.0
            self.work_progress = 0.0

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 6:
            pygame.draw.rect(surface, (160, 150, 130), (isx, isy, sw, sh))
            return

        # Каменный корпус
        pygame.draw.rect(surface, (140, 130, 115),
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        # Кирпичная текстура
        brick_color = (160, 140, 110)
        brick_h = max(2, sh // 6)
        for row in range(0, sh, brick_h + 1):
            offset = (row // (brick_h + 1)) % 2 * (sw // 4)
            for col in range(0, sw, sw // 3):
                bx = isx + col + offset
                by = isy + row
                bw = max(2, sw // 3 - 1)
                pygame.draw.rect(surface, brick_color,
                                 (bx, by, bw, brick_h))

        # Отверстие печи (тёмное)
        hole_w = max(3, sw // 3)
        hole_h = max(3, sh // 3)
        hole_x = isx + sw // 2 - hole_w // 2
        hole_y = isy + sh // 2 - hole_h // 2
        pygame.draw.rect(surface, (30, 25, 20),
                         (hole_x, hole_y, hole_w, hole_h))

        # Огонь внутри печи
        if self.is_working:
            import random
            flame_r = max(2, hole_w // 3)
            for i in range(3):
                fx = hole_x + hole_w // 2 + random.randint(-2, 2)
                fy = hole_y + hole_h // 2 + random.randint(-3, 0)
                fcolor = Colors.FIRE if i == 0 else Colors.FIRE_TIP
                pygame.draw.circle(surface, fcolor, (fx, fy), flame_r - i)

        # Прогресс плавки
        if self.is_working and sw > 12:
            bar_w = sw - 8
            bar_h = max(2, int(3 * camera.zoom))
            from utils import draw_progress_bar
            draw_progress_bar(surface, isx + 4, isy + sh - bar_h - 3,
                              bar_w, bar_h, self.work_progress,
                              Colors.ORANGE_GLOW)

        # Рамка
        pygame.draw.rect(surface, (120, 110, 95), (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

    def to_dict(self):
        d = super().to_dict()
        d['fuel'] = round(self.fuel, 2)
        d['fuel_buffer'] = self.fuel_buffer.copy()
        d['burning_fuel_type'] = self.burning_fuel_type
        d['input'] = self.input_buffer.copy()
        d['output'] = self.output_buffer.copy()
        d['recipe'] = list(self.current_recipe) if self.current_recipe else None
        d['progress'] = round(self.smelt_progress, 3)
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        if not isinstance(data, dict):
            return
        from utils import safe_float
        self.fuel = max(0.0, safe_float(data.get('fuel', 0.0), 0.0))
        self.fuel_buffer = data.get('fuel_buffer', [])
        burning = data.get('burning_fuel_type')
        self.burning_fuel_type = burning \
            if isinstance(burning, str) else (
                ItemType.COAL if self.fuel > 0 else None)
        self.input_buffer = data.get('input', [])
        self.output_buffer = data.get('output', [])
        recipe = data.get('recipe')
        self.current_recipe = tuple(recipe) if recipe else None
        self.smelt_progress = data.get('progress', 0.0)


class FurnaceElectric(Building):
    """
    Электрическая печь 3x3. Без угля, от электросети.
    Плавит быстрее, меньше загрязнение.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.FURNACE_ELECTRIC, tx, ty, rotation)
        self.max_health = 350.0
        self.health = 350.0
        self.smelt_time = FURNACE_ELECTRIC_SPEED
        self.power_consumption = FURNACE_ELECTRIC_POWER
        self.pollution_rate = 0.5  # Гораздо меньше

        self.input_buffer = []
        self.input_max = MAX_STACK_SIZE
        self.output_buffer = []
        self.output_max = MAX_STACK_SIZE

        self.smelt_progress = 0.0
        self.current_recipe = None

        self._glow_timer = 0.0

    def accept_input(self, item_type: str) -> bool:
        if item_type in FURNACE_RECIPES:
            if len(self.input_buffer) < self.input_max:
                self.input_buffer.append(item_type)
                return True
        return False

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""
        self._glow_timer += dt

        if self.power_satisfaction < 0.1:
            self.is_working = False
            self.warning = "Нет электричества"
            return

        if not self.input_buffer and self.current_recipe is None:
            self.is_working = False
            return

        if len(self.output_buffer) >= self.output_max:
            self.is_working = False
            self.warning = "Выход заполнен"
            return

        if self.current_recipe is None and self.input_buffer:
            input_type = _next_smelt_input(self.input_buffer)
            output_type = FURNACE_RECIPES.get(input_type)
            if output_type:
                for _ in range(FURNACE_INPUT_COUNTS.get(input_type, 1)):
                    self.input_buffer.remove(input_type)
                self.current_recipe = (input_type, output_type)
                self.smelt_progress = 0.0

        if self.current_recipe:
            self.is_working = True
            effective = dt * self.power_satisfaction
            self.smelt_progress += effective / self.smelt_time
            self.work_progress = self.smelt_progress

            if self.smelt_progress >= 1.0:
                _, output_type = self.current_recipe
                self.output_buffer.append(output_type)
                self.current_recipe = None
                self.smelt_progress = 0.0
                self.work_progress = 0.0
        else:
            self.is_working = False

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 8:
            pygame.draw.rect(surface, Colors.STEEL_LIGHT, (isx, isy, sw, sh))
            return

        # Стальной корпус
        pygame.draw.rect(surface, Colors.STEEL,
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        # Полосы (индустриальный стиль)
        stripe_color = Colors.YELLOW_WARN
        for i in range(3):
            stripe_y = isy + 3 + i * (sh // 4)
            pygame.draw.line(surface, stripe_color,
                             (isx + 3, stripe_y),
                             (isx + sw - 3, stripe_y),
                             max(1, int(camera.zoom)))

        # Электрическое свечение при работе
        if self.is_working:
            glow_alpha = int(100 + 50 * math.sin(self._glow_timer * 6))
            cx = isx + sw // 2
            cy = isy + sh // 2
            glow_r = max(3, sw // 4)
            glow_surf = pygame.Surface((glow_r * 2, glow_r * 2), pygame.SRCALPHA)
            pygame.draw.circle(glow_surf,
                               (*Colors.ELECTRICITY_SPARK, min(255, glow_alpha)),
                               (glow_r, glow_r), glow_r)
            surface.blit(glow_surf, (cx - glow_r, cy - glow_r))

        # Молния
        if sw > 16:
            cx = isx + sw // 2
            cy = isy + sh // 2
            bs = max(2, sw // 10)
            pygame.draw.polygon(surface, Colors.ELECTRICITY_SPARK, [
                (cx - bs, cy - bs * 2),
                (cx + bs, cy - bs * 2),
                (cx, cy),
                (cx + bs, cy),
                (cx - bs, cy + bs * 2),
                (cx, cy),
                (cx - bs, cy),
            ])

        # Рамка
        pygame.draw.rect(surface, Colors.STEEL_LIGHT, (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

        # Прогресс
        if self.is_working and sw > 12:
            bar_w = sw - 8
            bar_h = max(2, int(3 * camera.zoom))
            from utils import draw_progress_bar
            draw_progress_bar(surface, isx + 4, isy + sh - bar_h - 3,
                              bar_w, bar_h, self.work_progress,
                              Colors.ELECTRICITY_SPARK)

    def to_dict(self):
        d = super().to_dict()
        d['input'] = self.input_buffer.copy()
        d['output'] = self.output_buffer.copy()
        d['recipe'] = list(self.current_recipe) if self.current_recipe else None
        d['progress'] = round(self.smelt_progress, 3)
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.input_buffer = data.get('input', [])
        self.output_buffer = data.get('output', [])
        recipe = data.get('recipe')
        self.current_recipe = tuple(recipe) if recipe else None
        self.smelt_progress = data.get('progress', 0.0)