"""Screen-shatter-and-glue-back-together transition between cleared stages."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Callable

import pygame

from ..config import VIEWPORT_H, VIEWPORT_W
from ..math_utils import Vec2, clamp, ease_out_back, ease_out_cubic, lerpf


@dataclass
class _Shard:
    home: Vec2
    out_pos: Vec2
    out_rot: float
    local_pts: list[tuple[float, float]]
    bbox: pygame.Rect
    surf: pygame.Surface


class ShatterTransition:
    """Captures old/new screens onto 6x4 jagged triangle shards and animates shatter + reassembly."""

    GRID_COLS = 6
    GRID_ROWS = 4

    def __init__(self, audio: object | None = None) -> None:
        self.audio = audio
        self.active: bool = False
        self._phase: str = ""
        self._t: float = 0.0
        self._flash_alpha: float = 0.0
        self._shards: list[_Shard] = []
        self._on_swap: Callable[[], pygame.Surface] | None = None
        self._on_done: Callable[[], None] | None = None

    def start(
        self,
        old_surface: pygame.Surface,
        on_swap: Callable[[], pygame.Surface],
        on_done: Callable[[], None],
        play_sound: bool = True,
    ) -> None:
        self._on_swap = on_swap
        self._on_done = on_done
        self._build_shards(old_surface)
        if play_sound and self.audio is not None and hasattr(self.audio, "play_sfx"):
            self.audio.play_sfx("shatter", 0.0, 4.0)
        self.active = True
        self._phase = "burst"
        self._t = 0.0
        self._flash_alpha = 0.75

    def _build_shards(self, src_surface: pygame.Surface) -> None:
        verts: list[list[Vec2]] = []
        for r in range(self.GRID_ROWS + 1):
            row_arr: list[Vec2] = []
            for c in range(self.GRID_COLS + 1):
                nx = float(c) / float(self.GRID_COLS)
                ny = float(r) / float(self.GRID_ROWS)
                if 0 < c < self.GRID_COLS:
                    nx += random.uniform(-0.045, 0.045)
                if 0 < r < self.GRID_ROWS:
                    ny += random.uniform(-0.055, 0.055)
                row_arr.append(Vec2(nx * VIEWPORT_W, ny * VIEWPORT_H))
            verts.append(row_arr)

        center = Vec2(VIEWPORT_W * 0.5, VIEWPORT_H * 0.5)
        self._shards.clear()
        for r in range(self.GRID_ROWS):
            for c in range(self.GRID_COLS):
                n00 = verts[r][c]
                n10 = verts[r][c + 1]
                n11 = verts[r + 1][c + 1]
                n01 = verts[r + 1][c]
                for tri in ((n00, n10, n11), (n00, n11, n01)):
                    home = Vec2(
                        (tri[0].x + tri[1].x + tri[2].x) / 3.0,
                        (tri[0].y + tri[1].y + tri[2].y) / 3.0,
                    )
                    xs = [p.x for p in tri]
                    ys = [p.y for p in tri]
                    min_x = max(0, int(math.floor(min(xs))) - 1)
                    min_y = max(0, int(math.floor(min(ys))) - 1)
                    max_x = min(VIEWPORT_W, int(math.ceil(max(xs))) + 1)
                    max_y = min(VIEWPORT_H, int(math.ceil(max(ys))) + 1)
                    bw = max(4, max_x - min_x)
                    bh = max(4, max_y - min_y)
                    bbox = pygame.Rect(min_x, min_y, bw, bh)
                    local_pts = [(p.x - min_x, p.y - min_y) for p in tri]

                    surf = self._clip_shard_surface(src_surface, bbox, local_pts)

                    d = home - center
                    if d.length() < 4.0:
                        d = Vec2(random.uniform(-1.0, 1.0), random.uniform(-1.0, 1.0))
                    d = d.normalized()
                    scatter = random.uniform(95.0, 240.0)
                    out_pos = home + d * scatter + Vec2(0.0, random.uniform(-40.0, 85.0))
                    out_rot = random.uniform(-37.0, 37.0)
                    self._shards.append(
                        _Shard(
                            home=home,
                            out_pos=out_pos,
                            out_rot=out_rot,
                            local_pts=local_pts,
                            bbox=bbox,
                            surf=surf,
                        )
                    )

    @staticmethod
    def _clip_shard_surface(
        src_surface: pygame.Surface,
        bbox: pygame.Rect,
        local_pts: list[tuple[float, float]],
    ) -> pygame.Surface:
        mask = pygame.Surface((bbox.w, bbox.h), pygame.SRCALPHA)
        pygame.draw.polygon(mask, (255, 255, 255, 255), local_pts)
        piece = pygame.Surface((bbox.w, bbox.h), pygame.SRCALPHA)
        piece.blit(src_surface, (0, 0), bbox)
        piece.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        pygame.draw.polygon(piece, (36, 36, 46, 178), local_pts, width=2)
        return piece

    def update(self, delta: float) -> None:
        if not self.active:
            return
        if self._phase == "burst":
            self._t = min(1.0, self._t + delta / 0.42)
            self._flash_alpha = max(0.0, 0.75 * (1.0 - self._t * 1.9))
            if self._t >= 1.0:
                if self._on_swap is not None:
                    new_surf = self._on_swap()
                    for sh in self._shards:
                        sh.surf = self._clip_shard_surface(new_surf, sh.bbox, sh.local_pts)
                self._phase = "glue"
                self._t = 0.0
        elif self._phase == "glue":
            self._t = min(1.0, self._t + delta / 0.36)
            if self._t >= 1.0:
                self._phase = "fade"
                self._t = 0.0
                self._flash_alpha = 0.45
        elif self._phase == "fade":
            self._t = min(1.0, self._t + delta / 0.20)
            self._flash_alpha = max(0.0, 0.45 * (1.0 - self._t))
            if self._t >= 1.0:
                self.active = False
                self._shards.clear()
                if self._on_done is not None:
                    self._on_done()

    def render(self, surface: pygame.Surface) -> None:
        if not self.active:
            return
        if self._phase == "fade":
            alpha = int(clamp(1.0 - self._t, 0.0, 1.0) * 255)
            for sh in self._shards:
                s = sh.surf.copy()
                s.set_alpha(alpha)
                surface.blit(s, sh.bbox.topleft)
        else:
            for sh in self._shards:
                if self._phase == "burst":
                    e = ease_out_cubic(self._t)
                    pos = sh.home.lerp(sh.out_pos, e)
                    rot = lerpf(0.0, sh.out_rot, e)
                    scale = lerpf(1.0, 0.88, self._t)
                else:
                    e = ease_out_back(self._t)
                    pos = sh.out_pos.lerp(sh.home, e)
                    rot = lerpf(sh.out_rot, 0.0, e)
                    scale = lerpf(0.88, 1.0, e)
                spr = pygame.transform.rotozoom(sh.surf, -rot, scale)
                offset_center = Vec2(
                    sh.bbox.centerx - sh.home.x,
                    sh.bbox.centery - sh.home.y,
                )
                rad = math.radians(rot)
                rx = (offset_center.x * math.cos(rad) - offset_center.y * math.sin(rad)) * scale
                ry = (offset_center.x * math.sin(rad) + offset_center.y * math.cos(rad)) * scale
                surface.blit(spr, spr.get_rect(center=(int(round(pos.x + rx)), int(round(pos.y + ry)))))

        if self._flash_alpha > 0.01:
            flash = pygame.Surface((VIEWPORT_W, VIEWPORT_H), pygame.SRCALPHA)
            flash.fill((255, 250, 230, int(clamp(self._flash_alpha, 0.0, 1.0) * 255)))
            surface.blit(flash, (0, 0))


class PortalZoomTransition:
    """Zooms into the exit portal on stage clear, and zooms out with swoosh on stage load."""

    def __init__(self, audio: object | None = None) -> None:
        self.audio = audio
        self.active: bool = False
        self._mode: str = ""  # "zoom_in" | "reveal" | "zoom_out"
        self._t: float = 0.0
        self._dur: float = 0.45
        self._src_surf: pygame.Surface | None = None
        self._new_surf: pygame.Surface | None = None
        self._focus: Vec2 = Vec2(VIEWPORT_W * 0.5, VIEWPORT_H * 0.5)
        self._on_swap: Callable[[], pygame.Surface] | None = None
        self._on_done: Callable[[], None] | None = None

    def start_zoom_in(
        self,
        old_surface: pygame.Surface,
        focus_pos: Vec2,
        on_swap: Callable[[], pygame.Surface],
        on_done: Callable[[], None],
    ) -> None:
        self._src_surf = old_surface
        self._new_surf = None
        self._focus = Vec2(
            clamp(focus_pos.x, 40.0, float(VIEWPORT_W - 40)),
            clamp(focus_pos.y, 40.0, float(VIEWPORT_H - 40)),
        )
        self._on_swap = on_swap
        self._on_done = on_done
        self._mode = "zoom_in"
        self._t = 0.0
        self._dur = 0.48
        self.active = True

    def start_zoom_out(
        self,
        new_surface: pygame.Surface,
        focus_pos: Vec2,
        on_done: Callable[[], None],
    ) -> None:
        self._src_surf = new_surface
        self._new_surf = None
        self._focus = Vec2(
            clamp(focus_pos.x, 40.0, float(VIEWPORT_W - 40)),
            clamp(focus_pos.y, 40.0, float(VIEWPORT_H - 40)),
        )
        self._on_swap = None
        self._on_done = on_done
        self._mode = "zoom_out"
        self._t = 0.0
        self._dur = 0.46
        self.active = True
        if self.audio is not None and hasattr(self.audio, "play_sfx"):
            self.audio.play_sfx("swoosh", 0.03)

    def update(self, delta: float) -> None:
        if not self.active:
            return
        self._t = min(1.0, self._t + delta / self._dur)
        if self._t < 1.0:
            return

        if self._mode == "zoom_in":
            if self._on_swap is not None:
                self._new_surf = self._on_swap()
            self._mode = "reveal"
            self._t = 0.0
            self._dur = 0.22
        else:
            self.active = False
            self._src_surf = None
            self._new_surf = None
            if self._on_done is not None:
                self._on_done()

    def _draw_zoomed(
        self,
        surface: pygame.Surface,
        src: pygame.Surface,
        scale: float,
        center_pull: float,
        alpha: int = 255,
    ) -> None:
        sw = max(40, int(round(float(VIEWPORT_W) / max(1.0, scale))))
        sh = max(24, int(round(float(VIEWPORT_H) / max(1.0, scale))))
        norm_x = lerpf(self._focus.x / float(VIEWPORT_W), 0.5, center_pull)
        norm_y = lerpf(self._focus.y / float(VIEWPORT_H), 0.5, center_pull)
        sx = int(round(clamp(self._focus.x - float(sw) * norm_x, 0.0, float(VIEWPORT_W - sw))))
        sy = int(round(clamp(self._focus.y - float(sh) * norm_y, 0.0, float(VIEWPORT_H - sh))))
        crop = src.subsurface(pygame.Rect(sx, sy, sw, sh))
        scaled = pygame.transform.smoothscale(crop, (VIEWPORT_W, VIEWPORT_H))
        if alpha < 255:
            scaled.set_alpha(alpha)
        surface.blit(scaled, (0, 0))

    def render(self, surface: pygame.Surface) -> None:
        if not self.active:
            return

        if self._mode == "zoom_in" and self._src_surf is not None:
            ease = self._t * self._t * self._t
            scale = lerpf(1.0, 3.8, ease)
            self._draw_zoomed(surface, self._src_surf, scale, ease)
            # soft portal glow fade into clear screen
            flash_a = int(clamp(ease * 235.0, 0.0, 255.0))
            if flash_a > 2:
                overlay = pygame.Surface((VIEWPORT_W, VIEWPORT_H), pygame.SRCALPHA)
                overlay.fill((16, 26, 36, flash_a))
                surface.blit(overlay, (0, 0))
        elif self._mode == "reveal" and self._new_surf is not None:
            surface.fill((16, 26, 36))
            fade = self._new_surf.copy()
            fade.set_alpha(int(clamp(ease_out_cubic(self._t), 0.0, 1.0) * 255))
            surface.blit(fade, (0, 0))
        elif self._mode == "zoom_out" and self._src_surf is not None:
            ease = ease_out_cubic(self._t)
            scale = lerpf(2.6, 1.0, ease)
            alpha = int(clamp(lerpf(70.0, 255.0, min(1.0, self._t * 2.2)), 0.0, 255.0))
            surface.fill((20, 25, 36))
            self._draw_zoomed(surface, self._src_surf, scale, 1.0 - ease, alpha=alpha)
