"""
ui/chat.py — Чат мультиплеера.
"""
import pygame
from config import Colors
from utils import draw_text, create_font


class Chat:
    """Чат для мультиплеера."""

    def __init__(self, game):
        self.game = game
        self.refresh_fonts()
        self.messages = []  # [(nickname, text, timestamp)]
        self.max_messages = 50
        self.visible_messages = 8
        self.is_open = False
        self.input_text = ""
        self.fade_timer = 0.0

    def refresh_fonts(self):
        """Пересоздать шрифты после смены масштаба UI."""
        self.font = create_font(13)
        self.fade_duration = 8.0

    def add_message(self, nickname: str, text: str):
        import time
        self.messages.append((nickname, text, time.time()))
        if len(self.messages) > self.max_messages:
            self.messages.pop(0)
        self.fade_timer = 0.0

    def open(self, input_manager):
        self.is_open = True
        self.input_text = ""
        input_manager.start_text_input("", self._on_submit)

    def _on_submit(self, text):
        if text.strip():
            self.send(text.strip())
        self.is_open = False

    def send(self, text: str):
        """Показать своё сообщение и отправить его остальным игрокам."""
        nick = self.game.settings.get('nickname', 'Engineer')
        self.add_message(nick, text)
        client = getattr(self.game, 'network_client', None)
        server = getattr(self.game, 'network_server', None)
        if client:
            client.send_chat(text)
        elif server:
            from network.protocol import make_chat
            server.queue_broadcast(make_chat('host', nick, text))

    def update(self, dt):
        self.fade_timer += dt
        # Esc закрывает текстовый ввод в InputManager без вызова _on_submit.
        if self.is_open and not self.game.input.text_input_active:
            self.is_open = False

    def render(self, surface: pygame.Surface):
        sw, sh = surface.get_size()
        x = 10
        y = sh - 200
        line_h = 18

        # Показываем последние сообщения (с затуханием)
        import time
        now = time.time()
        visible = self.messages[-self.visible_messages:]

        for i, (nick, text, ts) in enumerate(visible):
            age = now - ts
            if not self.is_open and age > self.fade_duration:
                continue

            alpha = 255
            if not self.is_open and age > self.fade_duration - 2:
                alpha = int(255 * (self.fade_duration - age) / 2)
                alpha = max(0, min(255, alpha))

            msg_y = y + i * line_h
            nick_color = (*Colors.UI_HIGHLIGHT[:3],)
            text_color = (*Colors.UI_TEXT[:3],)

            nick_str = f"<{nick}> "
            if alpha < 255:
                # Полупрозрачный текст через отдельную поверхность
                nick_surf = self.font.render(nick_str, True, nick_color)
                text_surf = self.font.render(text, True, text_color)
                nick_surf.set_alpha(alpha)
                text_surf.set_alpha(alpha)
                surface.blit(nick_surf, (x, msg_y))
                surface.blit(text_surf, (x + nick_surf.get_width(), msg_y))
            else:
                draw_text(surface, nick_str, x, msg_y, self.font, nick_color)
                nick_w = self.font.size(nick_str)[0]
                draw_text(surface, text, x + nick_w, msg_y, self.font, text_color)

        # Поле ввода
        if self.is_open:
            input_y = y + self.visible_messages * line_h + 5
            input_rect = pygame.Rect(x, input_y, 400, 24)
            pygame.draw.rect(surface, Colors.UI_BG, input_rect)
            pygame.draw.rect(surface, Colors.UI_BORDER, input_rect, 1)

            inp = self.game.input
            draw_text(surface, f"> {inp.text_buffer}_",
                      x + 4, input_y + 3, self.font, Colors.UI_TEXT)