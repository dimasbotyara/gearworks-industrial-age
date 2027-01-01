"""
entities/inventory.py — Универсальный инвентарь.
Используется игроком, сундуками, вагонами, транспортом.
"""
from config import ItemType, MAX_STACK_SIZE


def max_stack_for(item_type: str) -> int:
    # Keep the existing universal stack rule for save compatibility. Equipment
    # transfers consume one item at a time from a stack.
    return MAX_STACK_SIZE


class ItemStack:
    """
    Стопка предметов: тип + количество.
    """
    __slots__ = ('item_type', 'count', 'max_stack')

    def __init__(self, item_type: str = None, count: int = 0,
                 max_stack: int = None):
        self.item_type = item_type
        self.count = count
        self.max_stack = (max_stack if max_stack is not None
                          else max_stack_for(item_type) if item_type
                          else MAX_STACK_SIZE)

    def is_empty(self) -> bool:
        return self.item_type is None or self.count <= 0

    def can_add(self, item_type: str, amount: int = 1) -> int:
        """Сколько можно добавить (с учётом стека)."""
        if self.is_empty():
            return min(amount, self.max_stack)
        if self.item_type != item_type:
            return 0
        return min(amount, self.max_stack - self.count)

    def add(self, item_type: str, amount: int = 1) -> int:
        """
        Добавить предметы. Возвращает сколько реально добавлено.
        """
        can = self.can_add(item_type, amount)
        if can <= 0:
            return 0
        if self.is_empty():
            self.item_type = item_type
            self.count = 0
            self.max_stack = max_stack_for(item_type)
            can = min(amount, self.max_stack)
        self.count += can
        return can

    def remove(self, amount: int = 1) -> int:
        """
        Убрать предметы. Возвращает сколько реально убрано.
        """
        if self.is_empty():
            return 0
        actual = min(amount, self.count)
        self.count -= actual
        if self.count <= 0:
            self.clear()
        return actual

    def clear(self):
        self.item_type = None
        self.count = 0
        self.max_stack = MAX_STACK_SIZE

    def to_dict(self) -> dict:
        if self.is_empty():
            return None
        return {'type': self.item_type, 'count': self.count}

    @classmethod
    def from_dict(cls, data) -> 'ItemStack':
        """Собрать стек из сейва/сети, не падая на битых данных.

        Битый слот (не словарь, тип не строка, количество — строка,
        bool, NaN/inf или за пределами стека) превращается в пустой слот:
        один плохой слот не должен ронять загрузку мира или чужой
        инвентарь в мультиплеере, а огромный ``count`` — плодить предметы
        сверх ``MAX_STACK_SIZE``.
        """
        if not isinstance(data, dict):
            return cls()
        item_type = data.get('type')
        if not isinstance(item_type, str) or not item_type:
            return cls()
        from utils import safe_int
        max_stack = max_stack_for(item_type)
        count = max(0, min(max_stack, safe_int(data.get('count', 0), 0)))
        if count <= 0:
            return cls()
        return cls(item_type, count, max_stack)

    def __repr__(self):
        if self.is_empty():
            return "ItemStack(empty)"
        return f"ItemStack({self.item_type} x{self.count})"


class Inventory:
    """
    Инвентарь с фиксированным количеством слотов.
    """

    def __init__(self, size: int = 40):
        self.size = size
        self.slots: list = [ItemStack() for _ in range(size)]

    def add_item(self, item_type: str, amount: int = 1) -> int:
        """
        Добавить предметы в инвентарь (в первый подходящий слот).
        Возвращает количество, которое НЕ поместилось.
        """
        remaining = amount

        # Сначала пытаемся дополнить существующие стеки
        for slot in self.slots:
            if remaining <= 0:
                break
            if not slot.is_empty() and slot.item_type == item_type:
                added = slot.add(item_type, remaining)
                remaining -= added

        # Затем заполняем пустые слоты
        for slot in self.slots:
            if remaining <= 0:
                break
            if slot.is_empty():
                added = slot.add(item_type, remaining)
                remaining -= added

        return remaining  # Сколько не поместилось

    def can_fit_items(self, items: dict) -> bool:
        """Check multiple additions together without modifying this inventory."""
        from copy import deepcopy
        trial = deepcopy(self)
        return all(trial.add_item(item, count) == 0 for item, count in items.items())

    def remove_item(self, item_type: str, amount: int = 1) -> int:
        """
        Убрать предметы из инвентаря.
        Возвращает сколько реально убрано.
        """
        remaining = amount
        for slot in self.slots:
            if remaining <= 0:
                break
            if not slot.is_empty() and slot.item_type == item_type:
                removed = slot.remove(remaining)
                remaining -= removed
        return amount - remaining  # Сколько реально убрали

    def count_item(self, item_type: str) -> int:
        """Подсчитать общее количество предмета в инвентаре."""
        total = 0
        for slot in self.slots:
            if not slot.is_empty() and slot.item_type == item_type:
                total += slot.count
        return total

    def has_item(self, item_type: str, amount: int = 1) -> bool:
        """Есть ли нужное количество предмета."""
        return self.count_item(item_type) >= amount

    def has_items(self, requirements: dict) -> bool:
        """
        Есть ли все нужные предметы.
        requirements: {item_type: count, ...}
        """
        for item_type, count in requirements.items():
            if self.count_item(item_type) < count:
                return False
        return True

    def remove_items(self, requirements: dict) -> bool:
        """
        Убрать несколько типов предметов сразу.
        Возвращает True если всё удалось, False — если чего-то не хватило (ничего не забирает).
        """
        if not self.has_items(requirements):
            return False
        for item_type, count in requirements.items():
            self.remove_item(item_type, count)
        return True

    def get_first_slot_with(self, item_type: str) -> int:
        """Найти первый слот с данным предметом. Возвращает индекс или -1."""
        for i, slot in enumerate(self.slots):
            if not slot.is_empty() and slot.item_type == item_type:
                return i
        return -1

    def get_first_empty_slot(self) -> int:
        """Первый пустой слот. -1 если полон."""
        for i, slot in enumerate(self.slots):
            if slot.is_empty():
                return i
        return -1

    def is_full(self) -> bool:
        """Инвентарь полностью заполнен?"""
        return all(not slot.is_empty() for slot in self.slots)

    def is_empty(self) -> bool:
        return all(slot.is_empty() for slot in self.slots)

    def get_fill_percent(self) -> float:
        """Fraction of total stack capacity occupied, from 0 to 1."""
        if not self.slots:
            return 0.0
        return sum(slot.count / slot.max_stack for slot in self.slots if not slot.is_empty()) / len(self.slots)

    def get_all_items(self) -> dict:
        """Получить словарь {item_type: total_count}."""
        items = {}
        for slot in self.slots:
            if not slot.is_empty():
                items[slot.item_type] = items.get(slot.item_type, 0) + slot.count
        return items

    def swap_slots(self, i: int, j: int):
        """Поменять местами два слота."""
        if 0 <= i < self.size and 0 <= j < self.size:
            self.slots[i], self.slots[j] = self.slots[j], self.slots[i]

    def clear(self):
        for slot in self.slots:
            slot.clear()

    def to_dict(self) -> list:
        return [slot.to_dict() for slot in self.slots]

    def load_from_dict(self, data: list):
        """Replace inventory contents from serialized slots.

        Clear every slot first: saves may contain fewer slots than the current
        inventory (or an empty list), and retaining the old tail would duplicate
        items when loading into an existing inventory.
        """
        # Сначала собираем все новые стеки и только потом меняем слоты:
        # битый элемент не должен оставлять инвентарь очищенным/половинным.
        loaded = [ItemStack.from_dict(slot_data)
                  for slot_data in (data or [])[:self.size]] \
            if isinstance(data, (list, tuple)) else []
        self.clear()
        for i, stack in enumerate(loaded):
            self.slots[i] = stack

    def __repr__(self):
        items = self.get_all_items()
        return f"Inventory({self.size} slots, {items})"