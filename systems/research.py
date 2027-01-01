"""
systems/research.py — Система исследований.
Дерево технологий с 6 цветами научных пакетов.
"""
from config import RESEARCH_TREE, ItemType


class ResearchSystem:
    """
    Управляет деревом технологий и прогрессом исследований.
    """

    def __init__(self):
        # Состояние каждого исследования
        self.research_state = {}
        for key, data in RESEARCH_TREE.items():
            self.research_state[key] = {
                'unlocked': False,       # Доступно ли для изучения
                'completed': False,      # Завершено ли
                'progress': 0.0,         # Прогресс [0..time]
                'packs_consumed': {},    # Сколько колб уже потрачено
            }

        # Текущее исследование
        self.current_research = None  # ключ из RESEARCH_TREE
        self.current_data = None      # данные исследования

        # Разблокированные предметы/рецепты
        self.unlocked_items = set()

        # Стартовые разблокировки (доступны без исследований)
        self._initial_unlocks = {
            ItemType.CONVEYOR, ItemType.DRILL_BURNER, ItemType.FURNACE_STONE,
            ItemType.PIPE, ItemType.WATER_PUMP, ItemType.BOILER,
            ItemType.STEAM_TURBINE, ItemType.POWER_POLE_SMALL,
            ItemType.STORAGE, ItemType.CHEST, ItemType.SIGN,
            ItemType.PISTOL, ItemType.AMMO_NORMAL,
        }
        self.unlocked_items.update(self._initial_unlocks)

        # Обновляем доступность
        self._update_availability()

        # Статистика
        self.total_packs_consumed = {}

    def _update_availability(self):
        """Обновить, какие исследования доступны."""
        for key, data in RESEARCH_TREE.items():
            state = self.research_state[key]
            if state['completed']:
                continue
            # Проверяем предпосылки
            prereqs = data.get('prerequisites', [])
            all_done = all(
                self.research_state.get(p, {}).get('completed', False)
                for p in prereqs
            )
            state['unlocked'] = all_done

    def select_research(self, key: str) -> bool:
        """Выбрать исследование для изучения."""
        if key not in RESEARCH_TREE:
            return False
        state = self.research_state[key]
        if state['completed']:
            return False
        if not state['unlocked']:
            return False

        self.current_research = key
        self.current_data = RESEARCH_TREE[key]
        return True

    def cancel_research(self):
        """Отложить текущее исследование; потраченные колбы не пропадают."""
        self.current_research = None
        self.current_data = None

    def get_current_research(self) -> dict:
        """Получить данные текущего исследования (для лабораторий)."""
        if self.current_research is None:
            return None
        data = RESEARCH_TREE[self.current_research]
        return {
            'key': self.current_research,
            'name': data['name'],
            'cost': data['cost'],
            'time': data['time'],
            'tier': data.get('tier', 1),
        }

    def consume_pack(self, pack_type: str) -> bool:
        """
        Лаборатория потребила одну колбу.
        Возвращает True если колба засчитана в прогресс.
        """
        if self.current_research is None:
            return False

        data = RESEARCH_TREE[self.current_research]
        cost = data['cost']

        if pack_type not in cost:
            return False

        state = self.research_state[self.current_research]
        consumed = state['packs_consumed'].get(pack_type, 0)
        needed = cost[pack_type]

        if consumed >= needed:
            return False  # Уже достаточно этого типа

        state['packs_consumed'][pack_type] = consumed + 1
        self.total_packs_consumed[pack_type] = (
            self.total_packs_consumed.get(pack_type, 0) + 1
        )

        # Проверяем, набрали ли все колбы
        self._check_completion()
        return True

    def add_progress(self, amount: float):
        """Добавить прогресс (от лабораторий)."""
        if self.current_research is None:
            return

        state = self.research_state[self.current_research]
        state['progress'] += amount

        data = RESEARCH_TREE[self.current_research]
        if state['progress'] >= data['time']:
            self._complete_research()

    def _check_completion(self):
        """Проверить, завершено ли текущее исследование по колбам."""
        if self.current_research is None:
            return

        data = RESEARCH_TREE[self.current_research]
        state = self.research_state[self.current_research]

        all_consumed = True
        for pack_type, needed in data['cost'].items():
            consumed = state['packs_consumed'].get(pack_type, 0)
            if consumed < needed:
                all_consumed = False
                break

        if all_consumed:
            # Все колбы собраны — исследование считаем завершённым
            # (прогресс по времени уже не нужен, упрощённо)
            self._complete_research()

    def _complete_research(self):
        """Завершить текущее исследование."""
        if self.current_research is None:
            return

        state = self.research_state[self.current_research]
        state['completed'] = True

        data = RESEARCH_TREE[self.current_research]
        # Разблокируем рецепты/предметы
        for item in data.get('unlocks', []):
            self.unlocked_items.add(item)

        # Сбрасываем текущее
        completed_key = self.current_research
        self.current_research = None
        self.current_data = None

        # Обновляем доступность
        self._update_availability()

        return completed_key

    def is_unlocked(self, item_type: str) -> bool:
        """Разблокирован ли предмет/рецепт."""
        return item_type in self.unlocked_items

    def get_progress_fraction(self) -> float:
        """Прогресс текущего исследования [0..1]."""
        if self.current_research is None:
            return 0.0
        data = RESEARCH_TREE[self.current_research]
        state = self.research_state[self.current_research]

        # По колбам
        total_packs = 0
        consumed_packs = 0
        for pack_type, needed in data['cost'].items():
            total_packs += needed
            consumed_packs += min(needed,
                                  state['packs_consumed'].get(pack_type, 0))

        if total_packs == 0:
            return 0.0
        return consumed_packs / total_packs

    def get_available_research(self) -> list:
        """Список доступных для изучения исследований."""
        available = []
        for key, state in self.research_state.items():
            if state['unlocked'] and not state['completed']:
                data = RESEARCH_TREE[key]
                available.append({
                    'key': key,
                    'name': data['name'],
                    'cost': data['cost'],
                    'tier': data.get('tier', 1),
                    'progress': self.get_progress_for(key),
                })
        return available

    def get_completed_research(self) -> list:
        """Список завершённых исследований."""
        completed = []
        for key, state in self.research_state.items():
            if state['completed']:
                completed.append(key)
        return completed

    def get_progress_for(self, key: str) -> float:
        """Прогресс конкретного исследования."""
        if key not in RESEARCH_TREE:
            return 0.0
        data = RESEARCH_TREE[key]
        state = self.research_state[key]

        total = 0
        consumed = 0
        for pack_type, needed in data['cost'].items():
            total += needed
            consumed += min(needed,
                            state['packs_consumed'].get(pack_type, 0))
        return consumed / total if total > 0 else 0.0

    def get_pack_color(self, pack_type: str) -> tuple:
        """Цвет научного пакета для UI."""
        colors = {
            ItemType.SCIENCE_PACK_RED: (220, 50, 40),
            ItemType.SCIENCE_PACK_GREEN: (40, 200, 50),
            ItemType.SCIENCE_PACK_BLUE: (50, 100, 220),
            ItemType.SCIENCE_PACK_GRAY: (120, 120, 130),
            ItemType.SCIENCE_PACK_PURPLE: (160, 50, 200),
            ItemType.SCIENCE_PACK_YELLOW: (230, 210, 40),
        }
        return colors.get(pack_type, (150, 150, 150))

    def get_pack_name(self, pack_type: str) -> str:
        """Название научного пакета."""
        names = {
            ItemType.SCIENCE_PACK_RED: "Автоматизационный",
            ItemType.SCIENCE_PACK_GREEN: "Логистический",
            ItemType.SCIENCE_PACK_BLUE: "Химический",
            ItemType.SCIENCE_PACK_GRAY: "Военный",
            ItemType.SCIENCE_PACK_PURPLE: "Производственный",
            ItemType.SCIENCE_PACK_YELLOW: "Высокотехнологичный",
        }
        return names.get(pack_type, pack_type)

    def to_dict(self) -> dict:
        return {
            'states': {
                k: {
                    'completed': v['completed'],
                    'progress': round(v['progress'], 2),
                    'packs': dict(v['packs_consumed']),
                }
                for k, v in self.research_state.items()
                if v['completed'] or v['progress'] > 0 or v['packs_consumed']
            },
            'current': self.current_research,
            'unlocked': list(self.unlocked_items),
            'total_packs': dict(self.total_packs_consumed),
        }

    def load_from_dict(self, data: dict):
        if not isinstance(data, dict):
            data = {}
        from utils import safe_float, safe_int
        for s in self.research_state.values():
            s['completed'] = False
            s['progress'] = 0.0
            s['packs_consumed'] = {}
            s['unlocked'] = False
        states = data.get('states', {})
        if isinstance(states, dict):
            for key, state_data in states.items():
                if key in self.research_state and isinstance(state_data, dict):
                    s = self.research_state[key]
                    s['completed'] = bool(state_data.get('completed', False))
                    duration = float(RESEARCH_TREE[key].get('time', 0.0) or 0.0)
                    s['progress'] = max(0.0, min(
                        duration,
                        safe_float(state_data.get('progress', 0.0), 0.0)))
                    packs = state_data.get('packs', {})
                    s['packs_consumed'] = {
                        pack: max(0, safe_int(count, 0))
                        for pack, count in packs.items()
                        if isinstance(pack, str)
                    } if isinstance(packs, dict) else {}

        self.current_research = data.get('current')
        if self.current_research and self.current_research in RESEARCH_TREE:
            self.current_data = RESEARCH_TREE[self.current_research]
        else:
            self.current_research = None
            self.current_data = None

        # Только список строк: строка здесь раньше превращалась в множество
        # её букв ('a', 'u', ...) и засоряла разблокированные предметы.
        unlocked = data.get('unlocked', [])
        self.unlocked_items = {
            item for item in unlocked
            if isinstance(item, str)
        } if isinstance(unlocked, (list, tuple, set)) else set()
        self.unlocked_items.update(self._initial_unlocks)

        total_packs = data.get('total_packs', {})
        self.total_packs_consumed = {
            pack: max(0, safe_int(count, 0))
            for pack, count in total_packs.items()
            if isinstance(pack, str)
        } if isinstance(total_packs, dict) else {}

        self._update_availability()