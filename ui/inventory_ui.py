"""
ui/inventory_ui.py — Полноэкранный UI инвентаря с крафтом.
Слоты инвентаря, рецепты, экипировка.
"""
import pygame
from config import Colors, ItemType, RECIPES
from utils import draw_text, create_font, draw_progress_bar, draw_rect_with_border
from entities.items import (
    get_item_name, get_item_icon, ITEM_ICON_COLORS,
    get_hand_craftable
)
from utils import scale_ui


class InventoryUI:
    """Полноэкранный инвентарь с панелью крафта."""

    def __init__(self, game):
        self.game = game
        self.font = create_font(14)
        self.font_small = create_font(11)
        self.font_title = create_font(18, bold=True)

        self.slot_size = scale_ui(44)
        self.slot_gap = scale_ui(4)
        self.cols = 10

        # Скролл рецептов
        self.recipe_scroll = 0
        self.recipes_per_page = 12

        # Выбранный слот / предмет
        self.selected_slot = -1
        self.hovered_slot = -1
        self.hovered_recipe = -1
        self.dragging_item = None

        # Вкладки крафта
        self.craft_tabs = ["Все", "Логистика", "Производство", "Военное", "Наука"]
        self.active_tab = 0

    def handle_input(self, inp, player):
        """Обработка ввода в инвентаре."""
        mx, my = inp.mouse_screen

        # Клик по слоту инвентаря
        if inp.mouse_left_pressed:
            slot = self._get_slot_at(mx, my)
            if slot >= 0:
                self.selected_slot = slot
                item = player.inventory.slots[slot]
                if not item.is_empty():
                    # Выбираем для постройки если это здание
                    from config import BUILDING_SIZES
                    if item.item_type in BUILDING_SIZES:
                        inp.select_building(item.item_type)

            # Клик по рецепту
            recipe_idx = self._get_recipe_at(mx, my)
            if recipe_idx >= 0:
                craftable = self._get_filtered_recipes(player)
                if recipe_idx < len(craftable):
                    item_type = craftable[recipe_idx]['item_type']
                    self.game.crafting.start_hand_craft(
                        item_type, player.inventory
                    )
                    self.game.sound.play('ui_craft')

        # ПКМ — экипировать
        if inp.mouse_right_pressed:
            slot = self._get_slot_at(mx, my)
            if slot >= 0:
                item = player.inventory.slots[slot]
                if not item.is_empty():
                    self._try_equip(player, item.item_type, slot)

        # Скролл рецептов
        for event in pygame.event.get(pygame.MOUSEWHEEL):
            self.recipe_scroll = max(0, self.recipe_scroll - event.y)

        # Обновляем наведение
        self.hovered_slot = self._get_slot_at(mx, my)
        self.hovered_recipe = self._get_recipe_at(mx, my)

    def _try_equip(self, player, item_type, slot):
        """Экипировать предмет."""
        if item_type in (ItemType.PISTOL, ItemType.RIFLE):
            if player.weapon:
                player.inventory.add_item(player.weapon, 1)
            player.weapon = item_type
            player.inventory.slots[slot].remove(1)
        elif item_type in (ItemType.ARMOR_LIGHT, ItemType.ARMOR_HEAVY):
            if player.armor:
                player.inventory.add_item(player.armor, 1)
            player.armor = item_type
            player.inventory.slots[slot].remove(1)

    def render(self, surface: pygame.Surface, player):
        sw, sh = surface.get_size()

        # Затемнение фона
        overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 160))
        surface.blit(overlay, (0, 0))

        # Панель инвентаря (левая)
        inv_x = 40
        inv_y = 60
        self._render_inventory_grid(surface, inv_x, inv_y, player)

        # Панель экипировки
        equip_x = inv_x
        equip_y = inv_y + (self.slot_size + self.slot_gap) * 5 + 30
        self._render_equipment(surface, equip_x, equip_y, player)

        # Панель крафта (правая)
        craft_x = sw // 2 + 20
        craft_y = 60
        self._render_craft_panel(surface, craft_x, craft_y, player)

        # Тултип
        self._render_tooltip(surface, player)

        # Подсказки
        draw_text(surface, "ЛКМ: выбрать/крафтить | ПКМ: экипировать | I/ESC: закрыть",
                  sw // 2, sh - 25, self.font_small, Colors.UI_TEXT_DIM,
                  anchor="center")

    def _render_inventory_grid(self, surface, x, y, player):
        """Сетка слотов инвентаря."""
        draw_text(surface, "Инвентарь", x, y - 22,
                  self.font_title, Colors.UI_HIGHLIGHT)

        inv = player.inventory
        for i, slot in enumerate(inv.slots):
            col = i % self.cols
            row = i // self.cols
            sx = x + col * (self.slot_size + self.slot_gap)
            sy = y + row * (self.slot_size + self.slot_gap)

            slot_rect = pygame.Rect(sx, sy, self.slot_size, self.slot_size)

            # Фон
            bg = Colors.UI_SLOT_FILLED if not slot.is_empty() else Colors.UI_SLOT_EMPTY
            if i == self.hovered_slot:
                bg = Colors.UI_BUTTON_HOVER
            if i == self.selected_slot:
                bg = Colors.UI_HIGHLIGHT
            pygame.draw.rect(surface, bg, slot_rect)
            pygame.draw.rect(surface, Colors.UI_BORDER, slot_rect, 1)

            if not slot.is_empty():
                # Иконка
                icon = get_item_icon(slot.item_type, self.slot_size - 8)
                surface.blit(icon, (sx + 4, sy + 4))
                # Количество
                draw_text(surface, str(slot.count),
                          sx + self.slot_size - 3,
                          sy + self.slot_size - 3,
                          self.font_small, Colors.UI_TEXT,
                          anchor="bottomright")

    def _render_equipment(self, surface, x, y, player):
        """Панель экипировки."""
        draw_text(surface, "Экипировка", x, y - 22,
                  self.font_title, Colors.UI_HIGHLIGHT)

        slots_data = [
            ("Оружие", player.weapon),
            ("Броня", player.armor),
        ]

        for i, (label, item) in enumerate(slots_data):
            sx = x + i * (self.slot_size + 60 + self.slot_gap)
            sy = y

            draw_text(surface, label, sx, sy - 14,
                      self.font_small, Colors.UI_TEXT_DIM)

            slot_rect = pygame.Rect(sx, sy, self.slot_size, self.slot_size)
            bg = Colors.UI_SLOT_FILLED if item else Colors.UI_SLOT_EMPTY
            pygame.draw.rect(surface, bg, slot_rect)
            pygame.draw.rect(surface, Colors.UI_HIGHLIGHT, slot_rect, 2)

            if item:
                icon = get_item_icon(item, self.slot_size - 8)
                surface.blit(icon, (sx + 4, sy + 4))
                draw_text(surface, get_item_name(item),
                          sx + self.slot_size + 5, sy + 12,
                          self.font_small, Colors.UI_TEXT)

    def _render_craft_panel(self, surface, x, y, player):
        """Панель рецептов крафта."""
        draw_text(surface, "Крафт", x, y - 22,
                  self.font_title, Colors.UI_HIGHLIGHT)

        craftable = self._get_filtered_recipes(player)

        # Список рецептов
        row_h = 36
        visible = self.recipes_per_page
        start = self.recipe_scroll

        for i in range(start, min(start + visible, len(craftable))):
            recipe_data = craftable[i]
            item_type = recipe_data['item_type']
            recipe = recipe_data['recipe']
            can_craft = recipe_data['can_craft']

            ry = y + (i - start) * row_h
            row_rect = pygame.Rect(x, ry, 350, row_h - 2)

            # Фон
            bg = Colors.UI_SLOT_FILLED if can_craft else Colors.UI_SLOT_EMPTY
            if i == self.hovered_recipe:
                bg = Colors.UI_BUTTON_HOVER
            pygame.draw.rect(surface, bg, row_rect)

            # Иконка
            icon = get_item_icon(item_type, 24)
            surface.blit(icon, (x + 4, ry + 4))

            # Название
            name = get_item_name(item_type)
            count = recipe.get('result_count', 1)
            name_text = f"{name}" + (f" x{count}" if count > 1 else "")
            text_color = Colors.UI_TEXT if can_craft else Colors.UI_TEXT_DIM
            draw_text(surface, name_text, x + 32, ry + 4,
                      self.font_small, text_color)

            # Ингредиенты
            ing_x = x + 32
            ing_y = ry + 18
            for ing_type, ing_count in recipe['ingredients'].items():
                have = player.inventory.count_item(ing_type)
                ing_color = Colors.UI_TEXT if have >= ing_count else Colors.RED_WARN
                ing_name = get_item_name(ing_type)[:8]
                draw_text(surface, f"{ing_name}:{have}/{ing_count}",
                          ing_x, ing_y, self.font_small, ing_color)
                ing_x += 90

            pygame.draw.rect(surface, Colors.UI_BORDER, row_rect, 1)

    def _get_filtered_recipes(self, player) -> list:
        """Фильтрованные рецепты для крафта руками."""
        return self.game.crafting.get_available_recipes(
            player.inventory, "hand"
        )

    def _get_slot_at(self, mx, my) -> int:
        """Найти слот инвентаря под курсором."""
        inv_x, inv_y = 40, 60
        for i in range(self.game.player.inventory.size):
            col = i % self.cols
            row = i // self.cols
            sx = inv_x + col * (self.slot_size + self.slot_gap)
            sy = inv_y + row * (self.slot_size + self.slot_gap)
            if sx <= mx < sx + self.slot_size and sy <= my < sy + self.slot_size:
                return i
        return -1

    def _get_recipe_at(self, mx, my) -> int:
        """Найти рецепт под курсором."""
        sw = self.game.screen.get_width()
        craft_x = sw // 2 + 20
        craft_y = 60
        row_h = 36
        for i in range(self.recipes_per_page):
            ry = craft_y + i * row_h
            if craft_x <= mx < craft_x + 350 and ry <= my < ry + row_h:
                return self.recipe_scroll + i
        return -1

    def _render_tooltip(self, surface, player):
        """Тултип при наведении на слот."""
        if self.hovered_slot >= 0:
            slot = player.inventory.slots[self.hovered_slot]
            if not slot.is_empty():
                mx, my = self.game.input.mouse_screen
                name = get_item_name(slot.item_type)
                tip_w = max(120, len(name) * 8 + 20)
                tip_h = 30
                tip_x = min(mx + 15, surface.get_width() - tip_w - 5)
                tip_y = min(my + 15, surface.get_height() - tip_h - 5)

                pygame.draw.rect(surface, Colors.UI_BG,
                                 (tip_x, tip_y, tip_w, tip_h))
                pygame.draw.rect(surface, Colors.UI_BORDER,
                                 (tip_x, tip_y, tip_w, tip_h), 1)
                draw_text(surface, f"{name} x{slot.count}",
                          tip_x + 5, tip_y + 5,
                          self.font_small, Colors.UI_TEXT)