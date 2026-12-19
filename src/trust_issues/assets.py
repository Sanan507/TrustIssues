"""Texture, spritesheet, and font loader with caching for Trust-Issues."""

from __future__ import annotations

from pathlib import Path

import pygame


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


class AssetManager:
    """Loads and caches sprites, walk frames, backgrounds, and TrueType fonts."""

    def __init__(self, assets_dir: Path | None = None, headless: bool = False) -> None:
        self.assets_dir = assets_dir or (project_root() / "assets")
        self.headless = headless
        self._images: dict[str, pygame.Surface] = {}
        self._scaled: dict[tuple[str, int, int, bool, bool], pygame.Surface] = {}
        self._tinted: dict[tuple[int, tuple[int, int, int, int]], pygame.Surface] = {}
        self._fonts: dict[tuple[str, int], pygame.font.Font] = {}
        self.walk_frames: list[pygame.Surface] = []
        self._load_walk_frames()

    def _load_raw_image(self, rel_path: str) -> pygame.Surface:
        if rel_path in self._images:
            return self._images[rel_path]
        full = self.assets_dir / rel_path
        if full.exists():
            surf = pygame.image.load(str(full))
            if not self.headless and pygame.display.get_surface() is not None:
                surf = surf.convert() if "backgrounds/" in rel_path else surf.convert_alpha()
        else:
            surf = pygame.Surface((40, 40), pygame.SRCALPHA)
            surf.fill((255, 0, 255, 180))
        self._images[rel_path] = surf
        return surf

    def _load_walk_frames(self) -> None:
        sheet = self._load_raw_image("sprites/explorer_walk_6x5.png")
        sw, sh = sheet.get_size()
        if sw >= 254 * 6 and sh >= 254 * 5:
            for idx in range(4, 20):
                col = idx % 6
                row = idx // 6
                cell = pygame.Surface((254, 254), pygame.SRCALPHA)
                cell.blit(sheet, (0, 0), pygame.Rect(col * 254, row * 254, 254, 254))
                self.walk_frames.append(cell)
        else:
            self.walk_frames.append(self._load_raw_image("sprites/explorer.png"))

    def get_image(self, rel_path: str) -> pygame.Surface:
        return self._load_raw_image(rel_path)

    def get_scaled(
        self,
        rel_path: str,
        w: int,
        h: int,
        flip_x: bool = False,
        flip_y: bool = False,
    ) -> pygame.Surface:
        w = max(1, w)
        h = max(1, h)
        key = (rel_path, w, h, flip_x, flip_y)
        cached = self._scaled.get(key)
        if cached is not None:
            return cached
        base = self._load_raw_image(rel_path)
        surf = pygame.transform.smoothscale(base, (w, h))
        if flip_x or flip_y:
            surf = pygame.transform.flip(surf, flip_x, flip_y)
        self._scaled[key] = surf
        return surf

    def get_font(self, kind: str, size: int) -> pygame.font.Font:
        if not pygame.font.get_init():
            pygame.font.init()
        key = (kind, size)
        cached = self._fonts.get(key)
        if cached is not None:
            return cached
        font_files = {
            "display": "fonts/ChakraPetch-Bold.ttf",
            "body": "fonts/ChakraPetch-Regular.ttf",
            "mono": "fonts/SpaceMono-Regular.ttf",
            "title": "fonts/LilitaOne-Regular.ttf",
        }
        rel = font_files.get(kind, "fonts/ChakraPetch-Regular.ttf")
        full = self.assets_dir / rel
        if full.exists():
            font = pygame.font.Font(str(full), size)
        else:
            font = pygame.font.SysFont("arial", size, bold=(kind == "display"))
        self._fonts[key] = font
        return font

    _tint_cache: dict[tuple[int, tuple[int, int, int, int]], pygame.Surface] = {}

    @classmethod
    def tint_surface(cls, surf: pygame.Surface, rgba: tuple[int, int, int, int]) -> pygame.Surface:
        if rgba == (255, 255, 255, 255):
            return surf
        key = (id(surf), rgba)
        cached = cls._tint_cache.get(key)
        if cached is not None:
            return cached
        out = surf.copy()
        r, g, b, a = rgba
        if (r, g, b) != (255, 255, 255):
            out.fill((r, g, b, 255), special_flags=pygame.BLEND_RGBA_MULT)
        if a < 255:
            out.set_alpha(a)
        if len(cls._tint_cache) >= 256:
            cls._tint_cache.clear()
        cls._tint_cache[key] = out
        return out
