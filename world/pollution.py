"""
world/pollution.py — Глобальная система загрязнения.
Координирует диффузию между чанками, поглощение деревьями,
взаимодействие с колониями мицелидов, эволюцию.
"""
from config import (
    EVOLUTION_TIME_FACTOR, EVOLUTION_POLLUTION_FACTOR,
    EVOLUTION_KILL_FACTOR, NEST_POLLUTION_THRESHOLD
)
from utils import clamp


class PollutionSystem:
    """
    Глобальный контроллер загрязнения.
    Работает поверх чанковой диффузии — координирует глобальные эффекты.
    """

    def __init__(self, grid):
        self.grid = grid

        # Глобальный счётчик эволюции [0.0 .. 1.0]
        self.evolution = 0.0

        # Суммарное загрязнение в мире (для статистики и эволюции)
        self.total_pollution = 0.0

        # Время игры (для фактора эволюции)
        self.game_time = 0.0

        # Таймер обновления (не каждый кадр)
        self._update_timer = 0.0
        self._update_interval = 1.0  # Раз в секунду

        # Список источников загрязнения (здания, которые дымят)
        self.pollution_sources = []

    def register_source(self, building):
        """Зарегистрировать здание как источник загрязнения."""
        if building not in self.pollution_sources:
            self.pollution_sources.append(building)

    def unregister_source(self, building):
        """Убрать здание из источников."""
        if building in self.pollution_sources:
            self.pollution_sources.remove(building)

    def update(self, dt: float):
        """
        Главное обновление каждый кадр.
        """
        self.game_time += dt
        self._update_timer += dt

        if self._update_timer < self._update_interval:
            return
        self._update_timer = 0.0

        # Суммарное загрязнение со всех активных чанков
        total = 0.0
        for chunk in self.grid.active_chunks:
            total += chunk.total_pollution

        self.total_pollution = total

        # Эволюция от времени
        self.evolution += EVOLUTION_TIME_FACTOR * self._update_interval

        # Эволюция от загрязнения
        self.evolution += (total * EVOLUTION_POLLUTION_FACTOR *
                           self._update_interval)

        # Ограничиваем
        self.evolution = clamp(self.evolution, 0.0, 1.0)

        # Здания генерируют загрязнение
        self._emit_pollution()

    def _emit_pollution(self):
        """Здания выбрасывают загрязнение на свои тайлы."""
        for building in self.pollution_sources:
            if not building.is_working:
                continue
            # Каждое здание имеет свой pollution_rate
            rate = getattr(building, 'pollution_rate', 0.0)
            if rate > 0:
                self.grid.add_pollution(
                    building.tx, building.ty,
                    rate * self._update_interval
                )

    def on_parasite_killed(self):
        """A mycelid kill increases global defensive adaptation slightly."""
        self.evolution += EVOLUTION_KILL_FACTOR
        self.evolution = clamp(self.evolution, 0.0, 1.0)

    def on_biter_killed(self):
        """Compatibility alias for old combat callers."""
        self.on_parasite_killed()

    def get_nests_to_spawn(self, nests: list) -> list:
        """Legacy helper retained for callers using pollution-gated nests."""
        active_nests = []
        for nest in nests:
            # Проверяем загрязнение в клетке колонии
            tx, ty = nest.tx, nest.ty
            pollution = self.grid.get_pollution_at(tx, ty)
            if pollution >= NEST_POLLUTION_THRESHOLD:
                active_nests.append(nest)
        return active_nests

    def get_evolution_display(self) -> str:
        """Отображение эволюции в процентах."""
        return f"{self.evolution * 100:.1f}%"

    def to_dict(self) -> dict:
        return {
            'evolution': round(self.evolution, 6),
            'game_time': round(self.game_time, 1),
            'total_pollution': round(self.total_pollution, 1),
        }

    def load_from_dict(self, data: dict):
        if not isinstance(data, dict):
            data = {}
        from utils import safe_float
        self.evolution = clamp(
            safe_float(data.get('evolution', 0.0), 0.0), 0.0, 1.0)
        self.game_time = max(
            0.0, safe_float(data.get('game_time', 0.0), 0.0))
        self.total_pollution = max(
            0.0, safe_float(data.get('total_pollution', 0.0), 0.0))