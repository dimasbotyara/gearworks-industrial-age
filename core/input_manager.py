"""
core/input_manager.py — Обработка всего ввода: клавиатура, мышь, горячие клавиши.
Использует СКАН-КОДЫ для работы на любой раскладке.
"""
import pygame
from config import (
    Direction, ItemType, TILE_SIZE, BUILDING_SIZES
)

# ============================================================
# Скан-коды физических клавиш (работают на ЛЮБОЙ раскладке)
# Эти коды соответствуют позиции клавиши на клавиатуре,
# а не символу, который она генерирует.
# ============================================================
SCAN_W = pygame.KSCAN_W           # 26
SCAN_A = pygame.KSCAN_A           # 4
SCAN_S = pygame.KSCAN_S           # 22
SCAN_D = pygame.KSCAN_D           # 7
SCAN_E = pygame.KSCAN_E           # 8
SCAN_I = pygame.KSCAN_I           # 12
SCAN_R = pygame.KSCAN_R           # 21
SCAN_Q = pygame.KSCAN_Q           # 20
SCAN_Z = pygame.KSCAN_Z           # 29
SCAN_1 = pygame.KSCAN_1           # 30
SCAN_2 = pygame.KSCAN_2           # 31
SCAN_3 = pygame.KSCAN_3           # 32
SCAN_4 = pygame.KSCAN_4           # 33
SCAN_5 = pygame.KSCAN_5           # 34
SCAN_6 = pygame.KSCAN_6           # 35
SCAN_7 = pygame.KSCAN_7           # 36
SCAN_8 = pygame.KSCAN_8           # 37
SCAN_9 = pygame.KSCAN_9           # 38
SCAN_F3 = pygame.KSCAN_F3         # 60
SCAN_F5 = pygame.KSCAN_F5         # 62
SCAN_F9 = pygame.KSCAN_F9         # 66
SCAN_F11 = pygame.KSCAN_F11       # 68
SCAN_TAB = pygame.KSCAN_TAB           # 43
SCAN_SPACE = pygame.KSCAN_SPACE       # 44
SCAN_ESCAPE = pygame.KSCAN_ESCAPE     # 41
SCAN_RETURN = pygame.KSCAN_RETURN     # 40
SCAN_BACKSPACE = pygame.KSCAN_BACKSPACE  # 42
SCAN_GRAVE = pygame.KSCAN_GRAVE       # 53 — «~» / «ё»: игровая консоль
SCAN_F10 = pygame.KSCAN_F10           # 67 — альтернатива консоли
SCAN_UP = pygame.KSCAN_UP
SCAN_DOWN = pygame.KSCAN_DOWN
SCAN_PAGEUP = pygame.KSCAN_PAGEUP
SCAN_PAGEDOWN = pygame.KSCAN_PAGEDOWN


class InputManager:
    """
    Централизованная обработка ввода.
    Использует скан-коды для корректной работы на русской и любой другой раскладке.
    """

    def __init__(self):
        # Состояние клавиш движения
        self.keys = {
            'up': False, 'down': False,
            'left': False, 'right': False,
        }

        # Мышь
        self.mouse_screen = (0, 0)
        self.mouse_world = (0.0, 0.0)
        self.mouse_tile = (0, 0)
        self.mouse_left = False
        self.mouse_right = False
        self.mouse_left_pressed = False
        self.mouse_right_pressed = False
        self.mouse_left_released = False
        self.mouse_right_released = False

        # Действия (одиночные события за кадр)
        self.actions = {}

        # Строительство
        self.build_item = None
        self.build_rotation = Direction.NORTH
        self.build_ghost_tx = 0
        self.build_ghost_ty = 0
        self.build_can_place = False

        # Текстовый ввод (для чата/ника/консоли)
        self.text_input_active = False
        self.text_buffer = ""
        self.text_callback = None
        self._skip_text_once = False

        # Горячая панель (1-9)
        self.hotbar_slots = [None] * 9
        self.selected_hotbar = -1

    def update(self, events: list, camera):
        """
        Обработка всех событий за кадр.
        """
        # Сбрасываем одиночные события
        self.mouse_left_pressed = False
        self.mouse_right_pressed = False
        self.mouse_left_released = False
        self.mouse_right_released = False
        self.mouse_wheel = 0
        self.actions.clear()

        for event in events:
            if event.type == pygame.KEYDOWN:
                self._handle_key_down(event)
            elif event.type == pygame.KEYUP:
                self._handle_key_up(event)
            elif event.type == pygame.MOUSEBUTTONDOWN:
                self._handle_mouse_down(event)
            elif event.type == pygame.MOUSEBUTTONUP:
                self._handle_mouse_up(event)
            elif event.type == pygame.MOUSEMOTION:
                self.mouse_screen = event.pos
            elif event.type == pygame.MOUSEWHEEL:
                self.mouse_wheel += event.y
                if camera:
                    camera.handle_zoom(event)
            elif event.type == pygame.TEXTINPUT:
                if self.text_input_active:
                    # «~» уже обработан как хоткей консоли — символ не вводим.
                    if getattr(self, '_skip_text_once', False):
                        self._skip_text_once = False
                    else:
                        self.text_buffer += event.text

        # Обновляем мировые координаты мыши
        if camera:
            self.mouse_world = camera.screen_to_world(*self.mouse_screen)
            self.mouse_tile = camera.screen_to_tile(*self.mouse_screen)

        # Обновляем призрак строительства
        if self.build_item:
            self._update_build_ghost()

    def _handle_key_down(self, event):
        """Обработка нажатия клавиши через СКАН-КОД."""
        sc = event.scancode

        # ---- Текстовый ввод (чат, ник, консоль) ----
        if self.text_input_active:
            if sc == SCAN_RETURN:
                self.actions['text_submit'] = self.text_buffer
                self.text_input_active = False
                if self.text_callback:
                    self.text_callback(self.text_buffer)
                    self.text_callback = None
            elif sc == SCAN_ESCAPE:
                self.text_input_active = False
                self.text_buffer = ""
                self.text_callback = None
            elif sc == SCAN_BACKSPACE:
                self.text_buffer = self.text_buffer[:-1]
            # Спецклавиши: история/автодополнение/прокрутка консоли.
            elif sc == SCAN_TAB:
                self.actions['text_tab'] = True
            elif sc == SCAN_UP:
                self.actions['text_up'] = True
            elif sc == SCAN_DOWN:
                self.actions['text_down'] = True
            elif sc == SCAN_PAGEUP:
                self.actions['text_pageup'] = True
            elif sc == SCAN_PAGEDOWN:
                self.actions['text_pagedown'] = True
            elif sc == SCAN_F10:
                self.actions['console_toggle'] = True
            elif sc == SCAN_GRAVE:
                # «~» закрывает консоль, но не должен попадать в текст:
                # пропускаем соответствующий TEXTINPUT.
                self.actions['console_toggle'] = True
                self._skip_text_once = True
            # Ввод символов обрабатывается через TEXTINPUT
            return

        # ---- Движение WASD (скан-коды = физическая позиция) ----
        if sc == SCAN_W:
            self.keys['up'] = True
        elif sc == SCAN_S:
            self.keys['down'] = True
        elif sc == SCAN_A:
            self.keys['left'] = True
        elif sc == SCAN_D:
            self.keys['right'] = True

        # ---- Действия ----
        elif sc == SCAN_ESCAPE:
            self.actions['escape'] = True
        elif sc == SCAN_E:
            self.actions['interact'] = True
        elif sc == SCAN_RETURN:
            self.actions['enter'] = True
        elif sc == SCAN_I:
            self.actions['inventory'] = True
        elif sc == SCAN_Z:
            self.actions['drop_item'] = True
        elif sc == SCAN_R:
            self.actions['rotate'] = True
            self.build_rotation = Direction.rotate_cw(self.build_rotation)
        elif sc == SCAN_Q:
            self.actions['pipette'] = True
        elif sc == SCAN_SPACE:
            self.actions['shoot'] = True
        elif sc == SCAN_TAB:
            self.actions['tab'] = True
        elif sc == SCAN_GRAVE or sc == SCAN_F10:
            # «~» (ё) / F10 — открыть игровую консоль
            self.actions['console_toggle'] = True

        # ---- Горячие клавиши 1-9 (скан-коды) ----
        elif SCAN_1 <= sc <= SCAN_9:
            slot = sc - SCAN_1
            self.actions['hotbar'] = slot
            self.selected_hotbar = slot

        # ---- F-клавиши ----
        elif sc == SCAN_F5:
            self.actions['quicksave'] = True
        elif sc == SCAN_F9:
            self.actions['quickload'] = True
        elif sc == SCAN_F3:
            self.actions['debug'] = True
        elif sc == SCAN_F11:
            self.actions['fullscreen'] = True

    def _handle_key_up(self, event):
        """Отпускание клавиши через СКАН-КОД."""
        sc = event.scancode
        if sc == SCAN_W:
            self.keys['up'] = False
        elif sc == SCAN_S:
            self.keys['down'] = False
        elif sc == SCAN_A:
            self.keys['left'] = False
        elif sc == SCAN_D:
            self.keys['right'] = False

    def _handle_mouse_down(self, event):
        if hasattr(event, 'pos'):
            self.mouse_screen = event.pos
        if event.button == 1:
            self.mouse_left = True
            self.mouse_left_pressed = True
        elif event.button == 3:
            self.mouse_right = True
            self.mouse_right_pressed = True

    def _handle_mouse_up(self, event):
        if event.button == 1:
            self.mouse_left = False
            self.mouse_left_released = True
        elif event.button == 3:
            self.mouse_right = False
            self.mouse_right_released = True

    def _update_build_ghost(self):
        """Обновить позицию призрака строительства."""
        size = BUILDING_SIZES.get(self.build_item, (1, 1))
        w, h = size
        if self.build_rotation in (Direction.EAST, Direction.WEST):
            w, h = h, w

        # Привязка к сетке (центрируем под курсором)
        self.build_ghost_tx = self.mouse_tile[0] - w // 2
        self.build_ghost_ty = self.mouse_tile[1] - h // 2

    def select_building(self, item_type: str):
        """Выбрать здание для постройки."""
        self.build_item = item_type
        self.build_rotation = Direction.NORTH

    def cancel_building(self):
        """Отменить выбор здания."""
        self.build_item = None

    def start_text_input(self, initial_text: str = "",
                         callback=None):
        """Активировать текстовый ввод (чат, ник, консоль)."""
        self.text_input_active = True
        self.text_buffer = initial_text
        self.text_callback = callback
        self._skip_text_once = False
        # Нажатые клавиши движения не должны «протекать» в игру.
        for key in self.keys:
            self.keys[key] = False
        # Включаем повтор клавиш для удобного ввода
        pygame.key.set_repeat(500, 50)
        # Включаем IME / текстовый ввод
        pygame.key.start_text_input()

    def stop_text_input(self):
        """Деактивировать текстовый ввод."""
        self.text_input_active = False
        pygame.key.set_repeat(0, 0)
        pygame.key.stop_text_input()

    def is_action(self, name: str) -> bool:
        """Проверить, произошло ли действие в этом кадре."""
        return name in self.actions

    def get_action(self, name: str):
        """Получить значение действия."""
        return self.actions.get(name)

    def setup_hotbar(self, items: list):
        """Настроить горячую панель."""
        for i, item in enumerate(items[:9]):
            self.hotbar_slots[i] = item