"""Reachable, two-pane building inventory and configuration UI."""
import math

import pygame

from config import Colors, ItemType, RECIPES, HOTBAR_SLOTS, MAX_STACK_SIZE
from entities.building_inventory import BuildingInventoryAdapter
from entities.items import get_item_name, get_item_icon
from renderer.lucide_icons import get_lucide_icon
from utils import draw_text, create_font, draw_progress_bar, scale_ui
from buildings.assembler import Assembler
from buildings.inserter import Inserter
from buildings.lab import Lab
from buildings.oil_buildings import ChemicalPlant
from buildings.furnace import FurnaceStone, FurnaceElectric


TEXT = {
    'ru': {
        'player': 'ИНВЕНТАРЬ ИГРОКА', 'building': 'ЗДАНИЕ',
        'equipment': 'Экипировка', 'weapon': 'Оружие', 'armor': 'Броня',
        'axe': 'Топор', 'pickaxe': 'Кирка',
        'items': 'Предметы', 'settings': 'Настройки', 'close': 'Закрыть',
        'empty': 'Пусто', 'no_items': 'В здании нет предметов',
        'storage': 'Склад', 'input': 'Вход', 'fuel': 'Топливо',
        'output': 'Выход', 'packs': 'Научные пакеты', 'belt': 'Лента',
        'buffer': 'Буфер', 'components': 'Компоненты ракеты',
        'ammo': 'Боеприпасы', 'held': 'Предмет в руке',
        'processing': 'В обработке', 'working': 'Работает',
        'idle': 'Простаивает', 'health': 'Прочность',
        'recipe': 'Рецепт', 'current': 'Текущий',
        'choose_recipe': 'Выберите рецепт', 'no_recipe': 'Нет рецепта',
        'filter': 'Фильтр', 'none': 'Нет',
        'recipe_error': 'Нет места для возврата предметов',
        'scroll': 'Колесо: прокрутка',
        'hint': 'ЛКМ: взять / положить • ПКМ: один / половина • Перетаскивайте между панелями • E / Esc: закрыть',
    },
    'en': {
        'player': 'PLAYER INVENTORY', 'building': 'BUILDING',
        'equipment': 'Equipment', 'weapon': 'Weapon', 'armor': 'Armor',
        'axe': 'Axe', 'pickaxe': 'Pickaxe',
        'items': 'Items', 'settings': 'Settings', 'close': 'Close',
        'empty': 'Empty', 'no_items': 'This building has no item storage',
        'storage': 'Storage', 'input': 'Input', 'fuel': 'Fuel',
        'output': 'Output', 'packs': 'Science packs', 'belt': 'Belt items',
        'buffer': 'Input buffer', 'components': 'Rocket components',
        'ammo': 'Ammunition', 'held': 'Held item',
        'processing': 'Processing', 'working': 'Working',
        'idle': 'Idle', 'health': 'Health',
        'recipe': 'Recipe', 'current': 'Current',
        'choose_recipe': 'Choose a recipe', 'no_recipe': 'No recipe',
        'filter': 'Filter', 'none': 'None',
        'recipe_error': 'No room to return buffered items',
        'scroll': 'Mouse wheel: scroll',
        'hint': 'Left click: pick / place • Right click: one / half • Drag between panes • E / Esc: close',
    },
}

EQUIPMENT_SLOTS = ('weapon', 'armor', 'axe', 'pickaxe')
EQUIPMENT_TYPES = {
    'weapon': (ItemType.PISTOL, ItemType.RIFLE),
    'armor': (ItemType.ARMOR_LIGHT, ItemType.ARMOR_HEAVY),
    'axe': (ItemType.AXE,),
    'pickaxe': (ItemType.PICKAXE,),
}
EQUIPMENT_ICONS = {
    'weapon': 'sword', 'armor': 'shield', 'axe': 'axe', 'pickaxe': 'pickaxe',
}
COMMON_FILTER_ITEMS = (
    ItemType.IRON_ORE, ItemType.COPPER_ORE, ItemType.COAL,
    ItemType.IRON_PLATE, ItemType.COPPER_PLATE, ItemType.STEEL_PLATE,
    ItemType.COPPER_WIRE, ItemType.IRON_GEAR, ItemType.CIRCUIT_GREEN,
    ItemType.CIRCUIT_RED, ItemType.AMMO_NORMAL,
)


class BuildingUI:
    """A modal player/building inventory with optional building settings."""

    def __init__(self, game):
        self.game = game
        self.refresh_fonts()
        self.target_building = None
        self.visible = False
        self.view = 'inventory'
        self.recipe_scroll = 0
        self.inventory_scroll = 0
        self.recipe_error = False
        self.hovered_player_slot = -1
        self._hit_building_cells = []
        self._cached_layout = None
        # These methods provide the same equipment rules as the inventory
        # screen; they are used only for click transfers, never for rendering.
        from ui.inventory_ui import InventoryUI
        self._inventory_logic = object.__new__(InventoryUI)
        self._inventory_logic.game = game

    def refresh_fonts(self):
        self.font = create_font(14)
        self.font_small = create_font(11)
        self.font_tiny = create_font(9)
        self.font_title = create_font(17, bold=True)

    def text(self, key):
        language = getattr(self.game, 'settings', {}).get('language', 'en')
        return TEXT.get(language, TEXT['en']).get(key, key)

    @staticmethod
    def _has_settings(building):
        return isinstance(building, (Assembler, ChemicalPlant)) or (
            isinstance(building, Inserter) and building.is_filter
        )

    def open(self, building):
        self.target_building = building
        self.visible = True
        self.view = 'inventory'
        self.recipe_scroll = 0
        self.inventory_scroll = 0
        self.recipe_error = False
        self._cached_layout = None

    def close(self):
        player = getattr(self.game, 'player', None)
        cursor = getattr(player, 'cursor_stack', None) if player else None
        if cursor is not None and not cursor.is_empty():
            dropper = getattr(self.game, '_drop_cursor_item', None)
            if callable(dropper):
                dropper(player)
        self.target_building = None
        self.visible = False
        self._hit_building_cells = []
        self._cached_layout = None

    @staticmethod
    def _assembler_recipes():
        return [key for key, recipe in RECIPES.items()
                if recipe.get('building') in ('assembler', 'hand', None)]

    def _recipes(self):
        """Рецепты, доступные открытому зданию."""
        if isinstance(self.target_building, ChemicalPlant):
            return list(ChemicalPlant.CHEM_RECIPES)
        return self._assembler_recipes()

    @staticmethod
    def _selected_recipe(building):
        if isinstance(building, ChemicalPlant):
            return building.selected_recipe_key
        return building.selected_recipe

    def _layout(self, surface=None):
        surface = surface or self.game.screen
        sw, sh = surface.get_size()
        margin = max(10, min(24, int(sw * 0.02)))
        top = max(22, int(sh * 0.045))
        bottom = sh - margin
        gap = max(8, int(sw * 0.012))
        content_w = max(1, sw - margin * 2 - gap)
        left_w = int(content_w * 0.57)
        min_right = min(250, max(190, content_w // 3))
        left_w = min(left_w, content_w - min_right)
        right_w = content_w - left_w
        left = pygame.Rect(margin, top, left_w, max(1, bottom - top))
        right = pygame.Rect(left.right + gap, top, right_w,
                            max(1, bottom - top))

        gear_w = max(64, min(128, int(left.w * 0.24)))
        gear_gap = max(5, scale_ui(7))
        grid_x = left.x + scale_ui(12)
        grid_y = left.y + scale_ui(48)
        grid_w = max(50, left.w - scale_ui(24) - gear_w - gear_gap)
        cols = 8 if grid_w >= scale_ui(430) else 5
        inventory = self.game.player.inventory
        rows = max(1, math.ceil(inventory.size / cols))
        slot_gap = max(2, scale_ui(4))
        grid_height = max(1, left.bottom - scale_ui(16) - grid_y)
        slot = max(12, min(
            scale_ui(64),
            (grid_w - (cols - 1) * slot_gap) // cols,
            (grid_height - (rows - 1) * slot_gap) // rows,
        ))
        player_slots = []
        for index in range(inventory.size):
            x = grid_x + (index % cols) * (slot + slot_gap)
            y = grid_y + (index // cols) * (slot + slot_gap)
            player_slots.append(pygame.Rect(x, y, slot, slot))

        gear_x = grid_x + grid_w + gear_gap
        equipment_title_y = grid_y
        equipment_top = grid_y + scale_ui(21)
        equipment_bottom = left.bottom - scale_ui(12)
        gear_h = max(20, min(
            scale_ui(68),
            (equipment_bottom - equipment_top - 3 * scale_ui(6)) // 4,
        ))
        equipment_rects = []
        for index, slot_name in enumerate(EQUIPMENT_SLOTS):
            equipment_rects.append((
                slot_name,
                pygame.Rect(gear_x,
                            equipment_top + index * (gear_h + scale_ui(6)),
                            gear_w, gear_h),
            ))

        close_rect = pygame.Rect(
            right.right - scale_ui(40), right.y + scale_ui(8),
            scale_ui(30), scale_ui(30),
        )
        settings_rect = None
        if self.target_building and self._has_settings(self.target_building):
            settings_rect = pygame.Rect(
                close_rect.x - scale_ui(36), close_rect.y,
                scale_ui(30), scale_ui(30),
            )
        tab_rect = pygame.Rect(right.x + scale_ui(12),
                               right.y + scale_ui(43),
                               max(1, right.w - scale_ui(24)),
                               scale_ui(28))
        content_rect = pygame.Rect(
            right.x + scale_ui(12), right.y + scale_ui(80),
            max(1, right.w - scale_ui(24)),
            max(1, right.bottom - scale_ui(38) -
                (right.y + scale_ui(80))),
        )
        return {
            'left': left, 'right': right, 'grid_x': grid_x,
            'grid_y': grid_y, 'grid_w': grid_w, 'cols': cols,
            'rows': rows, 'slot': slot, 'slot_gap': slot_gap,
            'player_slots': player_slots,
            'equipment_title_y': equipment_title_y,
            'equipment_rects': equipment_rects,
            'close': close_rect, 'settings': settings_rect,
            'tab': tab_rect, 'content': content_rect,
        }

    def _sections(self):
        if self.target_building is None:
            return []
        return BuildingInventoryAdapter(self.target_building).sections()

    @staticmethod
    def _section_title(key):
        return {
            'storage': 'storage', 'input': 'input', 'fuel': 'fuel',
            'output': 'output', 'packs': 'packs', 'belt': 'belt',
            'buffer': 'buffer', 'components': 'components', 'ammo': 'ammo',
        }.get(key, key)

    def _place_building_cells(self, layout):
        content = layout['content']
        adapter_sections = self._sections()
        cell_size = max(22, min(scale_ui(48), (content.w - 8 * 4) // 5))
        cell_gap = max(3, scale_ui(4))
        columns = max(1, (content.w + cell_gap) // (cell_size + cell_gap))
        y = content.y - self.inventory_scroll
        placed = []
        for section in adapter_sections:
            title_h = scale_ui(22)
            y += title_h
            cells = section['cells']
            for index, cell in enumerate(cells):
                row, column = divmod(index, columns)
                rect = pygame.Rect(
                    content.x + column * (cell_size + cell_gap),
                    y + row * (cell_size + cell_gap),
                    cell_size, cell_size,
                )
                placed.append((cell, rect))
            rows = max(1, math.ceil(len(cells) / columns))
            y += rows * (cell_size + cell_gap) + scale_ui(8)
        self._hit_building_cells = placed
        self._building_content_height = y - content.y + self.inventory_scroll
        self._building_scroll_max = max(
            0, self._building_content_height - content.h
        )
        if self.inventory_scroll > self._building_scroll_max:
            self.inventory_scroll = self._building_scroll_max
            return self._place_building_cells(layout)
        return adapter_sections, cell_size

    def _recipe_layout(self, layout):
        content = layout['content']
        row_h = max(22, scale_ui(28))
        start_y = content.y + scale_ui(32)
        visible = max(1, (content.bottom - start_y) // row_h)
        recipes = self._recipes()
        self.recipe_scroll = max(
            0, min(self.recipe_scroll, max(0, len(recipes) - visible))
        )
        rows = []
        for index, item_type in enumerate(
                recipes[self.recipe_scroll:self.recipe_scroll + visible]):
            rect = pygame.Rect(
                content.x, start_y + index * row_h,
                content.w, row_h - 2,
            )
            rows.append((item_type, rect))
        return recipes, rows, row_h

    def _filter_layout(self, layout):
        content = layout['content']
        row_h = max(22, scale_ui(28))
        start_y = content.y + scale_ui(48)
        rows = []
        for index, item_type in enumerate(COMMON_FILTER_ITEMS):
            rect = pygame.Rect(content.x, start_y + index * row_h,
                               content.w, row_h - 2)
            if rect.y >= content.bottom:
                break
            rows.append((item_type, rect))
        return rows

    def handle_input(self, inp):
        if not self.visible or self.target_building is None:
            return
        if inp.is_action('escape') or inp.is_action('interact'):
            self.close()
            return
        range_check = getattr(self.game, '_building_in_interaction_range', None)
        if callable(range_check) and not range_check(self.target_building):
            self.close()
            return

        layout = self._layout()
        if layout['content'].collidepoint(inp.mouse_screen):
            wheel = getattr(inp, 'mouse_wheel', 0)
            if wheel:
                if self.view == 'inventory':
                    sections, _ = self._place_building_cells(layout)
                    del sections
                    self.inventory_scroll = max(
                        0, min(self._building_scroll_max,
                               self.inventory_scroll - wheel * scale_ui(48)),
                    )
                elif isinstance(self.target_building,
                                (Assembler, ChemicalPlant)):
                    self.recipe_scroll = max(
                        0, self.recipe_scroll - wheel * 2
                    )

        self.hovered_player_slot = self._player_slot_at(
            inp.mouse_screen, layout
        )
        if not inp.mouse_left_pressed and not inp.mouse_right_pressed:
            return

        mx, my = inp.mouse_screen
        if layout['close'].collidepoint(mx, my):
            self.close()
            return
        if layout['settings'] and layout['settings'].collidepoint(mx, my):
            self.view = 'settings' if self.view == 'inventory' else 'inventory'
            return

        if layout['tab'].collidepoint(mx, my):
            return

        player_slot = self._player_slot_at((mx, my), layout)
        if player_slot >= 0:
            self._handle_player_slot(player_slot, inp.mouse_right_pressed)
            return

        equipment_slot = self._equipment_at((mx, my), layout)
        if equipment_slot:
            if inp.mouse_right_pressed:
                self._inventory_logic._right_click_equipment(
                    self.game.player, equipment_slot
                )
            else:
                self._inventory_logic._left_click_equipment(
                    self.game.player, equipment_slot
                )
            return

        if self.view == 'inventory':
            self._place_building_cells(layout)
            for cell, rect in self._hit_building_cells:
                if rect.collidepoint(mx, my):
                    self._handle_building_cell(
                        cell, inp.mouse_right_pressed
                    )
                    return
        else:
            self._handle_settings_click(mx, my, layout)

    def _player_slot_at(self, pos, layout):
        for index, rect in enumerate(layout['player_slots']):
            if rect.collidepoint(pos):
                return index
        return -1

    @staticmethod
    def _equipment_at(pos, layout):
        for name, rect in layout['equipment_rects']:
            if rect.collidepoint(pos):
                return name
        return None

    def _sync_player_selection(self):
        player = self.game.player
        sync = getattr(player, 'sync_hotbar_selection', None)
        if callable(sync):
            sync()
        game_input = getattr(self.game, 'input', None)
        sync_build = getattr(game_input, 'sync_build_selection', None)
        if callable(sync_build):
            # Режим строительства следует за выбранным стеком: перенос
            # предметов в инвентаре не должен оставлять «залипший» призрак
            # или терять его, когда стек снова наполнен.
            sync_build(getattr(player, 'selected_item', None))

    def _handle_player_slot(self, index, right_click=False):
        player = self.game.player
        cursor = player.cursor_stack
        slot = player.inventory.slots[index]
        if right_click:
            if cursor.is_empty():
                if slot.is_empty():
                    return
                amount = (slot.count + 1) // 2
                cursor.item_type = slot.item_type
                cursor.count = amount
                cursor.max_stack = slot.max_stack
                slot.remove(amount)
            elif slot.is_empty() or slot.item_type == cursor.item_type:
                added = slot.add(cursor.item_type, 1)
                if added:
                    cursor.remove(added)
        elif cursor.is_empty():
            if slot.is_empty():
                return
            cursor.item_type, cursor.count = slot.item_type, slot.count
            cursor.max_stack = slot.max_stack
            slot.clear()
        elif slot.is_empty():
            slot.item_type, slot.count = cursor.item_type, cursor.count
            slot.max_stack = cursor.max_stack
            cursor.clear()
        elif slot.item_type == cursor.item_type:
            cursor.remove(slot.add(cursor.item_type, cursor.count))
        else:
            old = (slot.item_type, slot.count, slot.max_stack)
            slot.item_type, slot.count, slot.max_stack = (
                cursor.item_type, cursor.count, cursor.max_stack
            )
            cursor.item_type, cursor.count, cursor.max_stack = old
        self._sync_player_selection()

    def _handle_building_cell(self, cell, right_click=False):
        player = self.game.player
        cursor = player.cursor_stack
        client = getattr(self.game, 'network_client', None)
        if (client is not None and
                getattr(self.target_building, 'item_type', None) == 'chest' and
                hasattr(client, 'request_chest_transfer')):
            try:
                slot_idx = int(cell.slot_id.rsplit(':', 1)[1])
            except (ValueError, IndexError):
                return
            chest = self.target_building
            if cursor.is_empty():
                if not cell.can_take or cell.count <= 0:
                    return
                if (hasattr(client, 'has_pending_chest_slot') and
                        client.has_pending_chest_slot(chest.tx, chest.ty, slot_idx)):
                    return
                amount = max(1, (cell.count + 1) // 2) if right_click else cell.count
                client.request_chest_transfer(
                    'take', chest.tx, chest.ty, slot_idx, cell.item_type, amount
                )
                return

            if not cell.can_insert:
                return
            if cell.item_type and cell.item_type != cursor.item_type:
                return
            amount = 1 if right_click else cursor.count
            if amount <= 0:
                return
            item_type = cursor.item_type
            req_id = client.request_chest_transfer(
                'insert', chest.tx, chest.ty, slot_idx, item_type, amount
            )
            if req_id is not None:
                cursor.remove(amount)
            return

        adapter = BuildingInventoryAdapter(self.target_building)
        if cursor.is_empty():
            if not cell.can_take:
                return
            amount = cell.count
            if right_click:
                amount = max(1, (amount + 1) // 2)
            item_type, count = adapter.take(cell, amount)
            if count:
                cursor.item_type = item_type
                cursor.count = count
                cursor.max_stack = MAX_STACK_SIZE
            return

        amount = 1 if right_click else cursor.count
        accepted = adapter.insert(cell, cursor.item_type, amount)
        if accepted:
            cursor.remove(accepted)

    def _handle_settings_click(self, mx, my, layout):
        building = self.target_building
        if isinstance(building, (Assembler, ChemicalPlant)):
            recipes, rows, _ = self._recipe_layout(layout)
            for item_type, rect in rows:
                if rect.collidepoint(mx, my):
                    self.recipe_error = not building.change_recipe(
                        item_type, self.game.player.inventory
                    )
                    self._sync_player_selection()
                    return
        elif isinstance(building, Inserter) and building.is_filter:
            for item_type, rect in self._filter_layout(layout):
                if rect.collidepoint(mx, my):
                    building.set_filter(item_type)
                    return

    def _handle_click(self, mx, my):
        """Compatibility entry point used by tests and click dispatch."""
        layout = self._layout()
        if self.view == 'settings':
            self._handle_settings_click(mx, my, layout)
            return
        self._place_building_cells(layout)
        for cell, rect in self._hit_building_cells:
            if rect.collidepoint(mx, my):
                self._handle_building_cell(cell)
                return

    def render(self, surface):
        if not self.visible or self.target_building is None:
            return
        layout = self._layout(surface)
        sw, sh = surface.get_size()
        overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
        overlay.fill((4, 7, 11, 205))
        surface.blit(overlay, (0, 0))

        left, right = layout['left'], layout['right']
        for panel in (left, right):
            pygame.draw.rect(surface, Colors.UI_PANEL, panel, border_radius=7)
            pygame.draw.rect(surface, Colors.UI_BORDER, panel, 2,
                             border_radius=7)

        player = self.game.player
        draw_text(surface, self.text('player'), left.x + scale_ui(12),
                  left.y + scale_ui(10), self.font_title,
                  Colors.UI_HIGHLIGHT)
        draw_text(surface, self.text('equipment'),
                  left.x + layout['grid_w'] + scale_ui(28),
                  layout['equipment_title_y'], self.font_small,
                  Colors.UI_HIGHLIGHT)
        self._render_player_inventory(surface, player, layout)
        self._render_equipment(surface, player, layout)
        self._render_building_panel(surface, right, layout)
        draw_text(surface, self.text('hint'), sw // 2, sh - scale_ui(12),
                  self.font_tiny, Colors.UI_TEXT_DIM, anchor='midbottom')
        self._render_cursor(surface, player, layout)

    def _render_player_inventory(self, surface, player, layout):
        for index, (rect, stack) in enumerate(zip(
                layout['player_slots'], player.inventory.slots)):
            selected = getattr(player, 'selected_hotbar_slot', -1) == index
            hovered = index == self.hovered_player_slot
            bg = Colors.UI_BUTTON_HOVER if hovered else (
                Colors.UI_SLOT_FILLED if not stack.is_empty()
                else Colors.UI_SLOT_EMPTY
            )
            pygame.draw.rect(surface, bg, rect, border_radius=3)
            pygame.draw.rect(
                surface,
                Colors.UI_HIGHLIGHT if selected else Colors.UI_BORDER,
                rect, 2 if selected else 1, border_radius=3,
            )
            if not stack.is_empty():
                icon_size = max(10, min(rect.w - 8, rect.h - 8))
                surface.blit(get_item_icon(stack.item_type, icon_size),
                             (rect.centerx - icon_size // 2,
                              rect.centery - icon_size // 2))
                if stack.count > 1:
                    draw_text(surface, str(stack.count), rect.right - 2,
                              rect.bottom - 1, self.font_tiny,
                              Colors.UI_TEXT, anchor='bottomright')
            if index < HOTBAR_SLOTS:
                draw_text(surface, str(index + 1), rect.x + 2, rect.y + 1,
                          self.font_tiny, Colors.UI_TEXT_DIM)

    def _render_equipment(self, surface, player, layout):
        for name, rect in layout['equipment_rects']:
            item_type = getattr(player, name, None)
            hovered = rect.collidepoint(self.game.input.mouse_screen)
            bg = Colors.UI_BUTTON_HOVER if hovered else Colors.UI_SLOT_EMPTY
            pygame.draw.rect(surface, bg, rect, border_radius=4)
            pygame.draw.rect(surface, Colors.UI_BORDER, rect, 1,
                             border_radius=4)
            icon_size = max(12, min(28, rect.h - 8, rect.w // 4))
            icon = (get_item_icon(item_type, icon_size) if item_type else
                    get_lucide_icon(EQUIPMENT_ICONS[name], icon_size,
                                    Colors.UI_TEXT_DIM))
            if icon is not None:
                surface.blit(icon, (rect.x + 5,
                                    rect.centery - icon_size // 2))
            label = self.text(name)
            value = get_item_name(item_type) if item_type else self.text('none')
            text_x = rect.x + icon_size + 10
            old_clip = surface.get_clip()
            surface.set_clip(rect)
            draw_text(surface, label, text_x, rect.y + 3,
                      self.font_tiny, Colors.UI_TEXT_DIM)
            draw_text(surface, value, text_x, rect.y + max(13, rect.h // 2 - 3),
                      self.font_small, Colors.UI_TEXT)
            surface.set_clip(old_clip)

    def _render_building_panel(self, surface, panel, layout):
        building = self.target_building
        name = get_item_name(building.item_type)
        draw_text(surface, name, panel.x + scale_ui(12),
                  panel.y + scale_ui(10), self.font_title,
                  Colors.UI_HIGHLIGHT)

        close = layout['close']
        self._draw_icon_button(surface, close, 'package-x', self.text('close'))
        settings_rect = layout['settings']
        if settings_rect:
            icon_name = 'settings' if self.view == 'inventory' else 'package-open'
            label = self.text('settings' if self.view == 'inventory' else 'items')
            self._draw_icon_button(surface, settings_rect, icon_name, label)

        status = (getattr(building, 'warning', '') or
                  (self.text('working') if getattr(building, 'is_working', False)
                   else self.text('idle')))
        hp = f"{self.text('health')}: {building.health:.0f}/{building.max_health:.0f}"
        draw_text(surface, hp, panel.x + scale_ui(12),
                  panel.y + scale_ui(36), self.font_tiny, Colors.UI_TEXT_DIM)
        status_color = (Colors.UI_HEALTH_GREEN if building.is_working
                        else Colors.UI_TEXT_DIM)
        draw_text(surface, status, panel.x + scale_ui(12),
                  panel.y + scale_ui(49), self.font_tiny, status_color)

        tab = layout['tab']
        pygame.draw.rect(surface, Colors.UI_BG_SOFT, tab, border_radius=4)
        pygame.draw.rect(surface, Colors.UI_BORDER_DIM, tab, 1,
                         border_radius=4)
        if self.view == 'inventory':
            title = self.text('items')
            icon_name = 'package-open'
        else:
            title = self.text('settings')
            icon_name = 'settings'
        icon = get_lucide_icon(icon_name, scale_ui(16), Colors.UI_HIGHLIGHT)
        if icon is not None:
            surface.blit(icon, (tab.x + scale_ui(8),
                                tab.centery - icon.get_height() // 2))
        draw_text(surface, title, tab.x + scale_ui(30), tab.centery,
                  self.font_small, Colors.UI_TEXT, anchor='midleft')

        if self.view == 'settings' and settings_rect:
            self._render_settings(surface, layout)
        else:
            self._render_building_inventory(surface, layout)

        if isinstance(building, (FurnaceStone, FurnaceElectric)) and building.current_recipe:
            draw_progress_bar(
                surface, panel.x + scale_ui(12), panel.bottom - scale_ui(27),
                max(1, panel.w - scale_ui(24)), scale_ui(10),
                building.smelt_progress, Colors.ORANGE_GLOW,
            )
        elif isinstance(building, Assembler) and building._is_crafting:
            draw_progress_bar(
                surface, panel.x + scale_ui(12), panel.bottom - scale_ui(27),
                max(1, panel.w - scale_ui(24)), scale_ui(10),
                building.craft_progress, Colors.UI_HIGHLIGHT,
            )
        elif isinstance(building, Lab) and building.is_researching:
            draw_progress_bar(
                surface, panel.x + scale_ui(12), panel.bottom - scale_ui(27),
                max(1, panel.w - scale_ui(24)), scale_ui(10),
                building.research_progress, Colors.UI_HIGHLIGHT,
            )

    def _render_building_inventory(self, surface, layout):
        content = layout['content']
        old_clip = surface.get_clip()
        surface.set_clip(content)
        sections, cell_size = self._place_building_cells(layout)
        y = content.y - self.inventory_scroll
        if not sections:
            draw_text(surface, self.text('no_items'), content.x,
                      content.y + scale_ui(8), self.font_small,
                      Colors.UI_TEXT_DIM)
        cell_gap = max(3, scale_ui(4))
        columns = max(1, (content.w + cell_gap) // (cell_size + cell_gap))
        for section in sections:
            draw_text(surface, self.text(self._section_title(section['key'])),
                      content.x, y, self.font_small, Colors.UI_HIGHLIGHT)
            y += scale_ui(22)
            section_ids = {cell.slot_id for cell in section['cells']}
            for cell, rect in self._hit_building_cells:
                if cell.slot_id in section_ids:
                    self._render_building_cell(surface, cell, rect, cell_size)
            rows = max(1, math.ceil(len(section['cells']) / columns))
            y += rows * (cell_size + cell_gap) + scale_ui(8)
        surface.set_clip(old_clip)
        if sections and self._building_scroll_max > 0:
            draw_text(surface, self.text('scroll'), content.right - 2,
                      content.bottom - 2, self.font_tiny,
                      Colors.UI_TEXT_DIM, anchor='bottomright')

    def _render_building_cell(self, surface, cell, rect, cell_size):
        hovered = rect.collidepoint(self.game.input.mouse_screen)
        if cell.locked:
            bg = (76, 59, 28)
        elif hovered:
            bg = Colors.UI_BUTTON_HOVER
        else:
            bg = Colors.UI_SLOT_FILLED if cell.count else Colors.UI_SLOT_EMPTY
        pygame.draw.rect(surface, bg, rect, border_radius=3)
        border = Colors.YELLOW_WARN if cell.locked else Colors.UI_BORDER
        pygame.draw.rect(surface, border, rect, 1, border_radius=3)
        if cell.item_type:
            icon_size = max(10, min(rect.w - 8, rect.h - 8))
            icon = get_item_icon(cell.item_type, icon_size).copy()
            if cell.count <= 0 or (not cell.can_insert and not cell.can_take):
                icon.set_alpha(110)
            surface.blit(icon, (rect.centerx - icon_size // 2,
                                rect.centery - icon_size // 2))
            if cell.count > 1:
                draw_text(surface, str(cell.count), rect.right - 2,
                          rect.bottom - 1, self.font_tiny,
                          Colors.UI_TEXT, anchor='bottomright')
        elif cell.can_insert:
            icon = get_lucide_icon('package-plus',
                                   max(10, min(22, rect.w - 10)),
                                   Colors.UI_TEXT_DIM)
            if icon is not None:
                surface.blit(icon, (rect.centerx - icon.get_width() // 2,
                                    rect.centery - icon.get_height() // 2))
        if cell.locked:
            lock = get_lucide_icon('shield-check', scale_ui(12),
                                   Colors.YELLOW_WARN)
            if lock is not None:
                surface.blit(lock, (rect.right - lock.get_width() - 2,
                                    rect.y + 2))
        if cell.note and hovered:
            draw_text(surface, cell.note, rect.centerx, rect.bottom - 2,
                      self.font_tiny, Colors.UI_TEXT, anchor='midbottom')

    def _render_settings(self, surface, layout):
        building = self.target_building
        content = layout['content']
        old_clip = surface.get_clip()
        surface.set_clip(content)
        if isinstance(building, (Assembler, ChemicalPlant)):
            recipes, rows, _ = self._recipe_layout(layout)
            current = self._selected_recipe(building)
            selected_name = (get_item_name(current) if current else self.text('no_recipe'))
            draw_text(surface, f"{self.text('current')}: {selected_name}",
                      content.x, content.y, self.font_small,
                      Colors.YELLOW_WARN)
            for item_type, rect in rows:
                selected = item_type == current
                pygame.draw.rect(
                    surface,
                    Colors.UI_BUTTON_HOVER if selected else Colors.UI_SLOT_EMPTY,
                    rect, border_radius=3,
                )
                surface.blit(get_item_icon(item_type, scale_ui(19)),
                             (rect.x + scale_ui(4), rect.centery - scale_ui(9)))
                draw_text(surface, get_item_name(item_type),
                          rect.x + scale_ui(29), rect.centery,
                          self.font_small, Colors.UI_TEXT, anchor='midleft')
                marker = get_lucide_icon(
                    'circle-check' if selected else 'circle-dot', scale_ui(16),
                    Colors.UI_HIGHLIGHT if selected else Colors.UI_TEXT_DIM,
                )
                if marker is not None:
                    surface.blit(marker, (rect.right - marker.get_width() - 5,
                                          rect.centery - marker.get_height() // 2))
            if not recipes:
                draw_text(surface, self.text('choose_recipe'), content.x,
                          content.y + scale_ui(28), self.font_small,
                          Colors.UI_TEXT_DIM)
            hint = (self.text('recipe_error') if self.recipe_error
                    else self.text('scroll'))
            draw_text(surface, hint, content.x, content.bottom - 2,
                      self.font_tiny,
                      Colors.RED_WARN if self.recipe_error else Colors.UI_TEXT_DIM,
                      anchor='bottomleft')
        elif isinstance(building, Inserter) and building.is_filter:
            draw_text(surface, self.text('filter'), content.x,
                      content.y, self.font_small, Colors.UI_HIGHLIGHT)
            draw_text(surface,
                      f"{self.text('current')}: " +
                      (get_item_name(building.filter_item)
                       if building.filter_item else self.text('none')),
                      content.x, content.y + scale_ui(20),
                      self.font_tiny, Colors.YELLOW_WARN)
            rows = self._filter_layout(layout)
            for item_type, rect in rows:
                selected = item_type == building.filter_item
                pygame.draw.rect(
                    surface,
                    Colors.UI_BUTTON_HOVER if selected else Colors.UI_SLOT_EMPTY,
                    rect, border_radius=3,
                )
                surface.blit(get_item_icon(item_type, scale_ui(17)),
                             (rect.x + scale_ui(4), rect.centery - scale_ui(8)))
                draw_text(surface, get_item_name(item_type),
                          rect.x + scale_ui(27), rect.centery,
                          self.font_small, Colors.UI_TEXT, anchor='midleft')
                marker = get_lucide_icon(
                    'circle-check' if selected else 'circle-dot', scale_ui(15),
                    Colors.UI_HIGHLIGHT if selected else Colors.UI_TEXT_DIM,
                )
                if marker is not None:
                    surface.blit(marker, (rect.right - marker.get_width() - 4,
                                          rect.centery - marker.get_height() // 2))
        surface.set_clip(old_clip)

    def _draw_icon_button(self, surface, rect, icon_name, tooltip):
        hovered = rect.collidepoint(self.game.input.mouse_screen)
        color = Colors.UI_BUTTON_HOVER if hovered else Colors.UI_SLOT_EMPTY
        pygame.draw.rect(surface, color, rect, border_radius=4)
        pygame.draw.rect(surface,
                         Colors.UI_HIGHLIGHT if hovered else Colors.UI_BORDER,
                         rect, 1, border_radius=4)
        icon_size = max(12, min(scale_ui(20), rect.h - 8))
        icon = get_lucide_icon(icon_name, icon_size,
                               Colors.UI_HIGHLIGHT if hovered else Colors.UI_TEXT)
        if icon is not None:
            surface.blit(icon, (rect.centerx - icon_size // 2,
                                rect.centery - icon_size // 2))
        if hovered and tooltip:
            draw_text(surface, tooltip, rect.centerx, rect.bottom + 3,
                      self.font_tiny, Colors.UI_TEXT, anchor='midtop')

    def _render_cursor(self, surface, player, layout):
        cursor = getattr(player, 'cursor_stack', None)
        if cursor is None or cursor.is_empty():
            return
        mx, my = self.game.input.mouse_screen
        size = max(24, min(scale_ui(40), layout['slot']))
        rect = pygame.Rect(mx + scale_ui(10), my + scale_ui(10), size, size)
        pygame.draw.rect(surface, Colors.UI_BG, rect, border_radius=4)
        pygame.draw.rect(surface, Colors.UI_HIGHLIGHT, rect, 2,
                         border_radius=4)
        icon_size = max(8, size - scale_ui(8))
        surface.blit(get_item_icon(cursor.item_type, icon_size),
                     (rect.centerx - icon_size // 2,
                      rect.centery - icon_size // 2))
        draw_text(surface, str(cursor.count), rect.right - 2, rect.bottom - 2,
                  self.font_tiny, Colors.UI_TEXT, anchor='bottomright')
