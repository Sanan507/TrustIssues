"""Screen-shatter-and-glue-back-together transition between attempts and stages."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Callable

import pygame

from ..config import VIEWPORT_H, VIEWPORT_W
from ..math_utils import Vec2, clamp, ease_out_cubic, lerpf


@dataclass
class _Shard:
    home: Vec2
    out_pos: Vec2
    out_rot: float
    delay: float
    local_pts: list[tuple[float, float]]
    bbox: pygame.Rect
    mask: pygame.Surface
    surf: pygame.Surface
    cur_pos: Vec2
    cur_rot: float


class ShatterTransition:
    """Captures screens onto 4x2 (16) half-res colorkey shards for silky 60 FPS shatter + reassembly."""

    GRID_COLS = 4
    GRID_ROWS = 2
    HALF_W = VIEWPORT_W // 2
    HALF_H = VIEWPORT_H // 2
    COLORKEY = (1, 0, 2)

    BURST_DURATION = 0.34
    GLUE_DURATION = 0.30
    FADE_DURATION = 0.10

    def __init__(self, audio: object | None = None) -> None:
        self.audio = audio
        self.active: bool = False
        self._phase: str = ""
        self._t: float = 0.0
        self._just_swapped: bool = False
        self._flash_alpha: float = 0.0
        self._reduce_flash: bool = False
        self._shards: list[_Shard] = []
        self._new_screen_half: pygame.Surface | None = None
        self._on_swap: Callable[[], pygame.Surface] | None = None
        self._on_done: Callable[[], None] | None = None

        self._half_canvas: pygame.Surface | None = None
        self._void_bg_half: pygame.Surface | None = None
        self._flash_surf: pygame.Surface | None = None

    @property
    def covers_screen(self) -> bool:
        """True while opaque shatter void/shards cover the entire viewport."""
        return self.active and self._phase in ("burst", "glue")

    def _ensure_half_canvas(self) -> pygame.Surface:
        if self._half_canvas is None:
            self._half_canvas = pygame.Surface((self.HALF_W, self.HALF_H))
        return self._half_canvas

    def _ensure_void_bg_half(self) -> pygame.Surface:
        if self._void_bg_half is not None:
            return self._void_bg_half
        bg = pygame.Surface((self.HALF_W, self.HALF_H))
        bg.fill((10, 12, 20))
        lw, lh = 80, 45
        glow_low = pygame.Surface((lw, lh))
        for yy in range(lh):
            ny = (yy + 0.5) / lh
            for xx in range(lw):
                nx = (xx + 0.5) / lw
                dx = (nx - 0.5) / 0.48
                dy = (ny - 0.5) / 0.52
                d = math.sqrt(dx * dx + dy * dy)
                if d >= 1.0:
                    continue
                f = (1.0 - d) ** 2.1
                glow_low.set_at(
                    (xx, yy),
                    (
                        min(255, int(48 * f)),
                        min(255, int(40 * f)),
                        min(255, int(80 * f)),
                    ),
                )
        glow = pygame.transform.smoothscale(glow_low, (self.HALF_W, self.HALF_H))
        bg.blit(glow, (0, 0), special_flags=pygame.BLEND_ADD)
        self._void_bg_half = bg
        return bg

    def _ensure_flash_surf(self) -> pygame.Surface:
        if self._flash_surf is None:
            self._flash_surf = pygame.Surface((VIEWPORT_W, VIEWPORT_H), pygame.SRCALPHA)
        return self._flash_surf

    def start(
        self,
        old_surface: pygame.Surface,
        on_swap: Callable[[], pygame.Surface],
        on_done: Callable[[], None],
        play_sound: bool = True,
        reduce_flash: bool = False,
    ) -> None:
        self._on_swap = on_swap
        self._on_done = on_done
        self._reduce_flash = bool(reduce_flash)
        self._new_screen_half = None
        self._just_swapped = False
        self._build_shards(old_surface)
        if play_sound and self.audio is not None and hasattr(self.audio, "play_sfx"):
            self.audio.play_sfx("shatter", 0.0, 4.0)
        self.active = True
        self._phase = "burst"
        self._t = 0.0
        self._flash_alpha = 0.16 if self._reduce_flash else 0.48

    def _build_shards(self, src_surface: pygame.Surface) -> None:
        src_half = pygame.transform.scale(src_surface, (self.HALF_W, self.HALF_H))
        verts: list[list[Vec2]] = []
        for r in range(self.GRID_ROWS + 1):
            row_arr: list[Vec2] = []
            for c in range(self.GRID_COLS + 1):
                nx = float(c) / float(self.GRID_COLS)
                ny = float(r) / float(self.GRID_ROWS)
                if 0 < c < self.GRID_COLS:
                    nx += random.uniform(-0.055, 0.055)
                if 0 < r < self.GRID_ROWS:
                    ny += random.uniform(-0.075, 0.075)
                row_arr.append(Vec2(nx * self.HALF_W, ny * self.HALF_H))
            verts.append(row_arr)

        center = Vec2(self.HALF_W * 0.5, self.HALF_H * 0.5)
        max_dist = max(1.0, math.hypot(center.x, center.y))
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
                    max_x = min(self.HALF_W, int(math.ceil(max(xs))) + 1)
                    max_y = min(self.HALF_H, int(math.ceil(max(ys))) + 1)
                    bw = max(4, max_x - min_x)
                    bh = max(4, max_y - min_y)
                    bbox = pygame.Rect(min_x, min_y, bw, bh)
                    local_pts = [(p.x - min_x, p.y - min_y) for p in tri]

                    mask = pygame.Surface((bw, bh), pygame.SRCALPHA)
                    pygame.draw.polygon(mask, (255, 255, 255, 255), local_pts)
                    surf = self._clip_shard_surface(src_half, bbox, local_pts, mask)

                    d = home - center
                    dist = d.length()
                    if dist < 2.0:
                        d = Vec2(random.uniform(-1.0, 1.0), random.uniform(-1.0, 1.0))
                    dir_n = d.normalized()
                    scatter = random.uniform(36.0, 86.0)
                    out_pos = home + dir_n * scatter + Vec2(0.0, random.uniform(-14.0, 26.0))
                    out_rot = random.uniform(-24.0, 24.0)
                    delay = clamp((dist / max_dist) * 0.12, 0.0, 0.12)
                    self._shards.append(
                        _Shard(
                            home=home,
                            out_pos=out_pos,
                            out_rot=out_rot,
                            delay=delay,
                            local_pts=local_pts,
                            bbox=bbox,
                            mask=mask,
                            surf=surf,
                            cur_pos=home,
                            cur_rot=0.0,
                        )
                    )

    @classmethod
    def _clip_shard_surface(
        cls,
        src_half: pygame.Surface,
        bbox: pygame.Rect,
        local_pts: list[tuple[float, float]],
        mask: pygame.Surface,
    ) -> pygame.Surface:
        temp = pygame.Surface((bbox.w, bbox.h), pygame.SRCALPHA)
        temp.blit(src_half, (0, 0), bbox)
        temp.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        pygame.draw.polygon(temp, (20, 24, 34, 210), local_pts, width=2)
        pygame.draw.polygon(temp, (226, 238, 255, 190), local_pts, width=1)
        out = pygame.Surface((bbox.w, bbox.h))
        out.fill(cls.COLORKEY)
        out.blit(temp, (0, 0))
        out.set_colorkey(cls.COLORKEY)
        return out

    def update(self, delta: float) -> None:
        if not self.active:
            return
        if self._just_swapped:
            self._just_swapped = False
            return
        if self._phase == "burst":
            self._t = min(1.0, self._t + delta / self.BURST_DURATION)
            peak = 0.16 if self._reduce_flash else 0.48
            self._flash_alpha = max(0.0, peak * (1.0 - self._t * 2.2))
            for sh in self._shards:
                local_t = clamp((self._t - sh.delay) / max(0.01, 1.0 - sh.delay), 0.0, 1.0)
                e = ease_out_cubic(local_t)
                sh.cur_pos = sh.home.lerp(sh.out_pos, e)
                sh.cur_rot = lerpf(0.0, sh.out_rot, e)
            if self._t >= 1.0:
                if self._on_swap is not None:
                    new_surf = self._on_swap()
                    new_half = pygame.transform.scale(new_surf, (self.HALF_W, self.HALF_H))
                    self._new_screen_half = new_half
                    for sh in self._shards:
                        sh.surf = self._clip_shard_surface(new_half, sh.bbox, sh.local_pts, sh.mask)
                self._phase = "glue"
                self._t = 0.0
                self._just_swapped = True
        elif self._phase == "glue":
            self._t = min(1.0, self._t + delta / self.GLUE_DURATION)
            e = ease_out_cubic(self._t)
            for sh in self._shards:
                sh.cur_pos = sh.out_pos.lerp(sh.home, e)
                sh.cur_rot = lerpf(sh.out_rot, 0.0, e)
            if self._t >= 1.0:
                self._phase = "fade"
                self._t = 0.0
                self._flash_alpha = 0.10 if self._reduce_flash else 0.26
        elif self._phase == "fade":
            self._t = min(1.0, self._t + delta / self.FADE_DURATION)
            peak = 0.10 if self._reduce_flash else 0.26
            self._flash_alpha = max(0.0, peak * (1.0 - self._t))
            if self._t >= 1.0:
                self.active = False
                self._shards.clear()
                self._new_screen_half = None
                if self._on_done is not None:
                    self._on_done()

    def render(self, surface: pygame.Surface) -> None:
        if not self.active:
            return
        if self._phase in ("burst", "glue"):
            hc = self._ensure_half_canvas()
            hc.blit(self._ensure_void_bg_half(), (0, 0))
            if self._phase == "glue" and self._new_screen_half is not None and self._t > 0.65:
                bg_a = int(clamp((self._t - 0.65) / 0.35, 0.0, 1.0) * 255)
                if bg_a > 4:
                    self._new_screen_half.set_alpha(bg_a)
                    hc.blit(self._new_screen_half, (0, 0))
                    self._new_screen_half.set_alpha(255)
            for sh in self._shards:
                rot = sh.cur_rot
                if abs(rot) < 0.35:
                    spr = sh.surf
                    offset_x = sh.bbox.centerx - sh.home.x
                    offset_y = sh.bbox.centery - sh.home.y
                else:
                    spr = pygame.transform.rotate(sh.surf, -rot)
                    ocx = sh.bbox.centerx - sh.home.x
                    ocy = sh.bbox.centery - sh.home.y
                    rad = math.radians(rot)
                    c_r = math.cos(rad)
                    s_r = math.sin(rad)
                    offset_x = ocx * c_r - ocy * s_r
                    offset_y = ocx * s_r + ocy * c_r
                cx = int(round(sh.cur_pos.x + offset_x))
                cy = int(round(sh.cur_pos.y + offset_y))
                hc.blit(spr, spr.get_rect(center=(cx, cy)))
            pygame.transform.scale(hc, (VIEWPORT_W, VIEWPORT_H), surface)

        if self._flash_alpha > 0.01:
            flash = self._ensure_flash_surf()
            flash.fill((255, 250, 232, int(clamp(self._flash_alpha, 0.0, 1.0) * 255)))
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
