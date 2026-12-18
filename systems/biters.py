"""Organic parasite colonies, their biomass and the mycelid defenders.

The old prototype used a generic circular "nest" and enemies that only woke up
when a factory had already produced a large pollution cloud.  This module keeps
legacy class aliases for saved games, while the actual design is now based on
physical *colonies*: organic cores occupy real tiles, spread pink biomass one
cell at a time, level up independently, and slowly release the ground after
being destroyed.
"""
from __future__ import annotations

import math
import random
import pygame

from config import (
    Colors, TILE_SIZE, CHUNK_SIZE,
    PARASITE_STATS, PARASITE_MAX_PER_COLONY,
    COLONY_LEVELS, COLONY_GROWTH_BASE, COLONY_GROWTH_FROM_POLLUTION,
    COLONY_TERRITORY_GROW_INTERVAL,
    COLONY_BIOMASS_RECLAIM_INTERVAL, COLONY_BIOMASS_RECLAIM_FADE_SECONDS,
    COLONY_STARTING_DEFENDERS_MIN, COLONY_STARTING_DEFENDERS_MAX,
)
from utils import distance_sq, draw_progress_bar


# Kept module-local so balancing colony bodies does not need to leak into all
# configuration consumers. Manual dismantling time is configured separately.
_COLONY_HEALTH = {1: 260.0, 2: 430.0, 3: 680.0, 4: 1050.0}
_SPECIES_COLORS = {
    "sporeling": Colors.PARASITE_SCOUT,
    "stalker": Colors.PARASITE_STALKER,
    "mauler": Colors.PARASITE_MAULER,
    "guardian": Colors.PARASITE_GUARDIAN,
}
# Existing saves can contain the historical size labels.
_LEGACY_SPECIES = {
    "small": "sporeling",
    "medium": "stalker",
    "big": "mauler",
    "behemoth": "guardian",
}


class Parasite:
    """A mobile mycelid spawned by one parasite colony."""

    __slots__ = (
        "x", "y", "vx", "vy", "health", "max_health", "speed", "damage",
        "size_type", "species", "alive", "target", "target_x", "target_y",
        "path", "path_index", "path_timer", "attack_timer", "attack_cooldown",
        "color", "body_radius", "hit_radius", "colony_id", "_anim_timer",
        "_leg_offset",
    )

    def __init__(self, x: float, y: float, species: str = "sporeling",
                 colony_id: str | None = None, *, size_type: str | None = None):
        # ``size_type=`` was the historical Biter constructor keyword.
        # Accept it on the compatibility alias while the visible/new API uses
        # meaningful colony species names.
        if size_type is not None:
            species = size_type
        species = _LEGACY_SPECIES.get(species, species)
        if species not in PARASITE_STATS:
            species = "sporeling"
        stats = PARASITE_STATS[species]
        self.x = float(x)
        self.y = float(y)
        self.vx = self.vy = 0.0
        self.species = species
        # size_type stays for network/save compatibility.
        self.size_type = species
        self.colony_id = colony_id
        self.alive = True
        self.health = float(stats["hp"])
        self.max_health = float(stats["hp"])
        self.speed = float(stats["speed"])
        self.damage = float(stats["damage"])
        self.color = _SPECIES_COLORS[species]
        self.body_radius = float(stats.get("radius", 6))
        self.hit_radius = self.body_radius + 4.0

        self.target = None
        self.target_x = self.target_y = 0.0
        self.path = None
        self.path_index = 0
        self.path_timer = 0.0
        self.attack_timer = 0.0
        self.attack_cooldown = 1.0
        self._anim_timer = random.uniform(0, math.tau)
        self._leg_offset = 0.0

    def update(self, dt: float, grid=None):
        if not self.alive:
            return
        self._anim_timer += dt * (4.2 if self.species == "guardian" else 6.0)
        self.attack_timer = max(0.0, self.attack_timer - dt)

        if self.target is not None:
            if not getattr(self.target, "alive", True):
                self.target = None
                return
            if hasattr(self.target, "get_center_world"):
                self.target_x, self.target_y = self.target.get_center_world()
            else:
                self.target_x = getattr(self.target, "x", self.target_x)
                self.target_y = getattr(self.target, "y", self.target_y)
        elif self.target_x == 0 and self.target_y == 0:
            return

        dx = self.target_x - self.x
        dy = self.target_y - self.y
        dist = math.hypot(dx, dy)
        attack_range = self.body_radius + TILE_SIZE * 0.8
        if dist < attack_range:
            self.vx = self.vy = 0.0
            self._try_attack()
            return
        if dist <= 1:
            return

        nx, ny = dx / dist, dy / dist
        self.vx = nx * self.speed
        self.vy = ny * self.speed
        self._leg_offset += self.speed * dt * 0.3
        new_x = self.x + self.vx * dt
        new_y = self.y + self.vy * dt

        if grid is None:
            self.x, self.y = new_x, new_y
            return

        can_x = can_y = True
        tile_x = int(new_x // TILE_SIZE)
        tile_y = int(self.y // TILE_SIZE)
        if not grid.is_passable_for_biter(tile_x, tile_y):
            can_x = False
            obstacle = grid.get_building_at(tile_x, tile_y)
            if obstacle is not None:
                self.target = obstacle
                self.target_x, self.target_y = obstacle.get_center_world()
        tile_x = int(self.x // TILE_SIZE)
        tile_y = int(new_y // TILE_SIZE)
        if not grid.is_passable_for_biter(tile_x, tile_y):
            can_y = False
            obstacle = grid.get_building_at(tile_x, tile_y)
            if obstacle is not None:
                self.target = obstacle
                self.target_x, self.target_y = obstacle.get_center_world()
        if can_x:
            self.x = new_x
        if can_y:
            self.y = new_y

    def _try_attack(self):
        if self.attack_timer > 0 or self.target is None:
            return
        if not getattr(self.target, "alive", True):
            self.target = None
            return
        self.attack_timer = self.attack_cooldown
        take_damage = getattr(self.target, "take_damage", None)
        if callable(take_damage):
            take_damage(self.damage, source=self)

    def take_damage(self, amount: float, source=None):
        self.health = max(0.0, self.health - max(0.0, amount))
        if self.health <= 0:
            self.alive = False

    def set_target_pos(self, x: float, y: float):
        self.target = None
        self.target_x, self.target_y = float(x), float(y)

    def render(self, surface: pygame.Surface, camera):
        if not self.alive:
            return
        sx, sy = camera.world_to_screen(self.x, self.y)
        if not (-35 <= sx <= surface.get_width() + 35 and
                -35 <= sy <= surface.get_height() + 35):
            return
        isx, isy = round(sx), round(sy)
        r = max(2, round(self.body_radius * camera.zoom))
        direction = math.atan2(self.vy, self.vx) if (self.vx or self.vy) else 0.0

        # Leg silhouette first: different species use a different number of
        # segments, so they are readable without Factorio-style colour labels.
        legs = 3 if self.species in ("sporeling", "stalker") else 4
        leg_color = tuple(max(0, channel - 42) for channel in self.color)
        for index in range(legs):
            phase = self._anim_timer + index * math.tau / legs
            for side in (-1, 1):
                angle = direction + side * (0.72 + math.sin(phase) * 0.18)
                length = r * (1.25 if self.species != "guardian" else 1.45)
                ex = round(isx + math.cos(angle) * length)
                ey = round(isy + math.sin(angle) * length)
                pygame.draw.line(surface, leg_color, (isx, isy), (ex, ey),
                                 max(1, round(camera.zoom)))

        body_w = max(r * 2, round(r * (2.55 if self.species == "mauler" else 2.2)))
        body_h = max(r * 2, round(r * (1.45 if self.species == "guardian" else 1.7)))
        pygame.draw.ellipse(surface, tuple(max(0, c - 38) for c in self.color),
                            (isx - body_w // 2 - 1, isy - body_h // 2 - 1,
                             body_w + 2, body_h + 2))
        pygame.draw.ellipse(surface, self.color,
                            (isx - body_w // 2, isy - body_h // 2,
                             body_w, body_h))
        # Organic plates, not a pair of red eyes.
        plate = tuple(min(255, c + 38) for c in self.color)
        for index in range(2 if r < 8 else 3):
            offset = (index - 1) * max(2, r // 2)
            px = round(isx + math.cos(direction) * offset - math.sin(direction) * r * .18)
            py = round(isy + math.sin(direction) * offset + math.cos(direction) * r * .18)
            pygame.draw.circle(surface, plate, (px, py), max(1, r // 4))

        if self.health < self.max_health and r > 3:
            width = max(8, r * 2)
            draw_progress_bar(surface, isx - width // 2, isy - r - 5,
                              width, max(1, round(2 * camera.zoom)),
                              self.health / self.max_health,
                              Colors.UI_HEALTH_GREEN if self.health / self.max_health > .3
                              else Colors.UI_HEALTH_RED)


class ParasiteColony:
    """A physical colony core which develops, spreads biomass and spawns types.

    Colony territory is intentionally stored as exact cells.  It makes the
    minimap truthful, lets saves restore a partially reclaimed landscape, and
    avoids approximating a settlement with an arbitrary radius marker.
    """

    is_parasite_colony = True

    _STRUCTURE_OFFSETS = {
        1: ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)),
        2: ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1),
            (1, 1), (-1, -1), (2, 0), (0, 2)),
        3: ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1),
            (1, 1), (-1, -1), (1, -1), (-1, 1),
            (2, 0), (-2, 0), (0, 2), (0, -2), (2, 1), (-1, -2)),
        4: ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1),
            (1, 1), (-1, -1), (1, -1), (-1, 1),
            (2, 0), (-2, 0), (0, 2), (0, -2),
            (2, 1), (-1, -2), (2, -1), (-2, 1), (1, 2), (-2, -1)),
    }

    def __init__(self, tx: int, ty: int, data: dict | None = None):
        data = data or {}
        self.tx, self.ty = int(tx), int(ty)
        self.x = self.tx * TILE_SIZE + TILE_SIZE / 2
        self.y = self.ty * TILE_SIZE + TILE_SIZE / 2
        self.colony_id = str(data.get("id", f"colony:{self.tx}:{self.ty}"))
        self.seed = int(data.get(
            "seed", (self.tx * 73856093 ^ self.ty * 19349663 ^ 0x5E771E) & 0x7FFFFFFF
        ))
        default_defenders = random.Random(self.seed ^ 0xD3F3).randint(
            COLONY_STARTING_DEFENDERS_MIN, COLONY_STARTING_DEFENDERS_MAX
        )
        self.starting_defenders = max(
            COLONY_STARTING_DEFENDERS_MIN,
            min(COLONY_STARTING_DEFENDERS_MAX,
                int(data.get("starting_defenders", default_defenders))),
        )
        self.level = max(1, min(4, int(data.get("level", 1))))
        self.growth = max(0.0, float(data.get("growth", 0.0)))
        self.age = max(0.0, float(data.get("age", 0.0)))
        self.alive = bool(data.get("alive", True))
        self.max_health = _COLONY_HEALTH[self.level]
        self.health = max(0.0, min(self.max_health, float(data.get("health", self.max_health))))
        if self.health <= 0:
            self.alive = False

        self.spawn_timer = max(0.0, float(data.get("spawn_timer", random.Random(self.seed).uniform(0.0, 5.0))))
        self.pollution_absorbed = max(0.0, float(data.get("absorbed", 0.0)))
        self._pulse_timer = random.Random(self.seed ^ 0xF00D).uniform(0, math.tau)
        self._territory_timer = 0.0
        self._territory_cursor = max(0, int(data.get("territory_cursor", 0)))
        self.territory: set[tuple[int, int]] = {
            (int(item[0]), int(item[1]))
            for item in data.get("territory", [])
            if isinstance(item, (tuple, list)) and len(item) == 2
        }
        self._registered_tiles: set[tuple[int, int]] = set()
        self._candidate_tiles = self._make_territory_candidates()

    @property
    def radius(self) -> float:
        # Visual radius stays close to the actual core footprint.
        return TILE_SIZE * (0.70 + self.level * 0.32)

    @property
    def hit_radius(self) -> float:
        return self.radius * 0.82

    @property
    def manual_mine_time(self) -> float:
        return float(COLONY_LEVELS[self.level]["manual_mine_time"])

    def get_center_world(self) -> tuple[float, float]:
        return self.x, self.y

    def _rotation(self) -> int:
        return self.seed % 4

    def _rotate_offset(self, dx: int, dy: int) -> tuple[int, int]:
        rotation = self._rotation()
        for _ in range(rotation):
            dx, dy = -dy, dx
        return dx, dy

    def get_structure_tiles(self) -> set[tuple[int, int]]:
        return {
            (self.tx + self._rotate_offset(dx, dy)[0],
             self.ty + self._rotate_offset(dx, dy)[1])
            for dx, dy in self._STRUCTURE_OFFSETS[self.level]
        }

    def get_tiles(self) -> list[tuple[int, int]]:
        return list(self._registered_tiles or self.get_structure_tiles())

    def get_size(self) -> tuple[int, int]:
        tiles = self.get_structure_tiles()
        min_x = min(tx for tx, _ in tiles)
        max_x = max(tx for tx, _ in tiles)
        min_y = min(ty for _, ty in tiles)
        max_y = max(ty for _, ty in tiles)
        return max_x - min_x + 1, max_y - min_y + 1

    def activate(self, grid) -> None:
        """Register the collidable core and restore/seed its territory."""
        if not self.alive:
            return
        grid.register_parasite_structure(self)
        if self.territory:
            # Saved/network grids may hold a partially faded value while a
            # destroyed neighbour reclaims territory.  Restore only missing
            # cells, never overwrite the authoritative per-cell strength.
            baseline = .58 + self.level * .10
            for tx, ty in self.territory:
                if grid.get_biomass_at(tx, ty) <= .001:
                    grid.set_biomass(tx, ty, baseline)
        else:
            self._grow_territory(grid, count=11)

    def _make_territory_candidates(self) -> list[tuple[float, int, int]]:
        maximum = float(COLONY_LEVELS[4]["territory_radius"])
        edge = math.ceil(maximum + 1)
        candidates = []
        for dy in range(-edge, edge + 1):
            for dx in range(-edge, edge + 1):
                distance = math.hypot(dx, dy)
                # Deterministic rough edge.  It prevents a perfect circular
                # stain while retaining a contiguous settlement footprint.
                h = ((dx * 92821 + dy * 68917 + self.seed * 31) & 0xFFFF) / 65535.0
                limit = maximum * (0.88 + h * 0.20)
                if distance > limit:
                    continue
                jitter = (((dx * 17713 ^ dy * 27183 ^ self.seed) & 0xFF) / 255.0) * .28
                candidates.append((distance + jitter, dx, dy))
        candidates.sort(key=lambda value: value[0])
        return candidates

    def _grow_territory(self, grid, count: int = 1) -> int:
        captured = 0
        target_radius = float(COLONY_LEVELS[self.level]["territory_radius"])
        # Use a slightly loose check because candidates include deterministic
        # jitter solely for ordering, not to create disconnected islands.
        while self._territory_cursor < len(self._candidate_tiles) and captured < count:
            _, dx, dy = self._candidate_tiles[self._territory_cursor]
            if math.hypot(dx, dy) > target_radius:
                break
            self._territory_cursor += 1
            tx, ty = self.tx + dx, self.ty + dy
            tile = grid.get_tile(tx, ty)
            if tile is None or tile.is_water:
                continue
            self.territory.add((tx, ty))
            strength = min(1.0, .58 + self.level * .10)
            grid.set_biomass(tx, ty, max(strength, grid.get_biomass_at(tx, ty)))
            captured += 1
        return captured

    def _set_level(self, level: int, grid) -> bool:
        level = max(1, min(4, int(level)))
        if level == self.level:
            return False
        old_max = self.max_health
        health_fraction = self.health / old_max if old_max > 0 else 1.0
        self.level = level
        self.max_health = _COLONY_HEALTH[level]
        self.health = max(self.health, self.max_health * health_fraction)
        grid.register_parasite_structure(self)
        return True

    def update(self, dt: float, pollution_level: float, grid) -> None:
        if not self.alive:
            return
        self.age += dt
        self._pulse_timer += dt
        absorbed = max(0.0, pollution_level) * dt * .05
        self.pollution_absorbed += absorbed
        self.growth += dt * (COLONY_GROWTH_BASE + min(250.0, pollution_level) * COLONY_GROWTH_FROM_POLLUTION)

        desired_level = 1
        for level, rules in COLONY_LEVELS.items():
            if self.growth >= rules["growth_required"]:
                desired_level = level
        self._set_level(desired_level, grid)

        self._territory_timer += dt
        while self._territory_timer >= COLONY_TERRITORY_GROW_INTERVAL:
            self._territory_timer -= COLONY_TERRITORY_GROW_INTERVAL
            if self._grow_territory(grid, count=1) == 0:
                break

        self.spawn_timer += dt

    def should_spawn(self, local_population: int = 0) -> bool:
        if not self.alive or local_population >= PARASITE_MAX_PER_COLONY:
            return False
        return self.spawn_timer >= float(COLONY_LEVELS[self.level]["spawn_cooldown"])

    def spawn_parasite(self) -> Parasite:
        self.spawn_timer = 0.0
        choices = COLONY_LEVELS[self.level]["species"]
        roll = random.Random(self.seed + int(self.age * 19) + int(self.growth * 7)).random()
        accumulated = 0.0
        species = choices[-1][0]
        for candidate, weight in choices:
            accumulated += weight
            if roll <= accumulated:
                species = candidate
                break
        angle = random.uniform(0.0, math.tau)
        spawn_r = self.radius + random.uniform(TILE_SIZE * .7, TILE_SIZE * 1.3)
        return Parasite(
            self.x + math.cos(angle) * spawn_r,
            self.y + math.sin(angle) * spawn_r,
            species=species,
            colony_id=self.colony_id,
        )

    def take_damage(self, amount: float, source=None):
        self.health = max(0.0, self.health - max(0.0, amount))
        if self.health <= 0:
            self.alive = False

    def render(self, surface: pygame.Surface, camera):
        if not self.alive:
            return
        sx, sy = camera.world_to_screen(self.x, self.y)
        r = max(8, round(self.radius * camera.zoom))
        if not (-r * 2 <= sx <= surface.get_width() + r * 2 and
                -r * 2 <= sy <= surface.get_height() + r * 2):
            return
        isx, isy = round(sx), round(sy)
        pulse = 1.0 + .06 * math.sin(self._pulse_timer * 2.2)
        outer = max(7, round(r * pulse))
        # Tiny distant colonies need only a clear silhouette. This also skips
        # several temporary surfaces and decorative draw calls per core.
        if outer <= 12:
            pygame.draw.ellipse(surface, Colors.COLONY_FLESH_DARK,
                                (isx - outer, isy - max(5, outer // 2),
                                 outer * 2, max(10, outer)))
            pygame.draw.ellipse(surface, Colors.COLONY_FLESH,
                                (isx - outer + 2, isy - max(4, outer // 2) + 2,
                                 max(1, outer * 2 - 4), max(6, outer - 4)))
            pygame.draw.circle(surface, Colors.COLONY_FLESH_LIGHT,
                               (isx, isy), max(2, outer // 3))
            if self.health < self.max_health:
                width = max(20, outer * 2)
                draw_progress_bar(surface, isx - width // 2, isy - outer - 9,
                                  width, max(2, round(3 * camera.zoom)),
                                  self.health / self.max_health, Colors.UI_HEALTH_RED)
            return

        rng = random.Random(self.seed)

        # Low, uneven organic base: it follows the actual core scale and is
        # built from ridges/lobes instead of a single coloured circle.
        pygame.draw.ellipse(surface, (42, 12, 34),
                            (isx - outer * 2, isy, outer * 3, outer))
        points = []
        lobes = 9 + self.level * 2
        for index in range(lobes):
            angle = math.tau * index / lobes + (self.seed % 13) * .09
            lobe_r = outer * rng.uniform(.74, 1.13)
            points.append((round(isx + math.cos(angle) * lobe_r),
                           round(isy + math.sin(angle) * lobe_r * .72)))
        pygame.draw.polygon(surface, Colors.COLONY_FLESH_DARK, points)
        inner_points = [
            (round(isx + (px - isx) * .90), round(isy + (py - isy) * .90))
            for px, py in points
        ]
        pygame.draw.polygon(surface, Colors.COLONY_FLESH, inner_points)

        for index in range(3 + self.level * 2):
            angle = index * 2.399 + self._pulse_timer * .07
            lobe_distance = outer * (.25 + (index % 3) * .15)
            lx = round(isx + math.cos(angle) * lobe_distance)
            ly = round(isy + math.sin(angle) * lobe_distance * .72)
            lr = max(3, round(outer * (.19 + (index % 2) * .06)))
            pygame.draw.circle(surface, Colors.COLONY_FLESH_DARK, (lx + 1, ly + 1), lr + 1)
            pygame.draw.circle(surface, Colors.COLONY_FLESH_LIGHT, (lx, ly), lr)
            pygame.draw.circle(surface, Colors.COLONY_FLESH, (lx - max(1, lr // 4), ly), max(1, lr // 2))
            if index % 2 == 0:
                pygame.draw.circle(surface, (53, 18, 41), (lx, ly), max(1, lr // 3))

        # Central breathing sac and a few veins make it read as a colony.
        core_r = max(4, round(outer * .28 * pulse))
        pygame.draw.circle(surface, (68, 23, 52), (isx, isy), core_r + 2)
        pygame.draw.circle(surface, Colors.COLONY_FLESH_LIGHT, (isx, isy), core_r)
        pygame.draw.circle(surface, (238, 151, 183),
                           (isx - max(1, core_r // 3), isy - max(1, core_r // 3)),
                           max(1, core_r // 3))
        for index in range(4):
            angle = index * math.tau / 4 + self._pulse_timer * .15
            ex = round(isx + math.cos(angle) * outer * .78)
            ey = round(isy + math.sin(angle) * outer * .55)
            pygame.draw.line(surface, Colors.BIOMASS_VEIN, (isx, isy), (ex, ey),
                             max(1, round(camera.zoom)))

        if self.health < self.max_health:
            width = max(20, outer * 2)
            draw_progress_bar(surface, isx - width // 2, isy - outer - 9,
                              width, max(2, round(3 * camera.zoom)),
                              self.health / self.max_health, Colors.UI_HEALTH_RED)

    def to_dict(self) -> dict:
        return {
            "id": self.colony_id,
            "tx": self.tx,
            "ty": self.ty,
            "seed": self.seed,
            "level": self.level,
            "growth": round(self.growth, 3),
            "starting_defenders": self.starting_defenders,
            "age": round(self.age, 3),
            "health": round(self.health, 2),
            "alive": self.alive,
            "spawn_timer": round(self.spawn_timer, 3),
            "absorbed": round(self.pollution_absorbed, 3),
            "territory_cursor": self._territory_cursor,
            "territory": [[tx, ty] for tx, ty in sorted(self.territory)],
        }


class ParasiteManager:
    """Owns mycelids, colony development, targets and slow land recovery."""

    def __init__(self, grid, pollution_system):
        self.grid = grid
        self.pollution = pollution_system
        self.biters: list[Parasite] = []  # legacy public collection name
        self.nests: list[ParasiteColony] = []  # legacy public collection name
        self.max_biters = 350
        self.max_biters_rendered = 200
        self.siege_mode = False
        self.siege_target = None
        self.siege_spawn_multiplier = 1.0
        self.peaceful = False  # чит: мицелиды бездействуют
        self._ai_timer = 0.0
        self._ai_interval = 1.0
        self._spawn_timer = 0.0
        self._spawn_interval = 1.0
        self._reclaiming: list[dict] = []

    @property
    def colonies(self) -> list[ParasiteColony]:
        return self.nests

    @property
    def parasites(self) -> list[Parasite]:
        return self.biters

    def create_colonies_from_data(self, colonies_data: list,
                                  spawn_initial_defenders: bool = True) -> None:
        for data in colonies_data or []:
            if not isinstance(data, dict):
                continue
            colony = ParasiteColony(data.get("tx", 0), data.get("ty", 0), data)
            self.nests.append(colony)
            colony.activate(self.grid)
            if spawn_initial_defenders and colony.alive:
                # Keep the colony's normal cooldown intact: the starting
                # guards are additional to its first scheduled spawn.
                spawn_timer = colony.spawn_timer
                for _ in range(colony.starting_defenders):
                    self.biters.append(colony.spawn_parasite())
                colony.spawn_timer = spawn_timer

    def create_nests_from_data(self, nests_data: list) -> None:
        """Compatibility name used by existing generated worlds/saves."""
        self.create_colonies_from_data(nests_data)

    def get_colony_at(self, tx: int, ty: int):
        return self.grid.get_parasite_structure_at(tx, ty)

    def sync_colonies_from_data(self, colonies_data: list) -> None:
        """Apply a light host snapshot without recreating every entity frame."""
        incoming = {
            str(data.get('id', f"colony:{data.get('tx', 0)}:{data.get('ty', 0)}")): data
            for data in (colonies_data or []) if isinstance(data, dict)
        }
        existing = {colony.colony_id: colony for colony in self.nests}
        for colony_id, colony in list(existing.items()):
            if colony_id not in incoming:
                self.destroy_colony(colony)
        for colony_id, data in incoming.items():
            colony = existing.get(colony_id)
            if colony is None:
                colony = ParasiteColony(data.get('tx', 0), data.get('ty', 0), data)
                self.nests.append(colony)
                colony.activate(self.grid)
                continue
            level = max(1, min(4, int(data.get('level', colony.level))))
            colony._set_level(level, self.grid)
            colony.growth = float(data.get('growth', colony.growth))
            colony.age = float(data.get('age', colony.age))
            colony.health = max(0.0, min(colony.max_health,
                                         float(data.get('health', colony.health))))
            colony.alive = bool(data.get('alive', colony.alive)) and colony.health > 0
            remote_territory = {
                (int(cell[0]), int(cell[1])) for cell in data.get('territory', [])
                if isinstance(cell, (tuple, list)) and len(cell) == 2
            }
            if remote_territory:
                colony.territory = remote_territory
                baseline = .58 + colony.level * .10
                for tx, ty in remote_territory:
                    if self.grid.get_biomass_at(tx, ty) <= .001:
                        self.grid.set_biomass(tx, ty, baseline)

    def activate_siege(self, target_building):
        self.siege_mode = True
        self.siege_target = target_building
        self.siege_spawn_multiplier = 5.0

    def deactivate_siege(self):
        self.siege_mode = False
        self.siege_target = None
        self.siege_spawn_multiplier = 1.0

    def update(self, dt: float, player=None):
        self._ai_timer += dt
        self._spawn_timer += dt

        dead_parasites = []
        for parasite in self.biters:
            parasite.update(dt, self.grid)
            if not parasite.alive:
                dead_parasites.append(parasite)
                if self.pollution:
                    on_kill = getattr(self.pollution, 'on_parasite_killed',
                                      getattr(self.pollution, 'on_biter_killed', None))
                    if callable(on_kill):
                        on_kill()
        for parasite in dead_parasites:
            if parasite in self.biters:
                self.biters.remove(parasite)

        self._resolve_parasite_collisions(player)

        dead_colonies = []
        for colony in self.nests:
            if not colony.alive:
                dead_colonies.append(colony)
                continue
            pollution = self.grid.get_pollution_at(colony.tx, colony.ty)
            colony.update(dt, pollution, self.grid)
        for colony in dead_colonies:
            self.destroy_colony(colony)

        self._update_reclamation(dt)

        if self._spawn_timer >= self._spawn_interval:
            self._spawn_timer = 0.0
            self._do_spawning()
        if self._ai_timer >= self._ai_interval:
            self._ai_timer = 0.0
            self._update_ai_targets(player)

    def _resolve_parasite_collisions(self, player=None) -> None:
        """Separate overlapping mycelids with a small spatial hash.

        The bucket pass keeps this close to O(n) even at the population cap,
        instead of comparing every pair of units on every frame.
        """
        cell_size = 64.0
        buckets: dict[tuple[int, int], list[Parasite]] = {}
        alive = [parasite for parasite in self.biters if parasite.alive]
        for parasite in alive:
            key = (int(parasite.x // cell_size), int(parasite.y // cell_size))
            buckets.setdefault(key, []).append(parasite)

        neighbor_offsets = ((0, 0), (1, -1), (1, 0), (1, 1), (0, 1))
        for (bx, by), members in buckets.items():
            for ox, oy in neighbor_offsets:
                nearby = buckets.get((bx + ox, by + oy), ())
                if ox == 0 and oy == 0:
                    pairs = ((members[i], members[j])
                             for i in range(len(members))
                             for j in range(i + 1, len(members)))
                else:
                    pairs = ((first, second) for first in members
                             for second in nearby)
                for first, second in pairs:
                    dx, dy = second.x - first.x, second.y - first.y
                    minimum = first.body_radius + second.body_radius
                    distance_sq_value = dx * dx + dy * dy
                    if distance_sq_value >= minimum * minimum:
                        continue
                    if distance_sq_value <= 1e-8:
                        dx, dy = 1.0, 0.0
                        distance = 1.0
                    else:
                        distance = math.sqrt(distance_sq_value)
                    push = (minimum - distance) * 0.5
                    nx, ny = dx / distance, dy / distance
                    self._try_separate(first, -nx * push, -ny * push)
                    self._try_separate(second, nx * push, ny * push)

        if player is None or not getattr(player, "alive", False):
            return
        player_radius = float(getattr(player, "radius", 10))
        for parasite in alive:
            dx, dy = parasite.x - player.x, parasite.y - player.y
            minimum = parasite.body_radius + player_radius
            distance_sq_value = dx * dx + dy * dy
            if distance_sq_value >= minimum * minimum:
                continue
            if distance_sq_value <= 1e-8:
                dx, dy = 1.0, 0.0
                distance = 1.0
            else:
                distance = math.sqrt(distance_sq_value)
            push = minimum - distance
            self._try_separate(parasite, dx / distance * push,
                               dy / distance * push)

    def _try_separate(self, parasite: Parasite, dx: float, dy: float) -> None:
        new_x, new_y = parasite.x + dx, parasite.y + dy
        tx, ty = int(new_x // TILE_SIZE), int(new_y // TILE_SIZE)
        if self.grid.is_passable_for_biter(tx, ty):
            parasite.x, parasite.y = new_x, new_y

    def _population_for(self, colony_id: str) -> int:
        return sum(1 for parasite in self.biters
                   if parasite.alive and parasite.colony_id == colony_id)

    def _do_spawning(self):
        if len(self.biters) >= self.max_biters:
            return
        for colony in self.nests:
            if not colony.alive or len(self.biters) >= self.max_biters:
                continue
            population = self._population_for(colony.colony_id)
            if self.siege_mode:
                count = max(1, int(2 * self.siege_spawn_multiplier))
                colony.spawn_timer = max(
                    colony.spawn_timer,
                    float(COLONY_LEVELS[colony.level]["spawn_cooldown"]),
                )
            else:
                count = 1
            if not colony.should_spawn(population):
                continue
            for _ in range(count):
                if len(self.biters) >= self.max_biters:
                    return
                parasite = colony.spawn_parasite()
                self.biters.append(parasite)

    def _update_ai_targets(self, player=None):
        if self.peaceful:
            # Чит «мирный режим»: цели снимаются, мицелиды бездействуют.
            for parasite in self.biters:
                parasite.target = None
            return
        if self.siege_mode and self.siege_target and self.siege_target.alive:
            target_x, target_y = self.siege_target.get_center_world()
            for parasite in self.biters:
                if parasite.target is None or not getattr(parasite.target, "alive", True):
                    parasite.target = self.siege_target
                    parasite.target_x, parasite.target_y = target_x, target_y
            return

        # Colonies actively defend their cores when the engineer gets close,
        # even on a clean map where the pollution-driven attack system is idle.
        if player is not None and getattr(player, "alive", False):
            for parasite in self.biters:
                if parasite.target is player:
                    parasite.target = None
            alert_radius_sq = (TILE_SIZE * 12) ** 2
            for colony in self.nests:
                if not colony.alive or distance_sq(
                        player.x, player.y, colony.x, colony.y) > alert_radius_sq:
                    continue
                for parasite in self.biters:
                    if parasite.alive and parasite.colony_id == colony.colony_id:
                        parasite.target = player
                        parasite.target_x, parasite.target_y = player.x, player.y

        most_polluted = self.grid.get_most_polluted_chunk()
        if most_polluted is None:
            return
        target_building = None
        best_pollution = -1.0
        for building in most_polluted.buildings:
            if getattr(building, "alive", False) and getattr(building, "pollution_rate", 0) > best_pollution:
                best_pollution = building.pollution_rate
                target_building = building
        target_x = most_polluted.world_x + TILE_SIZE * CHUNK_SIZE / 2
        target_y = most_polluted.world_y + TILE_SIZE * CHUNK_SIZE / 2
        for parasite in self.biters:
            if parasite.target is not None and getattr(parasite.target, "alive", False):
                continue
            if target_building is not None:
                parasite.target = target_building
                parasite.target_x, parasite.target_y = target_building.get_center_world()
            else:
                parasite.set_target_pos(target_x, target_y)

    def destroy_colony(self, colony: ParasiteColony) -> bool:
        """Remove a core immediately and begin a very slow cell-wise recovery."""
        if colony not in self.nests:
            return False
        colony.alive = False
        self.grid.unregister_parasite_structure(colony)
        cells = sorted(
            colony.territory,
            key=lambda cell: math.hypot(cell[0] - colony.tx, cell[1] - colony.ty),
            reverse=True,
        )
        if cells:
            self._reclaiming.append({
                "pending": cells,
                "cursor": 0,
                "active": {},
                "timer": 0.0,
            })
        self.nests.remove(colony)
        # Freed defenders do not turn into inert scenery: they immediately
        # seek the nearest living factory/building, even before pollution exists.
        living_buildings = [building for building in self.grid.all_buildings
                            if getattr(building, "alive", False)]
        for parasite in self.biters:
            if parasite.colony_id != colony.colony_id:
                continue
            parasite.colony_id = None
            if living_buildings:
                target = min(
                    living_buildings,
                    key=lambda building: distance_sq(
                        parasite.x, parasite.y, *building.get_center_world()
                    ),
                )
                parasite.target = target
                parasite.target_x, parasite.target_y = target.get_center_world()
            else:
                parasite.set_target_pos(colony.x, colony.y)
        return True

    def _update_reclamation(self, dt: float):
        if not self._reclaiming:
            return
        finished = []
        for record in self._reclaiming:
            record["timer"] = float(record.get("timer", 0.0)) + dt
            if record["timer"] < COLONY_BIOMASS_RECLAIM_INTERVAL:
                continue
            step_dt = record["timer"]
            record["timer"] = 0.0
            pending = record.get("pending", [])
            cursor = int(record.get("cursor", 0))
            active = record.setdefault("active", {})

            # Older saves may contain a queued one-cell-at-a-time reclaim.
            # Start the remaining cells together so the whole patch recovers
            # in tens of seconds rather than taking many minutes.
            for tx, ty in pending[cursor:]:
                active[f"{tx},{ty}"] = self.grid.get_biomass_at(tx, ty)
            record["cursor"] = len(pending)

            originals = record.setdefault("originals", {})
            for key, amount in active.items():
                originals.setdefault(key, float(amount))
            elapsed = float(record.get("elapsed", 0.0)) + step_dt
            record["elapsed"] = elapsed
            remaining = max(0.0, 1.0 - elapsed / COLONY_BIOMASS_RECLAIM_FADE_SECONDS)
            for key in list(active):
                try:
                    tx_text, ty_text = key.split(",", 1)
                    tx, ty = int(tx_text), int(ty_text)
                except (AttributeError, ValueError):
                    active.pop(key, None)
                    originals.pop(key, None)
                    continue
                new_amount = float(originals.get(key, active[key])) * remaining
                self.grid.set_biomass(tx, ty, new_amount)
                if new_amount <= 0.001:
                    active.pop(key, None)
                    originals.pop(key, None)
                else:
                    active[key] = new_amount
            if record["cursor"] >= len(pending) and not active:
                finished.append(record)
        for record in finished:
            self._reclaiming.remove(record)

    def get_biters_in_range(self, x: float, y: float, radius: float) -> list:
        radius_sq = radius * radius
        return [parasite for parasite in self.biters
                if parasite.alive and distance_sq(x, y, parasite.x, parasite.y) <= radius_sq]

    def get_all_enemies(self) -> list:
        enemies = [parasite for parasite in self.biters if parasite.alive]
        enemies.extend(colony for colony in self.nests if colony.alive)
        return enemies

    def render(self, surface, camera):
        for colony in self.nests:
            colony.render(surface, camera)
        rendered = 0
        for parasite in self.biters:
            if rendered >= self.max_biters_rendered:
                break
            if parasite.alive and camera.is_visible(parasite.x, parasite.y, margin=35):
                parasite.render(surface, camera)
                rendered += 1

    @staticmethod
    def _serialize_reclaim(record: dict) -> dict:
        return {
            "pending": [[tx, ty] for tx, ty in record.get("pending", [])],
            "cursor": int(record.get("cursor", 0)),
            "active": {str(key): round(float(value), 4)
                       for key, value in record.get("active", {}).items()},
            "originals": {str(key): round(float(value), 4)
                          for key, value in record.get("originals", {}).items()},
            "elapsed": round(float(record.get("elapsed", 0.0)), 3),
            "timer": round(float(record.get("timer", 0.0)), 4),
        }

    def to_dict(self) -> dict:
        colonies = [colony.to_dict() for colony in self.nests]
        return {
            # Both keys make old saves and callers load transparently.
            "colonies": colonies,
            "nests": colonies,
            "biters": len(self.biters),
            "siege": self.siege_mode,
            "reclaiming": [self._serialize_reclaim(record)
                            for record in self._reclaiming],
        }

    def load_from_dict(self, data: dict):
        self.grid.clear_parasite_structures()
        self.nests.clear()
        self.biters.clear()
        self._reclaiming.clear()
        colonies = data.get("colonies", data.get("nests", [])) if isinstance(data, dict) else []
        self.create_colonies_from_data(colonies)
        self.siege_mode = bool(data.get("siege", False)) if isinstance(data, dict) else False
        for raw in data.get("reclaiming", []) if isinstance(data, dict) else []:
            if not isinstance(raw, dict):
                continue
            pending = [
                (int(cell[0]), int(cell[1])) for cell in raw.get("pending", [])
                if isinstance(cell, (list, tuple)) and len(cell) == 2
            ]
            active = {}
            for key, amount in raw.get("active", {}).items():
                if isinstance(key, str):
                    active[key] = max(0.0, float(amount))
            originals = {}
            for key, amount in raw.get("originals", {}).items():
                if isinstance(key, str):
                    originals[key] = max(0.0, float(amount))
            self._reclaiming.append({
                "pending": pending,
                "cursor": max(0, min(len(pending), int(raw.get("cursor", 0)))),
                "active": active,
                "originals": originals,
                "elapsed": max(0.0, float(raw.get("elapsed", 0.0))),
                "timer": max(0.0, float(raw.get("timer", 0.0))),
            })


# Historical imports continue to work while all visible terminology uses the
# distinct "мицелиды / колонии" design.
Biter = Parasite
BiterNest = ParasiteColony
BiterManager = ParasiteManager
