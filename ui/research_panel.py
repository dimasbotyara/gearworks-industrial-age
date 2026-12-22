"""
ui/research_panel.py — Выбор исследования.

Открывается кнопкой из инвентаря и занимает весь экран, поэтому сетке
предметов и рецептам не мешает: слева список технологий по уровням, справа
стоимость, условия и кнопка запуска.
"""
import pygame

from config import RESEARCH_TREE, Colors
from core.translations import research_name
from entities.items import get_item_icon, get_item_name
from renderer.lucide_icons import get_lucide_icon
from utils import create_font, draw_progress_bar, draw_text


TEXT = {
    'ru': {
        'title': 'ИССЛЕДОВАНИЯ', 'back': 'Назад', 'tier': 'Уровень',
        'cost': 'Нужны колбы:', 'unlocks': 'Открывает:',
        'requires': 'Сначала изучите:', 'start': 'Исследовать',
        'pause': 'Отложить', 'done': 'Изучено', 'locked': 'Пока закрыто',
        'none': 'Сейчас ничего не изучается', 'current': 'Изучается',
        'labs': 'Колбы доставляют в лаборатории: им нужно электричество.',
        'hint': 'ЛКМ: выбрать • Колесо: прокрутка • Esc: назад к инвентарю',
    },
    'en': {
        'title': 'RESEARCH', 'back': 'Back', 'tier': 'Tier',
        'cost': 'Science packs:', 'unlocks': 'Unlocks:',
        'requires': 'Research first:', 'start': 'Research',
        'pause': 'Pause', 'done': 'Researched', 'locked': 'Locked',
        'none': 'Nothing is being researched', 'current': 'Researching',
        'labs': 'Deliver packs to laboratories. They need electricity.',
        'hint': 'Left click: select • Wheel: scroll • Esc: back to inventory',
    },
}

ROW_H = 32
HEADER_H = 26


class ResearchPanel:
    def __init__(self, game):
        self.game = game
        self.visible = False
        self.selected = None
        self.scroll = 0
        self.refresh_fonts()

        # Строки списка: заголовок уровня (число) либо ключ технологии
        self.rows = []
        tier = None
        for key, data in sorted(RESEARCH_TREE.items(),
                                key=lambda item: item[1]['tier']):
            if data['tier'] != tier:
                tier = data['tier']
                self.rows.append(tier)
            self.rows.append(key)

    def refresh_fonts(self):
        self.font = create_font(14)
        self.font_small = create_font(12)
        self.font_tiny = create_font(10)
        self.font_title = create_font(18, bold=True)

    def text(self, key):
        return TEXT.get(self.game.settings.get('language', 'en'),
                        TEXT['en'])[key]

    def open(self):
        research = self.game.research
        self.visible = True
        available = research.get_available_research()
        self.selected = (research.current_research
                         or (available[0]['key'] if available else None)
                         or self.rows[1])
        self._scroll_to_selected()

    def close(self):
        self.visible = False

    # ---- Геометрия ----
    def _layout(self):
        sw, sh = self.game.screen.get_size()
        top, bottom = 16, sh - 32
        list_w = min(420, (sw - 46) // 2)
        left = pygame.Rect(16, top, list_w, bottom - top)
        right = pygame.Rect(left.right + 14, top, sw - left.right - 30,
                            bottom - top)
        back_w = self.font_small.size(self.text('back'))[0] + 40
        return {
            'left': left, 'right': right,
            'list': pygame.Rect(left.x + 10, left.y + 44, left.w - 20,
                                left.h - 54),
            'back': pygame.Rect(right.right - back_w - 12, right.y + 8,
                                back_w, 26),
            'action': pygame.Rect(right.x + 14, right.bottom - 48,
                                  min(240, right.w - 28), 34),
        }

    def _row_rects(self, area):
        y = area.y - self.scroll
        for row in self.rows:
            height = HEADER_H if isinstance(row, int) else ROW_H
            yield row, pygame.Rect(area.x, y, area.w, height - 3)
            y += height

    def _clamp_scroll(self, area):
        total = sum(HEADER_H if isinstance(row, int) else ROW_H
                    for row in self.rows)
        self.scroll = max(0, min(self.scroll, total - area.h))

    def _scroll_to_selected(self):
        area = self._layout()['list']
        self.scroll = 0
        for row, rect in self._row_rects(area):
            if row == self.selected:
                self.scroll = rect.centery - area.centery
        self._clamp_scroll(area)

    # ---- Ввод ----
    def handle_input(self, inp):
        layout = self._layout()
        pos = inp.mouse_screen
        area = layout['list']
        if area.collidepoint(pos):
            self.scroll -= getattr(inp, 'mouse_wheel', 0) * ROW_H
        self._clamp_scroll(area)
        if not inp.mouse_left_pressed:
            return
        if layout['back'].collidepoint(pos):
            self.close()
        elif layout['action'].collidepoint(pos):
            self._activate()
        elif area.collidepoint(pos):
            for row, rect in self._row_rects(area):
                if not isinstance(row, int) and rect.collidepoint(pos):
                    self.selected = row
                    self.game.sound.play('ui_click')

    def _activate(self):
        """Кнопка справа: начать выбранное или отложить текущее."""
        current = self.game.research.current_research
        key = None if current == self.selected else self.selected
        success = self.game.choose_research(key)
        self.game.sound.play('ui_click' if success else 'ui_error')

    def _status(self, key):
        research = self.game.research
        state = research.research_state[key]
        if state['completed']:
            return 'done'
        if research.current_research == key:
            return 'current'
        return 'open' if state['unlocked'] else 'locked'

    # ---- Отрисовка ----
    def render(self, surface):
        layout = self._layout()
        self._clamp_scroll(layout['list'])
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 12, 205))
        surface.blit(shade, (0, 0))
        for name in ('left', 'right'):
            pygame.draw.rect(surface, Colors.UI_BG, layout[name],
                             border_radius=6)
            pygame.draw.rect(surface, Colors.UI_BORDER, layout[name], 2,
                             border_radius=6)
        draw_text(surface, self.text('title'), layout['left'].x + 12,
                  layout['left'].y + 10, self.font_title,
                  Colors.UI_HIGHLIGHT)
        self._render_list(surface, layout['list'])
        self._render_details(surface, layout)
        self._button(surface, layout['back'], self.text('back'), 'arrow-left')
        sw, sh = surface.get_size()
        draw_text(surface, self.text('hint'), sw // 2, sh - 15,
                  self.font_tiny, Colors.UI_TEXT_DIM, anchor='center')

    def _button(self, surface, rect, label, icon_name=None, enabled=True):
        hovered = enabled and rect.collidepoint(self.game.input.mouse_screen)
        pygame.draw.rect(surface, Colors.UI_BUTTON_HOVER if hovered
                         else Colors.UI_SLOT_EMPTY, rect, border_radius=4)
        pygame.draw.rect(surface, Colors.UI_HIGHLIGHT if enabled
                         else Colors.UI_BORDER_DIM, rect, 1, border_radius=4)
        color = Colors.UI_TEXT if enabled else Colors.UI_TEXT_DIM
        icon = get_lucide_icon(icon_name, 16, color) if icon_name else None
        width = self.font_small.size(label)[0] + (22 if icon else 0)
        x = rect.centerx - width // 2
        if icon is not None:
            surface.blit(icon, (x, rect.centery - 8))
            x += 22
        draw_text(surface, label, x, rect.centery, self.font_small, color,
                  anchor='midleft')

    def _render_list(self, surface, area):
        research = self.game.research
        old_clip = surface.get_clip()
        surface.set_clip(area)
        for row, rect in self._row_rects(area):
            if not rect.colliderect(area):
                continue
            if isinstance(row, int):
                draw_text(surface, f"{self.text('tier')} {row}", rect.x + 2,
                          rect.centery + 2, self.font_small,
                          Colors.UI_TEXT_DIM, anchor='midleft')
                continue
            status = self._status(row)
            hovered = (rect.collidepoint(self.game.input.mouse_screen)
                       and area.collidepoint(self.game.input.mouse_screen))
            fill = (Colors.UI_BUTTON_HOVER if hovered or row == self.selected
                    else Colors.UI_SLOT_FILLED if status in ('open', 'current')
                    else Colors.UI_SLOT_EMPTY)
            pygame.draw.rect(surface, fill, rect, border_radius=4)
            fraction = research.get_progress_for(row)
            if fraction > 0 and status != 'done':
                pygame.draw.rect(surface, Colors.UI_BLUE,
                                 (rect.x + 2, rect.bottom - 3,
                                  round((rect.w - 4) * fraction), 2))
            if row == self.selected:
                pygame.draw.rect(surface, Colors.UI_HIGHLIGHT, rect, 1,
                                 border_radius=4)
            icon = get_item_icon(RESEARCH_TREE[row]['unlocks'][0], 20)
            if status == 'locked':
                icon = icon.copy()
                icon.set_alpha(90)
            surface.blit(icon, (rect.x + 5, rect.centery - 10))

            # Справа: галочка изученного либо цвета нужных колб
            right = rect.right - 8
            if status == 'done':
                check = get_lucide_icon('circle-check', 16, Colors.UI_GREEN)
                if check is not None:
                    surface.blit(check, (right - 16, rect.centery - 8))
                right -= 20
            else:
                for pack in reversed(RESEARCH_TREE[row]['cost']):
                    pygame.draw.circle(surface, research.get_pack_color(pack),
                                       (right - 4, rect.centery), 4)
                    right -= 11
            color = {'done': Colors.UI_GREEN, 'current': Colors.UI_HIGHLIGHT,
                     'open': Colors.UI_TEXT,
                     'locked': Colors.UI_TEXT_DIM}[status]
            surface.set_clip(pygame.Rect(
                rect.x, rect.y, max(0, right - rect.x - 4),
                rect.h).clip(area))
            draw_text(surface, research_name(row), rect.x + 32, rect.centery,
                      self.font_small, color, anchor='midleft')
            surface.set_clip(area)
        surface.set_clip(old_clip)

    def _render_details(self, surface, layout):
        research = self.game.research
        panel, key = layout['right'], self.selected
        x, y = panel.x + 14, panel.y + 12
        old_clip = surface.get_clip()
        surface.set_clip(panel.inflate(-6, -6))

        current = research.current_research
        draw_text(surface, self.text('none') if current is None else
                  f"{self.text('current')}: {research_name(current)}",
                  x, y, self.font_small,
                  Colors.UI_TEXT_DIM if current is None
                  else Colors.UI_HIGHLIGHT)
        y += 36
        data = RESEARCH_TREE[key]
        status = self._status(key)
        draw_text(surface, research_name(key), x, y, self.font_title,
                  Colors.UI_TEXT)
        y += 34

        draw_text(surface, self.text('cost'), x, y, self.font_small,
                  Colors.UI_TEXT_DIM)
        y += 20
        consumed = research.research_state[key]['packs_consumed']
        for pack, needed in data['cost'].items():
            have = needed if status == 'done' else consumed.get(pack, 0)
            surface.blit(get_item_icon(pack, 18), (x, y))
            draw_text(surface, get_item_name(pack), x + 26, y + 9,
                      self.font_small, Colors.UI_TEXT, anchor='midleft')
            bar = pygame.Rect(x + panel.w // 2, y + 4, panel.w // 2 - 90, 10)
            if bar.w > 24:
                draw_progress_bar(surface, *bar, have / needed,
                                  research.get_pack_color(pack))
            draw_text(surface, f'{have}/{needed}', panel.right - 14, y + 9,
                      self.font_small, Colors.UI_TEXT, anchor='midright')
            y += 22

        y += 8
        draw_text(surface, self.text('unlocks'), x, y, self.font_small,
                  Colors.UI_TEXT_DIM)
        y += 20
        for item in data['unlocks']:
            surface.blit(get_item_icon(item, 20), (x, y))
            draw_text(surface, get_item_name(item), x + 28, y + 10,
                      self.font_small, Colors.UI_TEXT, anchor='midleft')
            y += 24

        missing = [name for name in data['prerequisites']
                   if not research.research_state[name]['completed']]
        if missing:
            y += 8
            draw_text(surface, self.text('requires'), x, y, self.font_small,
                      Colors.UI_TEXT_DIM)
            y += 20
            for name in missing:
                draw_text(surface, f'• {research_name(name)}', x, y,
                          self.font_small, Colors.UI_RED)
                y += 18
        elif status != 'done':
            draw_text(surface, self.text('labs'), x, y + 8, self.font_small,
                      Colors.UI_TEXT_DIM)

        surface.set_clip(old_clip)
        label = {'done': 'done', 'locked': 'locked', 'current': 'pause',
                 'open': 'start'}[status]
        self._button(surface, layout['action'], self.text(label),
                     'circle-check' if status == 'done' else 'flask-conical',
                     enabled=status in ('open', 'current'))
