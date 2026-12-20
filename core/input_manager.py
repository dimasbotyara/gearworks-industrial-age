"""
core/input_manager.py — Обработка всего ввода: клавиатура, мышь, горячие клавиши.
Использует СКАН-КОДЫ для работы на любой раскладке.

Игровые действия (движение, взаимодействие и т.д.) привязаны к клавишам
через settings["keybinds"] и переназначаются в настройках (вкладка
«Управление»). Раскладки-независимые служебные клавиши (ESC, Enter,
Backspace, Tab, цифры быстрого доступа, F10) остаются фиксированными.
"""
import pygame
from config import (
    Direction, ItemType, TILE_SIZE, BUILDING_SIZES, DEFAULT_KEYBINDS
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
SCAN_F10 = pygame.KSCAN_F10       # 67 — альтернатива консоли
SCAN_F11 = pygame.KSCAN_F11       # 68
SCAN_TAB = pygame.KSCAN_TAB       # 43
SCAN_SPACE = pygame.KSCAN_SPACE   # 44
SCAN_ESCAPE = pygame.KSCAN_ESCAPE     # 41
SCAN_RETURN = pygame.KSCAN_RETURN     # 40
SCAN_BACKSPACE = pygame.KSCAN_BACKSPACE  # 42
SCAN_GRAVE = pygame.KSCAN_GRAVE       # 53 — «~» / «ё»: игровая консоль
SCAN_UP = pygame.KSCAN_UP
SCAN_DOWN = pygame.KSCAN_DOWN
SCAN_PAGEUP = pygame.KSCAN_PAGEUP
SCAN_PAGEDOWN = pygame.KSCAN_PAGEDOWN

# Событие потери фокуса окном (в старых сборках pygame может отсутствовать).
_EVT_FOCUS_LOST = getattr(pygame, "WINDOWFOCUSLOST", -1)

# Служебные клавиши, которые нельзя занять при переназначении:
# меню и текстовый ввод зависят от них напрямую.
RESERVED_SCANCODES = frozenset({
    SCAN_ESCAPE, SCAN_RETURN, SCAN_BACKSPACE, SCAN_TAB, SCAN_F10,
    SCAN_1, SCAN_2, SCAN_3, SCAN_4, SCAN_5,
    SCAN_6, SCAN_7, SCAN_8, SCAN_9,
})

# Действия, управляющие движением (состояние «клавиша удерживается»).
MOVEMENT_ACTIONS = {
    'move_up': 'up',
    'move_down': 'down',
    'move_left': 'left',
    'move_right': 'right',
}


class InputManager:
    """
    Централизованная обработка ввода.
    Использует скан-коды для корректной работы на русской и любой другой раскладке.
    """

    def __init__(self, settings=None):
        # Состояние клавиш движения
        self.keys = {
            'up': False, 'down': False,
            'left': False, 'right': False,
        }

        # Привязки действий -> скан-код (см. config.DEFAULT_KEYBINDS)
        self.settings = settings
        self.bindings = dict(DEFAULT_KEYBINDS)
        self._sc_action = {}
        self.reload_bindings()

        # Режим захвата клавиши (переназначение в настройках):
        # capture_armed=True → первый нажатый скан-код попадает в
        # captured_scancode (0 = Escape — отмена), остальные действия
        # в этом кадре не генерируются.
        self.capture_armed = False
        self.captured_scancode = None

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
        self.mouse_wheel = 0

        # Действия (одиночные события за кадр)
        self.actions = {}
        # Действия, чья клавиша сейчас физически зажата. Нужны для
        # «зажал — сделал больше» (например, Z: тап — один предмет,
        # удержание — весь слот).
        self.held_actions = set()

        # Строительство
        self.build_item = None
        self.build_rotation = Direction.NORTH
        self.build_ghost_tx = 0
        self.build_ghost_ty = 0
        self.build_can_place = False
        # True после осознанной отмены строительства (ПКМ / Esc): выбранный
        # слот остаётся активным, но призрак постройки не должен возвращаться
        # сам по себе. Сбрасывается только новым выбором слота/здания.
        self.build_dismissed = False

        # Текстовый ввод (для чата/ника/консоли)
        self.text_input_active = False
        self.text_buffer = ""
        self.text_callback = None
        self._skip_text_once = False

    # ================================================================
    # ПРИВЯЗКИ КЛАВИШ
    # ================================================================
    def set_settings(self, settings):
        """Запомнить источник настроек и перечитать привязки."""
        self.settings = settings
        self.reload_bindings()

    def reload_bindings(self):
        """Перечитать привязки из настроек (дополняя дефолтными)."""
        saved = {}
        if isinstance(self.settings, dict):
            saved = self.settings.get('keybinds') or {}
        merged = dict(DEFAULT_KEYBINDS)
        if isinstance(saved, dict):
            for action, scancode in saved.items():
                if action in merged and isinstance(scancode, int):
                    merged[action] = scancode
        self.bindings = merged
        # Удерживаемые клавиши движения сбрасываем: после смены привязок
        # старые клавиши могли «залипнуть» в неактивном состоянии.
        for key in self.keys:
            self.keys[key] = False
        self._rebuild_action_map()

    def _rebuild_action_map(self):
        """Скан-код -> действие (для быстрого поиска в обработчике событий)."""
        self._sc_action = {}
        for action, scancode in self.bindings.items():
            # При конфликте выигрывает первая привязка из DEFAULT_KEYBINDS.
            self._sc_action.setdefault(scancode, action)

    def binding_for(self, action: str):
        """Скан-код, привязанный к действию (или None)."""
        return self.bindings.get(action)

    def rebind(self, action: str, scancode: int) -> int:
        """Привязать действие к клавише.

        Если клавиша уже занята другим действием — привязки меняются
        местами. Возвращает прошлую клавишу этого действия.
        """
        old = self.bindings.get(action)
        if action not in self.bindings:
            return None
        holder = self._sc_action.get(scancode)
        if holder is not None and holder != action:
            self.bindings[holder] = old
        self.bindings[action] = scancode
        # Не оставляем «залипшее» движение: клавиши могли быть зажаты
        # в момент переназначения.
        for key in self.keys:
            self.keys[key] = False
        self._rebuild_action_map()
        return old

    def start_key_capture(self):
        """Включить режим ожидания нажатия клавиши (для настроек)."""
        self.capture_armed = True
        self.captured_scancode = None

    def stop_key_capture(self):
        """Отменить режим захвата клавиши."""
        self.capture_armed = False
        self.captured_scancode = None

    def consume_captured_scancode(self):
        """Забрать результат захвата (int, 0 = Escape, или None)."""
        if self.captured_scancode is None:
            return None
        value = self.captured_scancode
        self.captured_scancode = None
        self.capture_armed = False
        return value

    # ================================================================
    # СОБЫТИЯ
    # ================================================================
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
            elif event.type == _EVT_FOCUS_LOST:
                # Окно потеряло фокус — KEYUP-ы могли не дойти. Отпускаем всё,
                # иначе зажатая клавиша «залипнет» (например, удержание
                # выброса выбросило бы весь слот после возврата в игру).
                for key in self.keys:
                    self.keys[key] = False
                self.held_actions.clear()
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

        # ---- Захват клавиши для переназначения (настройки) ----
        if self.capture_armed:
            # 0 — служебный маркер: нажат Esc, пользователь отменил.
            self.captured_scancode = 0 if sc == SCAN_ESCAPE else sc
            return

        # ---- Текстовый ввод (чат, ник, консоль) ----
        if self.text_input_active:
            if sc == SCAN_RETURN:
                self.actions['text_submit'] = self.text_buffer
                callback = self.text_callback
                self.text_callback = None
                self.stop_text_input()
                if callback:
                    callback(self.text_buffer)
            elif sc == SCAN_ESCAPE:
                self.actions['text_cancel'] = True
                self.text_callback = None
                self.stop_text_input()
                self.text_buffer = ""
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

        # ---- Служебные клавиши (не переназначаются) ----
        if sc == SCAN_ESCAPE:
            self.actions['escape'] = True
            return
        if sc == SCAN_RETURN:
            self.actions['enter'] = True
            return
        if sc == SCAN_TAB:
            self.actions['tab'] = True
            return
        if sc == SCAN_F10:
            # F10 — фиксированная альтернатива консоли («~» переназначаем).
            self.actions['console_toggle'] = True
            return
        if SCAN_1 <= sc <= SCAN_8:
            # Клавиша 9 больше не закреплена за хотбаром (в нём восемь
            # слотов), но остаётся зарезервированной для меню.
            self.actions['hotbar'] = sc - SCAN_1
            return

        # ---- Переназначаемые действия ----
        action = self._sc_action.get(sc)
        if action is None:
            return
        if action in MOVEMENT_ACTIONS:
            self.keys[MOVEMENT_ACTIONS[action]] = True
            return
        if action == 'rotate':
            self.build_rotation = Direction.rotate_cw(self.build_rotation)
        self.actions[action] = True
        self.held_actions.add(action)

    def _handle_key_up(self, event):
        """Отпускание клавиши через СКАН-КОД."""
        # Во время захвата клавиши тоже обрабатываем отпускание: иначе
        # зажатое движение может «залипнуть» после переназначения.
        action = self._sc_action.get(event.scancode)
        if action in MOVEMENT_ACTIONS:
            self.keys[MOVEMENT_ACTIONS[action]] = False
        if action is not None:
            self.held_actions.discard(action)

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
        self.build_dismissed = False

    def cancel_building(self, explicit: bool = False):
        """Отменить выбор здания.

        ``explicit=True`` — игрок сам закрыл режим строительства
        (ПКМ или Esc). Такой выбор не должен «оживать» при синхронизации
        с инвентарём: слот остаётся выбранным, но призрак не возвращается.
        """
        self.build_item = None
        if explicit:
            self.build_dismissed = True

    def sync_build_selection(self, item_type):
        """Держать режим строительства в согласии с выбранным стеком.

        Вызывается после ``player.sync_hotbar_selection()``. Если стек
        выбранного слота опустел (например, последний предмет только что
        поставлен) — призрак убирается. Если предметы снова появились в
        этом слоте (крафт, подбор, перенос в инвентаре) — призрак
        возвращается, как будто игрок выбрал слот заново. Осознанная
        отмена (ПКМ / Esc) при этом не отменяется.
        """
        buildable = bool(item_type) and item_type in BUILDING_SIZES
        if self.build_item and self.build_item != item_type:
            self.build_item = None
        if buildable and not self.build_item and not self.build_dismissed:
            self.build_item = item_type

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
        self.held_actions.clear()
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

    def is_action_held(self, name: str) -> bool:
        """Клавиша действия зажата прямо сейчас (не только в этом кадре)."""
        return name in self.held_actions

    def get_action(self, name: str):
        """Получить значение действия."""
        return self.actions.get(name)
