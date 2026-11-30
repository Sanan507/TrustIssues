"""Procedural retro sound effects generated with NumPy and pygame.mixer."""

from __future__ import annotations

import numpy as np


class SoundBank:
    """Synthesizes lightweight retro game audio without external asset files."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = False
        self._sounds: dict[str, object] = {}
        if not enabled:
            return
        try:
            import pygame

            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
            self._pygame = pygame
            self._sounds = {
                "jump": self._tone(260, 520, 0.09, 0.25),
                "land": self._tone(130, 80, 0.06, 0.18),
                "telegraph": self._tone(620, 740, 0.07, 0.14),
                "slam": self._tone(110, 48, 0.12, 0.30),
                "death": self._tone(320, 75, 0.24, 0.35),
                "checkpoint": self._tone(520, 880, 0.14, 0.22),
                "door_bait": self._tone(440, 290, 0.18, 0.24),
                "goal": self._tone(523, 1046, 0.28, 0.28),
            }
            self.enabled = True
        except Exception:
            self.enabled = False

    def _tone(self, start_hz: float, end_hz: float, duration: float, volume: float):
        sample_rate = 22050
        n_samples = int(sample_rate * duration)
        t = np.linspace(0.0, duration, n_samples, endpoint=False)
        freqs = np.linspace(start_hz, end_hz, n_samples)
        phase = 2.0 * np.pi * np.cumsum(freqs) / sample_rate
        wave = np.sign(np.sin(phase))  # crisp retro square wave
        envelope = np.linspace(1.0, 0.05, n_samples)
        pcm = (wave * envelope * volume * 32767).astype(np.int16)
        return self._pygame.sndarray.make_sound(pcm)

    def play(self, name: str) -> None:
        if self.enabled and name in self._sounds:
            self._sounds[name].play()
