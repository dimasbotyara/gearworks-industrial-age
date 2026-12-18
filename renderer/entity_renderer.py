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

    def render_players(self, surface: pygame.Surface, camera):
        """Отрисовка всех игроков (локальный + удалённые)."""
        # Локальный игрок
        if self.game.player:
            self.game.player.render(surface, camera)

        # Удалённые игроки (мультиплеер)
        if hasattr(self.game, 'network_client') and self.game.network_client:
            self.game.network_client.render_remote_players(surface, camera)

    def render_biters(self, surface: pygame.Surface, camera) -> int:
        """
        Отрисовка мицелидов с оптимизациями:
        - Culling: не рисуем за экраном
        - Лимит: не больше max_biters_rendered
        - LOD: далёкие мицелиды рисуются упрощённо
        - Сортировка: ближайшие к камере рисуются в приоритете
        """
        if not self.game.biters:
            return 0

        biters = self.game.biters.biters
        nests = self.game.biters.nests

        # Рисуем органические колонии
        for nest in nests:
            if not nest.alive:
                continue
            if camera.is_visible(nest.x, nest.y, margin=50):
                nest.render(surface, camera)

        # Сортируем мицелидов по расстоянию до центра камеры (ближние — приоритет)
        cam_x, cam_y = camera.x, camera.y
        visible_biters = []

        for biter in biters:
            if not biter.alive:
                continue
            # Быстрый culling
            sx, sy = camera.world_to_screen(biter.x, biter.y)
            if (-50 <= sx <= surface.get_width() + 50 and
                    -50 <= sy <= surface.get_height() + 50):
                d_sq = distance_sq(cam_x, cam_y, biter.x, biter.y)
                visible_biters.append((d_sq, biter))

        # Сортируем по расстоянию и ограничиваем
        visible_biters.sort(key=lambda x: x[0])
        rendered = 0

        for d_sq, biter in visible_biters:
            if rendered >= self.max_biters_rendered:
                break

            # LOD по расстоянию
            screen_radius = max(1, int(biter.body_radius * camera.zoom))

            if screen_radius < 2:
                # Самый далёкий LOD: одна точка
                sx, sy = camera.world_to_screen(biter.x, biter.y)
                pygame.draw.circle(surface, biter.color,
                                   (int(sx), int(sy)), 1)
            elif screen_radius < 5:
                # Средний LOD: кружок без деталей
                sx, sy = camera.world_to_screen(biter.x, biter.y)
                pygame.draw.circle(surface, biter.color,
                                   (int(sx), int(sy)), screen_radius)
                # Красные глаза
                pygame.draw.circle(surface, (220, 40, 30),
                                   (int(sx) + screen_radius // 3,
                                    int(sy) - screen_radius // 3), 1)
            else:
                # Полный рендер
                biter.render(surface, camera)

            rendered += 1

        return rendered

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