"""
ui/menu.py — Главное меню: Одиночная, Мультиплеер, Настройки, Выход.
Выбор ника, настройки графики/звука/оптимизации.
"""
import pygame
from config import Colors, SCREEN_WIDTH, SCREEN_HEIGHT, DEFAULT_SETTINGS, WINDOW_TITLE
from utils import draw_text, create_font, draw_rect_with_border, scale_ui
from core.translations import t, set_language


class Button:
    """Кнопка UI."""

    def __init__(self, x, y, w, h, text, font, action=None):
        self.rect = pygame.Rect(x, y, w, h)
        self.text = text
        self.font = font
        self.action = action
        self.hovered = False
        self.pressed = False

    def update(self, mouse_pos, mouse_clicked):
        self.hovered = self.rect.collidepoint(mouse_pos)
        if self.hovered and mouse_clicked:
            self.pressed = True
            return self.action
        self.pressed = False
        return None

    def render(self, surface):
        if self.pressed:
            color = Colors.UI_BUTTON_PRESS
        elif self.hovered:
            color = Colors.UI_BUTTON_HOVER
        else:
            color = Colors.UI_BUTTON
        pygame.draw.rect(surface, color, self.rect)
        pygame.draw.rect(surface, Colors.UI_BORDER, self.rect, 2)

        text_color = Colors.UI_HIGHLIGHT if self.hovered else Colors.UI_TEXT
        draw_text(surface, self.text,
                  self.rect.centerx, self.rect.centery,
                  self.font, text_color, anchor="center")


class Slider:
    """Ползунок UI."""

    def __init__(self, x, y, w, h, label, value=0.5, font=None):
        self.rect = pygame.Rect(x, y, w, h)
        self.label = label
        self.value = value
        self.font = font
        self.dragging = False

    def update(self, mouse_pos, mouse_down, mouse_pressed):
        if mouse_pressed and self.rect.collidepoint(mouse_pos):
            self.dragging = True
        if not mouse_down:
            self.dragging = False
        if self.dragging:
            rel_x = mouse_pos[0] - self.rect.x
            self.value = max(0.0, min(1.0, rel_x / self.rect.w))

    def render(self, surface):
        # Подпись
        draw_text(surface, self.label,
                  self.rect.x, self.rect.y - 18,
                  self.font, Colors.UI_TEXT)

        # Полоска
        pygame.draw.rect(surface, Colors.UI_BG_LIGHT, self.rect)
        fill_w = int(self.rect.w * self.value)
        pygame.draw.rect(surface, Colors.UI_HIGHLIGHT,
                         (self.rect.x, self.rect.y, fill_w, self.rect.h))
        pygame.draw.rect(surface, Colors.UI_BORDER, self.rect, 1)

        # Ручка
        handle_x = self.rect.x + fill_w
        handle_r = self.rect.h // 2 + 2
        pygame.draw.circle(surface, Colors.UI_TEXT,
                           (handle_x, self.rect.centery), handle_r)

        # Значение
        draw_text(surface, f"{int(self.value * 100)}%",
                  self.rect.right + 10, self.rect.centery,
                  self.font, Colors.UI_TEXT_DIM, anchor="midleft")


class MainMenu:
    """Главное меню игры."""

    def __init__(self, game):
        self.game = game
        s = game.settings
        # Устанавливаем текущий язык
        set_language(s.get('language', 'en'))

        # Экран при старте
        if s.get('first_launch', False):
            self.screen = 'language_select'
        else:
            self.screen = 'main'

        font_large = create_font(36, bold=True)
        font_medium = create_font(22)
        font_small = create_font(16)
        self.font_large = font_large
        self.font_medium = font_medium
        self.font_small = font_small

        cx = SCREEN_WIDTH // 2
        btn_w = scale_ui(300)
        btn_h = scale_ui(50)
        start_y = scale_ui(280)

        self.buttons_main = [
            Button(cx - btn_w // 2, start_y, btn_w, btn_h,
                   t("menu_singleplayer"), font_medium, 'start'),
            Button(cx - btn_w // 2, start_y + scale_ui(70), btn_w, btn_h,
                   t("menu_multiplayer"), font_medium, 'multiplayer'),
            Button(cx - btn_w // 2, start_y + scale_ui(140), btn_w, btn_h,
                   t("menu_settings"), font_medium, 'settings'),
            Button(cx - btn_w // 2, start_y + scale_ui(210), btn_w, btn_h,
                   t("menu_load"), font_medium, 'load'),
            Button(cx - btn_w // 2, start_y + scale_ui(280), btn_w, btn_h,
                   t("menu_quit"), font_medium, 'quit'),
        ]

        # Настройки
        slider_x = cx - scale_ui(120)
        slider_w = scale_ui(240)
        slider_h = scale_ui(16)
        sy = 200
        self.sliders = [
            Slider(slider_x, sy, slider_w, slider_h,
                   t("settings_master_vol"), s.get('master_volume', 0.7), font_small),
            Slider(slider_x, sy + 60, slider_w, slider_h,
                   t("settings_music_vol"), s.get('music_volume', 0.5), font_small),
            Slider(slider_x, sy + 120, slider_w, slider_h,
                   t("settings_sfx_vol"), s.get('sfx_volume', 0.8), font_small),
            Slider(slider_x, sy + 180, slider_w, slider_h,
                   t("settings_particles"), s.get('particle_density', 1.0), font_small),
        ]
        self.buttons_settings = [
            Button(cx - btn_w // 2, sy + 240, btn_w, btn_h,
                   "", font_small, 'toggle_lang'),
            Button(cx - btn_w // 2, sy + 300, btn_w, btn_h,
                   "", font_small, 'toggle_lowq'),
            Button(cx - btn_w // 2, sy + 360, btn_w, btn_h,
                   t("settings_nickname"), font_medium, 'nickname'),
            Button(cx - btn_w // 2, sy + 430, btn_w, btn_h,
                   t("settings_back"), font_medium, 'back'),
        ]

        # Выбор языка
        self.buttons_lang = [
            Button(cx - btn_w // 2, sy + 50, btn_w, btn_h, t("lang_en"), font_medium, 'en'),
            Button(cx - btn_w // 2, sy + 120, btn_w, btn_h, t("lang_ru"), font_medium, 'ru'),
        ]

        # Ник
        self.nickname = s.get('nickname', 'Engineer')
        self.nickname_editing = False

        # Анимация фона
        self._bg_timer = 0.0

    def handle_input(self, inp) -> str:
        mouse_pos = inp.mouse_screen
        clicked = inp.mouse_left_pressed

        if self.screen == 'language_select':
            for btn in self.buttons_lang:
                result = btn.update(mouse_pos, clicked)
                if result:
                    self.game.settings['language'] = result
                    self.game.settings['first_launch'] = False
                    set_language(result)
                    self._update_texts()
                    self._apply_settings()
                    self.screen = 'main'
                    return None

        elif self.screen == 'main':
            for btn in self.buttons_main:
                result = btn.update(mouse_pos, clicked)
                if result:
                    if result == 'settings':
                        self.screen = 'settings'
                        return None
                    return result

        elif self.screen == 'settings':
            for slider in self.sliders:
                slider.update(mouse_pos, inp.mouse_left, clicked)

            for btn in self.buttons_settings:
                result = btn.update(mouse_pos, clicked)
                if result == 'back':
                    self._apply_settings()
                    self.screen = 'main'
                elif result == 'toggle_lowq':
                    self.game.settings['low_quality_mode'] = not self.game.settings.get('low_quality_mode', False)
                elif result == 'toggle_lang':
                    lang = self.game.settings.get('language', 'en')
                    new_lang = 'ru' if lang == 'en' else 'en'
                    self.game.settings['language'] = new_lang
                    set_language(new_lang)
                    self._update_texts()
                elif result == 'nickname':
                    self.nickname_editing = True
                    inp.start_text_input(self.nickname, self._on_nickname_set)

            if inp.is_action('text_submit'):
                self.nickname_editing = False

            if inp.is_action('escape'):
                self._apply_settings()
                self.screen = 'main'

        return None

    def _update_texts(self):
        self.buttons_main[0].text = t("menu_singleplayer")
        self.buttons_main[1].text = t("menu_multiplayer")
        self.buttons_main[2].text = t("menu_settings")
        self.buttons_main[3].text = t("menu_load")
        self.buttons_main[4].text = t("menu_quit")
        self.sliders[0].label = t("settings_master_vol")
        self.sliders[1].label = t("settings_music_vol")
        self.sliders[2].label = t("settings_sfx_vol")
        self.sliders[3].label = t("settings_particles")
        self.buttons_settings[2].text = t("settings_nickname")
        self.buttons_settings[3].text = t("settings_back")

    def _on_nickname_set(self, text):
        self.nickname = text[:20] if text else "Engineer"
        self.game.settings['nickname'] = self.nickname
        self.nickname_editing = False

    def _apply_settings(self):
        s = self.game.settings
        s['master_volume'] = self.sliders[0].value
        s['music_volume'] = self.sliders[1].value
        s['sfx_volume'] = self.sliders[2].value
        s['particle_density'] = self.sliders[3].value
        s['nickname'] = self.nickname
        self.game.sound.update_volumes(s)
        self.game.settings_manager.save(s)

    def update(self, dt):
        self._bg_timer += dt

    def render(self, surface):
        surface.fill(Colors.UI_BG)

        # Декоративные шестерни на фоне
        self._draw_background(surface)

        if self.screen == 'main':
            self._render_main(surface)
        elif self.screen == 'settings':
            self._render_settings(surface)
        elif self.screen == 'language_select':
            self._render_language_select(surface)

    def _draw_background(self, surface):
        """Анимированный индустриальный фон."""
        import math
        sw, sh = surface.get_size()

        # Тёмные шестерни
        for i in range(5):
            angle = self._bg_timer * (0.2 + i * 0.1)
            cx = int(sw * (0.15 + i * 0.2))
            cy = int(sh * 0.7 + math.sin(self._bg_timer + i) * 30)
            r = 40 + i * 15
            color = (35 + i * 3, 32 + i * 2, 28 + i * 2)
            pygame.draw.circle(surface, color, (cx, cy), r, 3)
            for j in range(8):
                a = angle + j * (math.pi / 4)
                gx = int(cx + math.cos(a) * r)
                gy = int(cy + math.sin(a) * r)
                pygame.draw.line(surface, color, (cx, cy), (gx, gy), 2)

    def _render_main(self, surface):
        sw = surface.get_width()
        # Заголовок
        draw_text(surface, "Gearworks", sw // 2, 100,
                  self.font_large, Colors.UI_HIGHLIGHT, anchor="center")
        draw_text(surface, "Industrial Age", sw // 2, 145,
                  self.font_small, Colors.UI_TEXT_DIM, anchor="center")
        draw_text(surface, f"{self.nickname}", sw // 2, 200,
                  self.font_small, Colors.ORANGE_GLOW, anchor="center")

        for btn in self.buttons_main:
            btn.render(surface)

        # Подсказка
        draw_text(surface, "v0.1 — Python + Pygame CE",
                  sw // 2, surface.get_height() - 30,
                  self.font_small, Colors.UI_TEXT_DIM, anchor="center")

    def _render_settings(self, surface):
        sw = surface.get_width()
        draw_text(surface, t("settings_title"), sw // 2, 100,
                  self.font_large, Colors.UI_HIGHLIGHT, anchor="center")

        # Ник
        nick_color = Colors.YELLOW_WARN if self.nickname_editing else Colors.UI_TEXT
        draw_text(surface, f"{self.nickname}", sw // 2, 155,
                  self.font_medium, nick_color, anchor="center")

        for slider in self.sliders:
            slider.render(surface)

        # Статус языка
        lang = self.game.settings.get('language', 'en')
        self.buttons_settings[0].text = f"{t('settings_language')}: {t('lang_' + lang)}"

        # Статус низкого качества
        lq = self.game.settings.get('low_quality_mode', False)
        lq_text = t("settings_on") if lq else t("settings_off")
        self.buttons_settings[1].text = f"{t('settings_low_quality')}: {lq_text}"

        for btn in self.buttons_settings:
            btn.render(surface)

    def _render_language_select(self, surface):
        sw = surface.get_width()
        draw_text(surface, t("lang_select_title"), sw // 2, 180,
                  self.font_large, Colors.UI_HIGHLIGHT, anchor="center")
                  
        for btn in self.buttons_lang:
            btn.render(surface)