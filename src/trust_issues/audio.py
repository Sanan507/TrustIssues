"""Centralized music and SFX manager with cooldown spam protection."""

from __future__ import annotations

from pathlib import Path

import pygame

from .assets import project_root

SFX_FILES: dict[str, str] = {
    "jump": "audio/sfx_jump.wav",
    "land": "audio/sfx_land.wav",
    "telegraph": "audio/sfx_telegraph.wav",
    "trap_spring": "audio/sfx_trap_spring.wav",
    "floor_drop": "audio/sfx_floor_drop.wav",
    "wall_slide": "audio/sfx_wall_slide.wav",
    "death": "audio/sfx_death.wav",
    "rewind": "audio/sfx_rewind.wav",
    "laugh": "audio/sfx_laugh.wav",
    "gravity": "audio/sfx_gravity.wav",
    "button": "audio/sfx_button.wav",
    "shatter": "audio/sfx_shatter.wav",
    "win": "audio/sfx_win.wav",
    "victory": "audio/sfx_victory.wav",
    "swoosh": "audio/sfx_swoosh.wav",
    "dash": "audio/sfx_dash.wav",
    "gear": "audio/sfx_gear.wav",
}


class AudioManager:
    """Plays looping arena BGM and rate-limited SFX; no-ops safely when headless."""

    def __init__(self, assets_dir: Path | None = None, headless: bool = False) -> None:
        self.assets_dir = assets_dir or (project_root() / "assets")
        self.headless = headless
        self.is_muted: bool = False
        self.music_muted: bool = False
        self.sfx_muted: bool = False
        self.music_volume: float = 1.0
        self.sfx_volume: float = 1.0
        self._ready: bool = False
        self._sfx: dict[str, pygame.mixer.Sound] = {}
        self._last_play_ms: dict[str, int] = {}

        if not self.headless:
            self._init_mixer()

    def _init_mixer(self) -> None:
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            pygame.mixer.set_num_channels(16)
            for key, rel in SFX_FILES.items():
                p = self.assets_dir / rel
                if p.exists():
                    snd = pygame.mixer.Sound(str(p))
                    snd.set_volume(0.63)
                    self._sfx[key] = snd
            bgm = self.assets_dir / "audio/bgm_arena.ogg"
            if bgm.exists():
                pygame.mixer.music.load(str(bgm))
                pygame.mixer.music.set_volume(0.32 * self.music_volume)
                if not self.music_muted:
                    pygame.mixer.music.play(-1)
            self._ready = True
        except pygame.error:
            self._ready = False

    def set_muted(self, muted: bool) -> None:
        self.is_muted = muted
        self.set_music_muted(muted)
        self.set_sfx_muted(muted)

    def set_music_muted(self, muted):
        #mute or unmute background music only
        self.music_muted = muted
        self.is_muted = self.music_muted and self.sfx_muted
        if not self._ready:
            return
        try:
            if muted:
                pygame.mixer.music.stop()
            elif not pygame.mixer.music.get_busy():
                pygame.mixer.music.set_volume(0.32 * self.music_volume)
                pygame.mixer.music.play(-1)
        except pygame.error:
            pass

    def set_sfx_muted(self, muted):
        #mute or unmute game sound effects only
        self.sfx_muted = muted
        self.is_muted = self.music_muted and self.sfx_muted

    def stop_sfx(self):
        if not self._ready:
            return
        try:
            pygame.mixer.stop()
        except pygame.error:
            pass

    def set_music_volume(self, volume):
        self.music_volume = max(0.0, min(1.0, float(volume)))
        if not self._ready:
            return
        try:
            pygame.mixer.music.set_volume(0.32 * self.music_volume)
        except pygame.error:
            pass

    def set_sfx_volume(self, volume):
        self.sfx_volume = max(0.0, min(1.0, float(volume)))

    def play_sfx(
        self,
        sfx_name: str,
        _pitch_variance: float = 0.05,
        volume_offset_db: float = 0.0,
    ) -> None:
        if self.sfx_muted or not self._ready:
            return
        snd = self._sfx.get(sfx_name)
        if snd is None:
            return
        now = pygame.time.get_ticks()
        if now - self._last_play_ms.get(sfx_name, 0) < 45:
            return
        self._last_play_ms[sfx_name] = now
        try:
            vol = max(0.05, min(1.0, 0.63 * self.sfx_volume * (10.0 ** (volume_offset_db / 20.0))))
            snd.set_volume(vol)
            snd.play()
        except pygame.error:
            pass
