"""
buildings/oil_buildings.py — Нефтевышка (2x2), НПЗ (3x3), Химзавод (2x2).
Нефтяная цепочка: Нефть -> НПЗ -> Мазут/Дизель/Газ -> Химзавод -> Пластик/Кислота.
"""
import math
from collections import Counter
import pygame
from config import (
    Colors, Direction, ItemType, TileType, TILE_SIZE, MAX_STACK_SIZE,
    PUMPJACK_OUTPUT
)
from buildings.building_base import Building
from buildings.pipes import FluidType


class Pumpjack(Building):
    """
    Нефтевышка 2x2. Ставится на нефтяной тайл, качает сырую нефть.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.PUMPJACK, tx, ty, rotation)
        self.max_health = 200.0
        self.health = 200.0
        self.power_consumption = 90.0
        self.pollution_rate = 4.0

        self.output_rate = PUMPJACK_OUTPUT
        self.oil_buffer = 0.0
        self.oil_capacity = 50.0

        self._pump_angle = 0.0
        self._pump_speed = 0.0

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""

        if self.power_satisfaction < 0.1:
            self.is_working = False
            self.warning = "Нет электричества"
            self._pump_speed *= 0.9
            self._pump_angle += self._pump_speed * dt
            return

        # Проверяем нефть под ногами
        has_oil = False
        if grid:
            for dy in range(2):
                for dx in range(2):
                    tile = grid.get_tile(self.tx + dx, self.ty + dy)
                    if tile and tile.tile_type == TileType.OIL and tile.resource_amount > 0:
                        has_oil = True
                        break
                if has_oil:
                    break

        if not has_oil:
            self._push_oil(grid)
            self.is_working = False
            self.warning = "Нет нефти"
            self._pump_speed *= 0.9
            self._pump_angle += self._pump_speed * dt
            return

        if self.oil_buffer >= self.oil_capacity:
            self._push_oil(grid)
            if self.oil_buffer >= self.oil_capacity:
                self.is_working = False
                self.warning = "Буфер полон"
                self._pump_speed *= 0.95
                self._pump_angle += self._pump_speed * dt
                return

        self.is_working = True
        effective = dt * self.power_satisfaction
        self.oil_buffer = min(self.oil_capacity,
                              self.oil_buffer + self.output_rate * effective)

        # Истощаем тайлы
        if grid:
            for dy in range(2):
                for dx in range(2):
                    tile = grid.get_tile(self.tx + dx, self.ty + dy)
                    if tile and tile.tile_type == TileType.OIL:
                        tile.deplete(self.output_rate * effective * 0.01)

        # Анимация качалки
        target_speed = 3.0
        self._pump_speed += (target_speed - self._pump_speed) * dt * 2
        self._pump_angle += self._pump_speed * dt

        # Выталкиваем нефть в трубу
        self._push_oil(grid)

    def _push_oil(self, grid):
        if grid is None or self.oil_buffer <= 0:
            return
        dx, dy = Direction.DELTA[self.rotation]
        w, h = self.get_size()
        for offset in range(max(w, h)):
            if abs(dx) > 0:
                out_tx = self.tx + (w if dx > 0 else -1)
                out_ty = self.ty + offset
            else:
                out_tx = self.tx + offset
                out_ty = self.ty + (h if dy > 0 else -1)
            target = grid.get_building_at(out_tx, out_ty)
            if target and hasattr(target, 'add_fluid'):
                if target.can_accept_fluid(FluidType.CRUDE_OIL):
                    transfer = min(5.0, self.oil_buffer)
                    actual = target.add_fluid(FluidType.CRUDE_OIL, transfer)
                    self.oil_buffer -= actual
                    if self.oil_buffer <= 0:
                        break

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 6:
            pygame.draw.rect(surface, Colors.OIL, (isx, isy, sw, sh))
            return

        # Основание
        pygame.draw.rect(surface, Colors.STEEL_DARK,
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        cx = isx + sw // 2
        cy = isy + sh // 2

        # Вышка (треугольник)
        tower_w = max(3, sw // 3)
        pygame.draw.polygon(surface, Colors.RUST, [
            (cx - tower_w // 2, isy + sh - 3),
            (cx + tower_w // 2, isy + sh - 3),
            (cx, isy + 3),
        ])

        # Качалка (коромысло)
        arm_len = max(4, sw // 3)
        arm_y_offset = math.sin(self._pump_angle) * max(2, sh // 6)
        arm_start = (cx - arm_len, int(cy + arm_y_offset - sh // 6))
        arm_end = (cx + arm_len, int(cy - arm_y_offset - sh // 6))
        pygame.draw.line(surface, Colors.STEEL_LIGHT,
                         arm_start, arm_end,
                         max(1, int(2 * camera.zoom)))

        # Противовес
        cw_r = max(2, sw // 8)
        pygame.draw.circle(surface, Colors.STEEL, arm_start, cw_r)

        # Рамка
        pygame.draw.rect(surface, Colors.OIL_SHINE, (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

    def to_dict(self):
        d = super().to_dict()
        d['oil_buffer'] = round(self.oil_buffer, 2)
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.oil_buffer = data.get('oil_buffer', 0.0)


class Refinery(Building):
    """
    Нефтеперерабатывающий завод 3x3.
    Вход: сырая нефть.
    Выход: мазут, дизель, попутный газ.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.REFINERY, tx, ty, rotation)
        self.max_health = 500.0
        self.health = 500.0
        self.power_consumption = 420.0
        self.pollution_rate = 6.0

        # Буферы жидкостей
        self.crude_oil = 0.0
        self.crude_oil_capacity = 100.0
        self.heavy_oil = 0.0
        self.heavy_oil_capacity = 100.0
        self.light_oil = 0.0
        self.light_oil_capacity = 100.0
        self.petro_gas = 0.0
        self.petro_gas_capacity = 100.0

        # Скорость переработки
        self.process_rate = 1.0  # Нефти в секунду
        self._process_timer = 0.0

        # Анимация
        self._smoke_timer = 0.0

    def add_fluid(self, fluid_type: str, amount: float) -> float:
        if fluid_type == FluidType.CRUDE_OIL:
            space = self.crude_oil_capacity - self.crude_oil
            actual = min(amount, space)
            self.crude_oil += actual
            return actual
        return 0.0

    def can_accept_fluid(self, fluid_type: str) -> bool:
        if fluid_type == FluidType.CRUDE_OIL:
            return self.crude_oil < self.crude_oil_capacity
        return False

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""
        self._smoke_timer += dt

        if self.power_satisfaction < 0.1:
            self._push_outputs(grid)
            self.is_working = False
            self.warning = "Нет электричества"
            return

        if self.crude_oil <= 0:
            self._push_outputs(grid)
            self.is_working = False
            self.warning = "Нет нефти"
            return

        # Проверяем, есть ли место для продуктов (предварительно выталкивая накопленное)
        if (self.heavy_oil >= self.heavy_oil_capacity and
                self.light_oil >= self.light_oil_capacity and
                self.petro_gas >= self.petro_gas_capacity):
            self._push_outputs(grid)
            if (self.heavy_oil >= self.heavy_oil_capacity and
                    self.light_oil >= self.light_oil_capacity and
                    self.petro_gas >= self.petro_gas_capacity):
                self.is_working = False
                self.warning = "Выход заполнен"
                return

        self.is_working = True
        effective = dt * self.power_satisfaction

        # Переработка
        oil_used = self.process_rate * effective
        actual = min(oil_used, self.crude_oil)
        self.crude_oil -= actual

        # Выход: 30% мазут, 30% дизель, 40% газ
        self.heavy_oil = min(self.heavy_oil_capacity,
                             self.heavy_oil + actual * 0.3)
        self.light_oil = min(self.light_oil_capacity,
                             self.light_oil + actual * 0.3)
        self.petro_gas = min(self.petro_gas_capacity,
                             self.petro_gas + actual * 0.4)

        self.work_progress = self.crude_oil / self.crude_oil_capacity

        # Выталкиваем продукты в трубы
        self._push_outputs(grid)

    def _push_outputs(self, grid):
        if grid is None:
            return
        w, h = self.get_size()

        # Три выхода по сторонам (упрощённо — все с передней грани)
        dx, dy = Direction.DELTA[self.rotation]
        outputs = [
            (FluidType.HEAVY_OIL, 'heavy_oil'),
            (FluidType.LIGHT_OIL, 'light_oil'),
            (FluidType.PETROLEUM_GAS, 'petro_gas'),
        ]

        for i, (fluid_type, attr) in enumerate(outputs):
            amount = getattr(self, attr)
            if amount <= 0:
                continue

            if abs(dx) > 0:
                out_tx = self.tx + (w if dx > 0 else -1)
                out_ty = self.ty + i
            else:
                out_tx = self.tx + i
                out_ty = self.ty + (h if dy > 0 else -1)

            target = grid.get_building_at(out_tx, out_ty)
            if target and hasattr(target, 'add_fluid'):
                if target.can_accept_fluid(fluid_type):
                    transfer = min(3.0, amount)
                    actual = target.add_fluid(fluid_type, transfer)
                    setattr(self, attr, getattr(self, attr) - actual)

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 8:
            pygame.draw.rect(surface, Colors.RUST, (isx, isy, sw, sh))
            return

        # Корпус
        pygame.draw.rect(surface, Colors.RUST_DARK,
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        # Три колонны дистилляции
        col_w = max(3, sw // 5)
        col_gap = (sw - col_w * 3) // 4
        heights = [sh * 3 // 4, sh * 2 // 3, sh // 2]
        col_colors = [Colors.HEAVY_OIL, Colors.LIGHT_OIL, Colors.PETRO_GAS]

        for i in range(3):
            cx = isx + col_gap * (i + 1) + col_w * i
            cy = isy + sh - 3 - heights[i]
            pygame.draw.rect(surface, Colors.STEEL,
                             (cx, cy, col_w, heights[i]))
            # Жидкость внутри
            pygame.draw.rect(surface, col_colors[i],
                             (cx + 1, cy + heights[i] // 2,
                              col_w - 2, heights[i] // 2))

        # Дым при работе
        if self.is_working and sw > 16:
            import random
            smoke_x = isx + sw // 2 + int(math.sin(self._smoke_timer * 2) * 4)
            smoke_y = isy - max(3, int(8 * camera.zoom))
            smoke_r = max(2, int(5 * camera.zoom))
            smoke_surf = pygame.Surface((smoke_r * 3, smoke_r * 3), pygame.SRCALPHA)
            pygame.draw.circle(smoke_surf, (*Colors.SMOKE[:3], 100),
                               (smoke_r, smoke_r), smoke_r)
            surface.blit(smoke_surf, (smoke_x - smoke_r, smoke_y - smoke_r))

        # Рамка
        pygame.draw.rect(surface, Colors.RUST, (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

    def to_dict(self):
        d = super().to_dict()
        d['crude'] = round(self.crude_oil, 2)
        d['heavy'] = round(self.heavy_oil, 2)
        d['light'] = round(self.light_oil, 2)
        d['gas'] = round(self.petro_gas, 2)
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.crude_oil = data.get('crude', 0.0)
        self.heavy_oil = data.get('heavy', 0.0)
        self.light_oil = data.get('light', 0.0)
        self.petro_gas = data.get('gas', 0.0)


class ChemicalPlant(Building):
    """
    Химический завод 2x2.
    Превращает газ в пластик, мазут в смазку/кислоту.
    """

    CHEM_RECIPES = {
        'plastic': {
            'input_fluid': FluidType.PETROLEUM_GAS,
            'input_solid': ItemType.COAL,
            'output': ItemType.PLASTIC,
            'output_count': 2,
            'time': 1.0,
            'fluid_cost': 10.0,
        },
        'sulfuric_acid': {
            'input_fluid': FluidType.HEAVY_OIL,
            'input_solid': ItemType.IRON_PLATE,
            'output': ItemType.SULFURIC_ACID,
            'output_count': 1,
            'time': 2.0,
            'fluid_cost': 15.0,
        },
        'lubricant': {
            'input_fluid': FluidType.HEAVY_OIL,
            'input_solid': None,
            'output': ItemType.LUBRICANT,
            'output_count': 1,
            'time': 1.0,
            'fluid_cost': 10.0,
        },
    }

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.CHEMICAL_PLANT, tx, ty, rotation)
        self.max_health = 250.0
        self.health = 250.0
        self.power_consumption = 210.0
        self.pollution_rate = 3.0

        self.selected_recipe_key = None
        self.recipe = None

        # Буферы
        self.fluid_buffer = 0.0
        self.fluid_type = FluidType.NONE
        self.fluid_capacity = 50.0
        self.solid_buffer = []
        self.solid_max = MAX_STACK_SIZE
        self.output_buffer = []
        self.output_max = MAX_STACK_SIZE

        self.craft_progress = 0.0
        self._is_crafting = False
        self._bubble_timer = 0.0

    def set_recipe(self, recipe_key: str) -> bool:
        if recipe_key not in self.CHEM_RECIPES:
            return False
        if recipe_key == self.selected_recipe_key:
            return True
        if self._is_crafting or self.fluid_buffer > 0 or self.solid_buffer or self.output_buffer:
            return False
        self.selected_recipe_key = recipe_key
        self.recipe = self.CHEM_RECIPES[recipe_key]
        self.fluid_type = self.recipe['input_fluid']
        self.craft_progress = 0.0
        self._is_crafting = False
        return True

    def change_recipe(self, recipe_key, inventory):
        """Сменить рецепт, вернув игроку твёрдое сырьё и продукцию."""
        recipe = self.CHEM_RECIPES.get(recipe_key)
        if recipe is None:
            return False
        if recipe_key == self.selected_recipe_key:
            return True
        returned = Counter(self.solid_buffer)
        returned.update(self.output_buffer)
        if self._is_crafting and self.recipe and self.recipe.get('input_solid'):
            returned[self.recipe['input_solid']] += 1
        if not inventory.can_fit_items(returned):
            return False
        for item, count in returned.items():
            inventory.add_item(item, count)
        # Жидкость пригодна новому рецепту, только если её тип совпадает.
        fluid = (self.fluid_buffer
                 if self.fluid_type == recipe['input_fluid'] else 0.0)
        self.solid_buffer.clear()
        self.output_buffer.clear()
        self.fluid_buffer = 0.0
        self._is_crafting = False
        self.work_progress = 0.0
        self.set_recipe(recipe_key)
        self.fluid_buffer = fluid
        return True

    def add_fluid(self, fluid_type: str, amount: float) -> float:
        if self.recipe is None:
            return 0.0
        if fluid_type != self.recipe['input_fluid']:
            return 0.0
        space = self.fluid_capacity - self.fluid_buffer
        actual = min(amount, space)
        self.fluid_buffer += actual
        return actual

    def can_accept_fluid(self, fluid_type: str) -> bool:
        if self.recipe is None:
            return False
        return (fluid_type == self.recipe['input_fluid'] and
                self.fluid_buffer < self.fluid_capacity)

    def accept_input(self, item_type: str) -> bool:
        if self.recipe is None:
            return False
        needed_solid = self.recipe.get('input_solid')
        if needed_solid is None:
            return False
        if item_type == needed_solid and len(self.solid_buffer) < self.solid_max:
            self.solid_buffer.append(item_type)
            return True
        return False

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""
        self._bubble_timer += dt

        if self.recipe is None:
            self.is_working = False
            self.warning = "Нет рецепта"
            return

        if self.power_satisfaction < 0.1:
            self.is_working = False
            self.warning = "Нет электричества"
            return

        if len(self.output_buffer) >= self.output_max:
            self.is_working = False
            self.warning = "Выход заполнен"
            return

        if not self._is_crafting:
            fluid_cost = self.recipe['fluid_cost']
            needs_solid = self.recipe.get('input_solid') is not None

            if self.fluid_buffer < fluid_cost:
                self.is_working = False
                self.warning = "Нет жидкости"
                return
            if needs_solid and not self.solid_buffer:
                self.is_working = False
                self.warning = "Нет ингредиентов"
                return

            # Потребляем
            self.fluid_buffer -= fluid_cost
            if needs_solid:
                self.solid_buffer.pop(0)
            self._is_crafting = True
            self.craft_progress = 0.0

        if self._is_crafting:
            self.is_working = True
            effective = dt * self.power_satisfaction
            self.craft_progress += effective / self.recipe['time']
            self.work_progress = self.craft_progress

            if self.craft_progress >= 1.0:
                count = self.recipe.get('output_count', 1)
                for _ in range(count):
                    self.output_buffer.append(self.recipe['output'])
                self._is_crafting = False
                self.craft_progress = 0.0
                self.work_progress = 0.0

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 6:
            pygame.draw.rect(surface, (80, 160, 120), (isx, isy, sw, sh))
            return

        # Корпус (зеленоватая сталь)
        pygame.draw.rect(surface, (60, 120, 90),
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        cx = isx + sw // 2
        cy = isy + sh // 2

        # Реакторная колба (круг)
        flask_r = max(3, min(sw, sh) // 4)
        flask_color = {
            FluidType.PETROLEUM_GAS: Colors.PETRO_GAS,
            FluidType.HEAVY_OIL: Colors.HEAVY_OIL,
        }.get(self.fluid_type, (100, 180, 140))
        pygame.draw.circle(surface, flask_color, (cx, cy), flask_r)
        pygame.draw.circle(surface, (40, 80, 60), (cx, cy), flask_r, 2)

        # Пузырьки при работе
        if self.is_working:
            import random
            for _ in range(2):
                bx = cx + random.randint(-flask_r + 2, flask_r - 2)
                by = cy + random.randint(-flask_r + 2, flask_r - 2)
                br = max(1, int(2 * camera.zoom))
                pygame.draw.circle(surface, (200, 220, 200), (bx, by), br)

        # Рамка
        pygame.draw.rect(surface, (80, 160, 120), (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

        # Прогресс
        if self._is_crafting and sw > 12:
            bar_w = sw - 8
            bar_h = max(2, int(3 * camera.zoom))
            from utils import draw_progress_bar
            draw_progress_bar(surface, isx + 4, isy + sh - bar_h - 3,
                              bar_w, bar_h, self.work_progress,
                              Colors.PETRO_GAS)

    def to_dict(self):
        d = super().to_dict()
        d['recipe_key'] = self.selected_recipe_key
        d['fluid'] = round(self.fluid_buffer, 2)
        d['solid'] = self.solid_buffer.copy()
        d['output'] = self.output_buffer.copy()
        d['progress'] = round(self.craft_progress, 3)
        d['crafting'] = self._is_crafting
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        rk = data.get('recipe_key')
        if rk:
            self.set_recipe(rk)
        self.fluid_buffer = data.get('fluid', 0.0)
        self.solid_buffer = data.get('solid', [])
        self.output_buffer = data.get('output', [])
        self.craft_progress = data.get('progress', 0.0)
        self._is_crafting = data.get('crafting', False)


# Нужен импорт для render
from buildings.pipes import FluidType as _FT