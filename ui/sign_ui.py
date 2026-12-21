"""
ui/sign_ui.py — Оверлей ввода текста таблички и tooltip при наведении.
"""
import pygame

from buildings.sign import MAX_SIGN_TEXT_LENGTH, sanitize_sign_text
from config import Colors
from core.translations import t
from utils import create_font, draw_text, scale_ui


def wrap_text(text: str, font, max_width: int) -> list[str]:
    """Разбить текст по строкам, чтобы он поместился в max_width пикселей."""
    if not text:
        return []
    lines = []
    current = ""
    for word in text.split(' '):
        candidate = word if not current else f"{current} {word}"
        if font.size(candidate)[0] <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = ""
        # Длинное слово без пробелов режем посимвольно.
        chunk = ""
        for ch in word:
            if chunk and font.size(chunk + ch)[0] > max_width:
                lines.append(chunk)
                chunk = ch
            else:
                chunk += ch
        current = chunk
    if current:
        lines.append(current)
    return lines


def render_sign_tooltip(surface: pygame.Surface, font, sign, mouse_pos):
    """Отрисовать tooltip с надписью таблички при наведении мыши."""
    text = getattr(sign, 'text', '')
    if not text:
        return
    sw, sh = surface.get_size()
    max_text_w = min(scale_ui(320), max(120, sw - 40))
    lines = wrap_text(text, font, max_text_w)
    if not lines:
        return

    pad_x = max(6, scale_ui(10))
    pad_y = max(4, scale_ui(7))
    line_h = font.get_linesize()
    box_w = max(font.size(line)[0] for line in lines) + pad_x * 2
    box_h = len(lines) * line_h + pad_y * 2

    mx, my = int(mouse_pos[0]), int(mouse_pos[1])
    x = mx + scale_ui(16)
    y = my - box_h - scale_ui(10)
    if x + box_w > sw - 6:
        x = max(6, sw - box_w - 6)
    if y < 6:
        y = min(sh - box_h - 6, my + scale_ui(20))

    rect = pygame.Rect(x, y, box_w, box_h)
    bg = pygame.Surface(rect.size, pygame.SRCALPHA)
    bg.fill((22, 18, 14, 232))
    surface.blit(bg, rect.topleft)
    pygame.draw.rect(surface, (196, 148, 92), rect, 1,
                     border_radius=max(2, scale_ui(5)))

    ty = rect.y + pad_y
    for line in lines:
        draw_text(surface, line, rect.x + pad_x, ty, font, Colors.UI_TEXT)
        ty += line_h


class SignUI:
    """Модальное окно ввода текста для деревянной таблички."""

    def __init__(self, game):
        self.game = game
        self.visible = False
        self.target_sign = None
        self._caret_timer = 0.0
        self._done_rect = pygame.Rect(0, 0, 0, 0)
        self._cancel_rect = pygame.Rect(0, 0, 0, 0)
        self.refresh_fonts()

    def refresh_fonts(self):
        self.font_title = create_font(16, bold=True)
        self.font = create_font(14)
        self.font_small = create_font(11)

    def open(self, sign):
        """Открыть оверлей редактирования таблички."""
        self.target_sign = sign
        self.visible = True
        self._caret_timer = 0.0
        initial = sanitize_sign_text(getattr(sign, 'text', ''))
        inp = self.game.input
        for key in inp.keys:
            inp.keys[key] = False
        if hasattr(self.game, '_build_drag_active'):
            self.game._build_drag_active = False
        inp.start_text_input(initial, None)

    def close(self, save: bool = False):
        """Закрыть оверлей, опционально сохранив текст и отправив его в сеть."""
        sign = self.target_sign
        inp = self.game.input
        raw_text = inp.text_buffer if save else ""
        if inp.text_input_active:
            inp.stop_text_input()
        else:
            inp.text_buffer = ""

        self.visible = False
        self.target_sign = None

        if save and sign is not None and getattr(sign, 'alive', True):
            text = sign.set_text(raw_text)
            client = getattr(self.game, 'network_client', None)
            if client is not None and hasattr(client, 'send_sign_update'):
                client.send_sign_update(sign.tx, sign.ty, text)
            server = getattr(self.game, 'network_server', None)
            if server is not None and hasattr(server, 'queue_broadcast'):
                from network.protocol import make_sign_update
                server.queue_broadcast(make_sign_update(sign.tx, sign.ty, text))

    def _layout(self, surface):
        sw, sh = surface.get_size()
        panel_w = min(scale_ui(460), max(260, sw - 40))
        panel_h = scale_ui(196)
        panel = pygame.Rect(0, 0, panel_w, panel_h)
        panel.center = (sw // 2, sh // 2)

        pad = scale_ui(18)
        input_rect = pygame.Rect(
            panel.x + pad, panel.y + scale_ui(52),
            panel.w - pad * 2, scale_ui(54),
        )
        btn_h = scale_ui(34)
        btn_w = scale_ui(140)
        btn_gap = scale_ui(12)
        btn_y = panel.bottom - pad - btn_h
        done_rect = pygame.Rect(
            panel.centerx - btn_w - btn_gap // 2, btn_y, btn_w, btn_h,
        )
        cancel_rect = pygame.Rect(
            panel.centerx + btn_gap // 2, btn_y, btn_w, btn_h,
        )
        return panel, input_rect, done_rect, cancel_rect

    def handle_input(self, inp):
        if not self.visible:
            return
        if len(inp.text_buffer) > MAX_SIGN_TEXT_LENGTH:
            inp.text_buffer = inp.text_buffer[:MAX_SIGN_TEXT_LENGTH]

        if inp.is_action('text_submit'):
            submitted = inp.get_action('text_submit')
            inp.text_buffer = sanitize_sign_text(submitted)
            self.close(save=True)
            return

        if inp.is_action('text_cancel') or not inp.text_input_active:
            self.close(save=False)
            return

        if inp.mouse_left_pressed:
            _, _, self._done_rect, self._cancel_rect = self._layout(
                self.game.screen
            )
            mx, my = inp.mouse_screen
            if self._done_rect.collidepoint(mx, my):
                self.close(save=True)
                return
            if self._cancel_rect.collidepoint(mx, my):
                self.close(save=False)
                return

    def render(self, surface: pygame.Surface):
        if not self.visible:
            return
        sw, sh = surface.get_size()
        overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 145))
        surface.blit(overlay, (0, 0))

        panel, input_rect, done_rect, cancel_rect = self._layout(surface)
        self._done_rect = done_rect
        self._cancel_rect = cancel_rect

        pygame.draw.rect(surface, (36, 30, 24), panel, border_radius=scale_ui(8))
        pygame.draw.rect(surface, (196, 148, 92), panel, 2,
                         border_radius=scale_ui(8))

        draw_text(surface, t('sign_title'), panel.centerx, panel.y + scale_ui(24),
                  self.font_title, Colors.UI_HIGHLIGHT, anchor='center')

        # Поле ввода
        pygame.draw.rect(surface, (18, 16, 14), input_rect,
                         border_radius=scale_ui(4))
        pygame.draw.rect(surface, (168, 120, 68), input_rect, 1,
                         border_radius=scale_ui(4))

        buf = self.game.input.text_buffer[:MAX_SIGN_TEXT_LENGTH]
        self._caret_timer += 1.0 / 60.0
        caret = "_" if int(self._caret_timer * 2) % 2 == 0 else ""
        if not buf:
            placeholder = t('sign_placeholder')
            draw_text(surface, placeholder,
                      input_rect.x + scale_ui(8), input_rect.y + scale_ui(8),
                      self.font, Colors.UI_TEXT_DIM)
            if caret:
                draw_text(surface, caret,
                          input_rect.x + scale_ui(8), input_rect.y + scale_ui(8),
                          self.font, Colors.UI_TEXT)
        else:
            lines = wrap_text(buf + caret, self.font,
                              max(40, input_rect.w - scale_ui(16)))
            ly = input_rect.y + scale_ui(6)
            line_h = self.font.get_linesize()
            for line in lines[:2]:
                draw_text(surface, line, input_rect.x + scale_ui(8), ly,
                          self.font, Colors.UI_TEXT)
                ly += line_h

        # Счётчик символов и подсказка
        count_text = f"{len(buf)}/{MAX_SIGN_TEXT_LENGTH}"
        count_color = (Colors.YELLOW_WARN if len(buf) >= MAX_SIGN_TEXT_LENGTH
                       else Colors.UI_TEXT_DIM)
        draw_text(surface, count_text, input_rect.right,
                  input_rect.bottom + scale_ui(5),
                  self.font_small, count_color, anchor='topright')
        draw_text(surface, t('sign_hint'), input_rect.x,
                  input_rect.bottom + scale_ui(5),
                  self.font_small, Colors.UI_TEXT_DIM)

        # Кнопки снизу
        mouse = self.game.input.mouse_screen
        done_bg = ((88, 138, 72) if done_rect.collidepoint(mouse)
                   else (66, 110, 54))
        cancel_bg = ((96, 62, 56) if cancel_rect.collidepoint(mouse)
                     else (72, 48, 44))
        pygame.draw.rect(surface, done_bg, done_rect, border_radius=scale_ui(5))
        pygame.draw.rect(surface, (142, 192, 124), done_rect, 1,
                         border_radius=scale_ui(5))
        draw_text(surface, t('sign_done'), done_rect.centerx, done_rect.centery,
                  self.font, Colors.UI_TEXT, anchor='center')

        pygame.draw.rect(surface, cancel_bg, cancel_rect,
                         border_radius=scale_ui(5))
        pygame.draw.rect(surface, Colors.UI_BORDER, cancel_rect, 1,
                         border_radius=scale_ui(5))
        draw_text(surface, t('sign_cancel'), cancel_rect.centerx,
                  cancel_rect.centery, self.font, Colors.UI_TEXT, anchor='center')
