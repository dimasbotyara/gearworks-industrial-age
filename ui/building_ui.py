"""
ui/building_ui.py — UI при клике на здание: настройки, рецепт, фильтр.
"""
import pygame
from config import Colors, ItemType, RECIPES
from utils import draw_text, create_font, draw_progress_bar
from entities.items import get_item_name, get_item_icon
from buildings.assembler import Assembler
from buildings.inserter import Inserter
from buildings.lab import Lab
from buildings.oil_buildings import ChemicalPlant


class BuildingUI:
    """UI для настройки зданий (появляется при клике)."""

    def __init__(self, game):
        self.game = game
        self.refresh_fonts()

        self.target_building = None
        self.visible = False
        self.recipe_scroll = 0
        self.recipe_error = False

    def refresh_fonts(self):
        """Пересоздать шрифты после смены масштаба UI."""
        self.font = create_font(14)
        self.font_small = create_font(11)
        self.font_title = create_font(16, bold=True)

    def open(self, building):
        self.target_building = building
        self.visible = True
        self.recipe_scroll = 0
        self.recipe_error = False

    def close(self):
        self.target_building = None
        self.visible = False

    def handle_input(self, inp):
        if not self.visible or self.target_building is None:
            return

        if inp.is_action('escape'):
            self.close()
            return

        if isinstance(self.target_building, Assembler):
            recipes = self._assembler_recipes()
            self.recipe_scroll = max(0, min(self.recipe_scroll - getattr(inp, 'mouse_wheel', 0),
                                            max(0, len(recipes) - 10)))
        if inp.mouse_left_pressed:
            mx, my = inp.mouse_screen
            self._handle_click(mx, my)

    def _handle_click(self, mx, my):
        building = self.target_building
        if building is None:
            return

        # Use the same visible rows for drawing and hit testing.
        if isinstance(building, Assembler):
            panel_x = self.game.screen.get_width() // 2 - 150
            for row, item_type in enumerate(self._assembler_recipes()[self.recipe_scroll:self.recipe_scroll + 10]):
                rect = pygame.Rect(panel_x + 5, 160 + row * 30, 290, 28)
                if rect.collidepoint(mx, my):
                    self.recipe_error = not building.change_recipe(item_type, self.game.player.inventory)
                    break

        # Фильтр для манипулятора
        elif isinstance(building, Inserter) and building.is_filter:
            sw = self.game.screen.get_width()
            panel_x = sw // 2 - 100
            panel_y = 150
            common_items = [
                ItemType.IRON_ORE, ItemType.COPPER_ORE, ItemType.COAL,
                ItemType.IRON_PLATE, ItemType.COPPER_PLATE, ItemType.STEEL_PLATE,
                ItemType.COPPER_WIRE, ItemType.IRON_GEAR, ItemType.CIRCUIT_GREEN,
                ItemType.CIRCUIT_RED, ItemType.AMMO_NORMAL,
            ]
            row_h = 28
            for i, item_type in enumerate(common_items):
                ry = panel_y + 50 + i * row_h
                if panel_x <= mx < panel_x + 200 and ry <= my < ry + row_h:
                    building.set_filter(item_type)
                    break

    def render(self, surface):
        if not self.visible or self.target_building is None:
            return

        building = self.target_building
        sw, sh = surface.get_size()

        if isinstance(building, Assembler):
            self._render_assembler_ui(surface, building, sw, sh)
        elif isinstance(building, Inserter) and building.is_filter:
            self._render_filter_ui(surface, building, sw, sh)
        elif isinstance(building, Lab):
            self._render_lab_ui(surface, building, sw, sh)
        else:
            self._render_generic_ui(surface, building, sw, sh)

    def _render_assembler_ui(self, surface, building, sw, sh):
        panel_x = sw // 2 - 150
        panel_y = 100
        panel_w = 300
        panel_h = 400

        # Фон
        pygame.draw.rect(surface, Colors.UI_BG,
                         (panel_x, panel_y, panel_w, panel_h))
        pygame.draw.rect(surface, Colors.UI_BORDER,
                         (panel_x, panel_y, panel_w, panel_h), 2)

        draw_text(surface, "Сборочный автомат — Рецепт",
                  panel_x + 10, panel_y + 10,
                  self.font_title, Colors.UI_HIGHLIGHT)

        # Текущий рецепт
        if building.selected_recipe:
            name = get_item_name(building.selected_recipe)
            draw_text(surface, f"Текущий: {name}",
                      panel_x + 10, panel_y + 35,
                      self.font, Colors.YELLOW_WARN)

        recipes = self._assembler_recipes()
        for row, item_type in enumerate(recipes[self.recipe_scroll:self.recipe_scroll + 10]):
            ry = panel_y + 60 + row * 30
            bg = Colors.UI_SLOT_FILLED if item_type == building.selected_recipe else Colors.UI_SLOT_EMPTY
            pygame.draw.rect(surface, bg, (panel_x + 5, ry, panel_w - 10, 28))
            surface.blit(get_item_icon(item_type, 20), (panel_x + 8, ry + 3))
            draw_text(surface, get_item_name(item_type), panel_x + 34, ry + 6,
                      self.font_small, Colors.UI_TEXT)
        label = ("Нет места для возврата предметов" if self.recipe_error else
                 f"Колесо: прокрутка  {self.recipe_scroll + 1}–{min(self.recipe_scroll + 10, len(recipes))}/{len(recipes)}")
        draw_text(surface, label, panel_x + 8, panel_y + 370, self.font_small, Colors.YELLOW_WARN)

    @staticmethod
    def _assembler_recipes():
        return [key for key, recipe in RECIPES.items()
                if recipe.get('building') in ('assembler', 'hand', None)]

    def _render_filter_ui(self, surface, building, sw, sh):
        panel_x = sw // 2 - 100
        panel_y = 150
        panel_w = 200
        panel_h = 380

        pygame.draw.rect(surface, Colors.UI_BG,
                         (panel_x, panel_y, panel_w, panel_h))
        pygame.draw.rect(surface, Colors.UI_BORDER,
                         (panel_x, panel_y, panel_w, panel_h), 2)

        draw_text(surface, "Фильтр",
                  panel_x + 10, panel_y + 8,
                  self.font_title, Colors.UI_HIGHLIGHT)

        if building.filter_item:
            draw_text(surface, f"Выбран: {get_item_name(building.filter_item)}",
                      panel_x + 10, panel_y + 30,
                      self.font_small, Colors.YELLOW_WARN)

        common_items = [
            ItemType.IRON_ORE, ItemType.COPPER_ORE, ItemType.COAL,
            ItemType.IRON_PLATE, ItemType.COPPER_PLATE, ItemType.STEEL_PLATE,
            ItemType.COPPER_WIRE, ItemType.IRON_GEAR, ItemType.CIRCUIT_GREEN,
            ItemType.CIRCUIT_RED, ItemType.AMMO_NORMAL,
        ]
        row_h = 28
        for i, item_type in enumerate(common_items):
            ry = panel_y + 50 + i * row_h
            name = get_item_name(item_type)
            bg = Colors.UI_HIGHLIGHT if item_type == building.filter_item else Colors.UI_SLOT_EMPTY
            pygame.draw.rect(surface, bg, (panel_x + 5, ry, panel_w - 10, row_h - 2))
            draw_text(surface, name, panel_x + 10, ry + 5,
                      self.font_small, Colors.UI_TEXT)

    def _render_lab_ui(self, surface, building, sw, sh):
        panel_x = sw // 2 - 120
        panel_y = 150
        panel_w = 240
        panel_h = 200

        pygame.draw.rect(surface, Colors.UI_BG,
                         (panel_x, panel_y, panel_w, panel_h))
        pygame.draw.rect(surface, Colors.UI_BORDER,
                         (panel_x, panel_y, panel_w, panel_h), 2)

        draw_text(surface, "Лаборатория",
                  panel_x + 10, panel_y + 8,
                  self.font_title, Colors.UI_HIGHLIGHT)

        # Колбы в буфере
        y = panel_y + 35
        for pack_type, count in building.pack_buffer.items():
            name = get_item_name(pack_type)
            color = self.game.research.get_pack_color(pack_type)
            pygame.draw.circle(surface, color, (panel_x + 20, y + 8), 6)
            draw_text(surface, f"{name}: {count}",
                      panel_x + 32, y, self.font_small, Colors.UI_TEXT)
            y += 22

        # Прогресс
        if building.is_researching:
            draw_progress_bar(surface, panel_x + 10, panel_y + panel_h - 30,
                              panel_w - 20, 16, building.work_progress,
                              (100, 150, 255))

    def _render_generic_ui(self, surface, building, sw, sh):
        """Общая информация о здании."""
        panel_w = 220
        panel_h = 100
        panel_x = sw // 2 - panel_w // 2
        panel_y = 100

        pygame.draw.rect(surface, Colors.UI_BG,
                         (panel_x, panel_y, panel_w, panel_h))
        pygame.draw.rect(surface, Colors.UI_BORDER,
                         (panel_x, panel_y, panel_w, panel_h), 2)

        name = get_item_name(building.item_type)
        draw_text(surface, name, panel_x + 10, panel_y + 8,
                  self.font_title, Colors.UI_HIGHLIGHT)

        hp = f"HP: {building.health:.0f}/{building.max_health:.0f}"
        draw_text(surface, hp, panel_x + 10, panel_y + 32,
                  self.font_small, Colors.UI_TEXT)

        status = building.warning or ("Работает" if building.is_working else "Простаивает")
        s_color = Colors.UI_HEALTH_GREEN if building.is_working else Colors.UI_TEXT_DIM
        draw_text(surface, status, panel_x + 10, panel_y + 50,
                  self.font_small, s_color)