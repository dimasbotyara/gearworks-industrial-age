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
        """Перестроить сети труб (flood fill)."""
        self.pipe_networks.clear()
        visited = set()

        for building in self.grid.all_buildings:
            if not isinstance(building, Pipe) or id(building) in visited:
                continue

            network_pipes = []
            queue = [building]
            while queue:
                current = queue.pop(0)
                if id(current) in visited or not isinstance(current, Pipe):
                    continue
                visited.add(id(current))
                network_pipes.append(current)
                # Связи труба ищет в своём update; до первого тика (или в
                # неактивном чанке) они пусты, и сеть распалась бы на куски.
                if not current.connections:
                    current.ensure_connections(self.grid)
                for _, neighbor in current.connections:
                    if isinstance(neighbor, Pipe) and id(neighbor) not in visited:
                        queue.append(neighbor)

            if network_pipes:
                types = {p.fluid_type for p in network_pipes
                         if p.fluid_type != FluidType.NONE}
                # A connected network can contain distinct fluids (for example,
                # after joining two lines). Never silently convert or mix them.
                fluid_type = next(iter(types)) if len(types) == 1 else FluidType.NONE
                self.pipe_networks.append({
                    'pipes': network_pipes,
                    'fluid_type': fluid_type,
                    'mixed': len(types) > 1,
                    'total_fluid': sum(p.fluid_amount for p in network_pipes),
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

        for network in self.pipe_networks:
            self._balance_network(network)

    def _balance_network(self, network: dict):
        """Равномерно распределить однородную жидкость по трубам сети."""
        pipes = network['pipes']
        if not pipes or network.get('mixed', False):
            return

        total = sum(p.fluid_amount for p in pipes)
        fluid_type = next((p.fluid_type for p in pipes
                           if p.fluid_type != FluidType.NONE), FluidType.NONE)
        if total <= 0 or fluid_type == FluidType.NONE:
            return

        avg = total / len(pipes)
        for pipe in pipes:
            # Do not overwrite an incompatible pipe's fluid. This can happen
            # when fluid was injected after the network cache was rebuilt.
            if pipe.fluid_type not in (FluidType.NONE, fluid_type):
                return
        for pipe in pipes:
            pipe.fluid_type = fluid_type
            pipe.fluid_amount += (avg - pipe.fluid_amount) * 0.3

        network['fluid_type'] = fluid_type
        network['total_fluid'] = total

    def get_network_stats(self) -> list:
        """Статистика сетей для отладки."""
        return [{
            'id': i,
            'pipes': len(net['pipes']),
            'fluid': net['fluid_type'],
            'total': round(net['total_fluid'], 1),
        } for i, net in enumerate(self.pipe_networks)]

    def invalidate_all(self):
        """Сбросить кэш всех труб."""
        for building in self.grid.all_buildings:
            if isinstance(building, Pipe):
                building.invalidate_cache()
        self._dirty = True
