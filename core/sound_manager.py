"""
core/sound_manager.py — Менеджер звуков. Загрузка, воспроизведение, громкость.
Работает как заглушка, если звуковые файлы отсутствуют.
"""
import logging
import os
import pygame
from config import SOUND_PATHS
from paths import resource_path


logger = logging.getLogger("gearworks.audio")

# Зацикленные фоновые звуки мира управляются слайдером «Фон в игре»
# (ambient_volume), а не слайдером эффектов.
_AMBIENT_LOOPS = frozenset({
    "drill_loop", "furnace_loop", "fire_loop",
    "car_engine", "tank_engine", "train_move",
})


class SoundManager:
    """
    Централизованный менеджер звуков.
    Если звуковые файлы не найдены, методы работают как заглушки без ошибок.
    """

    def __init__(self, settings: dict):
        self.settings = settings
        self.sounds = {}       # name -> pygame.mixer.Sound
        self.loops = {}        # name -> channel (для зацикленных)
        self.music_playing = None

        self._audio_available = pygame.mixer.get_init() is not None
        self._enabled = self._audio_available

        if self._audio_available:
            self._load_all()
            self._apply_volumes()
        else:
            logger.warning(
                "Audio mixer is not initialized; sound effects and music are disabled."
            )

    def _load_all(self):
        """Загрузить все звуки из SOUND_PATHS."""
        loaded = 0
        for name, path in SOUND_PATHS.items():
            path = resource_path(path)
            if os.path.exists(path):
                try:
                    self.sounds[name] = pygame.mixer.Sound(path)
                    loaded += 1
                except pygame.error as exc:
                    logger.warning("Could not load audio asset '%s': %s", path, exc)

        if loaded:
            logger.info("Loaded %d of %d configured audio assets.", loaded, len(SOUND_PATHS))
        elif SOUND_PATHS:
            logger.info("No bundled audio assets found; the game will run silently.")

    def _apply_volumes(self):
        """Применить текущие настройки громкости ко всем звукам."""
        if not self._audio_available:
            return
        # Немая режим (settings["muted"]) обнуляет master, не останавливая
        # музыку/слои — unmute продолжает всё с того же места.
        master = 0.0 if self.settings.get("muted") else \
            self.settings.get("master_volume", 0.7)
        sfx = self.settings.get("sfx_volume", 0.8)
        music = self.settings.get("music_volume", 0.5)
        ambient = self.settings.get("ambient_volume", 0.4)

        for name, sound in self.sounds.items():
            if "music" in name or "theme" in name:
                sound.set_volume(master * music)
            elif "ambient" in name or name in _AMBIENT_LOOPS:
                sound.set_volume(master * ambient)
            else:
                sound.set_volume(master * sfx)

        # mixer.music играет и тему меню, и фоновую музыку мира —
        # громкость зависит от текущего трека.
        if self.music_playing == "game_ambient":
            pygame.mixer.music.set_volume(master * ambient)
        else:
            pygame.mixer.music.set_volume(master * music)

    def play(self, name: str):
        """Воспроизвести звук один раз."""
        if not self._enabled:
            return
        if name.startswith("ui_") and not self.settings.get("ui_sounds", True):
            return
        sound = self.sounds.get(name)
        if sound:
            sound.play()

    def play_loop(self, name: str):
        """Запустить зацикленный звук."""
        if not self._enabled:
            return
        if name in self.loops:
            return  # Уже играет
        sound = self.sounds.get(name)
        if sound:
            channel = sound.play(loops=-1)
            if channel:
                self.loops[name] = channel

    def stop_loop(self, name: str):
        """Остановить зацикленный звук."""
        channel = self.loops.pop(name, None)
        if channel:
            channel.stop()

    def stop_all_loops(self):
        """Остановить все зацикленные звуки."""
        for channel in self.loops.values():
            channel.stop()
        self.loops.clear()

    def play_music(self, name: str):
        """Запустить музыку через pygame.mixer.music."""
        if not self._audio_available or not self._enabled:
            return
        relative_path = SOUND_PATHS.get(name)
        if relative_path and (path := resource_path(relative_path)).is_file():
            try:
                pygame.mixer.music.load(path)
                pygame.mixer.music.play(loops=-1)
                self.music_playing = name
            except pygame.error as exc:
                logger.warning("Could not start music '%s': %s", path, exc)

    def stop_music(self):
        """Остановить музыку."""
        if self._audio_available:
            pygame.mixer.music.stop()
        self.music_playing = None

    def update_volumes(self, settings: dict):
        """Обновить громкости при изменении настроек."""
        self.settings = settings
        self._apply_volumes()

    def set_enabled(self, enabled: bool):
        """Включить/выключить все звуки."""
        self._enabled = bool(enabled and self._audio_available)
        if not self._enabled:
            self.stop_all_loops()
            self.stop_music()
