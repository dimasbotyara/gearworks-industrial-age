"""
ui/hud.py — HUD: панель здоровья, энергия, инвентарь-бар, мини-инфо,
индикатор исследования, обратный отсчёт ракеты.
"""
import pygame
from config import Colors, ItemType, TILE_SIZE, DEFAULT_HOTBAR_ITEMS
from utils import draw_text, create_font, draw_progress_bar
from entities.items import get_item_name, get_item_icon, ITEM_ICON_COLORS
from utils import scale_ui


class HUD:
    """Игровой интерфейс поверх мира."""

    def __init__(self, game):
        self.game = game
        self.refresh_fonts()

        # Default assignments are copied to each player and saved with the world.
        self.hotbar_items = list(DEFAULT_HOTBAR_ITEMS)
        self.hotbar_slot_size = 40
        self.selected_hotbar = -1

        self.hotbar_slot_size = scale_ui(40)

    def refresh_fonts(self):
        """Пересоздать шрифты после смены масштаба UI."""
        self.font = create_font(14)
        self.font_small = create_font(11)
        self.font_large = create_font(20, bold=True)

    def render(self, surface: pygame.Surface):
        sw, sh = surface.get_size()
        player = self.game.player

        # Полоска здоровья игрока (верх-лево)
        self._render_health(surface, 10, 10, player)

        # Оружие и патроны
        self._render_weapon_info(surface, 10, 50, player)

        # Панель быстрого доступа (низ-центр)
        self._render_hotbar(surface, sw, sh, player)

        # Мини-информация (верх-право)
        self._render_info_panel(surface, sw)

        # Индикатор исследования
        self._render_research(surface, sw)

        # Обратный отсчёт ракеты
        self._render_rocket_countdown(surface, sw, sh)

        # Индикатор крафта
        self._render_craft_progress(surface, sw, sh)

        # Подсказка выбранного здания
        if self.game.input.build_item:
            self._render_build_info(surface, sw, sh)

    def _render_health(self, surface, x, y, player):
        """Здоровье и броня."""
        bar_w = 200
        bar_h = 16

        # HP
        draw_text(surface, "HP", x, y, self.font_small, Colors.UI_TEXT)
        draw_progress_bar(surface, x + 25, y, bar_w, bar_h,
                          player.health / player.max_health,
                          Colors.UI_HEALTH_GREEN)
        draw_text(surface, f"{int(player.health)}/{int(player.max_health)}",
                  x + 30, y + 1, self.font_small, Colors.UI_TEXT)

        # Броня
        if player.armor:
            armor_name = get_item_name(player.armor)
            draw_text(surface, f"🛡 {armor_name}",
                      x, y + 20, self.font_small, Colors.STEEL_LIGHT)

    def _render_weapon_info(self, surface, x, y, player):
        """Show the item actually held in hands, including manual tools."""
        active_tool = getattr(player, 'active_tool', None)
        if active_tool:
            tool_name = 'Топор' if active_tool == 'axe' else 'Кирка'
            icon = '🪓' if active_tool == 'axe' else '⛏'
            draw_text(surface, f"{icon} {tool_name}", x, y,
                      self.font_small, Colors.ORANGE_GLOW)
            return
        if player.weapon:
            weapon_name = get_item_name(player.weapon)
            ammo_count = player.inventory.count_item(ItemType.AMMO_NORMAL)
            draw_text(surface, f"⚔ {weapon_name}", x, y,
                      self.font_small, Colors.YELLOW_WARN)
            draw_text(surface, f"Патроны: {ammo_count}", x, y + 16,
                      self.font_small, Colors.UI_TEXT_DIM)

    def _hotbar_layout(self, sw, sh, player=None):
        slot_size = min(self.hotbar_slot_size, max(18, (sw - 24 - 8 * 4) // 9))
        gap = scale_ui(4)
        total_w = 9 * slot_size + 8 * gap
        start_x = (sw - total_w) // 2
        y = sh - slot_size - 10
        rects = [pygame.Rect(start_x + i * (slot_size + gap), y,
                             slot_size, slot_size) for i in range(9)]
        return rects, slot_size, gap, total_w, start_x, y

    def handle_input(self, inp):
        """Select a quickbar item when clicked; return whether UI consumed it."""
        if not inp.mouse_left_pressed:
            return False
        sw, sh = self.game.screen.get_size()
        rects, *_ = self._hotbar_layout(sw, sh, self.game.player)
        for index, rect in enumerate(rects):
            if rect.collidepoint(inp.mouse_screen):
                self.game._handle_hotbar(index)
                return True
        return False

    @staticmethod
    def _available_count(player, item_type):
        if item_type is None:
            return 0
        count = player.inventory.count_item(item_type)
        if item_type == ItemType.AXE and getattr(player, 'axe', None):
            count += 1
        elif item_type == ItemType.PICKAXE and getattr(player, 'pickaxe', None):
            count += 1
        elif item_type in (ItemType.PISTOL, ItemType.RIFLE) and getattr(
                player, 'weapon', None) == item_type:
            count += 1
        elif item_type in (ItemType.ARMOR_LIGHT, ItemType.ARMOR_HEAVY) and getattr(
                player, 'armor', None) == item_type:
            count += 1
        return count

    def _render_hotbar(self, surface, sw, sh, player):
        """Draw all nine editable quickbar slots and their keyboard labels."""
        rects, slot_size, gap, total_w, start_x, y = self._hotbar_layout(
            sw, sh, player
        )
        panel_rect = pygame.Rect(start_x - 6, y - 6, total_w + 12,
                                 slot_size + 12)
        pygame.draw.rect(surface, (*Colors.UI_BG, 220), panel_rect)
        pygame.draw.rect(surface, Colors.UI_BORDER, panel_rect, 1)

        items = getattr(player, 'hotbar_items', self.hotbar_items)
        if not isinstance(items, list):
            items = self.hotbar_items
        items = (items + [None] * 9)[:9]
        selected_slot = getattr(player, 'selected_hotbar_slot', -1)
        inp = self.game.input

        for index, (item_type, slot_rect) in enumerate(zip(items, rects)):
            is_selected = (selected_slot == index or
                           (item_type is not None and inp.build_item == item_type))
            bg = Colors.UI_BUTTON_HOVER if is_selected else Colors.UI_SLOT_EMPTY
            pygame.draw.rect(surface, bg, slot_rect, border_radius=3)
            if item_type:
                count = self._available_count(player, item_type)
                icon = get_item_icon(item_type, max(12, slot_size - 8)).copy()
                if count <= 0:
                    icon.set_alpha(76)
                surface.blit(icon, (slot_rect.centerx - icon.get_width() // 2,
                                    slot_rect.centery - icon.get_height() // 2))
                if count > 1:
                    draw_text(surface, str(count), slot_rect.right - 2,
                              slot_rect.bottom - 2, self.font_small,
                              Colors.UI_TEXT, anchor='bottomright')
            border = Colors.UI_HIGHLIGHT if is_selected else Colors.UI_BORDER
            pygame.draw.rect(surface, border, slot_rect, 1, border_radius=3)
            draw_text(surface, str(index + 1), slot_rect.x + 2,
                      slot_rect.y + 1, self.font_small,
                      Colors.UI_TEXT_DIM)

        draw_text(surface,
                  "1–9: выбрать предмет | ЛКМ: использовать | R: поворот | ПКМ: добыча / снос",
                  sw // 2, y - 16, self.font_small, Colors.UI_TEXT_DIM,
                  anchor='center')

    def _render_info_panel(self, surface, sw):
        """Мини-информация: эволюция, загрязнение, энергия."""
        x = sw - 220
        y = 10
        line_h = 18

        panel_w = 210
        panel_h = 100
        pygame.draw.rect(surface, (*Colors.UI_BG, 200),
                         (x - 5, y - 5, panel_w + 10, panel_h + 10))
        pygame.draw.rect(surface, Colors.UI_BORDER,
                         (x - 5, y - 5, panel_w + 10, panel_h + 10), 1)

        pollution = self.game.pollution
        evolution = pollution.evolution

        # Эволюция
        evo_color = Colors.UI_HEALTH_GREEN if evolution < 0.5 else (
            Colors.YELLOW_WARN if evolution < 0.8 else Colors.RED_WARN
        )
        draw_text(surface, f"Эволюция: {evolution * 100:.1f}%",
                  x, y, self.font_small, evo_color)

        # Загрязнение
        draw_text(surface, f"Загрязнение: {pollution.total_pollution:.0f}",
                  x, y + line_h, self.font_small, Colors.UI_TEXT_DIM)

        # Энергия
        stats = self.game.power_grid.get_network_stats()
        if stats:
            total_prod = sum(s['production'] for s in stats)
            total_cons = sum(s['consumption'] for s in stats)
            sat = stats[0]['satisfaction'] if stats else 1.0
            energy_color = Colors.UI_ENERGY_YELLOW if sat > 0.8 else Colors.RED_WARN
            draw_text(surface, f"Энергия: {total_prod:.0f}/{total_cons:.0f} kW",
                      x, y + line_h * 2, self.font_small, energy_color)

        # Мицелиды и физические колонии
        num_biters = len(self.game.biters.parasites)
        num_nests = len(self.game.biters.colonies)
        draw_text(surface, f"Мицелиды: {num_biters} | Колонии: {num_nests}",
                  x, y + line_h * 3, self.font_small, Colors.UI_TEXT_DIM)

        # Время игры
        game_time = pollution.game_time
        minutes = int(game_time // 60)
        hours = minutes // 60
        mins = minutes % 60
        secs = int(game_time % 60)
        draw_text(surface, f"Время: {hours:02d}:{mins:02d}:{secs:02d}",
                  x, y + line_h * 4, self.font_small, Colors.UI_TEXT_DIM)

    def _render_research(self, surface, sw):
        """Индикатор текущего исследования."""
        research = self.game.research
        current = research.get_current_research()
        if current is None:
            return

        x = sw // 2 - 150
        y = 10
        bar_w = 300
        bar_h = 20

        # Фон
        pygame.draw.rect(surface, (*Colors.UI_BG, 200),
                         (x - 5, y - 5, bar_w + 10, 50))

        # Название
        name = current['name']
        draw_text(surface, f"🔬 {name}", x, y,
                  self.font_small, Colors.UI_TEXT)

        # Прогресс
        frac = research.get_progress_fraction()
        draw_progress_bar(surface, x, y + 16, bar_w, bar_h, frac,
                          (100, 150, 255))

        # Колбы нужные (цветные точки)
        cost = current['cost']
        cx = x + 4
        for pack_type, needed in cost.items():
            color = research.get_pack_color(pack_type)
            state = research.research_state.get(
                research.current_research, {}
            )
            consumed = state.get('packs_consumed', {}).get(pack_type, 0)
            # Кружок
            pygame.draw.circle(surface, color, (cx + 6, y + bar_h + 24), 6)
            draw_text(surface, f"{consumed}/{needed}",
                      cx + 16, y + bar_h + 18,
                      self.font_small, Colors.UI_TEXT_DIM)
            cx += 60

    def _render_rocket_countdown(self, surface, sw, sh):
        """Обратный отсчёт ракеты (если активен)."""
        silo = self.game.rocket_silo
        if silo is None:
            return

        if silo.phase == 'ready':
            # Кнопка ЗАПУСК
            btn_w = 200
            btn_h = 50
            bx = sw // 2 - btn_w // 2
            by = 80
            btn_rect = pygame.Rect(bx, by, btn_w, btn_h)
            pygame.draw.rect(surface, Colors.RED_WARN, btn_rect)
            pygame.draw.rect(surface, Colors.YELLOW_WARN, btn_rect, 3)
            draw_text(surface, "🚀 ЗАПУСТИТЬ РАКЕТУ",
                      sw // 2, by + btn_h // 2,
                      self.font, Colors.UI_TEXT, anchor="center")

            # Клик по кнопке
            if self.game.input.mouse_left_pressed:
                mx, my = self.game.input.mouse_screen
                if btn_rect.collidepoint(mx, my):
                    silo.launch_rocket()

        elif silo.phase == 'countdown':
            # Большой таймер
            remaining = max(0, silo.countdown_timer)
            minutes = int(remaining // 60)
            seconds = int(remaining % 60)

            # Мигающий красный фон
            import math
            alpha = int(100 + 50 * math.sin(self.game.pollution.game_time * 4))
            warn_surf = pygame.Surface((sw, 60), pygame.SRCALPHA)
            warn_surf.fill((200, 30, 20, alpha))
            surface.blit(warn_surf, (0, 60))

            draw_text(surface, f"⚠ ОСАДА! {minutes:02d}:{seconds:02d} ⚠",
                      sw // 2, 80,
                      self.font_large, Colors.YELLOW_WARN, anchor="center")

    def _render_craft_progress(self, surface, sw, sh):
        """Прогресс ручного крафта."""
        crafting = self.game.crafting
        if not crafting.is_crafting:
            return

        item = crafting.get_current_item()
        if item is None:
            return

        bar_w = 150
        bar_h = 14
        x = sw // 2 - bar_w // 2
        y = sh - 80

        name = get_item_name(item)
        draw_text(surface, f"Крафт: {name}", x, y - 16,
                  self.font_small, Colors.UI_TEXT)
        draw_progress_bar(surface, x, y, bar_w, bar_h,
                          crafting.get_progress(), Colors.UI_HIGHLIGHT)

        queue = crafting.get_queue_length()
        if queue > 1:
            draw_text(surface, f"+{queue - 1} в очереди",
                      x + bar_w + 8, y,
                      self.font_small, Colors.UI_TEXT_DIM)

    def _render_build_info(self, surface, sw, sh):
        """Подсказка при строительстве."""
        item_type = self.game.input.build_item
        name = get_item_name(item_type)
        count = self.game.player.inventory.count_item(item_type)

        text = f"Строим: {name} (×{count}) | R: поворот | ПКМ: отмена"
        draw_text(surface, text, sw // 2, sh - 60,
                  self.font_small, Colors.YELLOW_WARN, anchor="center")