"""Inventory and hand-crafting screen."""
import pygame

from config import Colors, ItemType, BUILDING_SIZES
from entities.items import get_item_name, get_item_icon
from utils import create_font, draw_text, draw_progress_bar


TEXT = {
    'ru': {
        'inventory': 'ИНВЕНТАРЬ', 'craft': 'РУЧНОЙ КРАФТ', 'equipment': 'Экипировка',
        'weapon': 'Оружие', 'armor': 'Броня', 'empty': 'нет',
        'all': 'Все рецепты', 'available': 'Доступные', 'details': 'Наведите на рецепт',
        'ingredients': 'Ингредиенты:', 'time': 'Время', 'seconds': 'с',
        'ready': 'ЛКМ: добавить в очередь', 'missing': 'Не хватает ингредиентов',
        'queue': 'Очередь', 'no_queue': 'Очередь пуста', 'cancel': 'Отменить',
        'blocked': 'Нет места для результата', 'cancel_failed': 'Нет места для возврата ингредиентов',
        'hint': 'ЛКМ: выбрать / крафт   •   ПКМ: экипировать   •   I / Esc: закрыть',
        'scroll': 'Колесо: прокрутка', 'no_recipes': 'Нет доступных рецептов',
        'equip_failed': 'Нет места для прежней экипировки',
    },
    'en': {
        'inventory': 'INVENTORY', 'craft': 'HAND CRAFTING', 'equipment': 'Equipment',
        'weapon': 'Weapon', 'armor': 'Armor', 'empty': 'none',
        'all': 'All recipes', 'available': 'Craftable', 'details': 'Hover over a recipe',
        'ingredients': 'Ingredients:', 'time': 'Time', 'seconds': 's',
        'ready': 'Left click: add to queue', 'missing': 'Missing ingredients',
        'queue': 'Queue', 'no_queue': 'Queue is empty', 'cancel': 'Cancel',
        'blocked': 'No room for the result', 'cancel_failed': 'No room to return ingredients',
        'hint': 'Left click: select / craft   •   Right click: equip   •   I / Esc: close',
        'scroll': 'Mouse wheel: scroll', 'no_recipes': 'No craftable recipes',
        'equip_failed': 'No room for previous equipment',
    },
}


class InventoryUI:
    def __init__(self, game):
        self.game = game
        self.refresh_fonts()
        self.recipe_scroll = 0
        self.only_craftable = False
        self.selected_slot = -1
        self.hovered_slot = -1
        self.hovered_recipe = -1
        self.message = ''

    def refresh_fonts(self):
        """Пересоздать шрифты после смены масштаба UI."""
        self.font = create_font(14)
        self.font_small = create_font(12)
        self.font_title = create_font(18, bold=True)

    def text(self, key):
        return TEXT.get(self.game.settings.get('language', 'en'), TEXT['en'])[key]

    def _layout(self):
        sw, sh = self.game.screen.get_size()
        margin = 16
        gap = 14
        top = 48
        bottom = sh - 40
        left_w = (sw - margin * 2 - gap) // 2
        right_x = margin + left_w + gap
        right_w = sw - margin - right_x
        cols = 8 if left_w >= 380 else 5
        rows = (self.game.player.inventory.size + cols - 1) // cols
        slot = max(20, min(44, (left_w - 24 - (cols - 1) * 4) // cols,
                           (bottom - top - 120 - (rows - 1) * 4) // rows))
        grid_x, grid_y = margin + 12, top + 42
        craft_y = top + 78
        detail_h = 112
        queue_h = 62
        list_h = max(28, bottom - craft_y - detail_h - queue_h - 18)
        row_h = 30
        per_page = max(1, list_h // row_h)
        return {'left': pygame.Rect(margin, top, left_w, bottom - top),
                'right': pygame.Rect(right_x, top, right_w, bottom - top),
                'grid_x': grid_x, 'grid_y': grid_y, 'cols': cols, 'rows': rows, 'slot': slot,
                'equipment_y': grid_y + rows * (slot + 4) + 10,
                'filter': pygame.Rect(right_x + 12, top + 38, min(150, right_w - 24), 27),
                'list': pygame.Rect(right_x + 12, craft_y, right_w - 24, per_page * row_h),
                'row_h': row_h, 'per_page': per_page,
                'detail': pygame.Rect(right_x + 12, bottom - detail_h - queue_h - 8, right_w - 24, detail_h),
                'queue': pygame.Rect(right_x + 12, bottom - queue_h, right_w - 24, queue_h - 8),
                'cancel': pygame.Rect(right_x + right_w - 94, bottom - queue_h + 5, 70, 24)}

    def _recipes(self, player):
        recipes = self.game.crafting.get_available_recipes(player.inventory, 'hand')
        if self.only_craftable:
            recipes = [recipe for recipe in recipes if recipe['can_craft']]
        return recipes

    def _clamp_scroll(self, recipes, layout):
        self.recipe_scroll = max(0, min(self.recipe_scroll, max(0, len(recipes) - layout['per_page'])))

    def _slot_at(self, pos, layout):
        for i in range(self.game.player.inventory.size):
            x = layout['grid_x'] + i % layout['cols'] * (layout['slot'] + 4)
            y = layout['grid_y'] + i // layout['cols'] * (layout['slot'] + 4)
            if pygame.Rect(x, y, layout['slot'], layout['slot']).collidepoint(pos):
                return i
        return -1

    def _recipe_at(self, pos, layout, recipes):
        if not layout['list'].collidepoint(pos):
            return -1
        index = self.recipe_scroll + (pos[1] - layout['list'].y) // layout['row_h']
        return index if index < len(recipes) else -1

    def handle_input(self, inp, player):
        layout = self._layout()
        recipes = self._recipes(player)
        self._clamp_scroll(recipes, layout)
        pos = inp.mouse_screen
        if layout['list'].collidepoint(pos):
            self.recipe_scroll -= getattr(inp, 'mouse_wheel', 0)
            self._clamp_scroll(recipes, layout)
        self.hovered_slot = self._slot_at(pos, layout)
        self.hovered_recipe = self._recipe_at(pos, layout, recipes)

        if inp.mouse_left_pressed:
            self.message = ''
            if layout['filter'].collidepoint(pos):
                self.only_craftable = not self.only_craftable
                self.recipe_scroll = 0
                self.hovered_recipe = -1
            elif layout['cancel'].collidepoint(pos) and self.game.crafting.is_crafting:
                if not self.game.crafting.cancel_craft(player.inventory):
                    self.message = self.text('cancel_failed')
            elif self.hovered_slot >= 0:
                self.selected_slot = self.hovered_slot
                item = player.inventory.slots[self.selected_slot]
                if not item.is_empty() and item.item_type in BUILDING_SIZES:
                    inp.select_building(item.item_type)
            elif self.hovered_recipe >= 0:
                item_type = recipes[self.hovered_recipe]['item_type']
                success = self.game.crafting.start_hand_craft(item_type, player.inventory)
                self.game.sound.play('ui_craft' if success else 'ui_error')
                if not success:
                    self.message = self.text('missing')
        if inp.mouse_right_pressed and self.hovered_slot >= 0:
            slot = player.inventory.slots[self.hovered_slot]
            if not slot.is_empty():
                self._try_equip(player, slot.item_type, self.hovered_slot)

    def _try_equip(self, player, item_type, slot_index):
        from copy import deepcopy
        if item_type in (ItemType.PISTOL, ItemType.RIFLE):
            attr = 'weapon'
        elif item_type in (ItemType.ARMOR_LIGHT, ItemType.ARMOR_HEAVY):
            attr = 'armor'
        else:
            return
        previous = getattr(player, attr)
        trial = deepcopy(player.inventory)
        trial.slots[slot_index].remove(1)
        if previous and trial.add_item(previous, 1):
            self.message = self.text('equip_failed')
            return
        player.inventory.slots[slot_index].remove(1)
        if previous:
            player.inventory.add_item(previous, 1)
        setattr(player, attr, item_type)
        self.message = ''

    def render(self, surface, player):
        sw, sh = surface.get_size()
        layout = self._layout()
        recipes = self._recipes(player)
        self._clamp_scroll(recipes, layout)
        self.hovered_slot = self._slot_at(self.game.input.mouse_screen, layout)
        self.hovered_recipe = self._recipe_at(self.game.input.mouse_screen, layout, recipes)
        overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
        overlay.fill((5, 8, 12, 205))
        surface.blit(overlay, (0, 0))
        for panel in (layout['left'], layout['right']):
            pygame.draw.rect(surface, Colors.UI_BG, panel, border_radius=6)
            pygame.draw.rect(surface, Colors.UI_BORDER, panel, 2, border_radius=6)
        left, right = layout['left'], layout['right']
        draw_text(surface, self.text('inventory'), left.x + 12, left.y + 10, self.font_title, Colors.UI_HIGHLIGHT)
        draw_text(surface, self.text('craft'), right.x + 12, right.y + 10, self.font_title, Colors.UI_HIGHLIGHT)

        for i, stack in enumerate(player.inventory.slots):
            x = layout['grid_x'] + i % layout['cols'] * (layout['slot'] + 4)
            y = layout['grid_y'] + i // layout['cols'] * (layout['slot'] + 4)
            rect = pygame.Rect(x, y, layout['slot'], layout['slot'])
            bg = Colors.UI_SLOT_FILLED if not stack.is_empty() else Colors.UI_SLOT_EMPTY
            if i == self.hovered_slot:
                bg = Colors.UI_BUTTON_HOVER
            pygame.draw.rect(surface, bg, rect, border_radius=3)
            pygame.draw.rect(surface, Colors.UI_HIGHLIGHT if i == self.selected_slot else Colors.UI_BORDER, rect, 1, border_radius=3)
            if not stack.is_empty():
                surface.blit(get_item_icon(stack.item_type, max(12, layout['slot'] - 8)), (x + 4, y + 4))
                draw_text(surface, str(stack.count), rect.right - 2, rect.bottom - 2, self.font_small, Colors.UI_TEXT, anchor='bottomright')
        y = layout['equipment_y']
        draw_text(surface, self.text('equipment'), left.x + 12, y, self.font, Colors.UI_HIGHLIGHT)
        for i, (label, item) in enumerate((('weapon', player.weapon), ('armor', player.armor))):
            value = get_item_name(item) if item else self.text('empty')
            draw_text(surface, f"{self.text(label)}: {value}", left.x + 12, y + 23 + i * 20, self.font_small, Colors.UI_TEXT)
        if self.hovered_slot >= 0:
            stack = player.inventory.slots[self.hovered_slot]
            if not stack.is_empty():
                draw_text(surface, f'{get_item_name(stack.item_type)} x{stack.count}', left.x + 12, min(y + 68, left.bottom - 20), self.font_small, Colors.YELLOW_WARN)

        pygame.draw.rect(surface, Colors.UI_BUTTON_HOVER, layout['filter'], border_radius=3)
        draw_text(surface, self.text('available' if self.only_craftable else 'all'), layout['filter'].x + 6, layout['filter'].y + 5, self.font_small, Colors.UI_TEXT)
        draw_text(surface, f"{min(self.recipe_scroll + 1, len(recipes))}–{min(self.recipe_scroll + layout['per_page'], len(recipes))} / {len(recipes)}", right.right - 12, layout['filter'].y + 6, self.font_small, Colors.UI_TEXT_DIM, anchor='topright')
        if not recipes:
            draw_text(surface, self.text('no_recipes'), layout['list'].x, layout['list'].y + 5, self.font_small, Colors.UI_TEXT_DIM)
        for row, data in enumerate(recipes[self.recipe_scroll:self.recipe_scroll + layout['per_page']]):
            index = self.recipe_scroll + row
            rect = pygame.Rect(layout['list'].x, layout['list'].y + row * layout['row_h'], layout['list'].w, layout['row_h'] - 2)
            bg = Colors.UI_BUTTON_HOVER if index == self.hovered_recipe else (Colors.UI_SLOT_FILLED if data['can_craft'] else Colors.UI_SLOT_EMPTY)
            pygame.draw.rect(surface, bg, rect, border_radius=3)
            surface.blit(get_item_icon(data['item_type'], 22), (rect.x + 4, rect.y + 3))
            count = data['recipe'].get('result_count', 1)
            name = get_item_name(data['item_type']) + (f' x{count}' if count > 1 else '')
            old = surface.get_clip()
            surface.set_clip(rect)
            draw_text(surface, name, rect.x + 32, rect.y + 6, self.font_small, Colors.UI_TEXT if data['can_craft'] else Colors.UI_TEXT_DIM)
            surface.set_clip(old)
        self._render_details(surface, layout, recipes, player)
        self._render_queue(surface, layout, player)
        draw_text(surface, self.text('hint'), sw // 2, sh - 20, self.font_small, Colors.UI_TEXT_DIM, anchor='center')

    def _render_details(self, surface, layout, recipes, player):
        rect = layout['detail']
        pygame.draw.rect(surface, Colors.UI_SLOT_EMPTY, rect, border_radius=3)
        old = surface.get_clip()
        surface.set_clip(rect)
        if 0 <= self.hovered_recipe < len(recipes):
            data = recipes[self.hovered_recipe]
            recipe = data['recipe']
            draw_text(surface, f"{get_item_name(data['item_type'])}  •  {self.text('time')}: {recipe.get('time', 1):g} {self.text('seconds')}", rect.x + 7, rect.y + 5, self.font_small, Colors.UI_HIGHLIGHT)
            draw_text(surface, self.text('ingredients'), rect.x + 7, rect.y + 24, self.font_small, Colors.UI_TEXT)
            ingredients = list(recipe['ingredients'].items())
            for i, (item, count) in enumerate(ingredients):
                have = player.inventory.count_item(item)
                x = rect.x + 7 + (i % 2) * (rect.w // 2)
                y = rect.y + 42 + (i // 2) * 17
                draw_text(surface, f'{get_item_name(item)} {have}/{count}', x, y, self.font_small, Colors.UI_TEXT if have >= count else Colors.RED_WARN)
            draw_text(surface, self.text('ready' if data['can_craft'] else 'missing'), rect.x + 7, rect.bottom - 19, self.font_small, Colors.UI_TEXT_DIM if data['can_craft'] else Colors.RED_WARN)
        else:
            draw_text(surface, self.text('details'), rect.x + 7, rect.y + 8, self.font_small, Colors.UI_TEXT_DIM)
            draw_text(surface, self.text('scroll'), rect.x + 7, rect.y + 30, self.font_small, Colors.UI_TEXT_DIM)
        surface.set_clip(old)

    def _render_queue(self, surface, layout, player):
        rect = layout['queue']
        crafting = self.game.crafting
        pygame.draw.rect(surface, Colors.UI_SLOT_EMPTY, rect, border_radius=3)
        if crafting.current_craft:
            current = crafting.current_craft
            blocked = current['progress'] >= current['time'] and not player.inventory.can_fit_items({current['item_type']: current['count']})
            label = self.text('blocked') if blocked else f"{self.text('queue')} ({crafting.get_queue_length()}): {get_item_name(current['item_type'])}"
            old = surface.get_clip()
            surface.set_clip(pygame.Rect(rect.x, rect.y, max(0, layout['cancel'].x - rect.x - 4), 28))
            draw_text(surface, label, rect.x + 7, rect.y + 7, self.font_small, Colors.YELLOW_WARN)
            surface.set_clip(old)
            pygame.draw.rect(surface, Colors.UI_BUTTON_HOVER, layout['cancel'], border_radius=3)
            draw_text(surface, self.text('cancel'), layout['cancel'].centerx, layout['cancel'].centery, self.font_small, Colors.UI_TEXT, anchor='center')
            draw_progress_bar(surface, rect.x + 7, rect.y + 32, rect.w - 14, 12, min(1, crafting.get_progress()), Colors.UI_HIGHLIGHT)
        else:
            draw_text(surface, self.text('no_queue'), rect.x + 7, rect.y + 7, self.font_small, Colors.UI_TEXT_DIM)
        if self.message:
            draw_text(surface, self.message, rect.x + 7, rect.bottom - 17, self.font_small, Colors.RED_WARN)
