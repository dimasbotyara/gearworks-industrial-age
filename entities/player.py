"""
entities/player.py — Класс игрока: движение, инвентарь, здоровье,
оружие, броня, ручная добыча с прогрессбаром и всплывающим текстом.
"""
import math
import pygame
from config import (
    Colors, TILE_SIZE, PLAYER_SPEED, PLAYER_HEALTH,
    PLAYER_INVENTORY_SIZE, PLAYER_MINING_SPEED, PLAYER_MINING_RANGE,
    ItemType, Direction, STARTING_ITEMS, ORE_ITEMS, HOTBAR_SLOTS
)
from entities.inventory import Inventory, ItemStack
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

        # Экипировка — отдельные слоты, не занимающие места в рюкзаке.
        # Старые сохранения без инструментов получают стандартный комплект.
        self.weapon = None
        self.armor = None
        self.axe = ItemType.AXE
        self.pickaxe = ItemType.PICKAXE
        # Tool temporarily shown while working; it never changes equipment.
        self.active_tool = None  # "axe" | "pickaxe" | None
        self.temporary_weapon_timer = 0.0
        self.selected_item = None
        self.selected_hotbar_slot = -1
        self.cursor_stack = ItemStack()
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
        # Недобитый прогресс последней цели: можно вернуться и доломать
        # (как в Factorio). Прогресс живёт только у одной цели — начав
        # другую, игрок теряет его.
        self._mining_resume = None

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

        # Читы (включаются игровой консолью)
        self.god_mode = False    # полная неуязвимость
        self.noclip = False      # проход сквозь всё

        # Всплывающие тексты
        self.floating_texts = []
        self._float_font = None

        # ============================================
        # АНИМАЦИЯ (НОВОЕ — только в Player, не в FloatingText!)
        # ============================================
        self._leg_anim = 0.0      # Фаза анимации ног (растёт от пройденного пути)
        self._tool_swing_timer = 0.0
        self._body_bob = 0.0      # Покачивание тела
        self._is_moving = False   # Реально движется ли игрок (не уперт в стену)

        # Отдача и дульная вспышка после выстрела
        self._recoil = 0.0        # 1.0 сразу после выстрела -> 0
        self._muzzle_timer = 0.0  # Остаток времени вспышки
        self._muzzle_seed = 0     # Случайный поворот вспышки на каждый выстрел

        # Кэш повёрнутых спрайтов шляпы/оружия: (ключ) -> Surface.
        # Вращение каждый кадр даёт дрожание (размер поверхности плавает)
        # и мусор в памяти, поэтому вращаем один раз на квантованный угол.
        self._sprite_cache = {}

        # Анимация смены предмета в руке: старый предмет плавно уходит
        # «внутрь тела», новый проявляется из тела к руке перед лицом.
        self._held_anim_duration = 0.22
        self._held_anim_elapsed = self._held_anim_duration
        self._held_visual_item = None
        self._held_prev_item = None

        # Дать стартовые предметы
        self._give_starting_items()

    def _give_starting_items(self):
        for item_type, count in STARTING_ITEMS.items():
            self.inventory.add_item(item_type, count)
        if self.inventory.has_item(ItemType.PISTOL):
            self.weapon = ItemType.PISTOL
            self.inventory.remove_item(ItemType.PISTOL, 1)
        # Firearms are equipped, but stay holstered until the player fires.
        self.selected_item = None

    def update(self, dt: float, keys_pressed: dict, mouse_world_pos: tuple,
               grid=None):
        if not self.alive:
            return

        if self.temporary_weapon_timer > 0:
            self.temporary_weapon_timer = max(
                0.0, self.temporary_weapon_timer - max(0.0, dt)
            )

        if self.in_vehicle:
            self.x = self.in_vehicle.x
            self.y = self.in_vehicle.y
            self.angle = self.in_vehicle.turret_angle
            # Остальная логика ходьбы не нужна, но таймеры идти обязаны
            self.invincible_timer = max(0.0, self.invincible_timer - dt)
            self.shoot_timer = max(0.0, self.shoot_timer - dt)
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
            old_x, old_y = self.x, self.y
            new_x = self.x + nx * self.speed * dt
            new_y = self.y + ny * self.speed * dt

            if grid:
                new_x, new_y = self._check_collision(new_x, new_y, grid)

            self.x = new_x
            self.y = new_y

            # Анимация ходьбы — только если реально сдвинулись.
            # Упершись в воду/стену/дерево клавиши нажаты, но смещения нет,
            # и раньше анимация всё равно играла (игрок «бежал на месте»).
            moved = math.hypot(new_x - old_x, new_y - old_y)
            if moved > 0.05:
                self._is_moving = True
                # Фаза от пройденного пути, а не от dt: анимация не
                # дёргается при плавающем FPS и на диагонали.
                self._leg_anim += moved * 0.10
                self._body_bob = math.sin(self._leg_anim) * 1.0
            else:
                self._is_moving = False
                self._body_bob *= max(0.0, 1.0 - dt * 10)
                if abs(self._body_bob) < 0.05:
                    self._body_bob = 0.0
        else:
            # Стоим — плавно останавливаем анимацию
            self._is_moving = False
            self._body_bob *= max(0.0, 1.0 - dt * 10)
            if abs(self._body_bob) < 0.05:
                self._body_bob = 0.0

        # Таймеры
        if self.shoot_timer > 0:
            self.shoot_timer -= dt
        if self._muzzle_timer > 0:
            self._muzzle_timer -= dt
        if self._recoil > 0:
            self._recoil = max(0.0, self._recoil - dt * 7.0)
        if self.invincible_timer > 0:
            self.invincible_timer -= dt

        # Continuous work-tool swing; angle is quantized by the sprite cache.
        if self.active_tool:
            self._tool_swing_timer += dt

        # Плавная смена предмета в руке (уход старого / появление нового).
        self._update_held_item_animation(dt)

        # Ручная добыча
        self._update_mining(dt, grid)

        # Всплывающие тексты
        for ft in self.floating_texts[:]:
            ft.update(dt)
            if not ft.alive:
                self.floating_texts.remove(ft)

        self.sync_hotbar_selection()

    def _check_collision(self, new_x: float, new_y: float, grid) -> tuple:
        """Коллизия с тайлами И деревьями."""
        if self.noclip:
            return new_x, new_y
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

        # Деревья берём только из ближних чанков: раньше каждый кадр
        # перебирались ВСЕ деревья мира (десятки тысяч) с hasattr/методами на
        # каждое — из-за этого ходьба стоила ~6 мс на кадр и роняла FPS
        # со 120 до 70.
        trees = None
        if hasattr(grid, 'get_trees_near'):
            trees = grid.get_trees_near(result_x, result_y, r)
        elif hasattr(grid, 'all_trees'):
            trees = grid.all_trees

        if trees is not None:
            from utils import distance_sq
            for tree in trees:
                if hasattr(tree, 'is_collidable'):
                    if not tree.is_collidable():
                        continue
                    tree_collision_r = tree.get_collision_radius()
                else:
                    if not getattr(tree, 'alive', False):
                        continue
                    tree_collision_r = max(4, tree.radius * 0.4)
                if tree_collision_r <= 0:
                    continue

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

        if (hasattr(self.mining_target, 'is_mineable') and
                not self.mining_target.is_mineable()):
            self.stop_mining()
            return

        if hasattr(self.mining_target, 'wx'):
            target_x = self.mining_target.wx
            target_y = self.mining_target.wy
        elif hasattr(self.mining_target, 'tx'):
            target_x = self.mining_target.tx * TILE_SIZE + TILE_SIZE // 2
            target_y = self.mining_target.ty * TILE_SIZE + TILE_SIZE // 2
        else:
            self.stop_mining()
            return

        dist = distance(self.x, self.y, target_x, target_y)
        max_range = self.mining_range * TILE_SIZE
        if dist > max_range:
            # Отошёл от цели — прогресс остаётся с ней, вернувшись, можно
            # доломать (и это не то же самое, что начать другую цель).
            self.stop_mining()
            return

        if self.mining_total <= 0:
            self.mining_total = self._get_mining_duration()
            self.mining_progress = 0.0

        self.mining_progress += dt

        if self.mining_progress >= self.mining_total:
            self._complete_mining(target_x, target_y, grid)

    def _get_mining_duration(self) -> float:
        target = self.mining_target
        if target is None:
            return 1.0
        if hasattr(target, 'chop'):
            return max(0.5, target.health / 20.0)
        elif hasattr(target, 'tile_type'):
            return 2.0
        return 1.0

    def _complete_mining(self, target_x, target_y, grid=None):
        """Завершение добычи."""
        import random
        target = self.mining_target
        if target is None:
            return

        item_type = None
        amount = 0

        if hasattr(target, 'finish_manual_chop'):
            item_type = ItemType.WOOD
            amount = target.finish_manual_chop()
        elif hasattr(target, 'chop'):
            # Compatibility path for older resource-like tree objects.
            target.health = 0
            target.alive = False
            item_type = ItemType.WOOD
            amount = random.randint(1, max(1, target.radius // 5))
        elif hasattr(target, 'tile_type'):
            tile = target
            item_type = ORE_ITEMS.get(tile.tile_type)
            if item_type:
                amount = random.randint(1, 3)
                amount = min(amount, tile.resource_amount)
                tile.deplete(amount)
                # Текстура руды зависит от остатка — перестроить чанк
                if grid is not None:
                    chunk = grid.get_chunk_at_tile(tile.tx, tile.ty)
                    if chunk is not None:
                        chunk.mark_dirty()
                if tile.resource_amount <= 0:
                    self.mining_target = None

        if item_type and amount > 0:
            overflow = self.inventory.add_item(item_type, amount)
            added = amount - overflow
            if overflow > 0 and hasattr(target, 'tile_type'):
                target.resource_amount += overflow
                if grid is not None:
                    chunk = grid.get_chunk_at_tile(target.tx, target.ty)
                    if chunk is not None:
                        chunk.mark_dirty()
            if added > 0:
                from entities.items import get_item_name
                name = get_item_name(item_type)
                color = self._get_resource_color(item_type)
                self.add_floating_text(
                    f"+{added} {name}",
                    target_x, target_y - 20,
                    color
                )

        self.mining_progress = 0.0
        self.mining_total = 0.0
        self._mining_resume = None

        if hasattr(target, 'is_mineable') and not target.is_mineable():
            self.mining_target = None
        elif hasattr(target, 'alive') and not target.alive:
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
        if hasattr(target, 'is_mineable') and not target.is_mineable():
            return
        if target is self.mining_target:
            return
        resume = self._mining_resume
        restored = False
        if (resume is not None and resume.get('target') is target
                and resume.get('total', 0.0) > 0.0):
            # Возврат к той же цели — продолжаем с сохранённого места.
            self.mining_progress = resume.get('progress', 0.0)
            self.mining_total = resume.get('total', 0.0)
            restored = True
        self._mining_resume = None
        if not restored:
            self.mining_progress = 0.0
            self.mining_total = 0.0
        self.mining_target = target

    def stop_mining(self):
        """Прекратить добычу, запомнив недобитый прогресс цели."""
        self._remember_mining_progress()
        self.mining_target = None
        self.mining_progress = 0.0
        self.mining_total = 0.0

    def _remember_mining_progress(self):
        """Сохранить прогресс цели, если его ещё можно продолжить."""
        target = self.mining_target
        if target is None:
            return
        if self.mining_progress <= 0.0 or self.mining_total <= 0.0:
            self._mining_resume = None
            return
        if hasattr(target, 'is_mineable') and not target.is_mineable():
            self._mining_resume = None
            return
        if getattr(target, 'resource_amount', 1) <= 0:
            self._mining_resume = None
            return
        # Прогресс живёт только у одной цели: новая запись затирает
        # прогресс любой другой.
        self._mining_resume = {
            'target': target,
            'progress': min(self.mining_progress, self.mining_total),
            'total': self.mining_total,
        }

    def get_mining_resume_fraction(self, target=None) -> float:
        """Доля недобитого прогресса цели (0.0, если прогресса нет)."""
        state = self._mining_resume
        if not state:
            return 0.0
        if target is not None and state.get('target') is not target:
            return 0.0
        total = state.get('total') or 0.0
        if total <= 0:
            return 0.0
        return max(0.0, min(1.0, state.get('progress', 0.0) / total))

    def forget_mining_progress(self):
        self._mining_resume = None

    def take_damage(self, amount: float, source=None):
        if self.god_mode:
            return
        if self.in_vehicle and self.in_vehicle.alive:
            # Кабина закрыта: удар принимает машина, пока она цела
            self.in_vehicle.take_damage(amount, source)
            return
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

    def has_tool(self, tool: str) -> bool:
        """Whether the named work tool is currently equipped."""
        item_type = ItemType.AXE if tool == 'axe' else ItemType.PICKAXE
        return getattr(self, tool, None) == item_type

    def set_equipment(self, slot: str, item_type):
        """Set one compatible equipment slot; inventory transfer is caller-owned."""
        allowed = {
            'weapon': (None, ItemType.PISTOL, ItemType.RIFLE),
            'armor': (None, ItemType.ARMOR_LIGHT, ItemType.ARMOR_HEAVY),
            'axe': (None, ItemType.AXE),
            'pickaxe': (None, ItemType.PICKAXE),
        }
        if slot not in allowed or item_type not in allowed[slot]:
            return False
        setattr(self, slot, item_type)
        if slot in ('axe', 'pickaxe'):
            if self.active_tool == slot and item_type is None:
                self.clear_active_tool()
        # The selected item is always derived from a physical inventory slot;
        # changing equipment must not silently select an off-grid item.
        self.sync_hotbar_selection()
        return True

    def sync_hotbar_selection(self):
        """Keep selection tied to the contents of its real inventory slot."""
        try:
            index = int(self.selected_hotbar_slot)
        except (TypeError, ValueError):
            index = -1
        if not 0 <= index < min(HOTBAR_SLOTS, self.inventory.size):
            self.selected_hotbar_slot = -1
            self.selected_item = None
            return None
        stack = self.inventory.slots[index]
        self.selected_item = None if stack.is_empty() else stack.item_type
        return self.selected_item

    def hold_temporary_weapon(self, duration: float = 3.0):
        """Draw the equipped firearm briefly after a successful space-shot."""
        if self.weapon in (ItemType.PISTOL, ItemType.RIFLE):
            self.clear_active_tool()
            self.temporary_weapon_timer = max(0.0, float(duration))

    def clear_temporary_weapon(self):
        self.temporary_weapon_timer = 0.0

    def set_active_tool(self, tool: str | None):
        """Show an equipped work tool without changing the firearm selection."""
        self.active_tool = tool if tool in ('axe', 'pickaxe') and self.has_tool(tool) else None

    def clear_active_tool(self):
        self.active_tool = None

    def get_held_item(self):
        """Return the actual item drawn in hand, if it is still available."""
        if (self.temporary_weapon_timer > 0 and
                self.weapon in (ItemType.PISTOL, ItemType.RIFLE)):
            return self.weapon
        if self.active_tool and self.has_tool(self.active_tool):
            return self.active_tool
        # ``None`` is an intentional empty-hand quickbar selection, not a
        # request to silently fall back to the equipped firearm.
        item_type = self.selected_item
        if item_type == ItemType.AXE:
            return 'axe' if self.has_tool('axe') else None
        if item_type == ItemType.PICKAXE:
            return 'pickaxe' if self.has_tool('pickaxe') else None
        if item_type in (ItemType.PISTOL, ItemType.RIFLE):
            return item_type if self.weapon == item_type else None
        if item_type in (ItemType.ARMOR_LIGHT, ItemType.ARMOR_HEAVY):
            return item_type if self.armor == item_type else None
        if item_type and self.inventory.has_item(item_type):
            return item_type
        return None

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
        self.sync_hotbar_selection()
        self.shoot_timer = cooldown
        # Отдача + вспышка для анимации выстрела
        self._recoil = 1.0
        self._muzzle_timer = 0.07
        self._muzzle_seed += 1
        # Пуля стартует у дула, а не из центра тела
        muzzle_dist = self.radius * 1.7
        return {
            'x': self.x + math.cos(self.angle) * muzzle_dist,
            'y': self.y + math.sin(self.angle) * muzzle_dist,
            'angle': self.angle,
            'damage': damage,
            'speed': speed,
            'owner': 'player',
            'muzzle_x': self.x + math.cos(self.angle) * muzzle_dist,
            'muzzle_y': self.y + math.sin(self.angle) * muzzle_dist,
        }

    def equip_weapon(self, weapon_type) -> bool:
        """Equip a firearm atomically, preserving both items if the bag is full.

        Integer slots 0 and 1 remain accepted for compatibility with older
        callers; new code passes the item type directly.
        """
        weapons = (ItemType.PISTOL, ItemType.RIFLE)
        if isinstance(weapon_type, int):
            if not 0 <= weapon_type < len(weapons):
                return False
            weapon_type = weapons[weapon_type]
        if weapon_type not in weapons:
            return False
        if self.weapon == weapon_type:
            return True
        if not self.inventory.has_item(weapon_type):
            return False

        from copy import deepcopy
        trial = deepcopy(self.inventory)
        if trial.remove_item(weapon_type, 1) != 1:
            return False
        if self.weapon and trial.add_item(self.weapon, 1) != 0:
            return False

        self.inventory.remove_item(weapon_type, 1)
        previous = self.weapon
        if previous:
            self.inventory.add_item(previous, 1)
        self.weapon = weapon_type
        self.sync_hotbar_selection()
        return True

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
            self.x = (self.in_vehicle.x + self.in_vehicle.collision_radius
                      + self.radius + 4)
            self.y = self.in_vehicle.y
            self.in_vehicle = None

    def get_tile_pos(self) -> tuple:
        return world_to_tile(self.x, self.y)

    def render(self, surface: pygame.Surface, camera, show_nickname=False):
        """
        Отрисовка локального игрока.

        show_nickname=False по умолчанию: собственный ник над головой
        не показывается (он виден только другим игрокам). Удалённые
        игроки рисуются через RemotePlayer и свой ник сохраняют.
        """
        if not self.alive:
            return
        if self.in_vehicle:
            return

        sx, sy = camera.world_to_screen(self.x, self.y)
        # round(), а не int(): усечение даёт неравномерные шаги в 1px
        # и видимое дрожание, особенно на диагонали.
        isx = round(sx)
        isy = round(sy + self._body_bob)
        r = max(4, round(self.radius * camera.zoom))

        if self.invincible_timer > 0:
            if int(self.invincible_timer * 10) % 2 == 0:
                return

        # 1. Тень
        shadow_surf = pygame.Surface((r * 3, r), pygame.SRCALPHA)
        pygame.draw.ellipse(shadow_surf, (0, 0, 0, 50), (0, 0, r * 3, r))
        surface.blit(shadow_surf, (isx - r + r // 2, isy + r // 2))

        # 2. Ноги (под телом)
        self._render_legs_topdown(surface, isx, isy, r, camera)

        # 3. Тело + шляпа
        self._render_hat_topdown(surface, isx, isy, r, camera)

        # 4. Предмет в руке — перед лицом, поверх шляпы: инженер держит его
        #    перед собой (как пистолет / кирку / топор), а не «в подмышке».
        self._render_held_item_topdown(surface, isx, isy, r, camera)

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

        # 6. Ник — только если явно попросили (для локального игрока
        # по умолчанию скрыт, см. show_nickname).
        if show_nickname and camera.zoom > 0.5:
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
        leg_r = max(2, round(r * 0.32))
        leg_color = (40, 100, 55)
        leg_outline = (20, 60, 30)

        # Перпендикуляр к направлению взгляда = стороны
        perp_x = -math.sin(self.angle)
        perp_y = math.cos(self.angle)
        fwd_x = math.cos(self.angle)
        fwd_y = math.sin(self.angle)

        # Расстояние ног от центра в стороны (float, округляем в конце)
        side_dist = r * 0.55

        # Анимация: ноги двигаются вперёд/назад при ходьбе.
        # Всё считаем во float и округляем один раз на выходе —
        # промежуточные int() давали дрожание на диагонали.
        if self._is_moving:
            swing = math.sin(self._leg_anim) * r * 0.4
        else:
            swing = 0.0

        for side, phase in ((-1, 1), (1, -1)):
            lx = round(isx + perp_x * side_dist * side + fwd_x * swing * phase)
            ly = round(isy + perp_y * side_dist * side + fwd_y * swing * phase)

            # Тень ноги
            pygame.draw.circle(surface, (0, 0, 0, 40), (lx + 1, ly + 1), leg_r)

            # Нога
            pygame.draw.circle(surface, leg_color, (lx, ly), leg_r)
            pygame.draw.circle(surface, leg_outline, (lx, ly), leg_r, 1)

            # Ботинок (чуть темнее, маленький круг)
            boot_r = max(1, round(leg_r * 0.5))
            boot_x = round(lx + fwd_x * leg_r * 0.3 * phase)
            boot_y = round(ly + fwd_y * leg_r * 0.3 * phase)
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
        # ШЛЯПА — инженерная каска/шляпа, повёрнутая к курсору.
        # Дизайн: поля + тулья + тонкая тёмная лента у основания тульи.
        # Никаких ярких колец/полосок посередине и вмятины.
        # Базовый спрайт рисуется один раз и кэшируется по углу.
        # ============================================
        hat = self._get_hat_sprite(r, camera)
        if hat is not None:
            rect = hat.get_rect(center=(isx, isy))
            surface.blit(hat, rect)

    # ------------------------------------------------------------------
    # Кэшированные спрайты (шляпа и оружие)
    # ------------------------------------------------------------------
    def _rotated_cached(self, base: pygame.Surface, cache_key, angle_rad: float):
        """Повернуть базовый спрайт, закэшировав результат по углу.

        Угол квантуется до целого градуса: pygame.transform.rotate каждый
        кадр даёт поверхность разного размера (bounding box), из-за чего
        спрайт визуально «плавает» на 1px — это и было дрожание.
        """
        deg = int(round(math.degrees(angle_rad))) % 360
        key = (cache_key, deg)
        cached = self._sprite_cache.get(key)
        if cached is None:
            # pygame вращает против часовой, а угол в игре — по часовой (y вниз)
            cached = pygame.transform.rotate(base, -deg)
            # Кэш не должен расти бесконечно при смене зума/брони
            if len(self._sprite_cache) > 800:
                self._sprite_cache.clear()
            self._sprite_cache[key] = cached
        return cached

    def _get_hat_sprite(self, r: int, camera):
        """Базовый (неповёрнутый) спрайт шляпы + поворот из кэша."""
        armor_key = self.armor or 'none'
        base_key = ('hat_base', r, armor_key)
        base = self._sprite_cache.get(base_key)
        if base is None:
            base = self._build_hat_base(r, camera)
            self._sprite_cache[base_key] = base
        return self._rotated_cached(base, ('hat', r, armor_key), self.angle)

    def _build_hat_base(self, r: int, camera) -> pygame.Surface:
        """Нарисовать шляпу «лицом» вправо (+X), без поворота."""
        # Палитра по броне: фетровая шляпа / лёгкий шлем / тяжёлый шлем
        if self.armor == ItemType.ARMOR_HEAVY:
            brim = (105, 110, 115)
            brim_edge = (70, 75, 80)
            crown = (135, 140, 145)
            crown_edge = (90, 95, 100)
            band = (55, 58, 62)
            stitch = (80, 85, 90)
        elif self.armor == ItemType.ARMOR_LIGHT:
            brim = (95, 120, 85)
            brim_edge = (65, 88, 58)
            crown = (115, 140, 100)
            crown_edge = (80, 105, 70)
            band = (50, 62, 40)
            stitch = (75, 95, 62)
        else:
            brim = (122, 88, 48)
            brim_edge = (88, 60, 30)
            crown = (142, 106, 62)
            crown_edge = (100, 70, 36)
            band = (62, 42, 20)
            stitch = (95, 66, 34)

        brim_long = max(3, round(r * 0.92))
        brim_short = max(3, round(r * 0.82))
        crown_long = max(2, round(r * 0.58))
        crown_short = max(2, round(r * 0.48))

        pad = 4
        w = (brim_long + pad) * 2
        h = (brim_short + pad) * 2
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        cx, cy = w // 2, h // 2

        # Мягкая тень полей (сдвинута вниз — свет сверху)
        pygame.draw.ellipse(
            surf, (0, 0, 0, 45),
            (cx - brim_long + 1, cy - brim_short + 2,
             brim_long * 2, brim_short * 2))

        # Поля: тёмный край, затем основной цвет, затем тонкая строчка
        pygame.draw.ellipse(
            surf, brim_edge,
            (cx - brim_long, cy - brim_short,
             brim_long * 2, brim_short * 2))
        inset = max(1, round(r * 0.12))
        pygame.draw.ellipse(
            surf, brim,
            (cx - brim_long + inset, cy - brim_short + inset,
             (brim_long - inset) * 2, (brim_short - inset) * 2))
        # Строчка по полям (тонкий контур чуть внутри края)
        if brim_long > 6:
            pygame.draw.ellipse(
                surf, stitch,
                (cx - brim_long + inset + 1, cy - brim_short + inset + 1,
                 (brim_long - inset - 1) * 2, (brim_short - inset - 1) * 2),
                1)

        # Блик на полях слева-сверху (в локальных координатах шляпы)
        if brim_long > 6:
            hl = pygame.Surface((brim_long, brim_short), pygame.SRCALPHA)
            pygame.draw.ellipse(
                hl, (255, 235, 190, 55),
                (0, 0, brim_long, brim_short))
            surf.blit(hl, (cx - brim_long + 2, cy - brim_short + 1))

        # Тулья: тёмный контур + основной цвет
        pygame.draw.ellipse(
            surf, crown_edge,
            (cx - crown_long, cy - crown_short,
             crown_long * 2, crown_short * 2))
        cin = max(1, round(r * 0.10))
        pygame.draw.ellipse(
            surf, crown,
            (cx - crown_long + cin, cy - crown_short + cin,
             (crown_long - cin) * 2, (crown_short - cin) * 2))

        # Тонкая тёмная лента у основания тульи (1-2px, без ярких цветов)
        band_w = max(1, round(r * 0.14))
        pygame.draw.ellipse(
            surf, band,
            (cx - crown_long - 1, cy - crown_short - 1,
             (crown_long + 1) * 2, (crown_short + 1) * 2),
            band_w)

        # Мягкий блик на тулье
        if crown_long > 4:
            hl2 = pygame.Surface((crown_long, crown_short), pygame.SRCALPHA)
            pygame.draw.ellipse(
                hl2, (255, 240, 200, 70),
                (0, 0, crown_long, crown_short))
            surf.blit(hl2, (cx - crown_long + 1, cy - crown_short + 1))

        return surf

    def _get_weapon_sprite(self, r: int, camera, held_item=None, angle=None):
        """Return a rotated firearm or contextual work-tool sprite."""
        held_item = held_item or self.get_held_item()
        base_key = ('held_base', r, held_item)
        base = self._sprite_cache.get(base_key)
        if base is None:
            base = self._build_weapon_base(r, camera, held_item)
            self._sprite_cache[base_key] = base
        return self._rotated_cached(
            base, ('held', r, held_item), self.angle if angle is None else angle
        )

    def _build_tool_base(self, r: int, tool: str) -> pygame.Surface:
        """Draw an axe or pickaxe pointing toward +X on a stable canvas."""
        length = self._held_weapon_length(r, tool)
        # The axe head is wider than the shaft; reserve room so its sharp tip
        # is not clipped when the rotated sprite is drawn.
        pad = max(5, round(r * (1.35 if tool == 'axe' else .55)))
        w = length * 2 + pad * 2
        h = max(round(r * 2.4), 12) + pad * 2
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        cx, cy = w // 2, h // 2
        handle = (117, 75, 37)
        handle_light = (170, 112, 58)
        iron_dark = (54, 59, 65)
        iron = (137, 147, 151)
        # Wooden shaft stays under the hat at its base.
        pygame.draw.line(surf, iron_dark, (cx - 1, cy + 1),
                         (cx + length, cy + 1), max(2, round(r * .22)))
        pygame.draw.line(surf, handle, (cx, cy), (cx + length, cy),
                         max(2, round(r * .16)))
        pygame.draw.line(surf, handle_light, (cx + 1, cy - 1),
                         (cx + length - 2, cy - 1), 1)
        head_x = cx + length
        if tool == 'axe':
            # The blade flares to the side of the haft. Its long, bright cutting
            # edge runs crosswise (vertical on this +X-facing base sprite), not
            # forward along the handle like a spear point.
            collar_x = head_x - max(2, round(r * .22))
            pygame.draw.line(surf, (70, 45, 25),
                             (collar_x, cy - max(2, round(r * .34))),
                             (collar_x, cy + max(2, round(r * .34))),
                             max(2, round(r * .26)))
            blade = [
                (head_x - round(r * .34), cy - round(r * .28)),
                (head_x - round(r * .12), cy - round(r * .56)),
                (head_x + round(r * .28), cy - round(r * .67)),
                (head_x + round(r * .73), cy - round(r * .59)),
                (head_x + round(r * .73), cy + round(r * .59)),
                (head_x + round(r * .28), cy + round(r * .67)),
                (head_x - round(r * .12), cy + round(r * .56)),
                (head_x - round(r * .34), cy + round(r * .28)),
            ]
            pygame.draw.polygon(surf, (32, 37, 43), blade)
            face = [
                blade[0], blade[1],
                (head_x + round(r * .27), cy - round(r * .44)),
                blade[3], blade[4],
                (head_x + round(r * .27), cy + round(r * .44)),
                blade[6], blade[7],
            ]
            pygame.draw.polygon(surf, (110, 125, 134), face)
            # A narrow bevel follows the side-facing edge from top to bottom.
            bevel = [
                (head_x + round(r * .53), cy - round(r * .55)),
                blade[3], blade[4],
                (head_x + round(r * .53), cy + round(r * .55)),
            ]
            pygame.draw.polygon(surf, (190, 202, 207), bevel)
            pygame.draw.line(surf, (246, 249, 247), blade[3], blade[4],
                             max(1, round(r * .10)))
            pygame.draw.line(surf, (224, 232, 233), blade[2], blade[3],
                             max(1, round(r * .10)))
            pygame.draw.line(surf, (224, 232, 233), blade[4], blade[5],
                             max(1, round(r * .10)))
            pygame.draw.line(surf, (71, 82, 90), blade[0], blade[7],
                             max(1, round(r * .08)))
            # A dark forged eye/socket and a warm haft seam finish the tool.
            pygame.draw.line(surf, (49, 53, 57),
                             (head_x - round(r * .12), cy - round(r * .36)),
                             (head_x - round(r * .12), cy + round(r * .36)),
                             max(1, round(r * .09)))
            pygame.draw.line(surf, (139, 91, 48),
                             (cx + max(2, round(length * .35)), cy + 1),
                             (head_x - max(3, round(r * .35)), cy + 1), 1)
        else:
            head_w = max(5, round(r * .8))
            head_h = max(2, round(r * .22))
            pygame.draw.line(surf, iron_dark,
                             (head_x - head_h, cy - head_w),
                             (head_x + head_h, cy + head_w),
                             max(2, round(r * .20)))
            pygame.draw.line(surf, iron,
                             (head_x - head_h - 1, cy - head_w),
                             (head_x + head_h - 1, cy + head_w), 1)
        return surf

    def _build_weapon_base(self, r: int, camera, held_item=None) -> pygame.Surface:
        """Build the currently held firearm, work tool, or selected item."""
        held_item = held_item or self.get_held_item()
        if held_item in ('axe', 'pickaxe'):
            return self._build_tool_base(r, held_item)
        if held_item not in (ItemType.PISTOL, ItemType.RIFLE):
            from entities.items import get_item_icon
            icon_size = max(14, round(r * 1.45))
            return get_item_icon(held_item, icon_size)

        is_rifle = (held_item == ItemType.RIFLE)
        barrel_len = self._held_weapon_length(r, held_item)
        body_w = max(2, round(r * (0.30 if is_rifle else 0.38)))
        grip_len = max(3, round(r * (0.55 if is_rifle else 0.45)))
        pad = 3
        w = barrel_len * 2 + pad * 2
        h = body_w + grip_len + pad * 2
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        cx, cy = w // 2, h // 2
        slide = (52, 54, 60)
        slide_hi = (110, 114, 122)
        grip = (96, 64, 34)
        grip_dark = (66, 42, 20)
        grip_w = max(2, body_w // 2)
        grip_x0 = cx - grip_w // 2
        pygame.draw.rect(surf, grip_dark,
                         (grip_x0 - 1, cy, grip_w + 2, grip_len + 1))
        pygame.draw.rect(surf, grip, (grip_x0, cy, grip_w, grip_len))
        pygame.draw.rect(surf, slide,
                         (cx, cy - body_w // 2 - 1, barrel_len, body_w + 2))
        pygame.draw.rect(surf, slide_hi,
                         (cx, cy - body_w // 2, barrel_len, max(1, body_w // 2)))
        pygame.draw.rect(surf, slide,
                         (cx + barrel_len - 2, cy - body_w // 2 - 1, 2, body_w + 2))
        if is_rifle:
            mag_x = cx + round(barrel_len * .45)
            pygame.draw.rect(surf, grip_dark,
                             (mag_x, cy + body_w // 2, 3, grip_len // 2 + 2))
            pygame.draw.rect(surf, grip,
                             (cx - 4, cy - body_w // 2 - 1, 4, body_w + 2))
        return surf

    # ------------------------------------------------------------------
    # Предмет в руке: положение перед лицом и анимация смены слота
    # ------------------------------------------------------------------
    def _update_held_item_animation(self, dt: float):
        """Следить за сменой предмета в руке и запускать анимацию."""
        current = self.get_held_item()
        if current == self._held_visual_item:
            if self._held_anim_elapsed < self._held_anim_duration:
                self._held_anim_elapsed = min(
                    self._held_anim_duration,
                    self._held_anim_elapsed + max(0.0, dt),
                )
            return
        # Предмет сменился: старый уходит в тело, новый появляется из тела.
        self._held_prev_item = self._held_visual_item
        self._held_visual_item = current
        self._held_anim_elapsed = 0.0

    @staticmethod
    def _is_work_tool(held_item) -> bool:
        return held_item in ('axe', 'pickaxe')

    @staticmethod
    def _is_firearm(held_item) -> bool:
        return held_item in (ItemType.PISTOL, ItemType.RIFLE)

    def _held_weapon_length(self, r: int, held_item) -> int:
        """Длина ствола/древка от кисти до кончика в экранных пикселях."""
        if held_item == ItemType.RIFLE:
            return max(6, round(r * 2.1))
        if held_item == ItemType.PISTOL:
            return max(6, round(r * 1.55))
        return max(8, round(r * 1.85))

    def _cache_sprite(self, key, sprite: pygame.Surface) -> pygame.Surface:
        """Положить спрайт в кэш, не давая ему расти бесконечно."""
        if len(self._sprite_cache) > 900:
            self._sprite_cache.clear()
        self._sprite_cache[key] = sprite
        return sprite

    def _get_held_anim_sprite(self, held_item, r: int, camera, angle: float,
                              scale: float = 1.0,
                              alpha: float = 255) -> pygame.Surface:
        """Спрайт предмета с масштабом и прозрачностью для анимации.

        Поворот кэшируется по углу (как и раньше), масштаб — по шагу 0.05.
        Альфа накладывается на копию: так кэш не разрастается на каждый
        кадр переключения слота.
        """
        base = self._get_weapon_sprite(r, camera, held_item, angle=angle)
        quant = min(1.0, max(0.2, round(scale * 20) / 20))
        if quant < 1.0:
            deg = int(round(math.degrees(angle))) % 360
            key = ('held_scale', r, held_item, deg, quant)
            sprite = self._sprite_cache.get(key)
            if sprite is None:
                size = (max(1, round(base.get_width() * quant)),
                        max(1, round(base.get_height() * quant)))
                sprite = self._cache_sprite(
                    key, pygame.transform.smoothscale(base, size)
                )
        else:
            sprite = base
        alpha = int(max(0, min(255, alpha)))
        if alpha < 255:
            sprite = sprite.copy()
            sprite.set_alpha(alpha)
        return sprite

    def _render_held_item_topdown(self, surface, isx, isy, r, camera):
        """Нарисовать предмет в руке перед лицом + плавную смену слота.

        Всё, что игрок держит (оружие, топор, кирка, любой предмет из
        хотбара), рисуется перед лицом поверх шляпы. При смене слота
        старый предмет уходит внутрь тела, новый проявляется из тела.
        """
        duration = self._held_anim_duration
        progress = 1.0
        if duration > 0:
            progress = min(1.0, max(0.0, self._held_anim_elapsed / duration))
        animating = progress < 1.0

        # Уходящий предмет втягивается в тело и растворяется.
        if animating and self._held_prev_item:
            out = min(1.0, progress / 0.45)
            alpha = 255 * (1.0 - out)
            if alpha > 8:
                self._blit_held_item(
                    surface, self._held_prev_item, isx, isy, r, camera,
                    reach=1.0 - 0.85 * out,
                    scale=1.0 - 0.55 * out,
                    alpha=alpha,
                    swing=False,
                    flash=False,
                )

        current = self._held_visual_item
        if not current:
            return

        appear = max(0.0, (progress - 0.25) / 0.75) if animating else 1.0
        alpha = min(255.0, appear * 1.35 * 255.0)
        if alpha <= 8:
            return
        self._blit_held_item(
            surface, current, isx, isy, r, camera,
            reach=0.30 + 0.70 * appear,
            scale=0.55 + 0.45 * appear,
            alpha=alpha,
            swing=not animating,
            flash=True,
            hand=appear > 0.85,
        )

    def _blit_held_item(self, surface, held_item, isx, isy, r, camera,
                        reach=1.0, scale=1.0, alpha=255.0, swing=False,
                        flash=False, hand=False):
        """Нарисовать один предмет в руке перед лицом игрока."""
        is_tool = self._is_work_tool(held_item)
        is_firearm = self._is_firearm(held_item)
        aimed = is_tool or is_firearm

        if is_tool and swing:
            swing_phase = math.sin(self._tool_swing_timer * math.tau * 1.8)
        else:
            swing_phase = 0.0

        if aimed:
            # Оружие и инструменты смотрят туда же, куда и взгляд игрока:
            # кисть перед лицом, предмет продолжает линию «рука → цель».
            aim = self.angle + swing_phase * 0.58
            hand_dist = (r * 0.92 + swing_phase * r * 0.30) * reach
            side = r * 0.16 * reach
            kick = self._recoil * r * 0.35 if is_firearm else 0.0
            hand_x = (isx + math.cos(aim) * (hand_dist - kick)
                      - math.sin(aim) * side)
            hand_y = (isy + math.sin(aim) * (hand_dist - kick)
                      + math.cos(aim) * side)
            sprite = self._get_held_anim_sprite(
                held_item, r, camera, aim, scale, alpha
            )
            hx, hy = round(hand_x), round(hand_y)
            surface.blit(sprite, sprite.get_rect(center=(hx, hy)))

            # Ладонь поверх рукояти: предмет читается как «в руке»,
            # а не «висит перед лицом» сам по себе.
            if hand:
                hand_r = max(2, round(r * 0.17))
                pygame.draw.circle(surface, (22, 46, 26), (hx, hy), hand_r)
                pygame.draw.circle(surface, (46, 84, 50), (hx, hy),
                                   max(1, hand_r - 1))

            if is_firearm and flash and self._muzzle_timer > 0:
                self._render_muzzle_flash(
                    surface, hx, hy, r, aim,
                    self._held_weapon_length(r, held_item) * scale,
                )
        else:
            # Обычный предмет: иконка висит перед лицом и не вращается
            # вместе с телом (иначе здание/ресурс выглядит «кувыркающимся»).
            # Дистанция учитывает размер иконки, чтобы на малом зуме
            # предмет не «надевался» на шляпу.
            icon_size = max(14, round(r * 1.45))
            hand_dist = (r * 0.92 + icon_size * 0.45) * reach
            hx = round(isx + math.cos(self.angle) * hand_dist)
            hy = round(isy + math.sin(self.angle) * hand_dist)
            sprite = self._get_held_anim_sprite(
                held_item, r, camera, 0.0, scale, alpha
            )
            surface.blit(sprite, sprite.get_rect(center=(hx, hy)))

    def _render_muzzle_flash(self, surface, hx, hy, r, aim, barrel_length):
        """Вспышка у дула — точно на конце ствола в руке."""
        from renderer.primitives import draw_glow
        mx = round(hx + math.cos(aim) * barrel_length)
        my = round(hy + math.sin(aim) * barrel_length)
        # Вспышка компактная: теперь дуло дальше от тела, и прежний
        # размер «съедал» весь пистолет.
        flash_r = max(3, round(r * .55))
        draw_glow(surface, (mx, my), round(flash_r * 2.2), Colors.MUZZLE_FLASH,
                  .8)
        rot = self._muzzle_seed * .7
        for i in range(4):
            angle = aim + rot + i * (math.pi / 2)
            ex = round(mx + math.cos(angle) * flash_r)
            ey = round(my + math.sin(angle) * flash_r)
            pygame.draw.line(surface, (255, 230, 130), (mx, my), (ex, ey),
                             max(1, round(r * .12)))
        pygame.draw.circle(surface, (255, 250, 220), (mx, my),
                           max(2, round(r * .22)))


    def to_dict(self) -> dict:
        return {
            'x': round(self.x, 1),
            'y': round(self.y, 1),
            'health': round(self.health, 1),
            'nickname': self.nickname,
            'weapon': self.weapon,
            'armor': self.armor,
            'axe': self.axe,
            'pickaxe': self.pickaxe,
            'selected_item': self.selected_item,
            'selected_hotbar_slot': self.selected_hotbar_slot,
            'cursor_stack': self.cursor_stack.to_dict(),
            'inventory': self.inventory.to_dict(),
            'alive': self.alive,
        }

    def load_from_dict(self, data: dict):
        if not isinstance(data, dict):
            return
        from utils import safe_float
        # Координаты/здоровье из сейва проверяются: строка или inf там
        # роняли движение, камеру и рендер уже после загрузки.
        self.x = safe_float(data.get('x', self.x), self.x)
        self.y = safe_float(data.get('y', self.y), self.y)
        self.health = max(0.0, min(
            float(self.max_health),
            safe_float(data.get('health', PLAYER_HEALTH), PLAYER_HEALTH)))
        nickname = data.get('nickname', 'Engineer')
        self.nickname = nickname if isinstance(nickname, str) else 'Engineer'
        weapon = data.get('weapon')
        self.weapon = weapon if isinstance(weapon, str) else None
        armor = data.get('armor')
        self.armor = armor if isinstance(armor, str) else None
        # Saves written before separate tool slots were introduced receive the
        # standard starting tools. An explicit null in a newer save stays empty.
        axe = data.get('axe', ItemType.AXE)
        self.axe = axe if isinstance(axe, str) or axe is None else None
        pickaxe = data.get('pickaxe', ItemType.PICKAXE)
        self.pickaxe = pickaxe \
            if isinstance(pickaxe, str) or pickaxe is None else None
        self.alive = bool(data.get('alive', True))
        inv_data = data.get('inventory')
        if inv_data is not None:
            self.inventory.load_from_dict(inv_data)

        valid_item_types = {
            value for name, value in vars(ItemType).items()
            if not name.startswith('_') and isinstance(value, str)
        }
        self.cursor_stack = ItemStack.from_dict(data.get('cursor_stack'))
        # Older saves stored independent quickbar assignments. Discard those
        # assignments rather than cloning them into the new physical slots.
        if 'hotbar_items' in data:
            self.selected_hotbar_slot = -1
            self.selected_item = None
        else:
            try:
                hotbar_slot = int(data.get('selected_hotbar_slot', -1))
            except (TypeError, ValueError):
                hotbar_slot = -1
            if 0 <= hotbar_slot < min(HOTBAR_SLOTS, self.inventory.size):
                self.selected_hotbar_slot = hotbar_slot
                stack = self.inventory.slots[hotbar_slot]
                actual_item = None if stack.is_empty() else stack.item_type
                self.selected_item = (
                    actual_item if actual_item in valid_item_types else None
                )
            else:
                self.selected_hotbar_slot = -1
                self.selected_item = None
        self.temporary_weapon_timer = 0.0
        self.active_tool = None
