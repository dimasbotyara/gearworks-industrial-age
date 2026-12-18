"""Inventory, equipment and hand-crafting screen."""
from copy import deepcopy

import pygame

from config import Colors, ItemType
from entities.inventory import ItemStack
from entities.items import get_item_name, get_item_icon
from renderer.lucide_icons import get_lucide_icon
from utils import create_font, draw_text, draw_progress_bar


TEXT = {
    'ru': {
        'inventory': 'ИНВЕНТАРЬ', 'craft': 'РУЧНОЙ КРАФТ',
        'equipment': 'Экипировка', 'weapon': 'Оружие', 'armor': 'Броня',
        'axe': 'Топор', 'pickaxe': 'Кирка', 'empty': 'нет',
        'all': 'Все рецепты', 'available': 'Доступные',
        'details': 'Наведите на рецепт', 'ingredients': 'Ингредиенты:',
        'time': 'Время', 'seconds': 'с', 'ready': 'ЛКМ: добавить в очередь',
        'missing': 'Не хватает ингредиентов', 'queue': 'Очередь',
        'no_queue': 'Очередь пуста', 'cancel': 'Отменить',
        'blocked': 'Нет места для результата',
        'cancel_failed': 'Нет места для возврата ингредиентов',
        'hint': 'ЛКМ: взять / положить • ПКМ: половина • 1–9: выбрать / назначить • Z: выбросить • I / Esc: закрыть',
        'scroll': 'Колесо: прокрутка', 'no_recipes': 'Нет доступных рецептов',
        'equip_failed': 'Нет места для прежней экипировки',
        'trash': 'Удалить', 'drop': 'Выбросить', 'hotbar': 'Быстрый доступ',
    },
    'en': {
        'inventory': 'INVENTORY', 'craft': 'HAND CRAFTING',
        'equipment': 'Equipment', 'weapon': 'Weapon', 'armor': 'Armor',
        'axe': 'Axe', 'pickaxe': 'Pickaxe', 'empty': 'none',
        'all': 'All recipes', 'available': 'Craftable',
        'details': 'Hover over a recipe', 'ingredients': 'Ingredients:',
        'time': 'Time', 'seconds': 's', 'ready': 'Left click: add to queue',
        'missing': 'Missing ingredients', 'queue': 'Queue',
        'no_queue': 'Queue is empty', 'cancel': 'Cancel',
        'blocked': 'No room for the result',
        'cancel_failed': 'No room to return ingredients',
        'hint': 'Left click: move • Right click: half • 1–9: select / assign • Z: drop • I / Esc: close',
        'scroll': 'Mouse wheel: scroll', 'no_recipes': 'No craftable recipes',
        'equip_failed': 'No room for previous equipment',
        'trash': 'Delete', 'drop': 'Drop', 'hotbar': 'Quick access',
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


class InventoryUI:
    def __init__(self, game):
        self.game = game
        self.refresh_fonts()
        self.recipe_scroll = 0
        self.only_craftable = False
        self.selected_slot = -1
        self.hovered_slot = -1
        self.hovered_equipment = -1
        self.hovered_hotbar = -1
        self.hovered_recipe = -1
        self.message = ''

    def refresh_fonts(self):
        """Recreate fonts after changing the UI scale."""
        self.font = create_font(14)
        self.font_small = create_font(12)
        self.font_tiny = create_font(10)
        self.font_title = create_font(18, bold=True)

    def text(self, key):
        return TEXT.get(self.game.settings.get('language', 'en'), TEXT['en'])[key]

    def _layout(self):
        sw, sh = self.game.screen.get_size()
        margin = 16
        gap = 14
        compact = sh < 520
        top = 28 if compact else 48
        bottom = sh - (24 if compact else 40)
        left_w = (sw - margin * 2 - gap) // 2
        right_x = margin + left_w + gap
        right_w = sw - margin - right_x
        left = pygame.Rect(margin, top, left_w, bottom - top)
        right = pygame.Rect(right_x, top, right_w, bottom - top)

        # A compact screen uses eight columns so the 40-slot bag needs only
        # five rows; normal layouts keep larger slots at the usual resolutions.
        cols = 8 if left_w >= 380 or compact else 5
        rows = (self.game.player.inventory.size + cols - 1) // cols
        grid_x, grid_y = left.x + 12, left.y + 42
        button_y = left.bottom - 36
        hotbar_size = max(14, min(52, (left_w - 24 - 8 * 4) // 9))
        hotbar_gap = 4
        hotbar_width = 9 * hotbar_size + 8 * hotbar_gap
        hotbar_x = left.centerx - hotbar_width // 2
        hotbar_y = button_y - hotbar_size - (6 if compact else 8)
        preferred_card_h = max(18, min(48, hotbar_size - 2))
        equipment_reserve = 18 + 4 + 2 * preferred_card_h + 4
        grid_bottom = hotbar_y - 8 - equipment_reserve
        width_slot = (left_w - 24 - (cols - 1) * 4) // cols
        height_slot = (grid_bottom - grid_y - (rows - 1) * 4) // max(1, rows)
        slot = max(10, min(64, width_slot, height_slot))
        equipment_y = grid_y + rows * (slot + 4) + 6
        equipment_grid_y = equipment_y + 18
        equipment_card_h = max(
            16, min(preferred_card_h,
                    (hotbar_y - 8 - equipment_grid_y - 4) // 2)
        )
        equipment_card_w = (left_w - 24 - 6) // 2
        equipment_rects = []
        for index in range(4):
            column, row = index % 2, index // 2
            equipment_rects.append(pygame.Rect(
                left.x + 12 + column * (equipment_card_w + 6),
                equipment_grid_y + row * (equipment_card_h + 4),
                equipment_card_w, equipment_card_h,
            ))
        hotbar_rects = [
            pygame.Rect(hotbar_x + i * (hotbar_size + hotbar_gap), hotbar_y,
                       hotbar_size, hotbar_size)
            for i in range(9)
        ]

        if sh < 340:
            craft_y = top + 66
            detail_h, queue_h = 84, 48
        else:
            craft_y = top + 78
            detail_h, queue_h = 112, 62
        list_h = max(28, bottom - craft_y - detail_h - queue_h - 18)
        row_h = 30
        per_page = max(1, list_h // row_h)
        return {
            'left': left, 'right': right,
            'grid_x': grid_x, 'grid_y': grid_y, 'cols': cols, 'rows': rows,
            'slot': slot, 'equipment_y': equipment_y,
            'equipment_rects': equipment_rects,
            'hotbar_rects': hotbar_rects, 'hotbar_y': hotbar_y,
            'trash': pygame.Rect(left.x + 12, button_y,
                                 (left.w - 30) // 2, 32),
            'drop': pygame.Rect(left.centerx + 3, button_y,
                                (left.w - 30) // 2, 32),
            'filter': pygame.Rect(right_x + 12, top + 38,
                                  min(150, right_w - 24), 27),
            'list': pygame.Rect(right_x + 12, craft_y,
                                right_w - 24, per_page * row_h),
            'row_h': row_h, 'per_page': per_page,
            'detail': pygame.Rect(right_x + 12,
                                  bottom - detail_h - queue_h - 8,
                                  right_w - 24, detail_h),
            'queue': pygame.Rect(right_x + 12, bottom - queue_h,
                                 right_w - 24, queue_h - 8),
            'cancel': pygame.Rect(right_x + right_w - 94,
                                  bottom - queue_h + 5, 70, 24),
        }

    def _recipes(self, player):
        recipes = self.game.crafting.get_available_recipes(player.inventory, 'hand')
        if self.only_craftable:
            recipes = [recipe for recipe in recipes if recipe['can_craft']]
        return recipes

    def _clamp_scroll(self, recipes, layout):
        self.recipe_scroll = max(
            0, min(self.recipe_scroll, max(0, len(recipes) - layout['per_page']))
        )

    def _slot_at(self, pos, layout):
        for i in range(self.game.player.inventory.size):
            x = layout['grid_x'] + i % layout['cols'] * (layout['slot'] + 4)
            y = layout['grid_y'] + i // layout['cols'] * (layout['slot'] + 4)
            if pygame.Rect(x, y, layout['slot'], layout['slot']).collidepoint(pos):
                return i
        return -1

    @staticmethod
    def _rect_index_at(pos, rects):
        for index, rect in enumerate(rects):
            if rect.collidepoint(pos):
                return index
        return -1

    def _recipe_at(self, pos, layout, recipes):
        if not layout['list'].collidepoint(pos):
            return -1
        index = self.recipe_scroll + (pos[1] - layout['list'].y) // layout['row_h']
        return index if index < len(recipes) else -1

    @staticmethod
    def _cursor(player):
        cursor = getattr(player, 'cursor_stack', None)
        if not isinstance(cursor, ItemStack):
            cursor = ItemStack()
            player.cursor_stack = cursor
        return cursor

    @staticmethod
    def _hotbar_items(player):
        items = getattr(player, 'hotbar_items', None)
        if not isinstance(items, list):
            from config import DEFAULT_HOTBAR_ITEMS
            items = list(DEFAULT_HOTBAR_ITEMS)
            player.hotbar_items = items
        if len(items) < 9:
            items.extend([None] * (9 - len(items)))
        return items

    def _select_hotbar(self, player, index):
        selector = getattr(self.game, '_handle_hotbar', None)
        if callable(selector):
            selector(index)
            return
        items = self._hotbar_items(player)
        player.selected_hotbar_slot = index
        player.selected_item = items[index]

    def _set_equipment(self, player, slot_name, item_type):
        setter = getattr(player, 'set_equipment', None)
        if callable(setter):
            return setter(slot_name, item_type)
        setattr(player, slot_name, item_type)
        return True

    def handle_input(self, inp, player):
        layout = self._layout()
        recipes = self._recipes(player)
        self._clamp_scroll(recipes, layout)
        pos = inp.mouse_screen
        if layout['list'].collidepoint(pos):
            self.recipe_scroll -= getattr(inp, 'mouse_wheel', 0)
            self._clamp_scroll(recipes, layout)
        self.hovered_slot = self._slot_at(pos, layout)
        self.hovered_equipment = self._rect_index_at(
            pos, layout['equipment_rects']
        )
        self.hovered_hotbar = self._rect_index_at(pos, layout['hotbar_rects'])
        self.hovered_recipe = self._recipe_at(pos, layout, recipes)

        if inp.mouse_left_pressed:
            self.message = ''
            cursor = self._cursor(player)
            if layout['trash'].collidepoint(pos):
                if not cursor.is_empty():
                    cursor.clear()
            elif layout['drop'].collidepoint(pos):
                if not cursor.is_empty():
                    self._drop_cursor_stack(player)
            elif layout['filter'].collidepoint(pos):
                self.only_craftable = not self.only_craftable
                self.recipe_scroll = 0
                self.hovered_recipe = -1
            elif layout['cancel'].collidepoint(pos) and self.game.crafting.is_crafting:
                if not self.game.crafting.cancel_craft(player.inventory):
                    self.message = self.text('cancel_failed')
            elif self.hovered_hotbar >= 0:
                if not cursor.is_empty():
                    self._hotbar_items(player)[self.hovered_hotbar] = cursor.item_type
                else:
                    self._select_hotbar(player, self.hovered_hotbar)
            elif self.hovered_equipment >= 0:
                self._left_click_equipment(
                    player, EQUIPMENT_SLOTS[self.hovered_equipment]
                )
            elif self.hovered_slot >= 0:
                self.selected_slot = self.hovered_slot
                self._left_click_inventory(player, self.hovered_slot)
            elif self.hovered_recipe >= 0 and cursor.is_empty():
                item_type = recipes[self.hovered_recipe]['item_type']
                success = self.game.crafting.start_hand_craft(
                    item_type, player.inventory
                )
                self.game.sound.play('ui_craft' if success else 'ui_error')
                if not success:
                    self.message = self.text('missing')

        if inp.mouse_right_pressed:
            if self.hovered_equipment >= 0:
                self._right_click_equipment(
                    player, EQUIPMENT_SLOTS[self.hovered_equipment]
                )
            elif self.hovered_slot >= 0:
                self._right_click_inventory(player, self.hovered_slot)

    def _left_click_inventory(self, player, index):
        cursor = self._cursor(player)
        slot = player.inventory.slots[index]
        if cursor.is_empty():
            if slot.is_empty():
                return
            cursor.item_type, cursor.count = slot.item_type, slot.count
            cursor.max_stack = slot.max_stack
            slot.clear()
            return

        if slot.is_empty():
            slot.item_type, slot.count = cursor.item_type, cursor.count
            slot.max_stack = cursor.max_stack
            cursor.clear()
        elif slot.item_type == cursor.item_type:
            cursor.remove(slot.add(cursor.item_type, cursor.count))
        else:
            old_type, old_count, old_max = slot.item_type, slot.count, slot.max_stack
            slot.item_type, slot.count, slot.max_stack = (
                cursor.item_type, cursor.count, cursor.max_stack
            )
            cursor.item_type, cursor.count, cursor.max_stack = (
                old_type, old_count, old_max
            )

    def _right_click_inventory(self, player, index):
        cursor = self._cursor(player)
        slot = player.inventory.slots[index]
        if cursor.is_empty():
            if slot.is_empty():
                return
            amount = (slot.count + 1) // 2
            cursor.item_type = slot.item_type
            cursor.count = amount
            cursor.max_stack = slot.max_stack
            slot.remove(amount)
            return

        if slot.is_empty() or slot.item_type == cursor.item_type:
            added = slot.add(cursor.item_type, 1)
            if added:
                cursor.remove(added)

    def _left_click_equipment(self, player, slot_name):
        cursor = self._cursor(player)
        equipped = getattr(player, slot_name, None)
        if cursor.is_empty():
            if equipped is None:
                return
            cursor.item_type, cursor.count = equipped, 1
            cursor.max_stack = 100
            self._set_equipment(player, slot_name, None)
            return

        if cursor.item_type not in EQUIPMENT_TYPES[slot_name]:
            return
        if equipped == cursor.item_type:
            return

        if equipped is not None and cursor.count > 1:
            trial = deepcopy(player.inventory)
            if trial.add_item(equipped, 1):
                self.message = self.text('equip_failed')
                return
            self._set_equipment(player, slot_name, cursor.item_type)
            cursor.remove(1)
            player.inventory.add_item(equipped, 1)
        else:
            self._set_equipment(player, slot_name, cursor.item_type)
            if equipped is None:
                cursor.remove(1)
            else:
                cursor.item_type, cursor.count = equipped, 1
                cursor.max_stack = 100

    def _right_click_equipment(self, player, slot_name):
        cursor = self._cursor(player)
        if cursor.is_empty():
            self._left_click_equipment(player, slot_name)
        elif cursor.item_type in EQUIPMENT_TYPES[slot_name]:
            self._left_click_equipment(player, slot_name)

    def _drop_cursor_stack(self, player):
        # Game's drop helper places the stack just outside the pickup radius.
        # Fall back to a generic manager for lightweight UI hosts and tests.
        dropper = getattr(self.game, 'drop_cursor_item', None)
        if not callable(dropper):
            dropper = getattr(self.game, '_drop_cursor_item', None)
        if callable(dropper):
            dropper(player)
            return
        cursor = self._cursor(player)
        manager = getattr(self.game, 'dropped_items', None)
        if manager is not None and not cursor.is_empty():
            manager.drop(cursor.item_type, cursor.count, player.x, player.y)
            cursor.clear()

    def _try_equip(self, player, item_type, slot_index):
        """Compatibility helper for quick-equipping from an inventory stack."""
        if item_type in (ItemType.PISTOL, ItemType.RIFLE):
            attr = 'weapon'
        elif item_type in (ItemType.ARMOR_LIGHT, ItemType.ARMOR_HEAVY):
            attr = 'armor'
        elif item_type == ItemType.AXE:
            attr = 'axe'
        elif item_type == ItemType.PICKAXE:
            attr = 'pickaxe'
        else:
            return
        previous = getattr(player, attr, None)
        trial = deepcopy(player.inventory)
        trial.slots[slot_index].remove(1)
        if previous and trial.add_item(previous, 1):
            self.message = self.text('equip_failed')
            return
        player.inventory.slots[slot_index].remove(1)
        if previous:
            player.inventory.add_item(previous, 1)
        self._set_equipment(player, attr, item_type)
        self.message = ''

    def render(self, surface, player):
        sw, sh = surface.get_size()
        layout = self._layout()
        recipes = self._recipes(player)
        self._clamp_scroll(recipes, layout)
        pos = self.game.input.mouse_screen
        self.hovered_slot = self._slot_at(pos, layout)
        self.hovered_equipment = self._rect_index_at(
            pos, layout['equipment_rects']
        )
        self.hovered_hotbar = self._rect_index_at(pos, layout['hotbar_rects'])
        self.hovered_recipe = self._recipe_at(pos, layout, recipes)

        overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
        overlay.fill((5, 8, 12, 205))
        surface.blit(overlay, (0, 0))
        for panel in (layout['left'], layout['right']):
            pygame.draw.rect(surface, Colors.UI_BG, panel, border_radius=6)
            pygame.draw.rect(surface, Colors.UI_BORDER, panel, 2, border_radius=6)
        left, right = layout['left'], layout['right']
        draw_text(surface, self.text('inventory'), left.x + 12, left.y + 10,
                  self.font_title, Colors.UI_HIGHLIGHT)
        draw_text(surface, self.text('craft'), right.x + 12, right.y + 10,
                  self.font_title, Colors.UI_HIGHLIGHT)

        for i, stack in enumerate(player.inventory.slots):
            x = layout['grid_x'] + i % layout['cols'] * (layout['slot'] + 4)
            y = layout['grid_y'] + i // layout['cols'] * (layout['slot'] + 4)
            rect = pygame.Rect(x, y, layout['slot'], layout['slot'])
            bg = Colors.UI_SLOT_FILLED if not stack.is_empty() else Colors.UI_SLOT_EMPTY
            if i == self.hovered_slot:
                bg = Colors.UI_BUTTON_HOVER
            pygame.draw.rect(surface, bg, rect, border_radius=3)
            pygame.draw.rect(
                surface,
                Colors.UI_HIGHLIGHT if i == self.selected_slot else Colors.UI_BORDER,
                rect, 1, border_radius=3,
            )
            if not stack.is_empty():
                icon_size = max(8, layout['slot'] - 8)
                surface.blit(get_item_icon(stack.item_type, icon_size),
                             (x + (layout['slot'] - icon_size) // 2,
                              y + (layout['slot'] - icon_size) // 2))
                draw_text(surface, str(stack.count), rect.right - 2,
                          rect.bottom - 2, self.font_tiny,
                          Colors.UI_TEXT, anchor='bottomright')

        draw_text(surface, self.text('equipment'), left.x + 12,
                  layout['equipment_y'], self.font, Colors.UI_HIGHLIGHT)
        equipment_items = [getattr(player, slot, None) for slot in EQUIPMENT_SLOTS]
        for index, (slot_name, item_type, rect) in enumerate(zip(
                EQUIPMENT_SLOTS, equipment_items, layout['equipment_rects'])):
            bg = (Colors.UI_BUTTON_HOVER if index == self.hovered_equipment
                  else Colors.UI_SLOT_EMPTY)
            pygame.draw.rect(surface, bg, rect, border_radius=4)
            selected = getattr(player, 'selected_item', None) == item_type and item_type
            border = Colors.UI_HIGHLIGHT if selected else Colors.UI_BORDER
            pygame.draw.rect(surface, border, rect, 1, border_radius=4)
            icon_size = max(14, min(34, rect.h - 8, rect.w // 4))
            icon = (get_item_icon(item_type, icon_size) if item_type else
                    get_lucide_icon(EQUIPMENT_ICONS[slot_name], icon_size,
                                    Colors.UI_TEXT_DIM))
            if icon is not None:
                surface.blit(icon, (rect.x + 6, rect.centery - icon_size // 2))
            label = self.text(slot_name)
            value = get_item_name(item_type) if item_type else self.text('empty')
            text_x = rect.x + icon_size + 13
            old_clip = surface.get_clip()
            surface.set_clip(rect)
            draw_text(surface, label, text_x, rect.y + 4,
                      self.font_tiny, Colors.UI_TEXT_DIM)
            draw_text(surface, value, text_x, rect.y + max(15, rect.h // 2 - 2),
                      self.font_small, Colors.UI_TEXT)
            surface.set_clip(old_clip)

        draw_text(surface, self.text('hotbar'), left.x + 12,
                  layout['hotbar_y'] - 18, self.font_tiny, Colors.UI_TEXT_DIM)
        hotbar_items = self._hotbar_items(player)
        for index, rect in enumerate(layout['hotbar_rects']):
            item_type = hotbar_items[index]
            selected = getattr(player, 'selected_hotbar_slot', 2) == index
            bg = (Colors.UI_BUTTON_HOVER if index == self.hovered_hotbar
                  else Colors.UI_SLOT_FILLED if selected
                  else Colors.UI_SLOT_EMPTY)
            pygame.draw.rect(surface, bg, rect, border_radius=3)
            border = Colors.UI_HIGHLIGHT if selected else Colors.UI_BORDER
            pygame.draw.rect(surface, border, rect, 1, border_radius=3)
            draw_text(surface, str(index + 1), rect.x + 2, rect.y + 1,
                      self.font_tiny, Colors.UI_TEXT_DIM)
            if item_type:
                icon_size = max(8, rect.w - 8)
                icon = get_item_icon(item_type, icon_size).copy()
                if item_type in (ItemType.AXE, ItemType.PICKAXE):
                    available = getattr(player, 'axe' if item_type == ItemType.AXE
                                         else 'pickaxe', None) is not None
                elif item_type in (ItemType.PISTOL, ItemType.RIFLE):
                    available = (getattr(player, 'weapon', None) == item_type or
                                 player.inventory.has_item(item_type))
                else:
                    available = player.inventory.has_item(item_type)
                if not available:
                    icon.set_alpha(90)
                surface.blit(icon, (rect.centerx - icon_size // 2,
                                    rect.centery - icon_size // 2))
                count = player.inventory.count_item(item_type)
                if item_type in (ItemType.AXE, ItemType.PICKAXE):
                    count = 1 if available else 0
                elif item_type in (ItemType.PISTOL, ItemType.RIFLE) and getattr(
                        player, 'weapon', None) == item_type:
                    count = max(1, count)
                if count > 1:
                    draw_text(surface, str(count), rect.right - 2, rect.bottom - 1,
                              self.font_tiny, Colors.UI_TEXT, anchor='bottomright')

        self._render_inventory_controls(surface, layout, player)

        pygame.draw.rect(surface, Colors.UI_BUTTON_HOVER, layout['filter'],
                         border_radius=3)
        draw_text(surface, self.text('available' if self.only_craftable else 'all'),
                  layout['filter'].x + 6, layout['filter'].y + 5,
                  self.font_small, Colors.UI_TEXT)
        draw_text(surface,
                  f"{min(self.recipe_scroll + 1, len(recipes))}–"
                  f"{min(self.recipe_scroll + layout['per_page'], len(recipes))} / {len(recipes)}",
                  right.right - 12, layout['filter'].y + 6,
                  self.font_small, Colors.UI_TEXT_DIM, anchor='topright')
        if not recipes:
            draw_text(surface, self.text('no_recipes'), layout['list'].x,
                      layout['list'].y + 5, self.font_small, Colors.UI_TEXT_DIM)
        for row, data in enumerate(recipes[
                self.recipe_scroll:self.recipe_scroll + layout['per_page']]):
            index = self.recipe_scroll + row
            rect = pygame.Rect(layout['list'].x,
                               layout['list'].y + row * layout['row_h'],
                               layout['list'].w, layout['row_h'] - 2)
            bg = (Colors.UI_BUTTON_HOVER if index == self.hovered_recipe else
                  Colors.UI_SLOT_FILLED if data['can_craft'] else Colors.UI_SLOT_EMPTY)
            pygame.draw.rect(surface, bg, rect, border_radius=3)
            surface.blit(get_item_icon(data['item_type'], 22),
                         (rect.x + 4, rect.y + 3))
            count = data['recipe'].get('result_count', 1)
            name = get_item_name(data['item_type']) + (f' x{count}' if count > 1 else '')
            old = surface.get_clip()
            surface.set_clip(rect)
            draw_text(surface, name, rect.x + 32, rect.y + 6, self.font_small,
                      Colors.UI_TEXT if data['can_craft'] else Colors.UI_TEXT_DIM)
            surface.set_clip(old)

        self._render_details(surface, layout, recipes, player)
        self._render_queue(surface, layout, player)
        draw_text(surface, self.text('hint'), sw // 2, sh - 20,
                  self.font_tiny, Colors.UI_TEXT_DIM, anchor='center')
        cursor = self._cursor(player)
        if not cursor.is_empty():
            mouse_x, mouse_y = self.game.input.mouse_screen
            size = max(24, min(40, layout['slot']))
            cursor_rect = pygame.Rect(mouse_x + 10, mouse_y + 10, size, size)
            pygame.draw.rect(surface, Colors.UI_BG, cursor_rect, border_radius=4)
            pygame.draw.rect(surface, Colors.UI_HIGHLIGHT, cursor_rect, 2,
                             border_radius=4)
            surface.blit(get_item_icon(cursor.item_type, size - 8),
                         (cursor_rect.x + 4, cursor_rect.y + 4))
            draw_text(surface, str(cursor.count), cursor_rect.right - 2,
                      cursor_rect.bottom - 2, self.font_tiny,
                      Colors.UI_TEXT, anchor='bottomright')

    def _render_inventory_controls(self, surface, layout, player):
        cursor = self._cursor(player)
        for key, icon_name, label, enabled in (
                ('trash', 'trash-2', self.text('trash'), not cursor.is_empty()),
                ('drop', 'package-open', self.text('drop'), not cursor.is_empty())):
            rect = layout[key]
            pygame.draw.rect(surface, Colors.UI_BUTTON_HOVER if enabled
                             else Colors.UI_SLOT_EMPTY, rect, border_radius=4)
            pygame.draw.rect(surface, Colors.UI_BORDER, rect, 1, border_radius=4)
            icon_size = min(20, rect.h - 8)
            icon = get_lucide_icon(icon_name, icon_size,
                                   Colors.UI_HIGHLIGHT if enabled
                                   else Colors.UI_TEXT_DIM)
            if icon is not None:
                surface.blit(icon, (rect.x + 8, rect.centery - icon_size // 2))
            old = surface.get_clip()
            surface.set_clip(rect)
            draw_text(surface, label, rect.x + icon_size + 15,
                      rect.centery, self.font_small,
                      Colors.UI_TEXT if enabled else Colors.UI_TEXT_DIM,
                      anchor='midleft')
            surface.set_clip(old)

    def _render_details(self, surface, layout, recipes, player):
        rect = layout['detail']
        pygame.draw.rect(surface, Colors.UI_SLOT_EMPTY, rect, border_radius=3)
        old = surface.get_clip()
        surface.set_clip(rect)
        if 0 <= self.hovered_recipe < len(recipes):
            data = recipes[self.hovered_recipe]
            recipe = data['recipe']
            draw_text(surface,
                      f"{get_item_name(data['item_type'])}  •  "
                      f"{self.text('time')}: {recipe.get('time', 1):g} {self.text('seconds')}",
                      rect.x + 7, rect.y + 5, self.font_small, Colors.UI_HIGHLIGHT)
            draw_text(surface, self.text('ingredients'), rect.x + 7,
                      rect.y + 24, self.font_small, Colors.UI_TEXT)
            ingredients = list(recipe['ingredients'].items())
            for i, (item, count) in enumerate(ingredients):
                have = player.inventory.count_item(item)
                x = rect.x + 7 + (i % 2) * (rect.w // 2)
                y = rect.y + 42 + (i // 2) * 17
                draw_text(surface, f'{get_item_name(item)} {have}/{count}', x, y,
                          self.font_small,
                          Colors.UI_TEXT if have >= count else Colors.RED_WARN)
            draw_text(surface,
                      self.text('ready' if data['can_craft'] else 'missing'),
                      rect.x + 7, rect.bottom - 19, self.font_small,
                      Colors.UI_TEXT_DIM if data['can_craft'] else Colors.RED_WARN)
        else:
            draw_text(surface, self.text('details'), rect.x + 7,
                      rect.y + 8, self.font_small, Colors.UI_TEXT_DIM)
            draw_text(surface, self.text('scroll'), rect.x + 7,
                      rect.y + 30, self.font_small, Colors.UI_TEXT_DIM)
        surface.set_clip(old)

    def _render_queue(self, surface, layout, player):
        rect = layout['queue']
        crafting = self.game.crafting
        pygame.draw.rect(surface, Colors.UI_SLOT_EMPTY, rect, border_radius=3)
        if crafting.current_craft:
            current = crafting.current_craft
            blocked = (current['progress'] >= current['time'] and
                       not player.inventory.can_fit_items({
                           current['item_type']: current['count']
                       }))
            label = (self.text('blocked') if blocked else
                     f"{self.text('queue')} ({crafting.get_queue_length()}): "
                     f"{get_item_name(current['item_type'])}")
            old = surface.get_clip()
            surface.set_clip(pygame.Rect(
                rect.x, rect.y, max(0, layout['cancel'].x - rect.x - 4), 28
            ))
            draw_text(surface, label, rect.x + 7, rect.y + 7,
                      self.font_small, Colors.YELLOW_WARN)
            surface.set_clip(old)
            pygame.draw.rect(surface, Colors.UI_BUTTON_HOVER,
                             layout['cancel'], border_radius=3)
            draw_text(surface, self.text('cancel'), layout['cancel'].centerx,
                      layout['cancel'].centery, self.font_small,
                      Colors.UI_TEXT, anchor='center')
            draw_progress_bar(surface, rect.x + 7, rect.y + 32,
                              rect.w - 14, 12, min(1, crafting.get_progress()),
                              Colors.UI_HIGHLIGHT)
        else:
            draw_text(surface, self.text('no_queue'), rect.x + 7,
                      rect.y + 7, self.font_small, Colors.UI_TEXT_DIM)
        if self.message:
            draw_text(surface, self.message, rect.x + 7, rect.bottom - 17,
                      self.font_small, Colors.RED_WARN)
