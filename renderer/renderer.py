"""
renderer/renderer.py — Главный рендерер.
Координирует порядок отрисовки всех слоёв мира, управляет
оптимизациями (culling, LOD, батчинг).
"""
import pygame
from core.translations import t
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
    7. Мицелиды и колонии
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
        self._glint_surf = None
        self._glint_rect = None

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

        # 3.5 Stacks dropped from the inventory or by Z key.
        if getattr(self.game, 'dropped_items', None):
            self.game.dropped_items.render(surface, camera)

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

        # 7. Мицелиды и колонии
        if self.game.biters:
            drawn = self.entity_renderer.render_biters(surface, camera)
            self.stats['entities_drawn'] += drawn

        # 8. Игроки
        self.entity_renderer.render_players(surface, camera)

        # 9. Снаряды и эффекты
        if self.game.combat:
            self.game.combat.render(surface, camera)

        # 10. Частицы. Даже в low quality очищаем пул, чтобы выключенный
        # режим не накапливал старые вспышки и не показывал их позже.
        if not low_q:
            self._update_and_render_particles(surface, camera)
        else:
            self.particles.clear()
            if self.game.combat:
                self.game.combat.impact_events.clear()

        # 11. Превью строительства (ghost)
        self._render_build_ghost(surface, camera)

        # Health UI is a dedicated topmost world pass. Bodies, players, and
        # effects can overlap a swarm but never hide its damage indicators.
        if self.game.biters:
            self.entity_renderer.render_health_bars(surface, camera)

        # 12. Tooltip для деревянной таблички при наведении мыши
        self._render_sign_tooltip(surface)

    def _render_sign_tooltip(self, surface):
        if self.game.grid is None or not getattr(self.game, 'input', None):
            return
        state = getattr(self.game, 'state', 'playing')
        if state != 'playing':
            return
        if ((getattr(self.game, '_building_ui', None) and self.game._building_ui.visible) or
                (getattr(self.game, '_sign_ui', None) and self.game._sign_ui.visible) or
                (getattr(self.game, '_console', None) and self.game._console.visible)):
            return
        tx, ty = self.game.input.mouse_tile
        building = self.game.grid.get_building_at(tx, ty)
        if building is None or getattr(building, 'item_type', None) != 'sign':
            return
        if not getattr(building, 'text', ''):
            return
        from ui.sign_ui import render_sign_tooltip
        from utils import create_font
        font = getattr(self, '_sign_tooltip_font', None)
        if font is None:
            font = create_font(13)
            self._sign_tooltip_font = font
        render_sign_tooltip(surface, font, building, self.game.input.mouse_screen)

    def _render_tiles(self, surface, camera):
        """Отрисовка тайлов через чанковую систему + анимированные блики воды."""
        if self.game.grid is None:
            return

        self.game.grid.render(surface, camera)

        # Анимация воды — лёгкий оверлей бликов поверх кэша чанка.
        # Раньше здесь каждый кадр перебирались ВСЕ видимые тайлы
        # (на макс. отдалении — десятки тысяч) и дёргался tile.color,
        # который всё равно не попадал на экран без перестройки чанка.
        self._render_water_glints(surface, camera)

        min_tx, min_ty, max_tx, max_ty = camera.get_visible_tile_range()
        self.stats['tiles_drawn'] = (max_tx - min_tx) * (max_ty - min_ty)

    def _render_water_glints(self, surface, camera):
        """Движущиеся блики на воде: дешёвые штрихи, фаза от координат+времени."""
        import math as _math
        from config import TileType as _TT
        low_q = self.game.settings.get('low_quality_mode', False)
        # На макс. отдалении блики нечитаемы — пропускаем совсем
        if camera.zoom < 0.45 or low_q:
            return
        t = pygame.time.get_ticks() / 1000.0
        # Один и тот же буфер на все кадры: раньше каждый кадр выделялась и
        # блиттилась полноэкранная SRCALPHA-поверхность, даже без воды в кадре.
        if (self._glint_surf is None or
                self._glint_surf.get_size() != surface.get_size()):
            self._glint_surf = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
            self._glint_rect = None
        glints = self._glint_surf
        # Чистим и блитим не весь экран, а только прошлую/новую область бликов.
        if self._glint_rect is not None:
            glints.fill((0, 0, 0, 0), self._glint_rect)
            self._glint_rect = None
        drawn = False
        drawn_rect = None
        min_tx, min_ty, max_tx, max_ty = camera.get_visible_tile_range()
        # Ограничиваем работу: не больше ~400 тайлов за кадр
        span_x = max_tx - min_tx
        span_y = max_ty - min_ty
        step = 1
        if span_x * span_y > 400:
            step = 2
        # Привязываем прореживание к мировому нулю, а не к краю экрана.
        # Раньше при каждом сдвиге камеры min_tx/min_ty менялись и при
        # step=2 выбирался другой набор «рыбок»/бликов: стоим — стабильно,
        # идём — рисунок воды перескакивает.
        start_tx = min_tx + ((-min_tx) % step)
        start_ty = min_ty + ((-min_ty) % step)
        for ty in range(start_ty, max_ty, step):
            for tx in range(start_tx, max_tx, step):
                tile = self.game.grid.get_tile(tx, ty)
                if tile is None or tile.tile_type != _TT.WATER:
                    continue
                # Фаза волны: бегущая волна по диагонали + локальный сдвиг
                phase = _math.sin(t * 1.6 + tx * 0.45 + ty * 0.3)
                if phase < 0.55:
                    continue
                sx, sy = camera.world_to_screen(
                    tx * TILE_SIZE + TILE_SIZE / 2,
                    ty * TILE_SIZE + TILE_SIZE / 2)
                if not (0 <= sx <= surface.get_width() and
                        0 <= sy <= surface.get_height()):
                    continue
                w = max(3, int(TILE_SIZE * camera.zoom * 0.35))
                alpha = int(40 + 60 * (phase - 0.55) / 0.45)
                glint_h = max(2, int(w * 0.5))
                glint_rect = pygame.Rect(int(sx) - w, int(sy) - int(w * 0.25),
                                         w * 2, glint_h)
                pygame.draw.ellipse(glints, (190, 225, 235, alpha),
                                    glint_rect)
                drawn_rect = glint_rect if drawn_rect is None else \
                    drawn_rect.union(glint_rect)
                drawn = True
        if drawn:
            self._glint_rect = drawn_rect
            surface.blit(glints, drawn_rect.topleft, drawn_rect)

    def _update_and_render_particles(self, surface, camera):
        """Обновление и рендер частиц."""
        dt = 0.016  # Приблизительный dt

        # Эффекты попаданий приходят из логики боя, чтобы рендерер
        # не создавал частицы напрямую внутри collision-кода.
        if self.game.combat and self.game.combat.impact_events:
            for x, y in self.game.combat.impact_events[:32]:
                self.particles.emit_impact(x, y, count=5)
            self.game.combat.impact_events.clear()

        # Дым от работающих зданий. Перебираем только активные чанки, а не
        # все здания мира: на большой базе сотни зданий вне экрана не должны
        # стоить ничего.
        if self._heavy_frame_counter % 10 == 0:
            grid = self.game.grid
            for chunk in grid.active_chunks:
                for building in chunk.buildings:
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
        # На игроке/транспорте строить нельзя — подсвечиваем красным
        blocker = getattr(self.game, 'building_body_blocker', None)
        if can and blocker is not None:
            blocker_key = blocker(tx, ty, item_type, rotation)
            if blocker_key:
                can = False
                reason = t(blocker_key)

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