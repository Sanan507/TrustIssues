"""Centralized music and SFX manager with cooldown spam protection."""

from __future__ import annotations

import array
import math
import random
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
        self._music_duck: float = 1.0
        self._ready: bool = False
        self._sfx: dict[str, pygame.mixer.Sound] = {}
        self._sfx_variants: dict[str, list[tuple[float, pygame.mixer.Sound]]] = {}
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
                    snd.set_volume(1.0)
                    self._sfx[key] = snd
                    self._sfx_variants[key] = self._build_pitch_variants(snd)
            bgm = self.assets_dir / "audio/bgm_arena.ogg"
            if bgm.exists():
                pygame.mixer.music.load(str(bgm))
                self._apply_music_volume()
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
                self._apply_music_volume()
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

    def _effective_music_volume(self) -> float:
        return 0.32 * (self.music_volume * self.music_volume) * self._music_duck

    def _apply_music_volume(self) -> None:
        if not self._ready:
            return
        try:
            pygame.mixer.music.set_volume(self._effective_music_volume())
        except pygame.error:
            pass

    def set_music_duck(self, factor: float) -> None:
        clamped = max(0.15, min(1.0, float(factor)))
        if abs(clamped - self._music_duck) < 1e-4:
            return
        self._music_duck = clamped
        self._apply_music_volume()

    def set_music_volume(self, volume):
        self.music_volume = max(0.0, min(1.0, float(volume)))
        self._apply_music_volume()

    def set_sfx_volume(self, volume):
        self.sfx_volume = max(0.0, min(1.0, float(volume)))

    @staticmethod
    def _resample_pcm16(raw: bytes, channels: int, rate: float) -> bytes:
        samples = array.array("h")
        samples.frombytes(raw)
        if channels <= 0 or len(samples) < channels * 2:
            return raw
        num_frames = len(samples) // channels
        out_frames = max(1, int(math.floor(num_frames / rate)))
        out = array.array("h", [0] * (out_frames * channels))
        last_frame = num_frames - 1
        for i in range(out_frames):
            src_pos = i * rate
            i0 = int(src_pos)
            if i0 >= last_frame:
                i0 = last_frame
                i1 = last_frame
                frac = 0.0
            else:
                i1 = i0 + 1
                frac = src_pos - i0
            inv = 1.0 - frac
            base0 = i0 * channels
            base1 = i1 * channels
            out_base = i * channels
            for ch in range(channels):
                val = int(round(samples[base0 + ch] * inv + samples[base1 + ch] * frac))
                if val > 32767:
                    val = 32767
                elif val < -32768:
                    val = -32768
                out[out_base + ch] = val
        return out.tobytes()

    @classmethod
    def _build_pitch_variants(
        cls,
        snd: pygame.mixer.Sound,
        rates: tuple[float, ...] = (0.94, 0.97, 1.0, 1.03, 1.06),
    ) -> list[tuple[float, pygame.mixer.Sound]]:
        variants: list[tuple[float, pygame.mixer.Sound]] = [(1.0, snd)]
        try:
            init = pygame.mixer.get_init()
            if init is None:
                return variants
            _freq, fmt, channels = init
            if fmt != -16 or channels not in (1, 2):
                return variants
            raw = snd.get_raw()
            num_frames = len(raw) // (2 * channels)
            if num_frames < 16 or num_frames > 150_000:
                return variants
            built: list[tuple[float, pygame.mixer.Sound]] = []
            for rate in rates:
                if abs(rate - 1.0) < 1e-4:
                    built.append((1.0, snd))
                else:
                    resampled = cls._resample_pcm16(raw, channels, rate)
                    var_snd = pygame.mixer.Sound(buffer=resampled)
                    var_snd.set_volume(1.0)
                    built.append((rate, var_snd))
            return built
        except Exception:
            return variants

    def _pick_variant(
        self,
        sfx_name: str,
        base_snd: pygame.mixer.Sound,
        pitch_variance: float,
    ) -> pygame.mixer.Sound:
        if pitch_variance <= 0.001:
            return base_snd
        variants = self._sfx_variants.get(sfx_name)
        if not variants or len(variants) <= 1:
            return base_snd
        span = min(0.15, float(pitch_variance))
        eligible = [s for rate, s in variants if abs(rate - 1.0) <= span + 1e-4]
        if not eligible:
            return base_snd
        if len(eligible) == 1:
            return eligible[0]
        return random.choice(eligible)

    def play_sfx(
        self,
        sfx_name: str,
        _pitch_variance: float = 0.05,
        volume_offset_db: float = 0.0,
    ) -> None:
        if self.sfx_muted or not self._ready or self.sfx_volume <= 0.001:
            return
        snd = self._sfx.get(sfx_name)
        if snd is None:
            return
        now = pygame.time.get_ticks()
        if now - self._last_play_ms.get(sfx_name, -1000) < 45:
            return
        gain = self.sfx_volume * self.sfx_volume
        vol = max(0.0, min(1.0, 0.63 * gain * (10.0 ** (volume_offset_db / 20.0))))
        if vol <= 0.001:
            return
        self._last_play_ms[sfx_name] = now
        chosen = self._pick_variant(sfx_name, snd, _pitch_variance)
        try:
            ch = chosen.play()
            if ch is not None and hasattr(ch, "set_volume"):
                ch.set_volume(vol)
            else:
                chosen.set_volume(vol)
        except pygame.error:
            pass
