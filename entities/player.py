"""
entities/player.py — Класс игрока: движение, инвентарь, здоровье,
оружие, броня, ручная добыча с прогрессбаром и всплывающим текстом.
"""
import math
import pygame
from config import (
    Colors, TILE_SIZE, PLAYER_SPEED, PLAYER_HEALTH,
    PLAYER_INVENTORY_SIZE, PLAYER_MINING_SPEED, PLAYER_MINING_RANGE,
    ItemType, Direction, STARTING_ITEMS, TileType
)
from entities.inventory import Inventory
from utils import normalize, clamp, world_to_tile, distance


class FloatingText:
    """Всплывающий текст (+ресурс) над головой."""
    __slots__ = ('text', 'x', 'y', 'timer', 'duration', 'color', 'alive')

    def __init__(self, text: str, x: float, y: float,
                 color=(220, 215, 200), duration=1.5):
        self.text = text
        self.x = x
        self.y = y
        self.timer = 0.0
        self.duration = duration
        self.color = color
        self.alive = True

    def update(self, dt):
        self.timer += dt
        self.y -= 40 * dt  # Плывёт вверх
        if self.timer >= self.duration:
            self.alive = False

    def render(self, surface, camera, font):
        if not self.alive:
            return
        sx, sy = camera.world_to_screen(self.x, self.y)
        alpha = max(0, int(255 * (1.0 - self.timer / self.duration)))
        text_surf = font.render(self.text, True, self.color)
        text_surf.set_alpha(alpha)
        rect = text_surf.get_rect(center=(int(sx), int(sy)))
        surface.blit(text_surf, rect)


class Player:
    """Игрок."""

    def __init__(self, x: float, y: float, nickname: str = "Engineer"):
        # Позиция
        self.x = x
        self.y = y
        self.vx = 0.0
        self.vy = 0.0
        self.speed = PLAYER_SPEED

        # Здоровье
        self.health = PLAYER_HEALTH
        self.max_health = PLAYER_HEALTH
        self.alive = True

        # Инвентарь
        self.inventory = Inventory(PLAYER_INVENTORY_SIZE)

        # Экипировка
        self.weapon = None
        self.armor = None
        self.weapon_slot = 0
        self.ammo_type = ItemType.AMMO_NORMAL

        # Ник
        self.nickname = nickname

        # Транспорт
        self.in_vehicle = None

        # Направление взгляда
        self.angle = 0.0

        # Ручная добыча
        self.mining_target = None
        self.mining_progress = 0.0
        self.mining_total = 0.0
        self.mining_speed = PLAYER_MINING_SPEED
        self.mining_range = PLAYER_MINING_RANGE

        # Постройка
        self.selected_building = None
        self.build_rotation = Direction.NORTH

        # Стрельба
        self.shoot_cooldown = 0.0
        self.shoot_timer = 0.0

        # Размер для коллизий
        self.radius = 10

        # Неуязвимость
        self.invincible_timer = 0.0
        self.invincible_duration = 0.5

        # Всплывающие тексты
        self.floating_texts = []
        self._float_font = None

        # ============================================
        # АНИМАЦИЯ (НОВОЕ — только в Player, не в FloatingText!)
        # ============================================
        self._leg_anim = 0.0      # Таймер анимации ног
        self._body_bob = 0.0      # Покачивание тела
        self._is_moving = False   # Движется ли игрок

        # Дать стартовые предметы
        self._give_starting_items()

    def _give_starting_items(self):
        for item_type, count in STARTING_ITEMS.items():
            self.inventory.add_item(item_type, count)
        if self.inventory.has_item(ItemType.PISTOL):
            self.weapon = ItemType.PISTOL
            self.inventory.remove_item(ItemType.PISTOL, 1)

    def update(self, dt: float, keys_pressed: dict, mouse_world_pos: tuple,
               grid=None):
        if not self.alive:
            return

        if self.in_vehicle:
            self.x = self.in_vehicle.x
            self.y = self.in_vehicle.y
            return

        # Направление к мыши
        if mouse_world_pos:
            dx = mouse_world_pos[0] - self.x
            dy = mouse_world_pos[1] - self.y
            if dx != 0 or dy != 0:
                self.angle = math.atan2(dy, dx)

        # Движение WASD
        move_x = 0.0
        move_y = 0.0
        if keys_pressed.get('up'):
            move_y -= 1
        if keys_pressed.get('down'):
            move_y += 1
        if keys_pressed.get('left'):
            move_x -= 1
        if keys_pressed.get('right'):
            move_x += 1

        if move_x != 0 or move_y != 0:
            nx, ny = normalize(move_x, move_y)
            new_x = self.x + nx * self.speed * dt
            new_y = self.y + ny * self.speed * dt

            if grid:
                new_x, new_y = self._check_collision(new_x, new_y, grid)

            self.x = new_x
            self.y = new_y

            # Анимация ходьбы
            self._is_moving = True
            self._leg_anim += dt * 8
            self._body_bob = math.sin(self._leg_anim) * 2
        else:
            # Стоим — плавно останавливаем анимацию
            self._is_moving = False
            self._leg_anim = 0.0
            self._body_bob = 0.0

        # Таймеры
        if self.shoot_timer > 0:
            self.shoot_timer -= dt
        if self.invincible_timer > 0:
            self.invincible_timer -= dt

        # Ручная добыча
        self._update_mining(dt, grid)

        # Всплывающие тексты
        for ft in self.floating_texts[:]:
            ft.update(dt)
            if not ft.alive:
                self.floating_texts.remove(ft)

    def _check_collision(self, new_x: float, new_y: float, grid) -> tuple:
        """Коллизия с тайлами И деревьями."""
        r = self.radius

        can_x = True
        tx1 = int((new_x - r) // TILE_SIZE)
        tx2 = int((new_x + r) // TILE_SIZE)
        ty1 = int((self.y - r) // TILE_SIZE)
        ty2 = int((self.y + r) // TILE_SIZE)
        for ty in range(ty1, ty2 + 1):
            for tx in range(tx1, tx2 + 1):
                if not grid.is_passable(tx, ty):
                    can_x = False
                    break
            if not can_x:
                break

        can_y = True
        tx1 = int((self.x - r) // TILE_SIZE)
        tx2 = int((self.x + r) // TILE_SIZE)
        ty1 = int((new_y - r) // TILE_SIZE)
        ty2 = int((new_y + r) // TILE_SIZE)
        for ty in range(ty1, ty2 + 1):
            for tx in range(tx1, tx2 + 1):
                if not grid.is_passable(tx, ty):
                    can_y = False
                    break
            if not can_y:
                break

        result_x = new_x if can_x else self.x
        result_y = new_y if can_y else self.y

        if hasattr(grid, 'all_trees'):
            from utils import distance_sq
            for tree in grid.all_trees:
                if not tree.alive:
                    continue
                tree_collision_r = max(4, tree.radius * 0.4)
                min_dist = r + tree_collision_r
                min_dist_sq = min_dist * min_dist

                d_sq = distance_sq(result_x, result_y, tree.wx, tree.wy)
                if d_sq < min_dist_sq and d_sq > 0:
                    d = math.sqrt(d_sq)
                    overlap = min_dist - d
                    push_x = (result_x - tree.wx) / d * overlap
                    push_y = (result_y - tree.wy) / d * overlap
                    result_x += push_x
                    result_y += push_y

        return result_x, result_y

    def _update_mining(self, dt: float, grid):
        """Обновление ручной добычи."""
        if self.mining_target is None:
            self.mining_progress = 0.0
            self.mining_total = 0.0
            return

        if hasattr(self.mining_target, 'wx'):
            target_x = self.mining_target.wx
            target_y = self.mining_target.wy
        elif hasattr(self.mining_target, 'tx'):
            target_x = self.mining_target.tx * TILE_SIZE + TILE_SIZE // 2
            target_y = self.mining_target.ty * TILE_SIZE + TILE_SIZE // 2
        else:
            self.mining_target = None
            return

        dist = distance(self.x, self.y, target_x, target_y)
        max_range = self.mining_range * TILE_SIZE
        if dist > max_range:
            self.mining_target = None
            self.mining_progress = 0.0
            return

        if self.mining_total <= 0:
            self.mining_total = self._get_mining_duration()
            self.mining_progress = 0.0

        self.mining_progress += dt

        if self.mining_progress >= self.mining_total:
            self._complete_mining(target_x, target_y)

    def _get_mining_duration(self) -> float:
        target = self.mining_target
        if target is None:
            return 1.0
        if hasattr(target, 'chop'):
            return max(0.5, target.health / 20.0)
        elif hasattr(target, 'tile_type'):
            return 2.0
        return 1.0

    def _complete_mining(self, target_x, target_y):
        """Завершение добычи."""
        import random
        target = self.mining_target
        if target is None:
            return

        item_type = None
        amount = 0

        if hasattr(target, 'chop'):
            target.health = 0
            target.alive = False
            item_type = ItemType.WOOD
            amount = random.randint(1, max(1, target.radius // 5))
        elif hasattr(target, 'tile_type'):
            tile = target
            item_map = {
                TileType.COAL: ItemType.COAL,
                TileType.IRON: ItemType.IRON_ORE,
                TileType.COPPER: ItemType.COPPER_ORE,
            }
            item_type = item_map.get(tile.tile_type)
            if item_type:
                amount = random.randint(1, 3)
                amount = min(amount, tile.resource_amount)
                tile.deplete(amount)
                if tile.resource_amount <= 0:
                    self.mining_target = None

        if item_type and amount > 0:
            self.inventory.add_item(item_type, amount)
            from entities.items import get_item_name
            name = get_item_name(item_type)
            color = self._get_resource_color(item_type)
            self.add_floating_text(
                f"+{amount} {name}",
                target_x, target_y - 20,
                color
            )

        self.mining_progress = 0.0
        self.mining_total = 0.0

        if hasattr(target, 'alive') and not target.alive:
            self.mining_target = None
        elif hasattr(target, 'resource_amount') and target.resource_amount <= 0:
            self.mining_target = None

    def _get_resource_color(self, item_type: str) -> tuple:
        colors = {
            ItemType.WOOD: (139, 105, 60),
            ItemType.COAL: (180, 180, 190),
            ItemType.IRON_ORE: (200, 195, 190),
            ItemType.COPPER_ORE: (220, 150, 70),
            ItemType.STONE: (170, 170, 165),
        }
        return colors.get(item_type, (220, 215, 200))

    def add_floating_text(self, text: str, x: float, y: float,
                          color=(220, 215, 200)):
        """Добавить всплывающий текст."""
        ft = FloatingText(text, x, y, color, duration=1.8)
        self.floating_texts.append(ft)
        if len(self.floating_texts) > 10:
            self.floating_texts.pop(0)

    def start_mining(self, target):
        if target is self.mining_target:
            return
        self.mining_target = target
        self.mining_progress = 0.0
        self.mining_total = 0.0

    def stop_mining(self):
        self.mining_target = None
        self.mining_progress = 0.0
        self.mining_total = 0.0

    def take_damage(self, amount: float, source=None):
        if self.invincible_timer > 0:
            return
        armor_reduction = 0.0
        if self.armor == ItemType.ARMOR_LIGHT:
            armor_reduction = 0.3
        elif self.armor == ItemType.ARMOR_HEAVY:
            armor_reduction = 0.6
        actual_damage = max(1, amount * (1.0 - armor_reduction))
        self.health -= actual_damage
        self.invincible_timer = self.invincible_duration
        if self.health <= 0:
            self.health = 0
            self.alive = False

    def heal(self, amount: float):
        self.health = min(self.max_health, self.health + amount)

    def respawn(self, x: float, y: float):
        self.x = x
        self.y = y
        self.health = self.max_health
        self.alive = True

    def can_shoot(self) -> bool:
        if self.weapon is None:
            return False
        if self.shoot_timer > 0:
            return False
        if self.weapon == ItemType.PISTOL:
            return self.inventory.has_item(ItemType.AMMO_NORMAL)
        elif self.weapon == ItemType.RIFLE:
            return self.inventory.has_item(ItemType.AMMO_NORMAL)
        return False

    def shoot(self) -> dict:
        if not self.can_shoot():
            return None
        if self.weapon == ItemType.PISTOL:
            damage = 8
            speed = 600
            cooldown = 0.4
            ammo = ItemType.AMMO_NORMAL
        elif self.weapon == ItemType.RIFLE:
            damage = 6
            speed = 800
            cooldown = 0.15
            ammo = ItemType.AMMO_NORMAL
        else:
            return None
        self.inventory.remove_item(ammo, 1)
        self.shoot_timer = cooldown
        return {
            'x': self.x,
            'y': self.y,
            'angle': self.angle,
            'damage': damage,
            'speed': speed,
            'owner': 'player',
        }

    def equip_weapon(self, slot: int):
        weapons = [ItemType.PISTOL, ItemType.RIFLE]
        if 0 <= slot < len(weapons):
            weapon_type = weapons[slot]
            if self.weapon == weapon_type:
                return
            if self.weapon:
                self.inventory.add_item(self.weapon, 1)
            if self.inventory.has_item(weapon_type):
                self.inventory.remove_item(weapon_type, 1)
                self.weapon = weapon_type
            elif self.weapon:
                self.inventory.remove_item(self.weapon, 1)

    def select_building(self, item_type: str):
        self.selected_building = item_type

    def rotate_building(self):
        self.build_rotation = Direction.rotate_cw(self.build_rotation)

    def enter_vehicle(self, vehicle):
        self.in_vehicle = vehicle
        vehicle.driver = self

    def exit_vehicle(self):
        if self.in_vehicle:
            self.in_vehicle.driver = None
            self.x = self.in_vehicle.x + 40
            self.y = self.in_vehicle.y
            self.in_vehicle = None

    def get_tile_pos(self) -> tuple:
        return world_to_tile(self.x, self.y)

    def render(self, surface: pygame.Surface, camera):
        if not self.alive:
            return
        if self.in_vehicle:
            return

        sx, sy = camera.world_to_screen(self.x, self.y)
        isx = int(sx)
        isy = int(sy + self._body_bob)
        r = max(4, int(self.radius * camera.zoom))

        if self.invincible_timer > 0:
            if int(self.invincible_timer * 10) % 2 == 0:
                return

        # 1. Тень
        shadow_surf = pygame.Surface((r * 3, r), pygame.SRCALPHA)
        pygame.draw.ellipse(shadow_surf, (0, 0, 0, 50), (0, 0, r * 3, r))
        surface.blit(shadow_surf, (isx - r + r // 2, isy + r // 2))

        # 2. Ноги (под телом)
        self._render_legs_topdown(surface, isx, isy, r, camera)

        # 3. Тело + шляпа (тело рисуется внутри метода, ДО шляпы)
        self._render_hat_topdown(surface, isx, isy, r, camera)

        # 4. Оружие (поверх всего)
        if self.weapon:
            self._render_weapon_topdown(surface, isx, isy, r, camera)

        # 5. Полоска здоровья
        if self.health < self.max_health:
            bar_w = r * 3
            bar_h = max(2, int(4 * camera.zoom))
            bar_x = isx - bar_w // 2
            bar_y = isy - r - bar_h - int(6 * camera.zoom)
            pygame.draw.rect(surface, (20, 20, 20),
                             (bar_x - 1, bar_y - 1, bar_w + 2, bar_h + 2))
            from utils import draw_progress_bar
            draw_progress_bar(surface, bar_x, bar_y, bar_w, bar_h,
                              self.health / self.max_health,
                              Colors.UI_HEALTH_GREEN)

        # 6. Ник
        if camera.zoom > 0.5:
            from utils import create_font, draw_text
            font = create_font(max(9, int(11 * camera.zoom)), bold=True)
            draw_text(surface, self.nickname,
                      isx + 1, isy - r - 20,
                      font, (0, 0, 0), anchor="center")
            draw_text(surface, self.nickname,
                      isx, isy - r - 21,
                      font, Colors.UI_TEXT, anchor="center")

        # 7. Прогрессбар добычи
        if self.mining_target is not None and self.mining_total > 0:
            bar_w = r * 4
            bar_h = max(3, int(5 * camera.zoom))
            bar_x = isx - bar_w // 2
            bar_y = isy + r + int(8 * camera.zoom)
            frac = clamp(self.mining_progress / self.mining_total, 0, 1)
            pygame.draw.rect(surface, (20, 20, 20),
                             (bar_x - 1, bar_y - 1, bar_w + 2, bar_h + 2))
            from utils import draw_progress_bar
            draw_progress_bar(surface, bar_x, bar_y, bar_w, bar_h,
                              frac, Colors.ORANGE_GLOW)
            if camera.zoom > 0.5:
                from utils import create_font, draw_text
                pct_font = create_font(max(8, int(9 * camera.zoom)))
                draw_text(surface, f"{int(frac * 100)}%",
                          isx, bar_y + bar_h + 2,
                          pct_font, Colors.UI_TEXT_DIM, anchor="midtop")

        # 8. Всплывающие тексты
        if self._float_font is None:
            from utils import create_font
            self._float_font = create_font(14, bold=True)
        for ft in self.floating_texts:
            ft.render(surface, camera, self._float_font)

    def _render_legs_topdown(self, surface, isx, isy, r, camera):
        """
        Ноги — два кружка, торчат из-под шляпы.

        Вид сверху:
             ( шляпа )
            o         o   <- ноги по бокам

        При ходьбе кружки двигаются вперёд/назад
        вдоль направления взгляда.
        """
        leg_r = max(2, int(r * 0.32))
        leg_color = (40, 100, 55)
        leg_outline = (20, 60, 30)

        # Перпендикуляр к направлению взгляда = стороны
        perp_x = -math.sin(self.angle)
        perp_y = math.cos(self.angle)
        fwd_x = math.cos(self.angle)
        fwd_y = math.sin(self.angle)

        # Расстояние ног от центра в стороны
        side_dist = int(r * 0.55)

        # Анимация: ноги двигаются вперёд/назад при ходьбе
        if self._is_moving:
            # Левая нога вперёд = правая назад и наоборот
            swing = math.sin(self._leg_anim) * int(r * 0.4)
        else:
            swing = 0.0

        for side, phase in ((-1, 1), (1, -1)):
            # Боковое смещение
            bx = int(perp_x * side_dist * side)
            by = int(perp_y * side_dist * side)

            # Анимационное смещение вдоль направления
            ax = int(fwd_x * swing * phase)
            ay = int(fwd_y * swing * phase)

            lx = isx + bx + ax
            ly = isy + by + ay

            # Тень ноги
            pygame.draw.circle(surface, (0, 0, 0, 40), (lx + 1, ly + 1), leg_r)

            # Нога
            pygame.draw.circle(surface, leg_color, (lx, ly), leg_r)
            pygame.draw.circle(surface, leg_outline, (lx, ly), leg_r, 1)

            # Ботинок (чуть темнее, маленький круг)
            boot_r = max(1, int(leg_r * 0.5))
            boot_x = lx + int(fwd_x * leg_r * 0.3 * phase)
            boot_y = ly + int(fwd_y * leg_r * 0.3 * phase)
            pygame.draw.circle(surface, (25, 60, 30), (boot_x, boot_y), boot_r)

    def _render_hat_topdown(self, surface, isx, isy, r, camera):
        """
        Шляпа — вытянутый эллипс, поворачивается к курсору.
        Тело рисуется ДО шляпы (видно по краям).
        """
        # ============================================
        # ПУЗО (тело)
        # ============================================
        body_color_top = Colors.DARK_GREEN_LIGHT
        body_color_bot = Colors.DARK_GREEN
        outline_color = (20, 50, 25)

        if self.armor == ItemType.ARMOR_HEAVY:
            body_color_top = Colors.STEEL_LIGHT
            body_color_bot = Colors.STEEL_DARK
            outline_color = Colors.STEEL_DARK
        elif self.armor == ItemType.ARMOR_LIGHT:
            body_color_top = (100, 140, 110)
            body_color_bot = Colors.DARK_GREEN
            outline_color = (20, 60, 30)

        pygame.draw.circle(surface, outline_color, (isx, isy), r + 1)
        from renderer.primitives import draw_gradient_circle
        draw_gradient_circle(surface, (isx, isy), r,
                             body_color_top, body_color_bot)

        if r > 5:
            pygame.draw.circle(surface,
                               tuple(min(255, c + 45) for c in body_color_top),
                               (isx - r // 3, isy - r // 3),
                               max(2, r // 3))

        # ============================================
        # ШЛЯПА — вытянутый эллипс, повёрнутый к курсору
        # ============================================
        # Размеры эллипса (длинная ось вдоль взгляда)
        brim_long = int(r * 0.88)  # Длинная полуось (вперёд-назад)
        brim_short = int(r * 0.78)  # Короткая полуось (в стороны)

        crown_long = int(r * 0.55)
        crown_short = int(r * 0.45)

        # Создаём поверхность для шляпы (рисуем без поворота, потом вращаем)
        hat_size = (brim_long + 4) * 2
        hat_surf = pygame.Surface((hat_size, hat_size), pygame.SRCALPHA)
        cx, cy = hat_size // 2, hat_size // 2

        # ---- Тень полей ----
        shadow_rect = (cx - brim_long + 2, cy - brim_short + 2,
                       brim_long * 2, brim_short * 2)
        pygame.draw.ellipse(hat_surf, (0, 0, 0, 50), shadow_rect)

        # ---- Поля (внешний эллипс) ----
        brim_color = (85, 52, 18)
        brim_shadow = (55, 32, 8)
        brim_highlight = (115, 75, 28)

        brim_rect = (cx - brim_long, cy - brim_short,
                     brim_long * 2, brim_short * 2)
        pygame.draw.ellipse(hat_surf, brim_color, brim_rect)
        pygame.draw.ellipse(hat_surf, brim_shadow, brim_rect,
                            max(1, int(2 * camera.zoom)))

        # Блик на полях (эллипс поменьше, сверху-слева)
        if brim_long > 6:
            hl_w = int(brim_long * 0.6)
            hl_h = int(brim_short * 0.5)
            hl_rect = (cx - brim_long + int(brim_long * 0.15),
                       cy - brim_short + int(brim_short * 0.15),
                       hl_w, hl_h)
            hl_surf = pygame.Surface((hl_w, hl_h), pygame.SRCALPHA)
            pygame.draw.ellipse(hl_surf, (*brim_highlight, 80), (0, 0, hl_w, hl_h))
            hat_surf.blit(hl_surf, (hl_rect[0], hl_rect[1]))

        # ---- Лента (кольцевой эллипс между полями и тульей) ----
        band_long = int((brim_long + crown_long) / 2)
        band_short = int((brim_short + crown_short) / 2)
        band_width = max(1, int((brim_short - crown_short) * 0.4))

        if self.armor == ItemType.ARMOR_HEAVY:
            band_color = Colors.STEEL_LIGHT
        elif self.armor == ItemType.ARMOR_LIGHT:
            band_color = (80, 160, 80)
        else:
            band_color = Colors.YELLOW_WARN

        band_rect = (cx - band_long, cy - band_short,
                     band_long * 2, band_short * 2)
        pygame.draw.ellipse(hat_surf, band_color, band_rect, band_width)

        # ---- Тулья (внутренний эллипс, тёмный) ----
        crown_color = (50, 28, 6)
        crown_top = (68, 40, 12)

        crown_rect = (cx - crown_long, cy - crown_short,
                      crown_long * 2, crown_short * 2)
        pygame.draw.ellipse(hat_surf, crown_color, crown_rect)

        # Блик на тулье
        if crown_long > 4:
            chl_w = int(crown_long * 0.7)
            chl_h = int(crown_short * 0.6)
            chl_surf = pygame.Surface((chl_w, chl_h), pygame.SRCALPHA)
            pygame.draw.ellipse(chl_surf, (*crown_top, 120), (0, 0, chl_w, chl_h))
            hat_surf.blit(chl_surf, (cx - crown_long + int(crown_long * 0.1),
                                     cy - crown_short + int(crown_short * 0.1)))

        # ---- Складки/вмятина на тулье (декор) ----
        if crown_long > 5:
            dent_w = int(crown_long * 0.5)
            dent_h = max(1, int(crown_short * 0.15))
            dent_rect = (cx - dent_w // 2, cy - dent_h // 2, dent_w, dent_h)
            pygame.draw.ellipse(hat_surf, (40, 22, 4, 100), dent_rect)

        # ---- Пряжка/значок (спереди, по длинной оси) ----
        if brim_long > 8:
            badge_x = cx + int(brim_long * 0.7)
            badge_y = cy
            badge_r = max(2, int(band_width * 1.2))
            # Фон пряжки
            pygame.draw.circle(hat_surf, (180, 150, 30), (badge_x, badge_y), badge_r)
            pygame.draw.circle(hat_surf, Colors.YELLOW_WARN, (badge_x, badge_y),
                               max(1, badge_r - 1))
            # Блик
            pygame.draw.circle(hat_surf, (255, 240, 120),
                               (badge_x - 1, badge_y - 1), max(1, badge_r // 2))

        # ---- Загнутый край (передний) ----
        if brim_long > 8:
            edge_start = (cx + int(brim_long * 0.85), cy - int(brim_short * 0.3))
            edge_end = (cx + int(brim_long * 0.85), cy + int(brim_short * 0.3))
            pygame.draw.line(hat_surf, (100, 65, 25),
                             edge_start, edge_end, max(1, int(2 * camera.zoom)))

        # ============================================
        # ПОВОРОТ — вращаем всю шляпу к курсору
        # ============================================
        angle_deg = -math.degrees(self.angle)  # pygame вращает против часовой
        rotated_hat = pygame.transform.rotate(hat_surf, angle_deg)
        rot_rect = rotated_hat.get_rect(center=(isx, isy))
        surface.blit(rotated_hat, rot_rect)

    def _render_weapon_topdown(self, surface, isx, isy, r, camera):
        """Оружие — торчит из-под полей шляпы в сторону курсора."""
        weapon_start = int(r * 0.6)  # Начало у края тульи
        weapon_end = int(r * 1.6)  # Конец за полями

        start_x = int(isx + math.cos(self.angle) * weapon_start)
        start_y = int(isy + math.sin(self.angle) * weapon_start)
        end_x = int(isx + math.cos(self.angle) * weapon_end)
        end_y = int(isy + math.sin(self.angle) * weapon_end)

        if self.weapon == ItemType.RIFLE:
            # Длинный ствол
            weapon_w = max(2, int(3 * camera.zoom))
            pygame.draw.line(surface, Colors.STEEL_DARK,
                             (start_x, start_y), (end_x, end_y),
                             weapon_w + 1)
            pygame.draw.line(surface, Colors.STEEL,
                             (start_x, start_y), (end_x, end_y),
                             weapon_w)
            # Приклад (перпендикулярная полоска)
            stock_x = start_x - int(math.cos(self.angle) * int(r * 0.3))
            stock_y = start_y - int(math.sin(self.angle) * int(r * 0.3))
            perp_x = -math.sin(self.angle)
            perp_y = math.cos(self.angle)
            stock_w = max(3, int(r * 0.4))
            pygame.draw.line(surface, Colors.RUST,
                             (int(stock_x + perp_x * stock_w),
                              int(stock_y + perp_y * stock_w)),
                             (int(stock_x - perp_x * stock_w),
                              int(stock_y - perp_y * stock_w)),
                             max(2, int(2 * camera.zoom)))
        else:
            # Пистолет — короткий и толстый
            weapon_w = max(2, int(4 * camera.zoom))
            short_end_x = int(isx + math.cos(self.angle) * int(r * 1.3))
            short_end_y = int(isy + math.sin(self.angle) * int(r * 1.3))
            pygame.draw.line(surface, Colors.STEEL_DARK,
                             (start_x, start_y),
                             (short_end_x, short_end_y),
                             weapon_w)

        # Дульный огонь при стрельбе
        if self.shoot_timer > 0.25:
            from renderer.primitives import draw_glow
            draw_glow(surface, (end_x, end_y),
                      max(4, int(8 * camera.zoom)),
                      Colors.MUZZLE_FLASH, 0.8)

    def to_dict(self) -> dict:
        return {
            'x': round(self.x, 1),
            'y': round(self.y, 1),
            'health': round(self.health, 1),
            'nickname': self.nickname,
            'weapon': self.weapon,
            'armor': self.armor,
            'inventory': self.inventory.to_dict(),
            'alive': self.alive,
        }

    def load_from_dict(self, data: dict):
        self.x = data.get('x', self.x)
        self.y = data.get('y', self.y)
        self.health = data.get('health', PLAYER_HEALTH)
        self.nickname = data.get('nickname', 'Engineer')
        self.weapon = data.get('weapon')
        self.armor = data.get('armor')
        self.alive = data.get('alive', True)
        inv_data = data.get('inventory')
        if inv_data is not None:
            self.inventory.load_from_dict(inv_data)