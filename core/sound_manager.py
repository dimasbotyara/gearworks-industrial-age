"""
core/sound_manager.py — Менеджер звуков. Загрузка, воспроизведение, громкость.
Работает как заглушка, если звуковые файлы отсутствуют.
"""
import os
import pygame
from config import SOUND_PATHS
from paths import resource_path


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
        self._enabled = True

        # Попробуем загрузить все звуки
        self._load_all()
        self._apply_volumes()

    def _load_all(self):
        """Загрузить все звуки из SOUND_PATHS."""
        for name, path in SOUND_PATHS.items():
            path = resource_path(path)
            if os.path.exists(path):
                try:
                    self.sounds[name] = pygame.mixer.Sound(path)
                except pygame.error as e:
                    print(f"[Sound] Не удалось загрузить '{path}': {e}")
            # Если файла нет — молча пропускаем

    def _apply_volumes(self):
        """Применить текущие настройки громкости ко всем звукам."""
        master = self.settings.get("master_volume", 0.7)
        sfx = self.settings.get("sfx_volume", 0.8)
        music = self.settings.get("music_volume", 0.5)

        for name, sound in self.sounds.items():
            if "music" in name or "theme" in name or "ambient" in name:
                sound.set_volume(master * music)
            else:
                sound.set_volume(master * sfx)

        pygame.mixer.music.set_volume(master * music)

    def play(self, name: str):
        """Воспроизвести звук один раз."""
        if not self._enabled:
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
        relative_path = SOUND_PATHS.get(name)
        if relative_path and (path := resource_path(relative_path)).is_file():
            try:
                pygame.mixer.music.load(path)
                pygame.mixer.music.play(loops=-1)
                self.music_playing = name
            except pygame.error as e:
                print(f"[Sound] Не удалось запустить музыку '{path}': {e}")

    def stop_music(self):
        """Остановить музыку."""
        pygame.mixer.music.stop()
        self.music_playing = None

    def update_volumes(self, settings: dict):
        """Обновить громкости при изменении настроек."""
        self.settings = settings
        self._apply_volumes()

    def set_enabled(self, enabled: bool):
        """Включить/выключить все звуки."""
        self._enabled = enabled
        if not enabled:
            self.stop_all_loops()
            self.stop_music()