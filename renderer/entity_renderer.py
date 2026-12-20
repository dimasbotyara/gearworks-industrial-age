"""
renderer/entity_renderer.py — Отрисовка сущностей: игроки, мицелиды.
Оптимизация: culling, лимит рендера, LOD для мицелидов.
"""
import pygame
from config import Colors, TILE_SIZE
from utils import distance_sq


class EntityRenderer:
    """
    Централизованная отрисовка сущностей с оптимизациями.
    """

    def __init__(self, game):
        self.game = game
        self.max_biters_rendered = game.settings.get('max_biters_rendered', 200)
        self._visible_biters = []

    def render_players(self, surface: pygame.Surface, camera):
        """Отрисовка всех игроков (локальный + удалённые)."""
        # Локальный игрок
        if self.game.player:
            self.game.player.render(surface, camera)

        # Удалённые игроки (мультиплеер)
        if hasattr(self.game, 'network_client') and self.game.network_client:
            self.game.network_client.render_remote_players(surface, camera)

        # The host is also a multiplayer peer. Render the same remote-player
        # representation from server-authoritative client states.
        server = getattr(self.game, 'network_server', None)
        if server:
            server.render_remote_players(surface, camera)

    def render_biters(self, surface: pygame.Surface, camera) -> int:
        """Draw colonies, their living support/egg structures, then mycelids."""
        self._visible_biters = []
        manager = self.game.biters
        if not manager:
            return 0

        for colony in manager.nests:
            if colony.alive and camera.is_visible(colony.x, colony.y, margin=60):
                colony.render(surface, camera)
        for structure in manager.structures:
            if structure.alive and camera.is_visible(structure.x, structure.y, margin=40):
                structure.render(surface, camera)
        for larva in manager.larvae:
            if larva.alive and camera.is_visible(larva.x, larva.y, margin=35):
                larva.render(surface, camera)

        cam_x, cam_y = camera.x, camera.y
        visible_biters = []
        for biter in manager.biters:
            if not biter.alive:
                continue
            sx, sy = camera.world_to_screen(biter.x, biter.y)
            if (-50 <= sx <= surface.get_width() + 50 and
                    -50 <= sy <= surface.get_height() + 50):
                visible_biters.append((distance_sq(cam_x, cam_y, biter.x, biter.y), biter))

        visible_biters.sort(key=lambda item: item[0])
        self._visible_biters = [biter for _, biter in
                                visible_biters[:self.max_biters_rendered]]
        rendered = 0
        for biter in self._visible_biters:
            screen_radius = max(1, int(biter.body_radius * camera.zoom))
            if screen_radius < 2:
                sx, sy = camera.world_to_screen(biter.x, biter.y)
                pygame.draw.circle(surface, biter.color, (round(sx), round(sy)), 1)
            elif screen_radius < 5:
                sx, sy = camera.world_to_screen(biter.x, biter.y)
                pygame.draw.circle(surface, biter.color,
                                   (round(sx), round(sy)), screen_radius)
                eye = tuple(min(255, channel + 50) for channel in biter.color)
                pygame.draw.circle(surface, eye,
                                   (round(sx + screen_radius * .35),
                                    round(sy - screen_radius * .30)), 1)
            else:
                biter.render(surface, camera)
            rendered += 1
        return rendered

    def render_health_bars(self, surface: pygame.Surface, camera):
        """Render HP bars last so overlapping sprites can never cover them."""
        manager = self.game.biters
        if not manager:
            return
        for colony in manager.nests:
            if colony.alive and camera.is_visible(colony.x, colony.y, margin=70):
                colony.render_health_bar(surface, camera)
        for structure in manager.structures:
            if structure.alive and camera.is_visible(structure.x, structure.y, margin=45):
                structure.render_health_bar(surface, camera)
        for larva in manager.larvae:
            if larva.alive and camera.is_visible(larva.x, larva.y, margin=35):
                larva.render_health_bar(surface, camera)
        for biter in self._visible_biters:
            if biter.alive:
                biter.render_health_bar(surface, camera)

    def render_damage_numbers(self, surface, camera, damage_events: list):
        """
        Отрисовка всплывающих чисел урона (опционально).
        damage_events: [(x, y, damage, timer), ...]
        """
        from utils import create_font, draw_text
        font = create_font(12, bold=True)

        for event in damage_events:
            x, y, damage, timer = event
            if timer > 1.0:
                continue

            sx, sy = camera.world_to_screen(x, y - timer * 30)
            alpha = int(255 * (1.0 - timer))

            text = f"-{int(damage)}"
            color = Colors.RED_WARN if damage > 20 else Colors.YELLOW_WARN

            text_surf = font.render(text, True, color)
            text_surf.set_alpha(alpha)
            surface.blit(text_surf, (int(sx) - text_surf.get_width() // 2,
                                      int(sy)))