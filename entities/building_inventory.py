"""Adapters for the different item buffers used by factory buildings.

The simulation predates a single inventory type: some buildings keep a list,
others a dictionary or a numeric fuel reserve.  This adapter presents those
stores as stable, draggable UI cells while mutating the original buffers so
belts, inserters, crafting and save files keep using their existing APIs.
"""
from collections import Counter
from dataclasses import dataclass
import math

from config import ItemType, MAX_STACK_SIZE
from entities.inventory import Inventory
from buildings.assembler import Assembler
from buildings.boiler import Boiler
from buildings.conveyor import Conveyor, Splitter
from buildings.drill import DrillBurner, DrillElectric
from buildings.furnace import (
    FurnaceStone, FurnaceElectric, FURNACE_RECIPES, FURNACE_INPUT_COUNTS,
)
from buildings.inserter import Inserter
from buildings.lab import Lab
from buildings.oil_buildings import ChemicalPlant
from buildings.rocket_silo import RocketSilo, ROCKET_COMPONENTS
from buildings.storage import Storage
from buildings.turrets import GunTurret


@dataclass(frozen=True)
class BuildingInventoryCell:
    """One visible input/output compartment for a building."""

    slot_id: str
    section: str
    item_type: str | None
    count: int = 0
    capacity: int = 0
    accepts: tuple = ()
    can_insert: bool = False
    can_take: bool = False
    locked: bool = False
    note: str = ""


class BuildingInventoryAdapter:
    """Expose supported building item buffers as sections of UI cells."""

    def __init__(self, building):
        self.building = building

    @staticmethod
    def _counts(items):
        return Counter(item for item in items if item)

    @staticmethod
    def _buffer_cells(section, counts, allowed=(), capacity=0,
                      can_insert=False, can_take=True, locked=False,
                      note=""):
        types = list(allowed)
        types.extend(item for item in counts if item not in types)
        if not types:
            types = [None]
        cells = []
        for index, item_type in enumerate(types):
            cells.append(BuildingInventoryCell(
                f"{section}:{item_type or index}", section, item_type,
                int(counts.get(item_type, 0)), int(capacity),
                tuple(allowed), bool(can_insert and
                                     (not allowed or item_type in allowed)),
                bool(can_take and not locked and
                     counts.get(item_type, 0) > 0),
                bool(locked), note,
            ))
        return cells

    @staticmethod
    def _inventory_cells(inventory, section="storage"):
        cells = []
        for index, stack in enumerate(inventory.slots):
            item_type = None if stack.is_empty() else stack.item_type
            cells.append(BuildingInventoryCell(
                f"{section}:{index}", section, item_type,
                stack.count if item_type else 0, stack.max_stack,
                (), True, bool(item_type), False,
            ))
        return cells

    def _fuel_cells(self, accepted, buffer, capacity, locked=False,
                    active_type=None, remaining=0.0):
        counts = self._counts(buffer)
        cells = self._buffer_cells(
            'fuel', counts, accepted, capacity,
            can_insert=True, can_take=not locked, locked=locked,
        )
        if remaining > 0:
            cells.append(BuildingInventoryCell(
                'fuel:active', 'fuel', active_type or ItemType.COAL,
                1, 1, (), False, False, True,
                f"Burning · {remaining:.1f}",
            ))
        return cells

    @staticmethod
    def _list_cells(section, items, capacity, can_insert=False,
                    can_take=True, locked=False, accepts=()):
        counts = Counter(items)
        # Output lists can contain more than one product type, so group each
        # type into a stack while preserving total counts in the source list.
        return BuildingInventoryAdapter._buffer_cells(
            section, counts, accepts, capacity, can_insert, can_take, locked,
        )

    def sections(self):
        """Return ordered {key, cells} sections for the right-hand UI pane."""
        building = self.building
        sections = []

        if isinstance(building, Storage) or isinstance(
                getattr(building, 'inventory', None), Inventory):
            sections.append({
                'key': 'storage',
                'cells': self._inventory_cells(building.inventory),
            })
            return sections

        if isinstance(building, (FurnaceStone, FurnaceElectric)):
            locked = building.current_recipe is not None
            counts = self._counts(building.input_buffer)
            if building.current_recipe:
                input_type = building.current_recipe[0]
                counts[input_type] += FURNACE_INPUT_COUNTS.get(input_type, 1)
            sections.append({
                'key': 'input',
                'cells': self._buffer_cells(
                    'input', counts, tuple(FURNACE_RECIPES),
                    building.input_max, True, True, locked,
                    'Processing' if locked else '',
                ),
            })
            if isinstance(building, FurnaceStone):
                sections.append({
                    'key': 'fuel',
                    'cells': self._fuel_cells(
                        (ItemType.COAL, ItemType.WOOD), building.fuel_buffer,
                        building.fuel_max, locked,
                        building.burning_fuel_type, building.fuel,
                    ),
                })
            sections.append({
                'key': 'output',
                'cells': self._list_cells(
                    'output', building.output_buffer, building.output_max,
                    can_take=True,
                ),
            })
            return sections

        if isinstance(building, DrillBurner):
            sections.append({
                'key': 'fuel',
                'cells': self._fuel_cells(
                    (ItemType.COAL,), building.fuel_buffer, building.fuel_max,
                    building.is_working, ItemType.COAL, building.fuel,
                ),
            })
            sections.append({
                'key': 'output',
                'cells': self._list_cells(
                    'output', building.output_buffer, building.output_max,
                    can_take=True,
                ),
            })
            return sections

        if isinstance(building, DrillElectric):
            sections.append({
                'key': 'output',
                'cells': self._list_cells(
                    'output', building.output_buffer, building.output_max,
                    can_take=True,
                ),
            })
            return sections

        if isinstance(building, Boiler):
            sections.append({
                'key': 'fuel',
                'cells': self._fuel_cells(
                    (ItemType.COAL,), building.fuel_buffer, building.fuel_max,
                    building.is_working, ItemType.COAL, building.fuel,
                ),
            })
            return sections

        if isinstance(building, Assembler):
            recipe = building.recipe_data or {}
            allowed = tuple(recipe.get('ingredients', {}).keys())
            counts = Counter({
                item: int(amount) for item, amount in building.input_buffer.items()
                if amount > 0
            })
            if building._is_crafting and recipe:
                counts.update(recipe.get('ingredients', {}))
            sections.append({
                'key': 'input',
                'cells': self._buffer_cells(
                    'input', counts, allowed,
                    max(1, building.input_max_per_type), True, True,
                    building._is_crafting,
                    'Processing' if building._is_crafting else '',
                ),
            })
            sections.append({
                'key': 'output',
                'cells': self._list_cells(
                    'output', building.output_buffer, building.output_max,
                    can_take=True,
                ),
            })
            return sections

        if isinstance(building, Lab):
            sections.append({
                'key': 'packs',
                'cells': self._buffer_cells(
                    'packs', building.pack_buffer, building.ACCEPTED_PACKS,
                    building.pack_max, True, True,
                ),
            })
            return sections

        if isinstance(building, ChemicalPlant):
            allowed = ((building.recipe.get('input_solid'),)
                       if building.recipe and building.recipe.get('input_solid')
                       else ())
            counts = self._counts(building.solid_buffer)
            if building._is_crafting and allowed:
                counts[allowed[0]] += 1
            sections.append({
                'key': 'input',
                'cells': self._buffer_cells(
                    'input', counts, allowed, building.solid_max, True, True,
                    building._is_crafting,
                    'Processing' if building._is_crafting else '',
                ),
            })
            sections.append({
                'key': 'output',
                'cells': self._list_cells(
                    'output', building.output_buffer, building.output_max,
                    can_take=True,
                ),
            })
            return sections

        if isinstance(building, Conveyor):
            cells = []
            for index in range(building.MAX_ITEMS):
                item = building.items[index] if index < len(building.items) else None
                item_type = item.item_type if item else None
                cells.append(BuildingInventoryCell(
                    f"belt:{index}", 'belt', item_type, 1 if item_type else 0,
                    1, (), item is None, item is not None,
                ))
            sections.append({'key': 'belt', 'cells': cells})
            return sections

        if isinstance(building, Splitter):
            cells = []
            for index in range(8):
                item_type = (building.input_buffer[index]
                             if index < len(building.input_buffer) else None)
                cells.append(BuildingInventoryCell(
                    f"buffer:{index}", 'buffer', item_type,
                    1 if item_type else 0, 1, (), item_type is None,
                    item_type is not None,
                ))
            sections.append({'key': 'buffer', 'cells': cells})
            return sections

        if isinstance(building, Inserter):
            item_type = building.held_item
            sections.append({
                'key': 'output',
                'cells': [BuildingInventoryCell(
                    'held:0', 'held', item_type, 1 if item_type else 0,
                    1, (), False, bool(item_type),
                )],
            })
            return sections

        if isinstance(building, RocketSilo):
            cells = []
            for component, info in ROCKET_COMPONENTS.items():
                cells.append(BuildingInventoryCell(
                    f"component:{component}", 'component', component,
                    int(building.components.get(component, 0)),
                    int(info['needed']), (component,),
                    building.phase == building.PHASE_BUILDING,
                    building.phase == building.PHASE_BUILDING and
                    building.components.get(component, 0) > 0,
                    building.phase != building.PHASE_BUILDING,
                ))
            sections.append({'key': 'components', 'cells': cells})
            return sections

        if isinstance(building, GunTurret):
            ammo_type = building.ammo_type or (
                ItemType.AMMO_AP if building.damage > 10 else ItemType.AMMO_NORMAL
            )
            sections.append({
                'key': 'ammo',
                'cells': [BuildingInventoryCell(
                    'ammo:main', 'ammo', ammo_type,
                    math.ceil(building.ammo_buffer / 10),
                    max(1, math.ceil(building.ammo_max / 10)),
                    (ItemType.AMMO_NORMAL, ItemType.AMMO_AP),
                    True, building.ammo_buffer > 0,
                    False,
                    f"{building.ammo_buffer} rounds",
                )],
            })
            return sections

        # Generic fallback for future content using the common list/dict APIs.
        input_buffer = getattr(building, 'input_buffer', None)
        output_buffer = getattr(building, 'output_buffer', None)
        if isinstance(input_buffer, (list, dict)):
            counts = (self._counts(input_buffer) if isinstance(input_buffer, list)
                      else Counter({k: v for k, v in input_buffer.items() if v}))
            sections.append({
                'key': 'input',
                'cells': self._buffer_cells('input', counts, (), MAX_STACK_SIZE, True, True),
            })
        if isinstance(output_buffer, list):
            sections.append({
                'key': 'output',
                'cells': self._list_cells('output', output_buffer, MAX_STACK_SIZE,
                                          can_take=True),
            })
        return sections

    def insert(self, cell: BuildingInventoryCell, item_type: str,
               amount: int) -> int:
        """Insert up to ``amount`` items; return the accepted quantity."""
        if amount <= 0 or not cell.can_insert:
            return 0
        if cell.accepts and item_type not in cell.accepts:
            return 0
        building = self.building

        if cell.section == 'storage' and isinstance(
                getattr(building, 'inventory', None), Inventory):
            lock = getattr(building, '_lock', None)
            def _do_insert():
                try:
                    index = int(cell.slot_id.rsplit(':', 1)[1])
                    slot = building.inventory.slots[index]
                except (ValueError, IndexError):
                    return 0
                if not slot.is_empty() and slot.item_type != item_type:
                    return 0
                added = slot.add(item_type, amount)
                if added and hasattr(building, 'mark_inventory_changed'):
                    building.mark_inventory_changed()
                return added
            if lock is not None:
                with lock:
                    return _do_insert()
            return _do_insert()

        accepted = 0
        for _ in range(int(amount)):
            if cell.section == 'belt' and isinstance(building, Conveyor):
                ok = building.accept_item(item_type)
            elif cell.section == 'buffer' and isinstance(building, Splitter):
                ok = building.accept_item(item_type)
            elif cell.section == 'ammo' and isinstance(building, GunTurret):
                ok = building.accept_input(item_type)
            elif cell.section in ('input', 'fuel', 'packs', 'component'):
                accept = getattr(building, 'accept_input', None)
                ok = bool(accept and accept(item_type))
            else:
                ok = False
            if not ok:
                break
            accepted += 1
        return accepted

    @staticmethod
    def _remove_from_list(buffer, item_type, amount):
        removed = 0
        while removed < amount:
            try:
                buffer.remove(item_type)
            except ValueError:
                break
            removed += 1
        return removed

    def take(self, cell: BuildingInventoryCell, amount: int | None = None):
        """Remove items from a cell; return ``(type, count)`` or ``(None, 0)``."""
        if not cell.can_take or cell.locked or cell.count <= 0:
            return None, 0
        item_type = cell.item_type
        requested = cell.count if amount is None else max(0, int(amount))
        requested = min(requested, cell.count)
        if not item_type or requested <= 0:
            return None, 0
        building = self.building

        if cell.section == 'storage' and isinstance(
                getattr(building, 'inventory', None), Inventory):
            lock = getattr(building, '_lock', None)
            def _do_take():
                try:
                    index = int(cell.slot_id.rsplit(':', 1)[1])
                    slot = building.inventory.slots[index]
                except (ValueError, IndexError):
                    return None, 0
                actual_type = slot.item_type
                removed = slot.remove(requested)
                if removed and hasattr(building, 'mark_inventory_changed'):
                    building.mark_inventory_changed()
                return (actual_type, removed) if removed else (None, 0)
            if lock is not None:
                with lock:
                    return _do_take()
            return _do_take()

        if cell.section in ('input', 'output', 'fuel', 'packs', 'component'):
            attr = {
                'input': ('input_buffer', 'solid_buffer'),
                'output': ('output_buffer',),
                'fuel': ('fuel_buffer',),
                'packs': ('pack_buffer',),
                'component': ('components',),
            }.get(cell.section, ())
            for name in attr:
                buffer = getattr(building, name, None)
                if isinstance(buffer, list):
                    removed = self._remove_from_list(buffer, item_type, requested)
                    return (item_type, removed) if removed else (None, 0)
                if isinstance(buffer, dict):
                    current = int(buffer.get(item_type, 0))
                    removed = min(current, requested)
                    if removed:
                        buffer[item_type] = current - removed
                    return (item_type, removed) if removed else (None, 0)

        if cell.section == 'belt' and isinstance(building, Conveyor):
            try:
                index = int(cell.slot_id.rsplit(':', 1)[1])
                item = building.items[index]
            except (ValueError, IndexError):
                return None, 0
            if item.item_type != item_type:
                return None, 0
            building.items.pop(index)
            return item_type, 1

        if cell.section == 'buffer' and isinstance(building, Splitter):
            try:
                index = int(cell.slot_id.rsplit(':', 1)[1])
                actual_type = building.input_buffer[index]
            except (ValueError, IndexError):
                return None, 0
            if actual_type != item_type:
                return None, 0
            building.input_buffer.pop(index)
            return item_type, 1

        if cell.section == 'held' and isinstance(building, Inserter):
            if building.held_item != item_type:
                return None, 0
            building.held_item = None
            return item_type, 1

        if cell.section == 'ammo' and isinstance(building, GunTurret):
            packs = min(requested, math.ceil(building.ammo_buffer / 10))
            if packs <= 0:
                return None, 0
            building.ammo_buffer = max(
                0, building.ammo_buffer - packs * 10
            )
            if building.ammo_buffer <= 0:
                building.ammo_type = None
                building.damage = 10
            return item_type, packs

        return None, 0

    def dismantle_contents(self) -> list[tuple[str, int]]:
        """Snapshot transferable items that should spill when this building dies.

        Fuel already accepted by a stone furnace is intentionally excluded,
        matching its special dismantling rule; an in-progress target is still
        returned as raw input so it is not destroyed with the structure.
        """
        building = self.building
        items = Counter()

        def add_list(values):
            items.update(item for item in values if item)

        inventory = getattr(building, 'inventory', None)
        if isinstance(inventory, Inventory):
            items.update(inventory.get_all_items())

        if isinstance(building, FurnaceStone):
            add_list(building.input_buffer)
            add_list(building.output_buffer)
            if building.current_recipe:
                input_type = building.current_recipe[0]
                items[input_type] += FURNACE_INPUT_COUNTS.get(input_type, 1)
            # All fuel, including queued fuel and remaining burn, is lost.
        elif isinstance(building, FurnaceElectric):
            add_list(building.input_buffer)
            add_list(building.output_buffer)
            if building.current_recipe:
                input_type = building.current_recipe[0]
                items[input_type] += FURNACE_INPUT_COUNTS.get(input_type, 1)
        elif isinstance(building, DrillBurner):
            add_list(building.output_buffer)
            add_list(building.fuel_buffer)
            if building.fuel > 0:
                items[ItemType.COAL] += math.ceil(building.fuel)
        elif isinstance(building, DrillElectric):
            add_list(building.output_buffer)
        elif isinstance(building, Boiler):
            add_list(building.fuel_buffer)
            if building.fuel > 0:
                items[ItemType.COAL] += math.ceil(building.fuel)
        elif isinstance(building, Assembler):
            items.update({key: count for key, count in building.input_buffer.items()
                          if count > 0})
            add_list(building.output_buffer)
            if building._is_crafting and building.recipe_data:
                items.update(building.recipe_data.get('ingredients', {}))
        elif isinstance(building, Lab):
            items.update({key: count for key, count in building.pack_buffer.items()
                          if count > 0})
        elif isinstance(building, ChemicalPlant):
            add_list(building.solid_buffer)
            add_list(building.output_buffer)
            if building._is_crafting and building.recipe:
                active = building.recipe.get('input_solid')
                if active:
                    items[active] += 1
        elif isinstance(building, Conveyor):
            add_list(item.item_type for item in building.items)
        elif isinstance(building, Splitter):
            add_list(building.input_buffer)
        elif isinstance(building, Inserter):
            if building.held_item:
                items[building.held_item] += 1
        elif isinstance(building, RocketSilo):
            items.update({key: count for key, count in building.components.items()
                          if count > 0})
        elif isinstance(building, GunTurret):
            ammo_type = building.ammo_type or (
                ItemType.AMMO_AP if building.damage > 10 else ItemType.AMMO_NORMAL
            )
            # Recover the partly used ten-round package as one ammo item;
            # the item remains the indivisible inventory unit.
            packs = math.ceil(building.ammo_buffer / 10)
            if packs:
                items[ammo_type] += packs

        return [(item_type, int(count)) for item_type, count in items.items()
                if item_type and count > 0]


def building_dismantle_contents(building) -> list[tuple[str, int]]:
    """Public helper used before ``Grid.remove_building`` clears buffers."""
    return BuildingInventoryAdapter(building).dismantle_contents()
