"""Organic parasite colonies, their biomass and the mycelid defenders.

The old prototype used a generic circular "nest" and enemies that only woke up
when a factory had already produced a large pollution cloud.  This module keeps
legacy class aliases for saved games, while the actual design is now based on
physical *colonies*: organic cores occupy real tiles, spread pink biomass one
cell at a time, level up independently, and slowly release the ground after
being destroyed.
"""
from __future__ import annotations

import heapq
import math
import random
import uuid
import pygame

from config import (
    Colors, TILE_SIZE, WORLD_SIZE_TILES,
    PARASITE_STATS, PARASITE_MAX_PER_COLONY,
    COLONY_LEVELS, COLONY_GROWTH_BASE, COLONY_GROWTH_FROM_POLLUTION,
    COLONY_TERRITORY_GROW_INTERVAL,
    COLONY_BIOMASS_RECLAIM_INTERVAL, COLONY_BIOMASS_RECLAIM_FADE_SECONDS,
    COLONY_STARTING_DEFENDERS_MIN, COLONY_STARTING_DEFENDERS_MAX,
)
from utils import distance_sq, draw_progress_bar, safe_float, safe_int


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

_ORPHAN_TRANSITION_SECONDS = 5.0
_ORPHAN_GRAY = (124, 128, 130)
_ORPHAN_FINAL_SPEED = 0.27
_ORPHAN_SELF_DAMAGE_PER_TICK = 5.0
_ORPHAN_SELF_DAMAGE_VARIATION = 2.0
_ORPHAN_SELF_DAMAGE_TICK_SECONDS = 0.5
_OUTSIDE_BIOMASS_SPEED_MULTIPLIER = 0.90
_LARVA_HATCH_SECONDS = {
    "sporeling": 3.0,
    "stalker": 4.2,
    "mauler": 5.6,
    "guardian": 7.0,
}
_LARVA_HEALTH_FACTOR = 0.45
_BROOD_SPAWN_INTERVAL = {1: 12.0, 2: 10.0, 3: 8.0, 4: 7.0}
_STRUCTURE_STATS = {
    "brood_sac": {"hp": 150.0, "mine_time": 4.0},
    "spore_spire": {"hp": 200.0, "mine_time": 5.0},
}
_SPIRE_SPEED_BONUS = 1.12
_SPIRE_DAMAGE_BONUS = 1.10


class Parasite:
    """A mobile mycelid spawned by one parasite colony."""

    __slots__ = (
        "x", "y", "vx", "vy", "health", "max_health", "speed", "damage",
        "size_type", "species", "alive", "target", "target_x", "target_y",
        "path", "path_index", "path_timer", "attack_timer", "attack_cooldown",
        "color", "base_color", "body_radius", "hit_radius", "colony_id",
        "entity_id", "orphaned", "orphan_elapsed", "no_attack",
        "orphan_following", "colony_speed_multiplier",
        "colony_damage_multiplier", "_anim_timer",
        "_leg_offset", "_stuck_time", "_path_goal", "_follow_offset_x",
        "_follow_offset_y",
    )

    def __init__(self, x: float, y: float, species: str = "sporeling",
                 colony_id: str | None = None, *, size_type: str | None = None,
                 entity_id: str | None = None):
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
        self.base_color = _SPECIES_COLORS[species]
        self.color = self.base_color
        self.body_radius = float(stats.get("radius", 6))
        self.hit_radius = self.body_radius + 4.0
        self.entity_id = str(entity_id or uuid.uuid4().hex)
        self.orphaned = False
        self.orphan_elapsed = 0.0
        self.no_attack = False
        self.orphan_following = False
        self.colony_speed_multiplier = 1.0
        self.colony_damage_multiplier = 1.0

        self.target = None
        self.target_x = self.target_y = 0.0
        self.path = None
        self.path_index = 0
        self.path_timer = 0.0
        self.attack_timer = 0.0
        self.attack_cooldown = 1.0
        self._anim_timer = random.uniform(0, math.tau)
        self._leg_offset = 0.0
        self._stuck_time = 0.0
        self._path_goal = None
        self._follow_offset_x = 0.0
        self._follow_offset_y = 0.0

    def _clear_path(self):
        self.path = None
        self.path_index = 0
        self._path_goal = None

    def _ensure_follow_offset(self):
        """Give each orphan a stable spot around its followed engineer."""
        if self._follow_offset_x or self._follow_offset_y:
            return
        seed = 2166136261
        for character in f"{self.colony_id or ''}:{self.entity_id}":
            seed = ((seed ^ ord(character)) * 16777619) & 0xFFFFFFFF
        angle = seed / 4294967296.0 * math.tau
        radius = TILE_SIZE * (1.75 + ((seed >> 8) % 7) * 0.45)
        self._follow_offset_x = math.cos(angle) * radius
        self._follow_offset_y = math.sin(angle) * radius

    def mark_orphaned(self, elapsed: float = 0.0):
        """Detach this unit from its destroyed core without erasing ownership."""
        if not self.orphaned:
            self._ensure_follow_offset()
        self.orphaned = True
        self.orphan_elapsed = max(self.orphan_elapsed, float(elapsed))
        self.no_attack = self.orphan_elapsed >= _ORPHAN_TRANSITION_SECONDS
        self.orphan_following = False
        self._clear_path()
        self._stuck_time = 0.0

    def _update_orphan_status(self, dt: float) -> float:
        """Return the orphan speed multiplier and update its fade/decay.

        Once fully orphaned, units take one fixed randomized damage pulse
        every half-second, independent of frame rate and maximum health.
        Elapsed-time pulse accounting preserves damage through hitches.
        """
        if not self.orphaned:
            self.color = self.base_color
            self.no_attack = False
            return 1.0

        previous_elapsed = self.orphan_elapsed
        self.orphan_elapsed += max(0.0, dt)
        blend = min(1.0, self.orphan_elapsed / _ORPHAN_TRANSITION_SECONDS)
        self.color = tuple(
            round(base * (1.0 - blend) + gray * blend)
            for base, gray in zip(self.base_color, _ORPHAN_GRAY)
        )
        self.no_attack = self.orphan_elapsed >= _ORPHAN_TRANSITION_SECONDS
        if not self.no_attack:
            return 1.0 - 0.34 * blend

        # A fixed amount per decay tick means robust species survive longer;
        # the previous percent-of-max-health drain killed all species together.
        previous_decay = max(0.0, previous_elapsed - _ORPHAN_TRANSITION_SECONDS)
        current_decay = max(0.0, self.orphan_elapsed - _ORPHAN_TRANSITION_SECONDS)
        previous_ticks = math.floor(
            (previous_decay + 1e-9) / _ORPHAN_SELF_DAMAGE_TICK_SECONDS
        )
        current_ticks = math.floor(
            (current_decay + 1e-9) / _ORPHAN_SELF_DAMAGE_TICK_SECONDS
        )
        for _ in range(max(0, current_ticks - previous_ticks)):
            damage = random.uniform(
                _ORPHAN_SELF_DAMAGE_PER_TICK - _ORPHAN_SELF_DAMAGE_VARIATION,
                _ORPHAN_SELF_DAMAGE_PER_TICK + _ORPHAN_SELF_DAMAGE_VARIATION,
            )
            self.health = max(0.0, self.health - damage)
            if self.health <= 0.0:
                self.alive = False
                break
        return _ORPHAN_FINAL_SPEED

    def update(self, dt: float, grid=None):
        if not self.alive:
            return
        dt = max(0.0, float(dt))
        self.path_timer = max(0.0, self.path_timer - dt)
        orphan_speed = self._update_orphan_status(dt)
        if not self.alive:
            return
        self._anim_timer += dt * (4.2 if self.species == "guardian" else 6.0)
        self.attack_timer = max(0.0, self.attack_timer - dt)

        if self.target is not None:
            if not getattr(self.target, "alive", True):
                self.target = None
                self.target_x = self.target_y = 0.0
                self.vx = self.vy = 0.0
                self._clear_path()
                return
            if hasattr(self.target, "get_center_world"):
                self.target_x, self.target_y = self.target.get_center_world()
            else:
                self.target_x = getattr(self.target, "x", self.target_x)
                self.target_y = getattr(self.target, "y", self.target_y)
            if self.orphaned and self.no_attack:
                self.target_x += self._follow_offset_x
                self.target_y += self._follow_offset_y
        elif self.target_x == 0 and self.target_y == 0:
            self.vx = self.vy = 0.0
            self._clear_path()
            return

        goal_x, goal_y = self.target_x, self.target_y
        if grid is not None:
            world_edge = (WORLD_SIZE_TILES - 0.5) * TILE_SIZE
            goal_x = max(TILE_SIZE * 0.5, min(world_edge, goal_x))
            goal_y = max(TILE_SIZE * 0.5, min(world_edge, goal_y))
            self.target_x, self.target_y = goal_x, goal_y
        dx, dy = goal_x - self.x, goal_y - self.y
        dist = math.hypot(dx, dy)
        target_radius = getattr(self.target, "radius", None) if self.target is not None else None
        get_size = getattr(self.target, "get_size", None)
        half_w = half_h = 0.0
        if target_radius is None:
            target_radius = TILE_SIZE * 0.8
            if callable(get_size):
                # Buildings are rectangles: measure to the wall, not to the
                # centre, otherwise anything larger than 2x2 is unreachable.
                size_w, size_h = get_size()
                half_w = size_w * TILE_SIZE * 0.5
                half_h = size_h * TILE_SIZE * 0.5
                target_radius -= TILE_SIZE * 0.5
        attack_range = self.body_radius + float(target_radius) + 2.0
        reach = math.hypot(max(0.0, abs(dx) - half_w),
                           max(0.0, abs(dy) - half_h))
        if reach < attack_range:
            self.vx = self.vy = 0.0
            self._clear_path()
            if not self.no_attack:
                self._try_attack()
            return
        if dist <= 1.0:
            self.vx = self.vy = 0.0
            return

        movement_speed = self.speed * orphan_speed * self.colony_speed_multiplier
        if grid is not None:
            current_tile = (int(self.x // TILE_SIZE), int(self.y // TILE_SIZE))
            if grid.get_biomass_at(*current_tile) <= 0.001:
                movement_speed *= _OUTSIDE_BIOMASS_SPEED_MULTIPLIER
        waypoint = None
        if grid is not None and self.path:
            if (self._path_goal is not None and
                    distance_sq(goal_x, goal_y, *self._path_goal) > (TILE_SIZE * 2.5) ** 2):
                self._clear_path()
            else:
                while self.path_index < len(self.path):
                    point_x, point_y = self.path[self.path_index]
                    arrival = max(5.0, movement_speed * dt * 1.25)
                    if distance_sq(self.x, self.y, point_x, point_y) > arrival * arrival:
                        break
                    self.path_index += 1
                if self.path_index >= len(self.path):
                    self._clear_path()
                else:
                    point_x, point_y = self.path[self.path_index]
                    if grid.is_passable_for_biter(
                            int(point_x // TILE_SIZE), int(point_y // TILE_SIZE)):
                        waypoint = (point_x, point_y)
                    else:
                        self._clear_path()

        if waypoint is not None:
            dx, dy = waypoint[0] - self.x, waypoint[1] - self.y
        dist = math.hypot(dx, dy)
        if dist <= 1.0:
            return
        nx, ny = dx / dist, dy / dist
        self.vx = nx * movement_speed
        self.vy = ny * movement_speed
        self._leg_offset += movement_speed * dt * 0.3
        new_x = self.x + self.vx * dt
        new_y = self.y + self.vy * dt

        if grid is None:
            self.x, self.y = new_x, new_y
            return

        old_x, old_y = self.x, self.y
        can_x = grid.is_passable_for_biter(int(new_x // TILE_SIZE),
                                           int(old_y // TILE_SIZE))
        can_y = grid.is_passable_for_biter(int(old_x // TILE_SIZE),
                                           int(new_y // TILE_SIZE))
        if can_x:
            self.x = new_x
        if can_y:
            self.y = new_y

        moved_sq = (self.x - old_x) ** 2 + (self.y - old_y) ** 2
        expected_step = movement_speed * dt
        if moved_sq < max(0.04, (expected_step * 0.18) ** 2):
            self._stuck_time += dt
            if self._stuck_time >= 0.30:
                if self.path_timer <= 0.0:
                    self._plan_path(grid, goal_x, goal_y, attack_range,
                                    half_w, half_h)
                    # Throttle expensive searches when a unit is trapped in
                    # an actually enclosed pocket, but keep retrying so newly
                    # opened terrain is noticed promptly.
                    self.path_timer = 0.45
                self._stuck_time = 0.0
        else:
            self._stuck_time = 0.0

    def _plan_path(self, grid, goal_x: float, goal_y: float,
                   approach_distance: float,
                   half_w: float = 0.0, half_h: float = 0.0) -> bool:
        """Find a passable route around water/buildings using bounded A*.

        ``half_w``/``half_h`` are the half extents of a rectangular target.
        """
        start = (int(self.x // TILE_SIZE), int(self.y // TILE_SIZE))
        if not grid.is_valid_tile(*start):
            self._clear_path()
            return False

        goal_tx = int(goal_x // TILE_SIZE)
        goal_ty = int(goal_y // TILE_SIZE)
        if not grid.is_valid_tile(goal_tx, goal_ty):
            self._clear_path()
            return False

        def tile_center(cell):
            return ((cell[0] + 0.5) * TILE_SIZE,
                    (cell[1] + 0.5) * TILE_SIZE)

        def distance_to_goal(cell):
            center_x, center_y = tile_center(cell)
            return math.hypot(max(0.0, abs(center_x - goal_x) - half_w),
                              max(0.0, abs(center_y - goal_y) - half_h))

        def heuristic(cell):
            return max(0.0, distance_to_goal(cell) - approach_distance) / TILE_SIZE

        passable_cache = {start: True}

        def passable(cell):
            if cell not in passable_cache:
                passable_cache[cell] = (
                    grid.is_valid_tile(*cell) and
                    grid.is_passable_for_biter(*cell)
                )
            return passable_cache[cell]

        start_h = heuristic(start)
        open_nodes = [(start_h, start_h, 0, start)]
        came_from = {}
        g_score = {start: 0.0}
        closed = set()
        sequence = 0
        best_partial = None
        # Without a full route, walk to the reachable cell nearest the goal.
        best_partial_score = (start_h, 0.0)
        found_goal = None
        expansions = 0
        max_expansions = 8192
        diagonal_cost = math.sqrt(2.0)
        neighbors = (
            (1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
            (1, 1, diagonal_cost), (1, -1, diagonal_cost),
            (-1, 1, diagonal_cost), (-1, -1, diagonal_cost),
        )

        while open_nodes and expansions < max_expansions:
            _, _, _, current = heapq.heappop(open_nodes)
            if current in closed:
                continue
            closed.add(current)
            expansions += 1

            if distance_to_goal(current) <= approach_distance:
                found_goal = current
                break

            current_g = g_score[current]
            for offset_x, offset_y, step_cost in neighbors:
                neighbor = (current[0] + offset_x, current[1] + offset_y)
                if not passable(neighbor) or neighbor in closed:
                    continue
                if offset_x and offset_y:
                    if (not passable((current[0] + offset_x, current[1])) or
                            not passable((current[0], current[1] + offset_y))):
                        continue

                tentative_g = current_g + step_cost
                if tentative_g >= g_score.get(neighbor, float("inf")):
                    continue
                came_from[neighbor] = current
                g_score[neighbor] = tentative_g
                neighbor_h = heuristic(neighbor)
                sequence += 1
                heapq.heappush(
                    open_nodes,
                    (tentative_g + neighbor_h, neighbor_h, sequence, neighbor),
                )
                partial_score = (neighbor_h, tentative_g)
                if partial_score < best_partial_score:
                    best_partial = neighbor
                    best_partial_score = partial_score

        destination = found_goal if found_goal is not None else best_partial
        if destination is None or destination == start:
            self._clear_path()
            return False

        cells = []
        cursor = destination
        while cursor != start:
            cells.append(cursor)
            cursor = came_from.get(cursor)
            if cursor is None:
                self._clear_path()
                return False
        cells.reverse()
        self.path = [tile_center(cell) for cell in cells]
        self.path_index = 0
        self._path_goal = (goal_x, goal_y)
        return True

    def _try_attack(self):
        if self.no_attack or self.attack_timer > 0 or self.target is None:
            return
        if not getattr(self.target, "alive", True):
            self.target = None
            return
        self.attack_timer = self.attack_cooldown
        take_damage = getattr(self.target, "take_damage", None)
        if callable(take_damage):
            # Victims include legacy rail units whose damage API only accepts an
            # amount; parasite attacks do not need source metadata.
            take_damage(self.damage * self.colony_damage_multiplier)

    def take_damage(self, amount: float, source=None):
        if (self.species == "sporeling" and
                getattr(source, "is_projectile", False) and
                random.random() < 0.30):
            self.health = 0.0
            self.alive = False
            return
        self.health = max(0.0, self.health - max(0.0, amount))
        if self.health <= 0:
            self.alive = False

    def set_target_pos(self, x: float, y: float):
        self.target = None
        self.target_x, self.target_y = float(x), float(y)
        self._clear_path()

    def render(self, surface: pygame.Surface, camera):
        if not self.alive:
            return
        sx, sy = camera.world_to_screen(self.x, self.y)
        if not (-50 <= sx <= surface.get_width() + 50 and
                -50 <= sy <= surface.get_height() + 50):
            return
        isx, isy = round(sx), round(sy)
        r = max(2, round(self.body_radius * camera.zoom))
        direction = math.atan2(self.vy, self.vx) if (self.vx or self.vy) else 0.0
        forward = (math.cos(direction), math.sin(direction))
        lateral = (-forward[1], forward[0])

        def point(a: float, b: float):
            return (round(isx + forward[0] * a + lateral[0] * b),
                    round(isy + forward[1] * a + lateral[1] * b))

        shade = tuple(max(0, channel - 62) for channel in self.color)
        dark = tuple(max(0, channel - 86) for channel in self.color)
        highlight = tuple(min(255, channel + 52) for channel in self.color)
        glow = (214, 237, 157) if self.species == "sporeling" else (255, 218, 137)

        # A soft belly shadow and articulated legs ground the creature in the
        # world. Three distinct leg pairs keep the silhouette readable in a mob.
        shadow_w = max(5, round(r * 3.2))
        shadow_h = max(3, round(r * 1.05))
        pygame.draw.ellipse(surface, (30, 22, 29),
                            (isx - shadow_w // 2 + 2, isy - shadow_h // 2 + r // 2,
                             shadow_w, shadow_h))
        leg_count = 3 if self.species in ("sporeling", "stalker") else 4
        line_w = max(1, round(camera.zoom * 1.4))
        for index in range(leg_count):
            along = (index - (leg_count - 1) / 2) * r * .48
            phase = self._anim_timer + index * math.tau / leg_count
            swing = math.sin(phase) * r * .18
            for side in (-1, 1):
                hip = point(along, side * r * .36)
                knee = point(along + swing, side * r * .88)
                foot = point(along - swing * .35, side * r * 1.20)
                pygame.draw.line(surface, dark, hip, knee, line_w + 1)
                pygame.draw.line(surface, shade, knee, foot, line_w)
                pygame.draw.circle(surface, dark, knee, max(1, round(r * .13)))
                pygame.draw.circle(surface, shade, foot, max(1, round(r * .16)))

        # The body is a small, oriented carapace rather than a flat oval. Each
        # species has its own proportion and armor landmarks.
        proportions = {
            "sporeling": (1.02, .68),
            "stalker": (1.28, .73),
            "mauler": (1.22, .98),
            "guardian": (1.48, 1.02),
        }
        body_len, body_wide = proportions[self.species]
        outline_shape = [
            (-1.00, -.34), (-.76, -.70), (-.28, -.84), (.34, -.75),
            (.82, -.48), (1.08, -.12), (1.00, .31), (.66, .66),
            (.10, .84), (-.48, .73), (-.90, .40),
        ]
        def body_points(scale=1.0):
            return [point(a * body_len * r * scale,
                          b * body_wide * r * scale)
                    for a, b in outline_shape]

        pygame.draw.polygon(surface, dark, body_points(1.08))
        pygame.draw.polygon(surface, shade, body_points(1.0))
        pygame.draw.polygon(surface, self.color, body_points(.91))

        # Overlapping dorsal plates create a ridged, almost insect-like shell.
        plate_count = {"sporeling": 2, "stalker": 3, "mauler": 3, "guardian": 4}[self.species]
        plate_radius = max(2, round(r * (.22 if self.species != "guardian" else .25)))
        for index in range(plate_count):
            along = (-.48 + index * (.92 / max(1, plate_count - 1))) * body_len * r
            side_scale = body_wide * r * (.43 if index in (0, plate_count - 1) else .50)
            points = [
                point(along - plate_radius, -side_scale * .72),
                point(along - plate_radius * .45, -side_scale),
                point(along + plate_radius * .70, -side_scale * .78),
                point(along + plate_radius, 0),
                point(along + plate_radius * .55, side_scale * .76),
                point(along - plate_radius * .55, side_scale),
                point(along - plate_radius, side_scale * .62),
            ]
            pygame.draw.polygon(surface, dark, points)
            plate_cx, plate_cy = point(along, 0)
            plate_width = max(2, round(plate_radius * 1.25))
            plate_height = max(2, round(side_scale * .62))
            pygame.draw.ellipse(
                surface, highlight,
                (plate_cx - plate_width // 2, plate_cy - plate_height // 2,
                 plate_width, plate_height),
            )

        if self.species == "sporeling":
            # Small bioluminescent sacs and delicate feelers distinguish scouts.
            for side in (-1, 1):
                base = point(body_len * r * .58, side * body_wide * r * .18)
                tip = point(body_len * r * .92, side * body_wide * r * .62)
                pygame.draw.line(surface, dark, base, tip, line_w + 1)
                pygame.draw.circle(surface, highlight, tip, max(1, round(r * .13)))
            for index, along in enumerate((-.45, .02, .43)):
                spot = point(along * body_len * r, (-.25 if index % 2 else .30) * body_wide * r)
                pygame.draw.circle(surface, highlight, spot, max(1, round(r * .14)))
        elif self.species == "stalker":
            # Gold-backed hunters carry dark cross-bands and paired brow horns.
            for side in (-1, 1):
                base = point(body_len * r * .62, side * body_wide * r * .48)
                tip = point(body_len * r * .82, side * body_wide * r * .91)
                pygame.draw.polygon(surface, dark, [base, tip,
                                   point(body_len * r * .39, side * body_wide * r * .60)])
            for along in (-.10, .28):
                a = point(along * body_len * r, -body_wide * r * .68)
                b = point((along + .08) * body_len * r, body_wide * r * .68)
                pygame.draw.line(surface, dark, a, b, max(1, round(r * .10)))
        elif self.species == "mauler":
            # Broad red brutes have a plated jaw, hooked tusks and shoulder spurs.
            jaw = [point(body_len * r * .62, -body_wide * r * .47),
                   point(body_len * r * 1.03, -body_wide * r * .28),
                   point(body_len * r * 1.13, 0),
                   point(body_len * r * 1.03, body_wide * r * .28),
                   point(body_len * r * .62, body_wide * r * .47)]
            pygame.draw.polygon(surface, dark, jaw)
            pygame.draw.line(surface, highlight, jaw[1], jaw[2], max(1, round(r * .10)))
            for side in (-1, 1):
                shoulder = point(-body_len * r * .28, side * body_wide * r * .80)
                horn = point(body_len * r * .05, side * body_wide * r * 1.22)
                rear = point(-body_len * r * .58, side * body_wide * r * .72)
                pygame.draw.polygon(surface, dark, [shoulder, horn, rear])
                pygame.draw.line(surface, highlight, shoulder, horn, line_w)
        else:
            # Guardians wear a crown of heavy plates and long segmented horns.
            for side in (-1, 1):
                shoulder = point(-body_len * r * .23, side * body_wide * r * .82)
                horn = point(body_len * r * .12, side * body_wide * r * 1.34)
                rear = point(-body_len * r * .63, side * body_wide * r * .72)
                pygame.draw.polygon(surface, dark, [shoulder, horn, rear])
                pygame.draw.line(surface, highlight, shoulder, horn, line_w + 1)
            crest = [point(-.10 * r, -body_wide * r * .30),
                     point(.30 * r, -body_wide * r * .54),
                     point(.62 * r, 0),
                     point(.30 * r, body_wide * r * .54),
                     point(-.10 * r, body_wide * r * .30)]
            pygame.draw.polygon(surface, highlight, crest)
            pygame.draw.polygon(surface, self.color, [point(.12 * r, -body_wide * r * .25),
                                                       point(.48 * r, 0),
                                                       point(.12 * r, body_wide * r * .25)])

        # Bright eyes, a brow ridge, and mandibles give every silhouette a face.
        eye_y = body_wide * r * .31
        eye_front = body_len * r * .64
        for side in (-1, 1):
            eye = point(eye_front, side * eye_y)
            pygame.draw.circle(surface, dark, eye, max(2, round(r * .20)))
            pygame.draw.circle(surface, glow, eye, max(1, round(r * .11)))
            glint = point(eye_front + r * .035, side * eye_y - r * .035)
            pygame.draw.circle(surface, (255, 248, 218), glint, max(1, round(r * .05)))
        mouth_a = point(body_len * r * .83, -body_wide * r * .18)
        mouth_b = point(body_len * r * .87, body_wide * r * .18)
        pygame.draw.line(surface, dark, mouth_a, mouth_b, max(1, round(r * .10)))

    def render_health_bar(self, surface: pygame.Surface, camera):
        """Draw the health UI in a separate pass above all creature sprites."""
        if not self.alive or self.health >= self.max_health:
            return
        sx, sy = camera.world_to_screen(self.x, self.y)
        r = max(2, round(self.body_radius * camera.zoom))
        width = max(12, round(r * 2.65))
        height = max(2, round(3 * camera.zoom))
        x = round(sx) - width // 2
        y = round(sy - r * 1.7 - max(4, 5 * camera.zoom))
        pygame.draw.rect(surface, (18, 16, 18), (x - 1, y - 1, width + 2, height + 2))
        fraction = max(0.0, min(1.0, self.health / self.max_health))
        color = Colors.UI_HEALTH_GREEN if fraction > .3 else Colors.UI_HEALTH_RED
        draw_progress_bar(surface, x, y, width, height, fraction, color)

    def to_dict(self) -> dict:
        return {
            "id": self.entity_id,
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "species": self.species,
            "hp": round(self.health, 2),
            "colony_id": self.colony_id,
            "orphaned": self.orphaned,
            "orphan_elapsed": round(self.orphan_elapsed, 3),
        }


class ParasiteColony:
    """A physical colony core which develops, spreads biomass and spawns types.

    Colony territory is intentionally stored as exact cells.  It makes the
    minimap truthful, lets saves restore a partially reclaimed landscape, and
    avoids approximating a settlement with an arbitrary radius marker.
    """

    is_parasite_colony = True
    is_parasite_structure = True
    demolition_kind = "colony"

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
        data = data if isinstance(data, dict) else {}
        # Числа из сейва/сети могут быть мусором — safe_* дают дефолты,
        # а не роняют загрузку колонии (и всего мира) посреди загрузки.
        self.tx, self.ty = safe_int(tx, 0), safe_int(ty, 0)
        self.x = self.tx * TILE_SIZE + TILE_SIZE / 2
        self.y = self.ty * TILE_SIZE + TILE_SIZE / 2
        self.colony_id = str(data.get("id", f"colony:{self.tx}:{self.ty}"))
        self.seed = safe_int(data.get(
            "seed", (self.tx * 73856093 ^ self.ty * 19349663 ^ 0x5E771E) & 0x7FFFFFFF
        ), (self.tx * 73856093 ^ self.ty * 19349663 ^ 0x5E771E) & 0x7FFFFFFF)
        default_defenders = random.Random(self.seed ^ 0xD3F3).randint(
            COLONY_STARTING_DEFENDERS_MIN, COLONY_STARTING_DEFENDERS_MAX
        )
        self.starting_defenders = max(
            COLONY_STARTING_DEFENDERS_MIN,
            min(COLONY_STARTING_DEFENDERS_MAX,
                safe_int(data.get("starting_defenders", default_defenders),
                         default_defenders)),
        )
        raw_supports = data.get("support_kinds", [])
        self.support_kinds = {
            str(kind) for kind in raw_supports
            if kind in ("brood_sac", "spore_spire")
        } if isinstance(raw_supports, (tuple, list, set)) else set()
        self.level = max(1, min(4, safe_int(data.get("level", 1), 1)))
        self.growth = max(0.0, safe_float(data.get("growth", 0.0), 0.0))
        self.age = max(0.0, safe_float(data.get("age", 0.0), 0.0))
        self.alive = bool(data.get("alive", True))
        self.max_health = _COLONY_HEALTH[self.level]
        self.health = max(0.0, min(self.max_health, safe_float(
            data.get("health", self.max_health), self.max_health)))
        if self.health <= 0:
            self.alive = False

        self.spawn_timer = max(0.0, safe_float(data.get(
            "spawn_timer", random.Random(self.seed).uniform(0.0, 5.0)),
            random.Random(self.seed).uniform(0.0, 5.0)))
        self.pollution_absorbed = max(
            0.0, safe_float(data.get("absorbed", 0.0), 0.0))
        self._pulse_timer = random.Random(self.seed ^ 0xF00D).uniform(0, math.tau)
        self._territory_timer = 0.0
        self._territory_cursor = max(
            0, safe_int(data.get("territory_cursor", 0), 0))
        raw_territory = data.get("territory", [])
        self.territory: set[tuple[int, int]] = {
            (safe_int(item[0], 0), safe_int(item[1], 0))
            for item in (raw_territory
                         if isinstance(raw_territory, (list, tuple)) else [])
            if isinstance(item, (tuple, list)) and len(item) == 2
            and not isinstance(item[0], bool) and not isinstance(item[1], bool)
            and (isinstance(item[0], (int, float, str))
                 and isinstance(item[1], (int, float, str)))
        }
        self._registered_tiles: set[tuple[int, int]] = set()
        self._candidate_tiles = self._make_territory_candidates()

    @property
    def radius(self) -> float:
        # Visual radius stays close to the actual core footprint.
        return TILE_SIZE * (0.70 + self.level * 0.32)

    @property
    def hit_radius(self) -> float:
        # The core artwork spans about three visual radii across. Bullets use
        # a circle, so half that width gives a compact proxy for the rendered
        # texture instead of the old undersized 0.82-radius hit target.
        return self.radius * 1.5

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

    def _territory_distance(self, dx: int, dy: int) -> float:
        """Seeded warped radius keeps colony fronts uneven at every level."""
        radius = math.hypot(dx, dy)
        if radius <= 1e-9:
            return 0.0
        phase = (self.seed & 0xFFFF) / 65535.0 * math.tau
        angle = math.atan2(dy, dx)
        radial_scale = (
            1.0
            + 0.11 * math.sin(angle * 3.0 + phase)
            + 0.065 * math.sin(angle * 5.0 - phase * 0.73)
            + 0.035 * math.sin(angle * 8.0 + phase * 1.31)
        )
        smooth_warp = (
            0.35 * math.sin(dx * 0.22 + phase)
            * math.sin(dy * 0.19 - phase * 0.7)
            * min(1.0, radius / 2.0)
        )
        return max(0.0, radius / radial_scale + smooth_warp)

    def _make_territory_candidates(self) -> list[tuple[float, int, int]]:
        maximum = float(COLONY_LEVELS[4]["territory_radius"])
        # The radial warp can extend a frontier beyond its nominal radius.
        edge = math.ceil(maximum * 1.25 + 2)
        candidates = []
        for dy in range(-edge, edge + 1):
            for dx in range(-edge, edge + 1):
                distance = self._territory_distance(dx, dy)
                # Low-frequency deterministic edge noise adds a few broader
                # bays and lobes without making isolated captured islands.
                cell_x, cell_y = math.floor(dx / 4), math.floor(dy / 4)
                rough = ((cell_x * 92821 + cell_y * 68917 + self.seed * 31)
                         & 0xFFFF) / 65535.0
                local_edge = maximum * (0.93 + rough * 0.14)
                if distance > local_edge:
                    continue
                candidates.append((distance, dx, dy))
        candidates.sort(key=lambda value: value[0])
        return candidates

    def _grow_territory(self, grid, count: int = 1) -> int:
        captured = 0
        target_radius = float(COLONY_LEVELS[self.level]["territory_radius"])
        while self._territory_cursor < len(self._candidate_tiles) and captured < count:
            shape_distance, dx, dy = self._candidate_tiles[self._territory_cursor]
            if shape_distance > target_radius:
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

    def choose_species(self) -> str:
        """Roll a species from this core's current evolutionary mix."""
        choices = COLONY_LEVELS[self.level]["species"]
        # A changing sequence number avoids several larvae receiving the same
        # species merely because they were queued during one simulation tick.
        roll_seed = self.seed + int(self.age * 19) + int(self.growth * 7)
        roll_seed ^= int(self.spawn_timer * 1000) + random.getrandbits(16)
        roll = random.Random(roll_seed).random()
        accumulated = 0.0
        for candidate, weight in choices:
            accumulated += weight
            if roll <= accumulated:
                return candidate
        return choices[-1][0]

    def spawn_parasite(self) -> Parasite:
        """Legacy/immediate guard spawn used by old saves and start defenders."""
        self.spawn_timer = 0.0
        species = self.choose_species()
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
            width = outer * 3
            left = isx - width // 2
            top = isy - max(5, outer // 2)
            pygame.draw.ellipse(surface, Colors.COLONY_FLESH_DARK,
                                (left, top, width, max(10, outer)))
            pygame.draw.ellipse(surface, Colors.COLONY_FLESH,
                                (left + 2, top + 2,
                                 max(1, width - 4), max(6, outer - 4)))
            pygame.draw.circle(surface, Colors.COLONY_FLESH_LIGHT,
                               (isx, isy), max(2, outer // 3))
            return

        rng = random.Random(self.seed)

        # Low, uneven organic base: it follows the actual core scale and is
        # built from ridges/lobes instead of a single coloured circle.
        pygame.draw.ellipse(surface, (42, 12, 34),
                            (isx - outer * 3 // 2, isy,
                             outer * 3, outer))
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


    def render_health_bar(self, surface: pygame.Surface, camera):
        if not self.alive or self.health >= self.max_health:
            return
        sx, sy = camera.world_to_screen(self.x, self.y)
        outer = max(8, round(self.radius * camera.zoom))
        width = max(20, outer * 2)
        height = max(2, round(3 * camera.zoom))
        x, y = round(sx) - width // 2, round(sy) - outer - max(6, round(9 * camera.zoom))
        pygame.draw.rect(surface, (18, 16, 18), (x - 1, y - 1, width + 2, height + 2))
        draw_progress_bar(surface, x, y, width, height,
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
            "support_kinds": sorted(self.support_kinds),
            "age": round(self.age, 3),
            "health": round(self.health, 2),
            "alive": self.alive,
            "spawn_timer": round(self.spawn_timer, 3),
            "absorbed": round(self.pollution_absorbed, 3),
            "territory_cursor": self._territory_cursor,
            "territory": [[tx, ty] for tx, ty in sorted(self.territory)],
        }


class ParasiteColonyStructure:
    """A destructible brood sac or spore spire belonging to one core."""

    is_parasite_structure = True
    is_parasite_colony_structure = True
    demolition_kind = "colony_structure"

    def __init__(self, tx: int, ty: int, kind: str, colony_id: str,
                 data: dict | None = None):
        data = data if isinstance(data, dict) else {}
        if kind not in _STRUCTURE_STATS:
            kind = "brood_sac"
        stats = _STRUCTURE_STATS[kind]
        self.tx, self.ty = safe_int(tx, 0), safe_int(ty, 0)
        self.x = self.tx * TILE_SIZE + TILE_SIZE / 2
        self.y = self.ty * TILE_SIZE + TILE_SIZE / 2
        self.kind = kind
        self.colony_id = str(colony_id)
        self.entity_id = str(data.get("id", f"{self.colony_id}:{kind}"))
        self.alive = bool(data.get("alive", True))
        stored_max_health = max(1.0, safe_float(
            data.get("max_health", stats["hp"]), stats["hp"]))
        stored_health = max(0.0, min(
            stored_max_health,
            safe_float(data.get("health", stored_max_health),
                       stored_max_health)
        ))
        if stored_max_health < stats["hp"]:
            # Bring old saves up to the new support-building balance while
            # preserving how damaged the structure was proportionally.
            health_fraction = stored_health / stored_max_health
            self.max_health = float(stats["hp"])
            self.health = self.max_health * health_fraction
        else:
            self.max_health = stored_max_health
            self.health = stored_health
        self.manual_mine_time = float(stats["mine_time"])
        self.hit_radius = TILE_SIZE * .46
        self.radius = TILE_SIZE * .38
        self.spawn_timer = max(
            0.0, safe_float(data.get("spawn_timer", 0.0), 0.0))
        self._pulse_timer = random.uniform(0.0, math.tau)
        self._registered_tiles: set[tuple[int, int]] = set()
        if self.health <= 0:
            self.alive = False

    def get_center_world(self) -> tuple[float, float]:
        return self.x, self.y

    def get_structure_tiles(self) -> set[tuple[int, int]]:
        return {(self.tx, self.ty)}

    def get_tiles(self) -> list[tuple[int, int]]:
        return [(self.tx, self.ty)]

    def get_size(self) -> tuple[int, int]:
        return 1, 1

    def activate(self, grid) -> bool:
        if not self.alive:
            return False
        return bool(grid.register_parasite_structure(self))

    def update(self, dt: float) -> None:
        if not self.alive:
            return
        self._pulse_timer += dt
        if self.kind == "brood_sac":
            self.spawn_timer += dt

    def take_damage(self, amount: float, source=None):
        self.health = max(0.0, self.health - max(0.0, amount))
        if self.health <= 0.0:
            self.alive = False

    def render(self, surface: pygame.Surface, camera):
        if not self.alive:
            return
        sx, sy = camera.world_to_screen(self.x, self.y)
        if not (-36 <= sx <= surface.get_width() + 36 and
                -36 <= sy <= surface.get_height() + 36):
            return
        cx, cy = round(sx), round(sy)
        scale = max(3, round(15 * camera.zoom))
        pulse = 1.0 + math.sin(self._pulse_timer * 2.0) * .07
        pygame.draw.ellipse(surface, (35, 20, 31),
                            (cx - scale, cy + scale // 3, scale * 2, max(3, scale // 2)))
        if self.kind == "brood_sac":
            # Layered fleshy cup, an exposed egg, and veined petals make the
            # production building distinct from the colony's main core.
            pygame.draw.polygon(surface, (70, 25, 52), [
                (cx - scale, cy + scale // 3), (cx - scale * 3 // 4, cy - scale // 2),
                (cx - scale // 3, cy - scale // 5), (cx, cy - scale // 2),
                (cx + scale // 3, cy - scale // 5), (cx + scale * 3 // 4, cy - scale // 2),
                (cx + scale, cy + scale // 3),
            ])
            pygame.draw.ellipse(surface, Colors.COLONY_FLESH,
                                (cx - scale, cy - scale // 3, scale * 2, scale))
            egg_r = max(2, round(scale * .42 * pulse))
            pygame.draw.ellipse(surface, (65, 28, 57),
                                (cx - egg_r - 1, cy - egg_r, egg_r * 2 + 2, egg_r * 2))
            pygame.draw.ellipse(surface, (218, 138, 184),
                                (cx - egg_r, cy - egg_r, egg_r * 2, egg_r * 2))
            pygame.draw.ellipse(surface, (245, 207, 220),
                                (cx - egg_r // 2, cy - egg_r // 2,
                                 max(2, egg_r), max(2, egg_r // 2)))
            for side in (-1, 1):
                pygame.draw.line(surface, Colors.BIOMASS_VEIN,
                                 (cx, cy + scale // 3),
                                 (cx + side * scale * 3 // 4, cy - scale // 2),
                                 max(1, round(camera.zoom)))
        else:
            # The spire is the colony's amplifier: branching tendrils gather
            # around a bright pulse-node, visibly marking the speed/damage aura.
            stem = [
                (cx - scale // 3, cy + scale), (cx - scale // 4, cy),
                (cx - scale // 2, cy - scale // 2), (cx, cy - scale),
                (cx + scale // 2, cy - scale // 2), (cx + scale // 4, cy),
                (cx + scale // 3, cy + scale),
            ]
            pygame.draw.polygon(surface, (66, 32, 91), stem)
            pygame.draw.line(surface, (157, 118, 190),
                             (cx, cy + scale // 2), (cx, cy - scale // 2),
                             max(1, round(camera.zoom * 1.4)))
            for side in (-1, 1):
                pygame.draw.line(surface, (116, 79, 148),
                                 (cx, cy), (cx + side * scale, cy - scale // 2),
                                 max(1, round(camera.zoom)))
                pygame.draw.circle(surface, (192, 146, 229),
                                   (cx + side * scale, cy - scale // 2),
                                   max(1, round(scale * .20)))
            orb = max(2, round(scale * .34 * pulse))
            pygame.draw.circle(surface, (51, 29, 78), (cx, cy - scale // 2), orb + 2)
            pygame.draw.circle(surface, (215, 179, 245), (cx, cy - scale // 2), orb)
            pygame.draw.circle(surface, (250, 236, 255),
                               (cx - orb // 3, cy - scale // 2 - orb // 3),
                               max(1, orb // 3))

    def render_health_bar(self, surface: pygame.Surface, camera):
        if not self.alive or self.health >= self.max_health:
            return
        sx, sy = camera.world_to_screen(self.x, self.y)
        width = max(16, round(34 * camera.zoom))
        height = max(2, round(3 * camera.zoom))
        x, y = round(sx) - width // 2, round(sy - 20 * camera.zoom)
        pygame.draw.rect(surface, (18, 16, 18), (x - 1, y - 1, width + 2, height + 2))
        draw_progress_bar(surface, x, y, width, height,
                          self.health / self.max_health, Colors.UI_HEALTH_RED)

    def to_dict(self) -> dict:
        return {
            "id": self.entity_id, "tx": self.tx, "ty": self.ty,
            "kind": self.kind, "colony_id": self.colony_id,
            "health": round(self.health, 2), "max_health": self.max_health,
            "alive": self.alive, "spawn_timer": round(self.spawn_timer, 3),
        }


class ParasiteLarva:
    """A vulnerable, stationary egg which hatches into one mobile species."""

    is_parasite_structure = True
    is_parasite_larva = True
    demolition_kind = "larva"

    def __init__(self, tx: int, ty: int, species: str, colony_id: str | None,
                 data: dict | None = None):
        data = data if isinstance(data, dict) else {}
        species = _LEGACY_SPECIES.get(species, species)
        if species not in PARASITE_STATS:
            species = "sporeling"
        self.tx, self.ty = safe_int(tx, 0), safe_int(ty, 0)
        self.x = self.tx * TILE_SIZE + TILE_SIZE / 2
        self.y = self.ty * TILE_SIZE + TILE_SIZE / 2
        self.species = species
        self.colony_id = colony_id
        self.entity_id = str(data.get("id", uuid.uuid4().hex))
        self.hatch_duration = max(.1, safe_float(data.get(
            "hatch_duration", _LARVA_HATCH_SECONDS[species]),
            _LARVA_HATCH_SECONDS[species]))
        self.hatch_elapsed = max(0.0, min(self.hatch_duration,
                                          safe_float(
                                              data.get("hatch_elapsed", 0.0),
                                              0.0)))
        default_health = max(5.0, PARASITE_STATS[species]["hp"] * _LARVA_HEALTH_FACTOR)
        stored_max_health = max(1.0, safe_float(
            data.get("max_health", default_health), default_health))
        stored_health = max(0.0, min(
            stored_max_health,
            safe_float(data.get("health", stored_max_health),
                       stored_max_health)
        ))
        if stored_max_health > default_health:
            # Existing incubating eggs inherit the reduced larval health too,
            # without turning already-damaged eggs into fresh ones.
            health_fraction = stored_health / stored_max_health
            self.max_health = default_health
            self.health = self.max_health * health_fraction
        else:
            self.max_health = stored_max_health
            self.health = stored_health
        self.manual_mine_time = max(1.0, self.max_health / 12.0)
        self.alive = bool(data.get("alive", True)) and self.health > 0.0
        self.orphaned = bool(data.get("orphaned", False))
        self.orphan_elapsed = max(
            0.0, safe_float(data.get("orphan_elapsed", 0.0), 0.0))
        self.body_radius = max(4.0, PARASITE_STATS[species]["radius"] * .8)
        self.hit_radius = self.body_radius + 5.0
        self._pulse_timer = random.uniform(0.0, math.tau)
        self._registered_tiles: set[tuple[int, int]] = set()

    @property
    def hatch_fraction(self) -> float:
        return min(1.0, self.hatch_elapsed / self.hatch_duration)

    @property
    def ready_to_hatch(self) -> bool:
        return self.hatch_elapsed >= self.hatch_duration

    def get_center_world(self) -> tuple[float, float]:
        return self.x, self.y

    def get_structure_tiles(self) -> set[tuple[int, int]]:
        return {(self.tx, self.ty)}

    def get_tiles(self) -> list[tuple[int, int]]:
        return [(self.tx, self.ty)]

    def get_size(self) -> tuple[int, int]:
        return 1, 1

    def update(self, dt: float) -> None:
        if self.alive:
            self.hatch_elapsed += max(0.0, dt)
            self._pulse_timer += dt
            if self.orphaned:
                self.orphan_elapsed += max(0.0, dt)

    def take_damage(self, amount: float, source=None):
        self.health = max(0.0, self.health - max(0.0, amount))
        if self.health <= 0.0:
            self.alive = False

    def render(self, surface: pygame.Surface, camera):
        if not self.alive:
            return
        sx, sy = camera.world_to_screen(self.x, self.y)
        if not (-30 <= sx <= surface.get_width() + 30 and
                -30 <= sy <= surface.get_height() + 30):
            return
        cx, cy = round(sx), round(sy)
        r = max(4, round(self.body_radius * camera.zoom))
        pulse = 1.0 + math.sin(self._pulse_timer * 3.2) * .06
        shell = tuple(max(0, channel - 48) for channel in _SPECIES_COLORS[self.species])
        body = _SPECIES_COLORS[self.species]
        highlight = tuple(min(255, channel + 48) for channel in body)
        pygame.draw.ellipse(surface, (31, 20, 29),
                            (cx - round(r * 1.35), cy + r // 2,
                             round(r * 2.7), max(3, round(r * .6))))
        w, h = max(8, round(r * 2.3 * pulse)), max(7, round(r * 1.65 * pulse))
        pygame.draw.ellipse(surface, (31, 18, 29),
                            (cx - w // 2 - 1, cy - h // 2 - 1, w + 2, h + 2))
        pygame.draw.ellipse(surface, shell,
                            (cx - w // 2, cy - h // 2, w, h))
        pygame.draw.ellipse(surface, body,
                            (cx - w // 2 + 2, cy - h // 2 + 2,
                             max(2, w - 4), max(2, h - 4)))
        pygame.draw.arc(surface, highlight,
                        (cx - w // 3, cy - h // 3,
                         max(2, w * 2 // 3), max(2, h * 2 // 3)),
                        .25, math.pi - .25, max(1, round(camera.zoom)))
        for index in range(3):
            spot_x = cx + (index - 1) * max(2, r // 2)
            pygame.draw.circle(surface, shell,
                               (spot_x, cy + (index % 2) * max(1, r // 5)),
                               max(1, round(r * .10)))
        bar_w = max(12, round(r * 2.0))
        bar_h = max(2, round(2 * camera.zoom))
        bx, by = cx - bar_w // 2, cy + r + max(2, round(3 * camera.zoom))
        pygame.draw.rect(surface, (18, 16, 18),
                         (bx - 1, by - 1, bar_w + 2, bar_h + 2))
        draw_progress_bar(surface, bx, by, bar_w, bar_h,
                          self.hatch_fraction, Colors.UI_HIGHLIGHT)

    def render_health_bar(self, surface: pygame.Surface, camera):
        if not self.alive or self.health >= self.max_health:
            return
        sx, sy = camera.world_to_screen(self.x, self.y)
        r = max(4, round(self.body_radius * camera.zoom))
        width = max(12, round(r * 2.2))
        height = max(2, round(3 * camera.zoom))
        x, y = round(sx) - width // 2, round(sy - r * 1.6 - 5 * camera.zoom)
        pygame.draw.rect(surface, (18, 16, 18), (x - 1, y - 1, width + 2, height + 2))
        fraction = max(0.0, self.health / self.max_health)
        draw_progress_bar(surface, x, y, width, height, fraction,
                          Colors.UI_HEALTH_GREEN if fraction > .3 else Colors.UI_HEALTH_RED)

    def to_dict(self) -> dict:
        return {
            "id": self.entity_id, "tx": self.tx, "ty": self.ty,
            "species": self.species, "colony_id": self.colony_id,
            "hatch_elapsed": round(self.hatch_elapsed, 3),
            "hatch_duration": round(self.hatch_duration, 3),
            "health": round(self.health, 2), "max_health": self.max_health,
            "orphaned": self.orphaned,
            "orphan_elapsed": round(self.orphan_elapsed, 3),
        }


class ParasiteManager:
    """Owns mycelids, colony development, targets and slow land recovery."""

    def __init__(self, grid, pollution_system):
        self.grid = grid
        self.pollution = pollution_system
        self.biters: list[Parasite] = []  # legacy public collection name
        self.nests: list[ParasiteColony] = []  # legacy public collection name
        self.structures: list[ParasiteColonyStructure] = []
        self.larvae: list[ParasiteLarva] = []
        self._destroyed_colony_ids: set[str] = set()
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

    def add_colony(self, colony: ParasiteColony,
                   spawn_initial_defenders: bool = False) -> bool:
        """Register a runtime-created colony and its appropriate supports."""
        if colony in self.nests or not colony.alive:
            return False
        self.nests.append(colony)
        colony.activate(self.grid)
        self._ensure_colony_supports(colony)
        if spawn_initial_defenders:
            for _ in range(colony.starting_defenders):
                self.biters.append(colony.spawn_parasite())
        return True

    def create_colonies_from_data(self, colonies_data: list,
                                  spawn_initial_defenders: bool = True) -> None:
        known = {colony.colony_id for colony in self.nests}
        for data in colonies_data or []:
            if not isinstance(data, dict):
                continue
            colony = ParasiteColony(data.get("tx", 0), data.get("ty", 0), data)
            if colony.colony_id in known:
                continue
            known.add(colony.colony_id)
            self.nests.append(colony)
            colony.activate(self.grid)
            self._ensure_colony_supports(colony)
            if spawn_initial_defenders and colony.alive:
                # Initial world guards already exist as mobile defenders.
                # Every later birth comes through a visible brood sac as a larva.
                spawn_timer = colony.spawn_timer
                for _ in range(colony.starting_defenders):
                    self.biters.append(colony.spawn_parasite())
                colony.spawn_timer = spawn_timer

    def _find_support_site(self, colony: ParasiteColony, kind: str):
        """Find a stable clear cell outside even a fully grown core footprint."""
        forbidden_core = {
            (colony.tx + dx, colony.ty + dy)
            for dx, dy in colony._STRUCTURE_OFFSETS[4]
        }
        start_radius = 3 if kind == "brood_sac" else 4
        kind_seed = 0xB00D if kind == "brood_sac" else 0x5A1E
        for radius in range(start_radius, start_radius + 5):
            offsets = []
            for dy in range(-radius, radius + 1):
                for dx in range(-radius, radius + 1):
                    if max(abs(dx), abs(dy)) == radius:
                        offsets.append((dx, dy))
            if not offsets:
                continue
            shift = (colony.seed ^ kind_seed) % len(offsets)
            offsets = offsets[shift:] + offsets[:shift]
            for dx, dy in offsets:
                tx, ty = colony.tx + dx, colony.ty + dy
                if (tx, ty) in forbidden_core or not self.grid.is_valid_tile(tx, ty):
                    continue
                tile = self.grid.get_tile(tx, ty)
                if (tile is None or tile.is_water or tile.building is not None or
                        self.grid.get_parasite_structure_at(tx, ty) is not None):
                    continue
                return tx, ty
        return None

    def _ensure_colony_supports(self, colony: ParasiteColony) -> None:
        if not colony.alive:
            return
        required = ["brood_sac"]
        if colony.level >= 2:
            required.append("spore_spire")
        for kind in required:
            if kind in colony.support_kinds:
                continue
            site = self._find_support_site(colony, kind)
            if site is None:
                continue
            structure = ParasiteColonyStructure(
                site[0], site[1], kind, colony.colony_id
            )
            if structure.activate(self.grid):
                self.structures.append(structure)
                colony.support_kinds.add(kind)

    def create_nests_from_data(self, nests_data: list) -> None:
        """Compatibility name used by existing generated worlds/saves."""
        self.create_colonies_from_data(nests_data)

    def get_colony_at(self, tx: int, ty: int):
        return self.grid.get_parasite_structure_at(tx, ty)

    def sync_colonies_from_data(self, colonies_data: list) -> None:
        """Apply host colony state without recreating every entity each tick."""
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
            else:
                level = max(1, min(4, safe_int(
                    data.get('level', colony.level), colony.level)))
                colony._set_level(level, self.grid)
                colony.growth = safe_float(
                    data.get('growth', colony.growth), colony.growth)
                colony.age = safe_float(
                    data.get('age', colony.age), colony.age)
                colony.health = max(0.0, min(colony.max_health,
                                             safe_float(
                                                 data.get('health',
                                                          colony.health),
                                                 colony.health)))
                colony.alive = bool(data.get('alive', colony.alive)) and colony.health > 0
                if 'support_kinds' in data:
                    colony.support_kinds = {
                        str(kind) for kind in data.get('support_kinds', [])
                        if kind in _STRUCTURE_STATS
                    }
                raw_territory = data.get('territory', [])
                remote_territory = {
                    (safe_int(cell[0], 0), safe_int(cell[1], 0))
                    for cell in (raw_territory
                                 if isinstance(raw_territory, (list, tuple))
                                 else [])
                    if isinstance(cell, (tuple, list)) and len(cell) == 2
                    and not isinstance(cell[0], bool)
                    and not isinstance(cell[1], bool)
                    and isinstance(cell[0], (int, float, str))
                    and isinstance(cell[1], (int, float, str))
                }
                if remote_territory:
                    colony.territory = remote_territory
                    baseline = .58 + colony.level * .10
                    for tx, ty in remote_territory:
                        if self.grid.get_biomass_at(tx, ty) <= .001:
                            self.grid.set_biomass(tx, ty, baseline)
            self._ensure_colony_supports(colony)

    def sync_parasites_from_data(self, parasites_data: list) -> None:
        """Reconcile stable host entity IDs while keeping local target refs."""
        records = [item for item in (parasites_data or []) if isinstance(item, dict)]
        existing = {parasite.entity_id: parasite for parasite in self.biters}
        synced = []
        for index, data in enumerate(records):
            entity_id = str(data.get('id', f'remote-parasite-{index}'))
            species = data.get('species', data.get('type', 'sporeling'))
            species = _LEGACY_SPECIES.get(species, species)
            parasite = existing.get(entity_id)
            if parasite is None or parasite.species != species:
                parasite = Parasite(
                    safe_float(data.get('x', 0.0), 0.0),
                    safe_float(data.get('y', 0.0), 0.0), species=species,
                    colony_id=data.get('colony_id'), entity_id=entity_id,
                )
            parasite.x = safe_float(data.get('x', parasite.x), parasite.x)
            parasite.y = safe_float(data.get('y', parasite.y), parasite.y)
            parasite.health = max(0.0, min(
                parasite.max_health,
                safe_float(data.get('hp', data.get('health', parasite.health)),
                           parasite.health)
            ))
            parasite.alive = bool(data.get('alive', True)) and parasite.health > 0.0
            parasite.colony_id = data.get('colony_id', parasite.colony_id)
            incoming_orphaned = bool(data.get('orphaned', parasite.orphaned))
            incoming_elapsed = max(0.0, safe_float(
                data.get('orphan_elapsed', parasite.orphan_elapsed),
                parasite.orphan_elapsed
            ))
            if incoming_orphaned:
                if not parasite.orphaned:
                    parasite.mark_orphaned(incoming_elapsed)
                    parasite.target = None
                    parasite.target_x = parasite.target_y = 0.0
                else:
                    parasite._ensure_follow_offset()
                parasite.orphaned = True
                parasite.orphan_elapsed = incoming_elapsed
                parasite.no_attack = incoming_elapsed >= _ORPHAN_TRANSITION_SECONDS
            else:
                parasite.orphaned = False
                parasite.orphan_elapsed = 0.0
                parasite.no_attack = False
                parasite.orphan_following = False
                parasite._follow_offset_x = 0.0
                parasite._follow_offset_y = 0.0
            parasite._update_orphan_status(0.0)
            synced.append(parasite)
        self.biters = synced

    def sync_structures_from_data(self, structures_data: list) -> None:
        records = [item for item in (structures_data or []) if isinstance(item, dict)]
        incoming_ids = {str(item.get('id', '')) for item in records}
        for structure in self.structures:
            if structure.entity_id not in incoming_ids:
                self.grid.unregister_parasite_structure(structure)
        existing = {structure.entity_id: structure for structure in self.structures
                    if structure.entity_id in incoming_ids}
        synced = []
        for data in records:
            entity_id = str(data.get('id', ''))
            kind = data.get('kind', 'brood_sac')
            structure = existing.get(entity_id)
            if structure is None or structure.kind != kind:
                structure = ParasiteColonyStructure(
                    data.get('tx', 0), data.get('ty', 0), kind,
                    data.get('colony_id', ''), data,
                )
                structure.activate(self.grid)
            else:
                incoming_max = max(1.0, safe_float(
                    data.get('max_health', structure.max_health),
                    structure.max_health
                ))
                incoming_health = max(0.0, min(
                    incoming_max,
                    safe_float(data.get('health', structure.health),
                               structure.health)
                ))
                if incoming_max < structure.max_health:
                    health_fraction = incoming_health / incoming_max
                    structure.health = structure.max_health * health_fraction
                else:
                    structure.max_health = incoming_max
                    structure.health = incoming_health
                structure.spawn_timer = max(0.0, safe_float(
                    data.get('spawn_timer', structure.spawn_timer),
                    structure.spawn_timer
                ))
                structure.alive = structure.health > 0.0
            synced.append(structure)
        for structure in self.structures:
            if structure not in synced:
                self.grid.unregister_parasite_structure(structure)
        self.structures = synced

    def sync_larvae_from_data(self, larvae_data: list) -> None:
        records = [item for item in (larvae_data or []) if isinstance(item, dict)]
        incoming_ids = {str(item.get('id', '')) for item in records}
        for larva in self.larvae:
            if larva.entity_id not in incoming_ids:
                self.grid.unregister_parasite_structure(larva)
        existing = {larva.entity_id: larva for larva in self.larvae
                    if larva.entity_id in incoming_ids}
        synced = []
        for index, data in enumerate(records):
            entity_id = str(data.get('id', f'remote-larva-{index}'))
            species = data.get('species', 'sporeling')
            larva = existing.get(entity_id)
            if larva is None or larva.species != species:
                larva = ParasiteLarva(
                    data.get('tx', 0), data.get('ty', 0), species,
                    data.get('colony_id'), data,
                )
                self.grid.register_parasite_structure(larva)
            else:
                larva.health = max(0.0, min(
                    larva.max_health,
                    safe_float(data.get('health', larva.health), larva.health)
                ))
                larva.hatch_elapsed = max(0.0, min(
                    larva.hatch_duration,
                    safe_float(data.get('hatch_elapsed', larva.hatch_elapsed),
                               larva.hatch_elapsed),
                ))
                larva.orphaned = bool(data.get('orphaned', larva.orphaned))
                larva.orphan_elapsed = max(0.0, safe_float(
                    data.get('orphan_elapsed', larva.orphan_elapsed),
                    larva.orphan_elapsed
                ))
                larva.alive = larva.health > 0.0
            synced.append(larva)
        for larva in self.larvae:
            if larva not in synced:
                self.grid.unregister_parasite_structure(larva)
        self.larvae = synced

    def sync_dynamic_entities_from_data(self, data: dict) -> None:
        """Apply the mobile, support-building and larva portion of a snapshot."""
        if not isinstance(data, dict):
            return
        self._destroyed_colony_ids.update(
            str(value) for value in data.get('destroyed_colonies', [])
        )
        if 'parasites' in data:
            self.sync_parasites_from_data(data.get('parasites', []))
        elif isinstance(data.get('biters'), list):
            self.sync_parasites_from_data(data.get('biters', []))
        if 'structures' in data:
            self.sync_structures_from_data(data.get('structures', []))
        if 'larvae' in data:
            self.sync_larvae_from_data(data.get('larvae', []))

    def activate_siege(self, target_building):
        self.siege_mode = True
        self.siege_target = target_building
        self.siege_spawn_multiplier = 5.0

    def deactivate_siege(self):
        self.siege_mode = False
        self.siege_target = None
        self.siege_spawn_multiplier = 1.0

    def update(self, dt: float, player=None):
        dt = max(0.0, float(dt))
        self._ai_timer += dt
        self._spawn_timer += dt

        spired_colonies = {
            structure.colony_id for structure in self.structures
            if structure.alive and structure.kind == "spore_spire"
        }
        dead_parasites = []
        for parasite in self.biters:
            if parasite.colony_id in self._destroyed_colony_ids and not parasite.orphaned:
                parasite.mark_orphaned()
            if parasite.orphaned:
                parasite.colony_speed_multiplier = 1.0
                parasite.colony_damage_multiplier = 1.0
            elif parasite.colony_id in spired_colonies:
                parasite.colony_speed_multiplier = _SPIRE_SPEED_BONUS
                parasite.colony_damage_multiplier = _SPIRE_DAMAGE_BONUS
            else:
                parasite.colony_speed_multiplier = 1.0
                parasite.colony_damage_multiplier = 1.0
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
            self._ensure_colony_supports(colony)
        for colony in dead_colonies:
            self.destroy_colony(colony)

        dead_structures = []
        for structure in self.structures:
            structure.update(dt)
            if not structure.alive:
                dead_structures.append(structure)
        for structure in dead_structures:
            self.grid.unregister_parasite_structure(structure)
            self.structures.remove(structure)

        dead_larvae = []
        ready_larvae = []
        for larva in self.larvae:
            if larva.colony_id in self._destroyed_colony_ids and not larva.orphaned:
                larva.orphaned = True
                larva.orphan_elapsed = 0.0
            larva.update(dt)
            if not larva.alive:
                dead_larvae.append(larva)
            elif larva.ready_to_hatch:
                ready_larvae.append(larva)
        for larva in dead_larvae:
            self.grid.unregister_parasite_structure(larva)
            if larva in self.larvae:
                self.larvae.remove(larva)
        for larva in ready_larvae:
            self._hatch_larva(larva)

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
        mobile = sum(1 for parasite in self.biters
                     if parasite.alive and parasite.colony_id == colony_id)
        incubating = sum(1 for larva in self.larvae
                         if larva.alive and larva.colony_id == colony_id)
        return mobile + incubating

    def _find_larva_site(self, brood: ParasiteColonyStructure):
        # Eggs appear in the immediately adjacent ring around their own brood
        # sac. If every neighbouring cell is blocked, wait rather than placing
        # the larva somewhere visually disconnected from its producer.
        candidates = []
        radius = 1
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                if max(abs(dx), abs(dy)) == radius:
                    candidates.append((dx, dy))
        random.shuffle(candidates)
        for dx, dy in candidates:
            tx, ty = brood.tx + dx, brood.ty + dy
            if not self.grid.is_valid_tile(tx, ty):
                continue
            tile = self.grid.get_tile(tx, ty)
            if (tile is None or tile.is_water or tile.building is not None or
                    self.grid.get_parasite_structure_at(tx, ty) is not None):
                continue
            return tx, ty
        return None

    def _hatch_larva(self, larva: ParasiteLarva) -> None:
        if larva not in self.larvae or not larva.alive:
            return
        self.grid.unregister_parasite_structure(larva)
        self.larvae.remove(larva)
        parasite = Parasite(
            larva.x, larva.y, species=larva.species,
            colony_id=larva.colony_id,
        )
        if larva.orphaned or larva.colony_id in self._destroyed_colony_ids:
            parasite.mark_orphaned(larva.orphan_elapsed)
            parasite._update_orphan_status(0.0)
        self.biters.append(parasite)

    def _do_spawning(self):
        population_total = sum(1 for parasite in self.biters if parasite.alive)
        population_total += sum(1 for larva in self.larvae if larva.alive)
        if population_total >= self.max_biters:
            return
        colonies = {colony.colony_id: colony for colony in self.nests if colony.alive}
        for brood in self.structures:
            if (not brood.alive or brood.kind != "brood_sac" or
                    population_total >= self.max_biters):
                continue
            colony = colonies.get(brood.colony_id)
            if colony is None:
                continue
            population = self._population_for(colony.colony_id)
            if population >= PARASITE_MAX_PER_COLONY:
                continue
            cooldown = _BROOD_SPAWN_INTERVAL[colony.level]
            if self.siege_mode:
                brood.spawn_timer = max(brood.spawn_timer, cooldown)
                count = max(1, int(2 * self.siege_spawn_multiplier))
            else:
                count = 1
            if brood.spawn_timer < cooldown:
                continue

            spawned = 0
            for _ in range(count):
                if (population >= PARASITE_MAX_PER_COLONY or
                        population_total >= self.max_biters):
                    break
                site = self._find_larva_site(brood)
                if site is None:
                    break
                larva = ParasiteLarva(
                    site[0], site[1], colony.choose_species(), colony.colony_id,
                )
                if not self.grid.register_parasite_structure(larva):
                    break
                self.larvae.append(larva)
                population += 1
                population_total += 1
                spawned += 1
            if spawned:
                brood.spawn_timer = 0.0

    def _update_ai_targets(self, player=None):
        if self.peaceful:
            # The peaceful-mode cheat still suppresses all hostile behaviour.
            for parasite in self.biters:
                parasite.target = None
                parasite.target_x = parasite.target_y = 0.0
            return

        # Only a colony's own orphaned units react to its core being lost.
        # During the five-second transition they keep their existing intent;
        # once disarmed, each follows a stable, spaced slot around an engineer
        # rather than dogpiling the exact same coordinate.
        for parasite in self.biters:
            if not parasite.orphaned:
                continue
            if (parasite.no_attack and player is not None and
                    getattr(player, "alive", False)):
                if (not parasite.orphan_following or
                        parasite.target is not player):
                    parasite._clear_path()
                parasite.orphan_following = True
                parasite.target = player
                parasite.target_x, parasite.target_y = player.x, player.y
            elif parasite.no_attack:
                parasite.orphan_following = False
                parasite.target = None
                parasite.target_x = parasite.target_y = 0.0
                parasite._clear_path()

        if self.siege_mode and self.siege_target and self.siege_target.alive:
            target_x, target_y = self.siege_target.get_center_world()
            for parasite in self.biters:
                if parasite.orphaned:
                    continue
                if parasite.target is None or not getattr(parasite.target, "alive", True):
                    parasite.target = self.siege_target
                    parasite.target_x, parasite.target_y = target_x, target_y
            return

        active_parasites = [parasite for parasite in self.biters if not parasite.orphaned]

        # Colonies actively defend their cores when the engineer gets close,
        # even on a clean map where the pollution-driven attack system is idle.
        if player is not None and getattr(player, "alive", False):
            for parasite in active_parasites:
                if parasite.target is player:
                    parasite.target = None
            alert_radius_sq = (TILE_SIZE * 12) ** 2
            for colony in self.nests:
                if not colony.alive or distance_sq(
                        player.x, player.y, colony.x, colony.y) > alert_radius_sq:
                    continue
                for parasite in active_parasites:
                    if parasite.alive and parasite.colony_id == colony.colony_id:
                        parasite.target = player
                        parasite.target_x, parasite.target_y = player.x, player.y

        most_polluted = self.grid.get_most_polluted_chunk()
        if most_polluted is None:
            target_building = None
        else:
            target_building = None
            best_pollution = -1.0
            for building in most_polluted.buildings:
                pollution_rate = getattr(building, "pollution_rate", 0)
                if (getattr(building, "alive", False) and
                        pollution_rate > best_pollution):
                    best_pollution = pollution_rate
                    target_building = building

        if target_building is None:
            # Residual pollution can outlive its source. Don't make every
            # idle colony converge on an arbitrary chunk-center waypoint.
            for parasite in active_parasites:
                if parasite.target is None:
                    parasite.target_x = parasite.target_y = 0.0
                    parasite._clear_path()
            return

        for parasite in active_parasites:
            if parasite.target is not None and getattr(parasite.target, "alive", False):
                continue
            parasite.target = target_building
            parasite.target_x, parasite.target_y = target_building.get_center_world()

    def destroy_colony(self, colony: ParasiteColony) -> bool:
        """Remove the core, orphan its defenders and start territory recovery."""
        if colony not in self.nests:
            return False
        colony.alive = False
        self._destroyed_colony_ids.add(colony.colony_id)
        self.grid.unregister_parasite_structure(colony)
        cells = sorted(
            (cell for cell in colony.territory
             if self.grid.get_biomass_at(*cell) > 0.001),
            key=lambda cell: math.hypot(cell[0] - colony.tx, cell[1] - colony.ty),
            reverse=True,
        )
        if cells:
            originals = {
                f"{tx},{ty}": self.grid.get_biomass_at(tx, ty)
                for tx, ty in cells
            }
            self._reclaiming.append({
                "pending": cells,
                "cursor": 0,
                "active": {},
                "originals": originals,
                "elapsed": 0.0,
                "timer": 0.0,
                "schedule_version": 1,
            })
        self.nests.remove(colony)

        # Core loss shuts down its support buildings immediately. Existing
        # larvae remain vulnerable and can hatch as already-orphaned units.
        for structure in self.structures[:]:
            if structure.colony_id == colony.colony_id:
                structure.alive = False
                self.grid.unregister_parasite_structure(structure)
                self.structures.remove(structure)
        for parasite in self.biters:
            if parasite.colony_id == colony.colony_id:
                parasite.mark_orphaned()
        for larva in self.larvae:
            if larva.colony_id == colony.colony_id:
                larva.orphaned = True
                larva.orphan_elapsed = 0.0
        return True

    def destroy_parasite_structure(self, target) -> bool:
        """Remove a brood sac, amplifier spire, or egg without a refund."""
        if isinstance(target, ParasiteColony):
            return self.destroy_colony(target)
        if isinstance(target, ParasiteLarva):
            if target not in self.larvae:
                return False
            target.alive = False
            target.health = 0.0
            self.grid.unregister_parasite_structure(target)
            self.larvae.remove(target)
            return True
        if isinstance(target, ParasiteColonyStructure):
            if target not in self.structures:
                return False
            target.alive = False
            target.health = 0.0
            self.grid.unregister_parasite_structure(target)
            self.structures.remove(target)
            return True
        return False

    def _update_reclamation(self, dt: float):
        if not self._reclaiming:
            return
        dt = max(0.0, float(dt))
        finished = []
        interval = max(0.01, float(COLONY_BIOMASS_RECLAIM_INTERVAL))
        duration = max(interval, float(COLONY_BIOMASS_RECLAIM_FADE_SECONDS))

        for record in self._reclaiming:
            pending = record.get("pending", [])
            if not pending:
                finished.append(record)
                continue

            originals = record.setdefault("originals", {})
            if len(originals) < len(pending):
                for tx, ty in pending:
                    key = f"{tx},{ty}"
                    if key not in originals:
                        originals[key] = self.grid.get_biomass_at(tx, ty)

            # Spend the 36-second recovery window on one cell at a time. Large
            # territories naturally advance to the next cell more often; small
            # ones linger longer per cell, but every patch finishes together.
            cell_duration = duration / len(pending)
            step_interval = min(interval, cell_duration)
            elapsed_before = max(0.0, float(record.get("elapsed", 0.0)))
            record["timer"] = max(0.0, float(record.get("timer", 0.0))) + dt
            if (record["timer"] + 1e-9 < step_interval and
                    elapsed_before + record["timer"] + 1e-9 < duration):
                continue
            step_dt = record["timer"]
            record["timer"] = 0.0
            elapsed = min(duration, elapsed_before + step_dt)
            position = elapsed / duration * len(pending)
            completed = min(len(pending), math.floor(position + 1e-9))
            cursor = max(0, min(len(pending), int(record.get("cursor", 0))))
            completed = max(cursor, completed)
            if completed >= len(pending):
                # Snap the final float-accumulated frame to the exact endpoint
                # so the task is removed at 36 seconds rather than one tick late.
                completed = len(pending)
                elapsed = duration
                position = float(len(pending))

            # Clear cells whose individual fade window has elapsed, then fade
            # only the current cell. Neighboring cells remain pink until their
            # own turn rather than all fading in parallel.
            for index in range(cursor, completed):
                tx, ty = pending[index]
                self.grid.set_biomass(tx, ty, 0.0)
            record["cursor"] = completed
            record["elapsed"] = elapsed
            active = record.setdefault("active", {})
            active.clear()

            if completed < len(pending) and elapsed < duration:
                fraction = max(0.0, min(1.0, position - completed))
                tx, ty = pending[completed]
                key = f"{tx},{ty}"
                new_amount = float(originals.get(key, 0.0)) * (1.0 - fraction)
                self.grid.set_biomass(tx, ty, new_amount)
                active[key] = new_amount
            else:
                for tx, ty in pending[completed:]:
                    self.grid.set_biomass(tx, ty, 0.0)
                if elapsed >= duration:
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
        enemies.extend(structure for structure in self.structures if structure.alive)
        enemies.extend(larva for larva in self.larvae if larva.alive)
        return enemies

    def render(self, surface, camera):
        for colony in self.nests:
            colony.render(surface, camera)
        for structure in self.structures:
            structure.render(surface, camera)
        for larva in self.larvae:
            larva.render(surface, camera)
        rendered = 0
        for parasite in self.biters:
            if rendered >= self.max_biters_rendered:
                break
            if parasite.alive and camera.is_visible(parasite.x, parasite.y, margin=50):
                parasite.render(surface, camera)
                rendered += 1
        # Keep every health overlay above the complete unit/structure pass.
        for colony in self.nests:
            colony.render_health_bar(surface, camera)
        for structure in self.structures:
            structure.render_health_bar(surface, camera)
        for larva in self.larvae:
            larva.render_health_bar(surface, camera)
        for parasite in self.biters:
            if parasite.alive:
                parasite.render_health_bar(surface, camera)

    @staticmethod
    def _serialize_reclaim(record: dict) -> dict:
        return {
            "schedule_version": 1,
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
            "parasites": [parasite.to_dict() for parasite in self.biters
                          if parasite.alive],
            "structures": [structure.to_dict() for structure in self.structures
                           if structure.alive],
            "larvae": [larva.to_dict() for larva in self.larvae if larva.alive],
            "destroyed_colonies": sorted(self._destroyed_colony_ids),
            "siege": self.siege_mode,
            "reclaiming": [self._serialize_reclaim(record)
                            for record in self._reclaiming],
        }

    def load_from_dict(self, data: dict):
        self.grid.clear_parasite_structures()
        self.nests.clear()
        self.biters.clear()
        self.structures.clear()
        self.larvae.clear()
        self._destroyed_colony_ids.clear()
        self._reclaiming.clear()
        data = data if isinstance(data, dict) else {}
        self._destroyed_colony_ids.update(
            str(value) for value in data.get("destroyed_colonies", [])
        )
        colonies = data.get("colonies", data.get("nests", []))
        has_entity_snapshot = isinstance(data.get("parasites"), list)
        self.create_colonies_from_data(
            colonies, spawn_initial_defenders=not has_entity_snapshot
        )
        if has_entity_snapshot:
            self.sync_parasites_from_data(data.get("parasites", []))
        if isinstance(data.get("structures"), list):
            self.sync_structures_from_data(data.get("structures", []))
        if isinstance(data.get("larvae"), list):
            self.sync_larvae_from_data(data.get("larvae", []))
        # Siege needs a live RocketSilo reference; Game._update_rocket_silo()
        # re-activates siege with target & spawn multiplier once the silo is ready.
        self.siege_mode = False
        self.siege_target = None
        self.siege_spawn_multiplier = 1.0
        for raw in data.get("reclaiming", []) if isinstance(data, dict) else []:
            if not isinstance(raw, dict):
                continue
            raw_pending = raw.get("pending", [])
            pending = [
                (safe_int(cell[0], 0), safe_int(cell[1], 0))
                for cell in (raw_pending
                             if isinstance(raw_pending, (list, tuple)) else [])
                if isinstance(cell, (list, tuple)) and len(cell) == 2
                and not isinstance(cell[0], bool)
                and not isinstance(cell[1], bool)
                and isinstance(cell[0], (int, float, str))
                and isinstance(cell[1], (int, float, str))
            ]
            raw_active = raw.get("active", {})
            raw_active = raw_active if isinstance(raw_active, dict) else {}
            raw_originals = raw.get("originals", {})
            raw_originals = raw_originals if isinstance(raw_originals, dict) else {}
            schedule_version = safe_int(raw.get("schedule_version", 0), 0)

            if schedule_version < 1:
                # Older saves faded every active cell in parallel. Restart only
                # the still-pink cells on the new sequential 36-second schedule.
                for key in raw_active:
                    if not isinstance(key, str):
                        continue
                    try:
                        tx_text, ty_text = key.split(",", 1)
                        cell = (int(tx_text), int(ty_text))
                    except ValueError:
                        continue
                    if cell not in pending:
                        pending.append(cell)
                pending = [cell for cell in pending
                           if self.grid.get_biomass_at(*cell) > 0.001]
                originals = {
                    f"{tx},{ty}": self.grid.get_biomass_at(tx, ty)
                    for tx, ty in pending
                }
                active = {}
                cursor = elapsed = timer = 0.0
            else:
                originals = {
                    str(key): max(0.0, safe_float(amount, 0.0))
                    for key, amount in raw_originals.items()
                    if isinstance(key, str)
                }
                for tx, ty in pending:
                    originals.setdefault(
                        f"{tx},{ty}", self.grid.get_biomass_at(tx, ty)
                    )
                active = {
                    str(key): max(0.0, safe_float(amount, 0.0))
                    for key, amount in raw_active.items()
                    if isinstance(key, str)
                }
                cursor = max(0, min(len(pending),
                                    safe_int(raw.get("cursor", 0), 0)))
                elapsed = max(0.0, safe_float(raw.get("elapsed", 0.0), 0.0))
                timer = max(0.0, safe_float(raw.get("timer", 0.0), 0.0))

            if pending:
                self._reclaiming.append({
                    "pending": pending,
                    "cursor": int(cursor),
                    "active": active,
                    "originals": originals,
                    "elapsed": elapsed,
                    "timer": timer,
                    "schedule_version": 1,
                })


# Historical imports continue to work while all visible terminology uses the
# distinct "мицелиды / колонии" design.
Biter = Parasite
BiterNest = ParasiteColony
BiterManager = ParasiteManager
