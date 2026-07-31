"""
systems/fluid_system.py — Глобальная система жидкостей.
Координирует потоки между трубами, насосами, бойлерами, НПЗ и т.д.
"""
from buildings.pipes import Pipe, FluidType


class FluidSystem:
    """
    Глобальный координатор жидкостей.
    Оптимизирует обработку труб, группируя их в сети.
    """

    def __init__(self, grid):
        self.grid = grid
        self.pipe_networks = []  # [{pipes: [...], fluid_type, total_fluid}]
        self._dirty = True
        self._update_timer = 0.0
        self._update_interval = 0.3

    def mark_dirty(self):
        """Пометить для перестройки сетей."""
        self._dirty = True

    def rebuild_networks(self):
        """
        Перестроить сети труб (flood fill).
        Каждая связная группа труб = одна сеть.
        """
        self.pipe_networks.clear()
        visited = set()

        for building in self.grid.all_buildings:
            if not isinstance(building, Pipe):
                continue
            if id(building) in visited:
                continue

            # BFS по трубам
            network_pipes = []
            queue = [building]
            while queue:
                current = queue.pop(0)
                if id(current) in visited:
                    continue
                if not isinstance(current, Pipe):
                    continue
                visited.add(id(current))
                network_pipes.append(current)

                for _, neighbor in current.connections:
                    if isinstance(neighbor, Pipe) and id(neighbor) not in visited:
                        queue.append(neighbor)

            if network_pipes:
                # Определяем тип жидкости в сети
                fluid_type = FluidType.NONE
                total = 0.0
                for p in network_pipes:
                    if p.fluid_type != FluidType.NONE:
                        fluid_type = p.fluid_type
                    total += p.fluid_amount

                self.pipe_networks.append({
                    'pipes': network_pipes,
                    'fluid_type': fluid_type,
                    'total_fluid': total,
                })

        self._dirty = False

    def update(self, dt: float):
        """Обновление жидкостных сетей."""
        self._update_timer += dt
        if self._update_timer < self._update_interval:
            return
        self._update_timer = 0.0

        if self._dirty:
            self.rebuild_networks()

        # Балансировка жидкости внутри каждой сети
        for network in self.pipe_networks:
            self._balance_network(network)

    def _balance_network(self, network: dict):
        """
        Быстрая балансировка: равномерно распределяем
        жидкость по всем трубам в сети.
        """
        pipes = network['pipes']
        if not pipes:
            return

        total = 0.0
        fluid_type = FluidType.NONE

        for p in pipes:
            total += p.fluid_amount
            if p.fluid_type != FluidType.NONE:
                fluid_type = p.fluid_type

        if total <= 0 or fluid_type == FluidType.NONE:
            return

        # Равномерное распределение
        avg = total / len(pipes)
        for p in pipes:
            p.fluid_type = fluid_type
            # Плавно приближаемся к среднему (не мгновенно)
            diff = avg - p.fluid_amount
            p.fluid_amount += diff * 0.3

        network['fluid_type'] = fluid_type
        network['total_fluid'] = total

    def get_network_stats(self) -> list:
        """Статистика сетей для отладки."""
        stats = []
        for i, net in enumerate(self.pipe_networks):
            stats.append({
                'id': i,
                'pipes': len(net['pipes']),
                'fluid': net['fluid_type'],
                'total': round(net['total_fluid'], 1),
            })
        return stats

    def invalidate_all(self):
        """Сбросить кэш всех труб."""
        for building in self.grid.all_buildings:
            if isinstance(building, Pipe):
                building.invalidate_cache()
        self._dirty = True