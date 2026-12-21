"""
buildings/sign.py — Деревянная табличка 1x1 с текстом и пиксельным паттерном.
Текст вводится игроком после установки и отображается как tooltip при наведении.
"""
import hashlib
import random
import pygame

from config import Direction, ItemType
from buildings.building_base import Building


MAX_SIGN_TEXT_LENGTH = 80


def sanitize_sign_text(text) -> str:
    """Очистить текст таблички и ограничить его длину."""
    if text is None:
        return ""
    raw = str(text).replace('\r', ' ').replace('\n', ' ').replace('\t', ' ')
    cleaned = ''.join(ch for ch in raw if ord(ch) >= 32)
    return cleaned[:MAX_SIGN_TEXT_LENGTH]


class Sign(Building):
    """Деревянная табличка 1x1 на двух ножках с произвольной подписью."""

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH, text: str = ""):
        super().__init__(ItemType.SIGN, tx, ty, rotation)
        self.max_health = 60.0
        self.health = 60.0
        self.text = sanitize_sign_text(text)
        self._pattern_cache_key = None
        self._pattern = ()

    def set_text(self, text: str) -> str:
        """Обновить текст таблички с очисткой и лимитом длины."""
        self.text = sanitize_sign_text(text)
        self._pattern_cache_key = None
        return self.text

    def get_pixel_pattern(self, cols: int = 9, rows: int = 3) -> tuple:
        """Детерминированный чёрный пиксельный паттерн (имитация надписи)."""
        key = (self.tx, self.ty, self.text, cols, rows)
        if key == self._pattern_cache_key:
            return self._pattern

        digest = hashlib.blake2b(
            f"{self.tx},{self.ty}:{self.text}".encode('utf-8'),
            digest_size=8,
        ).digest()
        rng = random.Random(int.from_bytes(digest, 'big'))

        density = 0.58 if self.text else 0.16
        pixels = []
        for r in range(rows):
            row = []
            for c in range(cols):
                # Делаем края чуть чище, чтобы узор выглядел как строчки на доске.
                edge_bias = 0.7 if (c == 0 or c == cols - 1) else 1.0
                row.append(rng.random() < density * edge_bias)
            pixels.append(tuple(row))
        self._pattern = tuple(pixels)
        self._pattern_cache_key = key
        return self._pattern

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = max(1, int(rect.w * camera.zoom))
        sh = max(1, int(rect.h * camera.zoom))
        isx, isy = int(sx), int(sy)

        wood_board = (168, 120, 68)
        wood_light = (196, 148, 92)
        wood_dark = (104, 68, 36)
        ink = (18, 16, 14)

        if sw < 6:
            pygame.draw.rect(surface, wood_board, (isx, isy, sw, sh))
            return

        # Две деревянные ножки по бокам
        leg_w = max(2, sw // 6)
        leg_h = max(3, int(sh * 0.44))
        board_w = max(4, sw - max(2, sw // 10) * 2)
        board_h = max(4, int(sh * 0.54))
        board_x = isx + (sw - board_w) // 2
        board_y = isy + max(1, int(sh * 0.10))
        leg_y = board_y + board_h - max(1, int(camera.zoom))
        left_leg_x = board_x + max(1, board_w // 8)
        right_leg_x = board_x + board_w - leg_w - max(1, board_w // 8)

        for lx in (left_leg_x, right_leg_x):
            pygame.draw.rect(surface, wood_dark, (lx, leg_y, leg_w, leg_h))
            if leg_w >= 3:
                pygame.draw.rect(surface, (132, 88, 48),
                                 (lx + 1, leg_y, max(1, leg_w - 2),
                                  max(1, leg_h - 1)))

        # Верхняя деревянная дощечка
        board_rect = pygame.Rect(board_x, board_y, board_w, board_h)
        pygame.draw.rect(surface, wood_board, board_rect)
        pygame.draw.rect(surface, wood_light,
                         (board_x + 1, board_y + 1,
                          max(1, board_w - 2), max(1, board_h // 4)))
        pygame.draw.rect(surface, wood_dark, board_rect, max(1, int(camera.zoom)))

        # Чёрный «рандомный» пиксельный паттерн поверх деревяшки
        cols, rows = 9, 3
        pattern = self.get_pixel_pattern(cols=cols, rows=rows)
        inner_x = board_x + max(2, board_w // 9)
        inner_y = board_y + max(2, board_h // 5)
        inner_w = max(cols, board_w - max(4, (board_w // 9) * 2))
        inner_h = max(rows, board_h - max(4, (board_h // 5) * 2))
        cell_w = inner_w / cols
        cell_h = inner_h / rows
        px_w = max(1, int(cell_w * 0.85))
        px_h = max(1, int(cell_h * 0.72))

        for r, row in enumerate(pattern):
            for c, filled in enumerate(row):
                if not filled:
                    continue
                px = int(inner_x + c * cell_w)
                py = int(inner_y + r * cell_h)
                pygame.draw.rect(surface, ink, (px, py, px_w, px_h))

    def to_dict(self):
        d = super().to_dict()
        d['text'] = self.text
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.set_text(data.get('text', ''))
