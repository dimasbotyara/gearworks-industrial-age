"""
renderer/renderer.py — Главный рендерер.
Координирует порядок отрисовки всех слоёв мира, управляет
оптимизациями (culling, LOD, батчинг).
"""
import pygame
from config import Colors, TILE_SIZE, CHUNK_SIZE
from renderer.building_renderer import BuildingRenderer
from renderer.entity_renderer import EntityRenderer
from renderer.effects import ParticleSystem


class WorldRenderer:
    """
    Главный рендерер мира. Рисует всё в правильном порядке:
    1. Тайлы (земля, ресурсы, вода)
    2. Здания (нижний слой: конвейеры, трубы, рельсы)
    3. Деревья
    4. Здания (верхний слой: стены, турели, фабрики)
    5. Провода ЛЭП
    6. Транспорт
    7. Кусаки
    8. Игроки (локальный + удалённые)
    9. Снаряды и эффекты
    10. Частицы
    """

    def __init__(self, game):
        self.game = game

        # Субрендереры
        self.building_renderer = BuildingRenderer(game)
        self.entity_renderer = EntityRenderer(game)
        self.particles = ParticleSystem(max_particles=300)
        self.particles.density = game.settings.get('particle_density', 1.0)

        # Статистика рендера
        self.stats = {
            'tiles_drawn': 0,
            'buildings_drawn': 0,
            'entities_drawn': 0,
            'particles_drawn': 0,
        }

        # Оптимизация: пропускаем кадры для тяжёлых слоёв
        self._heavy_frame_counter = 0

    def render(self, surface: pygame.Surface, camera):
        """Полная отрисовка мира."""
        self.stats = {k: 0 for k in self.stats}
        self._heavy_frame_counter += 1

        low_q = self.game.settings.get('low_quality_mode', False)

        # 1. Тайлы (чанки с кэшированными поверхностями)
        self._render_tiles(surface, camera)

        # 2. Нижние здания (конвейеры, трубы, рельсы — плоские)
        self.building_renderer.render_lower_layer(surface, camera)

        # 3. Деревья
        if self.game.tree_manager:
            self.game.tree_manager.render(surface, camera)

        # 4. Верхние здания (стены, фабрики, турели — объёмные)
        drawn = self.building_renderer.render_upper_layer(surface, camera)
        self.stats['buildings_drawn'] = drawn

        # 5. Провода ЛЭП
        if self.game.power_grid:
            show_areas = self.game.settings.get('show_power_areas', False)
            self.game.power_grid.render(surface, camera, show_areas)

        # 6. Транспорт
        if self.game.vehicles:
            self.game.vehicles.render(surface, camera)

        # 7. Кусаки
        if self.game.biters:
            drawn = self.entity_renderer.render_biters(surface, camera)
            self.stats['entities_drawn'] += drawn

        # 8. Игроки
        self.entity_renderer.render_players(surface, camera)

        # 9. Снаряды и эффекты
        if self.game.combat:
            self.game.combat.render(surface, camera)

        # 10. Частицы
        if not low_q:
            self._update_and_render_particles(surface, camera)

        # 11. Превью строительства (ghost)
        self._render_build_ghost(surface, camera)

    def _render_tiles(self, surface, camera):
        """Отрисовка тайлов через чанковую систему."""
        if self.game.grid is None:
            return

        self.game.grid.render(surface, camera)

        # Обновляем анимацию воды для видимых тайлов
        min_tx, min_ty, max_tx, max_ty = camera.get_visible_tile_range()
        count = 0
        # Обновляем только каждый 3й тайл для производительности
        step = 3 if self.game.settings.get('low_quality_mode', False) else 1

        for ty in range(min_ty, max_ty, step):
            for tx in range(min_tx, max_tx, step):
                tile = self.game.grid.get_tile(tx, ty)
                if tile and tile.tile_type == 1:  # WATER
                    tile.update(0.016)  # ~60fps dt
                    count += 1

        self.stats['tiles_drawn'] = (max_tx - min_tx) * (max_ty - min_ty)

    def _update_and_render_particles(self, surface, camera):
        """Обновление и рендер частиц."""
        dt = 0.016  # Приблизительный dt

        # Дым от работающих зданий
        if self._heavy_frame_counter % 10 == 0:
            for building in self.game.grid.all_buildings:
                if (building.is_working and
                        building.pollution_rate > 2 and
                        camera.is_rect_visible(*building.get_pixel_rect())):
                    cx, cy = building.get_center_world()
                    self.particles.emit_smoke(cx, cy - 10, count=1)

        self.particles.update(dt)
        self.particles.render(surface, camera)
        self.stats['particles_drawn'] = sum(
            1 for p in self.particles.particles if p.alive
        )

    def _render_build_ghost(self, surface, camera):
        """Превью строительства с подробной визуализацией."""
        inp = self.game.input
        if not inp.build_item:
            return

        tx = inp.build_ghost_tx
        ty = inp.build_ghost_ty
        item_type = inp.build_item
        rotation = inp.build_rotation

        can, reason = self.game.grid.can_place_building(
            tx, ty, item_type, rotation
        )
        # Дистанция строительства (PLAYER_BUILD_RANGE тайлов от игрока)
        if can and self.game.player and not self.game._in_build_range(
                tx, ty, item_type, rotation):
            can = False
            reason = "Слишком далеко (макс. 7 клеток)"

        self.building_renderer.render_ghost(
            surface, camera, item_type, tx, ty, rotation, can, reason
        )

    def get_stats_text(self) -> list:
        """Статистика для дебаг-оверлея."""
        return [
            f"Tiles: {self.stats['tiles_drawn']}",
            f"Buildings: {self.stats['buildings_drawn']}",
            f"Entities: {self.stats['entities_drawn']}",
            f"Particles: {self.stats['particles_drawn']}",
        ]