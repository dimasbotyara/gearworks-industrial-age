"""
systems/crafting.py — Система крафта: ручной и автоматический.
"""
import math
from config import RECIPES, ItemType
from entities.inventory import Inventory


class CraftingSystem:
    """
    Координирует ручной крафт и автоматический (через сборщики).
    """

    def __init__(self, research_system=None):
        self.research = research_system

        # Очередь ручного крафта
        self.craft_queue = []    # [{item_type, progress, time}]
        self.is_crafting = False
        self.current_craft = None
        self.instant = False     # чит: мгновенный ручной крафт

    def get_available_recipes(self, inventory: Inventory,
                              building_type: str = "hand") -> list:
        """
        Получить список рецептов, доступных для крафта.
        building_type: "hand", "assembler", "furnace", "chemical_plant"
        """
        available = []
        for item_type, recipe in RECIPES.items():
            recipe_building = recipe.get('building', 'hand')

            # Фильтр по типу здания
            if building_type == "hand":
                if recipe_building not in ('hand', None) and not recipe.get('hand_craftable', False):
                    continue
            else:
                if recipe_building != building_type:
                    continue

            # Проверяем, разблокирован ли рецепт
            if self.research and not self.research.is_unlocked(item_type):
                # Стартовые рецепты всегда доступны
                if building_type != 'hand':
                    continue

            # Есть ли ингредиенты
            can_craft = True
            for ing_type, ing_count in recipe['ingredients'].items():
                if inventory.count_item(ing_type) < ing_count:
                    can_craft = False
                    break

            available.append({
                'item_type': item_type,
                'recipe': recipe,
                'can_craft': can_craft,
            })

        return available

    def start_hand_craft(self, item_type: str, inventory: Inventory) -> bool:
        """Начать ручной крафт."""
        recipe = RECIPES.get(item_type)
        if recipe is None:
            return False
        if recipe.get('building') not in ('hand', None) and not recipe.get('hand_craftable', False):
            return False

        # Проверяем ингредиенты
        if not inventory.has_items(recipe['ingredients']):
            return False

        # Забираем ингредиенты
        inventory.remove_items(recipe['ingredients'])

        self.craft_queue.append({
            'item_type': item_type,
            'progress': 0.0,
            'time': recipe.get('time', 1.0),
            'count': recipe.get('result_count', 1),
        })

        if not self.is_crafting:
            self._start_next()

        return True

    def _start_next(self):
        """Начать следующий крафт из очереди."""
        if not self.craft_queue:
            self.is_crafting = False
            self.current_craft = None
            return

        self.current_craft = self.craft_queue[0]
        self.is_crafting = True

    def update(self, dt: float, inventory: Inventory):
        """Обновление ручного крафта."""
        if not self.is_crafting or self.current_craft is None:
            if self.craft_queue:
                self._start_next()
            return

        if self.instant:
            # Чит «мгновенный крафт» — мгновенно завершаем текущую операцию.
            self.current_craft['progress'] = self.current_craft['time']
        else:
            self.current_craft['progress'] += dt

        if self.current_craft['progress'] >= self.current_craft['time']:
            # Готово!
            item_type = self.current_craft['item_type']
            count = self.current_craft['count']
            # Keep the completed craft queued until the whole result fits.
            if not inventory.can_fit_items({item_type: count}):
                self.current_craft['progress'] = self.current_craft['time']
                return
            inventory.add_item(item_type, count)

            self.craft_queue.pop(0)
            self._start_next()

    def cancel_craft(self, inventory: Inventory):
        """Отменить текущий крафт (возвращает ингредиенты)."""
        if not self.is_crafting or self.current_craft is None:
            return

        item_type = self.current_craft['item_type']
        recipe = RECIPES.get(item_type)
        if not recipe or not inventory.can_fit_items(recipe['ingredients']):
            return False
        for ing_type, ing_count in recipe['ingredients'].items():
            inventory.add_item(ing_type, ing_count)

        self.craft_queue.pop(0)
        self._start_next()
        return True

    def to_dict(self):
        return [dict(craft) for craft in self.craft_queue]

    def load_from_dict(self, data):
        self.craft_queue = []
        if isinstance(data, list):
            for craft in data:
                if not isinstance(craft, dict):
                    continue
                item = craft.get('item_type')
                recipe = RECIPES.get(item)
                if not recipe or (recipe.get('building') not in ('hand', None) and not recipe.get('hand_craftable', False)):
                    continue
                progress = craft.get('progress', 0)
                if isinstance(progress, bool) or not isinstance(progress, (int, float)):
                    progress = 0
                elif not math.isfinite(progress):
                    progress = 0
                duration = recipe.get('time', 1.0)
                self.craft_queue.append({'item_type': item, 'progress': max(0, min(progress, duration)),
                                         'time': duration, 'count': recipe.get('result_count', 1)})
        self._start_next()

    def get_queue_length(self) -> int:
        return len(self.craft_queue)

    def get_progress(self) -> float:
        """Прогресс текущего крафта [0..1]."""
        if self.current_craft is None:
            return 0.0
        return self.current_craft['progress'] / self.current_craft['time']

    def get_current_item(self) -> str:
        if self.current_craft:
            return self.current_craft['item_type']
        return None