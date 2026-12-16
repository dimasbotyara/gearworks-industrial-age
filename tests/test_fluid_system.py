"""Regression tests for pipe-network fluid handling."""

from buildings.pipes import FluidType, Pipe
from systems.fluid_system import FluidSystem


class GridStub:
    def __init__(self, pipes):
        self.all_buildings = pipes


def connect(a, b):
    a.connections.append((0, b))
    b.connections.append((1, a))


def test_mixed_fluids_in_connected_network_are_not_overwritten():
    water, oil = Pipe(), Pipe()
    water.fluid_type, water.fluid_amount = FluidType.WATER, 80.0
    oil.fluid_type, oil.fluid_amount = FluidType.CRUDE_OIL, 20.0
    connect(water, oil)
    system = FluidSystem(GridStub([water, oil]))

    system.rebuild_networks()
    system._balance_network(system.pipe_networks[0])

    assert water.fluid_type == FluidType.WATER
    assert oil.fluid_type == FluidType.CRUDE_OIL
    assert (water.fluid_amount, oil.fluid_amount) == (80.0, 20.0)
    assert system.pipe_networks[0]['mixed'] is True


def test_homogeneous_network_balancing_conserves_fluid():
    first, second = Pipe(), Pipe()
    first.fluid_type, first.fluid_amount = FluidType.WATER, 100.0
    connect(first, second)
    system = FluidSystem(GridStub([first, second]))

    system.rebuild_networks()
    system._balance_network(system.pipe_networks[0])

    assert first.fluid_type == second.fluid_type == FluidType.WATER
    assert abs(first.fluid_amount + second.fluid_amount - 100.0) < 1e-9
    assert first.fluid_amount == 85.0
    assert second.fluid_amount == 15.0
