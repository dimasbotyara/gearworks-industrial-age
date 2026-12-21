"""
buildings/assembler.py — Сборочный автомат (Assembling Machine) 2x2.
Крафтит промежуточные и конечные предметы по рецептам.
"""
import pygame
import math
from config import (
    Colors, Direction, ItemType, TILE_SIZE,
    ASSEMBLER_SPEED, ASSEMBLER_POWER, RECIPES
)
from buildings.building_base import Building


class Assembler(Building):
    """
    Сборочный автомат 2x2.
    Выбирается рецепт -> принимает ингредиенты -> выдаёт продукт.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.ASSEMBLER, tx, ty, rotation)
        self.max_health = 300.0
        self.health = 300.0
        self.power_consumption = ASSEMBLER_POWER
        self.pollution_rate = 2.0

        # Рецепт
        self.selected_recipe = None  # item_type результата
        self.recipe_data = None      # Словарь рецепта из RECIPES

        # Буферы
        self.input_buffer = {}       # {item_type: count}
        self.input_max_per_type = 20
        self.output_buffer = []
        self.output_max = 10

        # Прогресс
        self.craft_progress = 0.0
        self.craft_time = ASSEMBLER_SPEED
        self._is_crafting = False

        # Анимация
        self._gear_angle = 0.0

    def set_recipe(self, item_type: str) -> bool:
        """Установить рецепт крафта."""
        recipe = RECIPES.get(item_type)
        if recipe is None:
            return False
        if recipe.get('building') not in ('assembler', 'hand', None):
            return False

        if self.selected_recipe == item_type:
            return True
        # Changing recipes must not silently discard buffered or in-progress items.
        if self._is_crafting or any(self.input_buffer.values()) or self.output_buffer:
            return False

        self.selected_recipe = item_type
        self.recipe_data = recipe
        self.craft_time = recipe.get('time', ASSEMBLER_SPEED)
        self.craft_progress = 0.0
        self._is_crafting = False
        self.input_buffer.clear()
        self.output_buffer.clear()
        return True

    def change_recipe(self, item_type, inventory):
        """Return buffered/in-progress items to the player before changing recipes."""
        recipe = RECIPES.get(item_type)
        if not recipe or recipe.get('building') not in ('assembler', 'hand', None):
            return False
        if self.selected_recipe == item_type:
            return True
        from collections import Counter
        returned = Counter({item: count for item, count in self.input_buffer.items() if count > 0})
        returned.update(self.output_buffer)
        if self._is_crafting and self.recipe_data:
            returned.update(self.recipe_data['ingredients'])
        if not inventory.can_fit_items(returned):
            return False
        for item, count in returned.items():
            inventory.add_item(item, count)
        self.input_buffer.clear()
        self.output_buffer.clear()
        self._is_crafting = False
        return self.set_recipe(item_type)

    def accept_input(self, item_type: str) -> bool:
        """Принять ингредиент."""
        if self.recipe_data is None:
            return False

        ingredients = self.recipe_data.get('ingredients', {})
        if item_type not in ingredients:
            return False

        current = self.input_buffer.get(item_type, 0)
        needed = ingredients[item_type]
        if current >= needed * 3:  # Буфер на 3 цикла
            return False

        self.input_buffer[item_type] = current + 1
        return True

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""

        if self.recipe_data is None:
            self.is_working = False
            self.warning = "Нет рецепта"
            return

        if self.power_satisfaction < 0.1:
            self.is_working = False
            self.warning = "Нет электричества"
            return

        result_count = self.recipe_data.get('result_count', 1)
        if len(self.output_buffer) + result_count > self.output_max:
            self.is_working = False
            self.warning = "Выход заполнен"
            return

        # Начинаем новый цикл крафта
        if not self._is_crafting:
            if self._has_ingredients():
                self._consume_ingredients()
                self._is_crafting = True
                self.craft_progress = 0.0
            else:
                self.is_working = False
                self.warning = "Нет ингредиентов"
                return

        # Крафтим
        if self._is_crafting:
            self.is_working = True
            effective = dt * self.power_satisfaction
            self.craft_progress += effective / self.craft_time
            self.work_progress = self.craft_progress
            self._gear_angle += effective * 3

            if self.craft_progress >= 1.0:
                # Готово!
                count = self.recipe_data.get('result_count', 1)
                for _ in range(count):
                    self.output_buffer.append(self.selected_recipe)
                self._is_crafting = False
                self.craft_progress = 0.0
                self.work_progress = 0.0

    def _has_ingredients(self) -> bool:
        """Есть ли все ингредиенты для одного цикла."""
        if self.recipe_data is None:
            return False
        for item_type, needed in self.recipe_data['ingredients'].items():
            if self.input_buffer.get(item_type, 0) < needed:
                return False
        return True

    def _consume_ingredients(self):
        """Забрать ингредиенты для одного цикла."""
        for item_type, needed in self.recipe_data['ingredients'].items():
            self.input_buffer[item_type] -= needed

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 6:
            pygame.draw.rect(surface, Colors.DARK_GREEN, (isx, isy, sw, sh))
            return

        # Корпус (тёмно-зелёный металл)
        pygame.draw.rect(surface, Colors.DARK_GREEN,
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        # Шестерня (вращающаяся)
        cx = isx + sw // 2
        cy = isy + sh // 2
        gear_r = max(3, min(sw, sh) // 4)

        for i in range(6):
            a = self._gear_angle + i * (math.pi / 3)
            gx = int(cx + math.cos(a) * gear_r)
            gy = int(cy + math.sin(a) * gear_r)
            pygame.draw.line(surface, Colors.STEEL_LIGHT,
                             (cx, cy), (gx, gy),
                             max(1, int(2 * camera.zoom)))

        # Центр шестерни
        inner_r = max(2, gear_r // 2)
        pygame.draw.circle(surface, Colors.STEEL_DARK, (cx, cy), inner_r)
        pygame.draw.circle(surface, Colors.STEEL, (cx, cy),
                           max(1, inner_r - 1))

        # Индикатор рецепта (цвет продукта)
        if self.selected_recipe and sw > 16:
            from entities.items import ITEM_ICON_COLORS
            recipe_color = ITEM_ICON_COLORS.get(self.selected_recipe,
                                                 (150, 150, 150))
            indicator_r = max(2, sw // 8)
            pygame.draw.circle(surface, recipe_color,
                               (isx + sw - indicator_r - 3,
                                isy + indicator_r + 3),
                               indicator_r)

        # Рамка
        pygame.draw.rect(surface, Colors.DARK_GREEN_LIGHT,
                         (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

        # Прогресс крафта
        if self._is_crafting and sw > 12:
            bar_w = sw - 8
            bar_h = max(2, int(3 * camera.zoom))
            from utils import draw_progress_bar
            draw_progress_bar(surface, isx + 4, isy + sh - bar_h - 3,
                              bar_w, bar_h, self.work_progress,
                              Colors.UI_HIGHLIGHT)

    def to_dict(self):
        d = super().to_dict()
        d['recipe'] = self.selected_recipe
        d['input_buffer'] = dict(self.input_buffer)
        d['output'] = self.output_buffer.copy()
        d['progress'] = round(self.craft_progress, 3)
        d['crafting'] = self._is_crafting
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        recipe = data.get('recipe')
        if recipe:
            self.set_recipe(recipe)
        self.input_buffer = data.get('input_buffer', {})
        self.output_buffer = data.get('output', [])
        self.craft_progress = data.get('progress', 0.0)
        self._is_crafting = data.get('crafting', False)