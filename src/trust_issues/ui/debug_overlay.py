"""Calibrated AI Inspector overlay for world vectors and live algorithm state."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Callable

import pygame

from ..config import VIEWPORT_H, VIEWPORT_W
from ..math_utils import clamp
from .widgets import Button

if TYPE_CHECKING:
    from ..assets import AssetManager
    from ..director import TrapDirector
    from ..game_state import GameState

_DEFAULT_ARM_NAMES = ("Preempt", "Ambush", "LateBait", "ApexCatch")
_STAIR_SHORT_NAMES = ("Full", "Gap", "High", "Drop", "Stag")
_STAIR_FULL_NAMES = ("Full Steps", "Mid-Gap", "High-Shift", "Drop-Lead", "Staggered")

_PANEL_W = 308
_PANEL_PAD = 12
_PANEL_INNER_W = _PANEL_W - _PANEL_PAD * 2

# Restrained matte vault / instrumentation palette
_PANEL_BG = (16, 20, 29, 224)
_PANEL_BORDER = (58, 68, 86, 215)
_HAIRLINE = (42, 50, 66)
_GRID = (34, 42, 56)
_PLOT_BG = (12, 16, 24)
_TEXT_HI = (236, 232, 222)
_TEXT_DIM = (134, 144, 162)
_TEXT_FAINT = (96, 106, 124)

# Purposeful signal colors only
_GOLD = (230, 184, 66)
_CYAN = (94, 182, 208)
_SAGE = (104, 194, 148)
_TERRA = (212, 96, 86)
_SLATE_BAR = (102, 114, 134)


class AIDebugOverlay:
    """Renders verified A* path, Kalman trajectory arc, agent vectors, and AI Inspector."""

    def __init__(
        self,
        game_state: GameState,
        on_bot_toggle: Callable[[], None],
        on_replan: Callable[[], None],
    ) -> None:
        self.game_state = game_state
        self.on_bot_toggle = on_bot_toggle
        self.on_replan = on_replan

        self._mouse_pos: tuple[int, int] = (-1, -1)
        self._spark_rect = pygame.Rect(0, 0, 1, 1)
        self._stair_bar_rects: list[pygame.Rect] = []

        self.panel_rect = pygame.Rect(VIEWPORT_W - _PANEL_W - 14, 56, _PANEL_W, 434)
        self.bot_btn = Button(
            rect=pygame.Rect(self.panel_rect.x + _PANEL_PAD, self.panel_rect.bottom - 36, 184, 26),
            text="Bot: OFF (B)",
            on_click=self.on_bot_toggle,
            style="glass",
            accent=(78, 92, 114, 215),
            font_size=11,
        )
        self.replan_btn = Button(
            rect=pygame.Rect(self.panel_rect.x + _PANEL_PAD + 192, self.panel_rect.bottom - 36, 92, 26),
            text="Re-Plan",
            on_click=self.on_replan,
            style="glass",
            accent=(78, 92, 114, 215),
            font_size=11,
        )

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if not self.game_state.ai_debug_enabled:
            return False
        self._mouse_pos = mouse_pos
        if self.bot_btn.handle_event(event, mouse_pos):
            return True
        if self.replan_btn.handle_event(event, mouse_pos):
            return True
        return False

    def update(self, mouse_pos: tuple[int, int]) -> None:
        if not self.game_state.ai_debug_enabled:
            return
        self._mouse_pos = mouse_pos
        self.bot_btn.text = "Bot: ON (B)" if self.game_state.bot_player_enabled else "Bot: OFF (B)"
        self.bot_btn.update_hover(mouse_pos)
        self.replan_btn.update_hover(mouse_pos)

    def render_world_vectors(self, surface: pygame.Surface, director: TrapDirector) -> None:
        if not self.game_state.ai_debug_enabled:
            return

        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)

        # 1. Verified solvable A* path
        path_pts = director.verified_path_points
        if len(path_pts) >= 2:
            pts = [p.as_int_tuple() for p in path_pts]
            pygame.draw.lines(overlay, (*_SAGE, 185), False, pts, 2)
            for i, p in enumerate(pts):
                r = 4 if (i == 0 or i == len(pts) - 1) else 2
                pygame.draw.circle(overlay, (*_SAGE, 225), p, r)

        # 2. Kalman predicted trajectory arc + landing reticle
        pred = director.predictor
        if len(pred.predicted_points) >= 2:
            ppts = pred.predicted_points
            for i in range(0, len(ppts) - 1, 2):
                pygame.draw.line(
                    overlay,
                    (*_CYAN, 220),
                    ppts[i].as_int_tuple(),
                    ppts[i + 1].as_int_tuple(),
                    2,
                )
            land = pred.predicted_landing.as_int_tuple()
            pygame.draw.circle(overlay, (*_CYAN, 225), land, 9, width=1)
            pygame.draw.line(overlay, (*_CYAN, 175), (land[0] - 13, land[1]), (land[0] + 13, land[1]), 1)
            pygame.draw.line(overlay, (*_CYAN, 175), (land[0], land[1] - 13), (land[0], land[1] + 13), 1)

        # 3. Active agent -> trap assignment lines
        for ag in director.agents:
            col = (*ag.get_accent_color(), 92)
            for tr in director.get_agent_traps(ag.agent_type):
                if tr.visible:
                    pygame.draw.line(overlay, col, ag.position.as_int_tuple(), tr.position.as_int_tuple(), 1)
                    pygame.draw.circle(overlay, (*ag.get_accent_color(), 185), tr.position.as_int_tuple(), 3)

        # 4. Moving platform patrol rails
        for pl in director.platforms:
            if pl.visible:
                a = (pl.home_position - pl.patrol_range).as_int_tuple()
                b = (pl.home_position + pl.patrol_range).as_int_tuple()
                pygame.draw.line(overlay, (*_CYAN, 115), a, b, 1)
                pygame.draw.circle(overlay, (*_GOLD, 210), pl.position.as_int_tuple(), 4)

        # 5. Stair manipulator bounding frame
        for st in director.stairs:
            if st.visible:
                r = pygame.Rect(int(st.position.x - 68), int(st.position.y - 42), 136, 84)
                pygame.draw.rect(overlay, (*_GOLD, 118), r, width=1)

        surface.blit(overlay, (0, 0))

    @staticmethod
    def _normalize_spike_arms(info: dict[str, Any]) -> list[dict[str, Any]]:
        raw = info.get("spike_arms")
        active_name = str(info.get("spike_arm", "Ambush"))
        fallback_sample = float(info.get("spike_sample", 0.5))
        arms: list[dict[str, Any]] = []
        if isinstance(raw, list) and len(raw) > 0:
            for idx, entry in enumerate(raw[:4]):
                if not isinstance(entry, dict):
                    continue
                name = str(entry.get("name", _DEFAULT_ARM_NAMES[idx % 4]))
                alpha = max(0.05, float(entry.get("alpha", 1.2)))
                beta = max(0.05, float(entry.get("beta", 1.2)))
                pulls = max(0, int(entry.get("pulls", 0)))
                hits = max(0, int(entry.get("hits", 0)))
                is_active = bool(entry.get("active", name == active_name))
                arms.append(
                    {
                        "name": name,
                        "alpha": alpha,
                        "beta": beta,
                        "pulls": pulls,
                        "hits": hits,
                        "active": is_active,
                    }
                )
        if not arms:
            for name in _DEFAULT_ARM_NAMES:
                is_active = name == active_name
                mu = clamp(fallback_sample, 0.05, 0.95) if is_active else 0.5
                arms.append(
                    {
                        "name": name,
                        "alpha": mu * 2.4,
                        "beta": (1.0 - mu) * 2.4,
                        "pulls": 0,
                        "hits": 0,
                        "active": is_active,
                    }
                )
        return arms

    @staticmethod
    def _normalize_fitness_history(info: dict[str, Any]) -> list[float]:
        raw = info.get("wall_fitness_history")
        vals: list[float] = []
        if isinstance(raw, list):
            for v in raw:
                try:
                    fv = float(v)
                    if not (math.isnan(fv) or math.isinf(fv)):
                        vals.append(clamp(fv, 0.0, 5.0))
                except (TypeError, ValueError):
                    continue
        if not vals:
            try:
                fb = float(info.get("wall_fit", 0.5))
                if math.isnan(fb) or math.isinf(fb):
                    fb = 0.5
            except (TypeError, ValueError):
                fb = 0.5
            vals = [clamp(fb, 0.0, 5.0)]
        return vals[-16:]

    @staticmethod
    def _short_strategy_label(strategy: str) -> str:
        clean = strategy.strip()
        if not clean:
            return "SYNC"
        words = clean.split()
        first = words[0].strip("-:/|")
        return first[:10] if len(first) <= 10 else first.split("-")[0][:10]

    @staticmethod
    def _draw_divider(surface: pygame.Surface, x: int, w: int, y: int) -> None:
        pygame.draw.line(surface, _HAIRLINE, (x, y), (x + w, y), 1)

    @staticmethod
    def _render_clipped_text(
        surface: pygame.Surface,
        text: str,
        font: pygame.font.Font,
        color: tuple[int, int, int],
        pos: tuple[int, int],
        max_w: int,
    ) -> None:
        s = text
        if font.size(s)[0] > max_w:
            while len(s) > 1 and font.size(s + "..")[0] > max_w:
                s = s[:-1]
            s += ".."
        surface.blit(font.render(s, True, color), pos)

    @staticmethod
    def _draw_utility_button(
        surface: pygame.Surface,
        btn: Button,
        font: pygame.font.Font,
        dot_color: tuple[int, int, int] | None = None,
    ) -> None:
        bg = (30, 38, 52, 235) if btn.hovered else (22, 27, 38, 225)
        border = (112, 128, 152, 230) if btn.hovered else (62, 74, 94, 215)
        if dot_color is not None:
            border = (*dot_color, 185) if not btn.hovered else (*dot_color, 235)
        r = btn.rect
        panel = pygame.Surface((r.w, r.h), pygame.SRCALPHA)
        pygame.draw.rect(panel, bg, pygame.Rect(0, 0, r.w, r.h), border_radius=4)
        pygame.draw.rect(panel, border, pygame.Rect(0, 0, r.w, r.h), width=1, border_radius=4)
        surface.blit(panel, r.topleft)

        fg = _TEXT_HI if btn.hovered or dot_color is not None else (196, 204, 216)
        ts = font.render(btn.text, True, fg)
        if dot_color is not None:
            total_w = 10 + ts.get_width()
            tx = r.centerx - total_w // 2
            pygame.draw.circle(surface, dot_color, (tx + 2, r.centery), 3)
            surface.blit(ts, (tx + 10, r.centery - ts.get_height() // 2))
        else:
            surface.blit(ts, ts.get_rect(center=r.center))

    def render_card(self, surface: pygame.Surface, director: TrapDirector, assets: AssetManager) -> None:
        if not self.game_state.ai_debug_enabled:
            return
        info = director.get_debug_telemetry()
        if not isinstance(info, dict):
            info = {}

        verified = bool(info.get("path_verified", True))
        strategy = str(info.get("strategy", "Sync")).strip() or "Sync"
        bot_on = bool(self.game_state.bot_player_enabled)
        bot_status = str(info.get("bot_status", "Pathing"))

        panel_h = 474 if bot_on else 460
        max_h = VIEWPORT_H - self.panel_rect.y - 12
        panel_h = min(panel_h, max_h)
        self.panel_rect.width = _PANEL_W
        self.panel_rect.x = VIEWPORT_W - _PANEL_W - 14
        self.panel_rect.height = panel_h

        self.bot_btn.rect = pygame.Rect(self.panel_rect.x + _PANEL_PAD, self.panel_rect.bottom - 35, 184, 25)
        self.replan_btn.rect = pygame.Rect(
            self.panel_rect.x + _PANEL_PAD + 192, self.panel_rect.bottom - 35, 92, 25
        )

        # Flat matte obsidian container (no glossy accent bar)
        panel = pygame.Surface((self.panel_rect.w, self.panel_rect.h), pygame.SRCALPHA)
        panel_box = pygame.Rect(0, 0, self.panel_rect.w, self.panel_rect.h)
        pygame.draw.rect(panel, _PANEL_BG, panel_box, border_radius=6)
        pygame.draw.rect(panel, _PANEL_BORDER, panel_box, width=1, border_radius=6)
        surface.blit(panel, self.panel_rect.topleft)

        f_hdr = assets.get_font("display", 12)
        f_sec = assets.get_font("display", 10)
        f_mono = assets.get_font("mono", 10)
        f_tiny = assets.get_font("mono", 9)

        px = self.panel_rect.x + _PANEL_PAD
        pr = self.panel_rect.right - _PANEL_PAD
        y = self.panel_rect.y

        # ---- Header ----
        surface.blit(f_hdr.render("AI INSPECTOR", True, _TEXT_HI), (px, y + 8))
        status_txt = "VERIFIED" if verified else "CHECKING"
        status_col = _SAGE if verified else _GOLD
        st_surf = f_tiny.render(status_txt, True, status_col)
        st_rect = st_surf.get_rect(topright=(pr, y + 9))
        surface.blit(st_surf, st_rect)
        pygame.draw.circle(surface, status_col, (st_rect.left - 7, st_rect.centery), 3)

        y += 26
        surface.blit(f_tiny.render("STRATEGY", True, _TEXT_FAINT), (px, y))
        strat_s = f_tiny.render(strategy, True, _GOLD)
        if strat_s.get_width() > _PANEL_INNER_W - 68:
            self._render_clipped_text(surface, strategy, f_tiny, _GOLD, (px + 64, y), _PANEL_INNER_W - 64)
        else:
            surface.blit(strat_s, strat_s.get_rect(topright=(pr, y)))

        y += 15
        self._draw_divider(surface, px, _PANEL_INNER_W, y)

        # ---- 1. Spike Bandit (Thompson Sampling dot-and-whisker plot) ----
        y += 6
        spike_arms = self._normalize_spike_arms(info)
        spike_sample = clamp(float(info.get("spike_sample", 0.5)), 0.0, 1.0)
        surface.blit(f_sec.render("SPIKE BANDIT", True, _TEXT_HI), (px, y))
        ts_meta = f_tiny.render(f"p={spike_sample:.2f}", True, _TEXT_DIM)
        surface.blit(ts_meta, ts_meta.get_rect(topright=(pr, y + 1)))
        y += 14

        rail_x = px + 60
        rail_w = 154
        rail_top = y + 3
        rail_bot = y + 16 * len(spike_arms) - 5
        # Shared subtle reference gridlines at 0.0 / 0.5 / 1.0
        for frac in (0.0, 0.5, 1.0):
            gx = rail_x + int(round(rail_w * frac))
            pygame.draw.line(surface, _GRID, (gx, rail_top), (gx, rail_bot), 1)

        for arm in spike_arms:
            name = str(arm["name"])[:9]
            alpha = float(arm["alpha"])
            beta = float(arm["beta"])
            pulls = int(arm["pulls"])
            hits = int(arm["hits"])
            active = bool(arm["active"])
            total = alpha + beta
            mean = alpha / total if total > 0.0 else 0.5
            variance = (alpha * beta) / (total * total * (total + 1.0)) if total > 0.0 else 0.0
            std = math.sqrt(max(0.0, variance))

            lbl_col = _GOLD if active else _TEXT_DIM
            surface.blit(f_tiny.render(name, True, lbl_col), (px, y + 1))

            cy = y + 7
            # 1px hairline rail
            pygame.draw.line(surface, _HAIRLINE, (rail_x, cy), (rail_x + rail_w, cy), 1)
            # Horizontal +-1 sigma uncertainty whisker
            lo_x = rail_x + int(round(rail_w * clamp(mean - std, 0.0, 1.0)))
            hi_x = rail_x + int(round(rail_w * clamp(mean + std, 0.0, 1.0)))
            w_col = _GOLD if active else _SLATE_BAR
            pygame.draw.line(surface, w_col, (lo_x, cy), (hi_x, cy), 2 if active else 1)
            pygame.draw.line(surface, w_col, (lo_x, cy - 3), (lo_x, cy + 3), 1)
            pygame.draw.line(surface, w_col, (hi_x, cy - 3), (hi_x, cy + 3), 1)
            # Posterior mean dot
            mx = rail_x + int(round(rail_w * clamp(mean, 0.0, 1.0)))
            dot_col = _GOLD if active else _TEXT_DIM
            pygame.draw.circle(surface, dot_col, (mx, cy), 3)
            if active:
                pygame.draw.circle(surface, _TEXT_HI, (mx, cy), 1)

            stat_txt = f"{mean:.2f} {hits:>2}/{pulls:<2}"
            st_s = f_tiny.render(stat_txt, True, _TEXT_HI if active else _TEXT_DIM)
            surface.blit(st_s, st_s.get_rect(topright=(pr, y + 1)))
            y += 15

        for frac, lbl in ((0.0, "0.0"), (0.5, "0.5"), (1.0, "1.0")):
            ax = rail_x + int(round(rail_w * frac))
            ls = f_tiny.render(lbl, True, _TEXT_FAINT)
            if frac == 0.0:
                surface.blit(ls, (ax, y - 1))
            elif frac == 1.0:
                surface.blit(ls, ls.get_rect(topright=(ax, y - 1)))
            else:
                surface.blit(ls, ls.get_rect(midtop=(ax, y - 1)))

        y += 12
        self._draw_divider(surface, px, _PANEL_INNER_W, y)

        # ---- 2. Wall GA (hairline sparkline + single genome row) ----
        y += 6
        wall_gen = int(info.get("wall_gen", 1))
        wall_fit = clamp(float(info.get("wall_fit", 0.5)), 0.0, 5.0)
        hist = self._normalize_fitness_history(info)
        genome = info.get("wall_genome") if isinstance(info.get("wall_genome"), dict) else {}

        surface.blit(f_sec.render("WALL GA", True, _TEXT_HI), (px, y))
        gm_s = f_tiny.render(f"G{wall_gen}  best {wall_fit:.2f}", True, _GOLD)
        surface.blit(gm_s, gm_s.get_rect(topright=(pr, y + 1)))
        y += 14

        y_max = min(5.0, max(1.0, math.ceil(max(max(hist), wall_fit) * 2.0) / 2.0))
        axis_lbl_w = 24
        spark_rect = pygame.Rect(px + axis_lbl_w, y, _PANEL_INNER_W - axis_lbl_w, 46)
        self._spark_rect = spark_rect
        pygame.draw.rect(surface, _PLOT_BG, spark_rect)

        for frac in (0.0, 0.5, 1.0):
            y_val = y_max * frac
            gy = spark_rect.bottom - 5 - int(round((spark_rect.h - 10) * frac))
            pygame.draw.line(surface, _GRID, (spark_rect.x + 1, gy), (spark_rect.right - 2, gy), 1)
            yl = f_tiny.render(f"{y_val:.1f}", True, _TEXT_FAINT)
            surface.blit(yl, yl.get_rect(midright=(spark_rect.x - 4, gy)))

        n_pts = len(hist)
        plot_pts: list[tuple[int, int]] = []
        for idx, val in enumerate(hist):
            if n_pts == 1:
                sx = spark_rect.centerx
            else:
                sx = spark_rect.x + 6 + int(round((spark_rect.w - 12) * (idx / (n_pts - 1))))
            sy = spark_rect.bottom - 5 - int(round((spark_rect.h - 10) * clamp(val / y_max, 0.0, 1.0)))
            plot_pts.append((sx, sy))

        if len(plot_pts) >= 2:
            pygame.draw.lines(surface, _GOLD, False, plot_pts, 2)
        elif plot_pts:
            pygame.draw.line(
                surface, _GOLD, (spark_rect.x + 6, plot_pts[0][1]), (spark_rect.right - 6, plot_pts[0][1]), 2
            )

        # Hollow peak marker + tiny latest point
        peak_idx = max(range(n_pts), key=lambda i: hist[i])
        peak_pt = plot_pts[peak_idx]
        pygame.draw.circle(surface, _PLOT_BG, peak_pt, 4)
        pygame.draw.circle(surface, _GOLD, peak_pt, 3, width=1)
        pygame.draw.circle(surface, _TEXT_HI, plot_pts[-1], 2)

        if spark_rect.collidepoint(self._mouse_pos) and n_pts >= 1:
            mx_rel = clamp((self._mouse_pos[0] - (spark_rect.x + 6)) / max(1, spark_rect.w - 12), 0.0, 1.0)
            hi = int(round(mx_rel * (n_pts - 1))) if n_pts > 1 else 0
            hx, hy = plot_pts[hi]
            pygame.draw.line(surface, _TEXT_FAINT, (hx, spark_rect.y + 1), (hx, spark_rect.bottom - 2), 1)
            pygame.draw.circle(surface, _TEXT_HI, (hx, hy), 3, width=1)
            tip_s = f_tiny.render(f"#{hi + 1} {hist[hi]:.2f}", True, _TEXT_HI)
            max_tx = spark_rect.right - tip_s.get_width() - 3
            tip_x = min(max_tx, max(spark_rect.x + 3, hx - tip_s.get_width() // 2))
            surface.blit(tip_s, (tip_x, spark_rect.y + 2))

        pygame.draw.rect(surface, _HAIRLINE, spark_rect, width=1)
        y += spark_rect.h + 4

        rng_m = float(genome.get("range_mult", 1.0))
        tel_m = float(genome.get("telegraph_scale", 1.0))
        cmb_w = float(genome.get("combo_weight", 1.0))
        led_t = float(genome.get("lead_time", 0.16))
        g_line = f"rng {rng_m:.2f}  tel {tel_m:.2f}  cmb {cmb_w:.2f}  lead {led_t:.2f}s"
        surface.blit(f_tiny.render(g_line, True, _TEXT_DIM), (px, y))

        y += 14
        self._draw_divider(surface, px, _PANEL_INNER_W, y)

        # ---- 3. Platform Control (Kalman line + 4 hairline fuzzy meters) ----
        y += 6
        kalman = info.get("kalman") if isinstance(info.get("kalman"), dict) else {}
        fuzzy = info.get("fuzzy") if isinstance(info.get("fuzzy"), dict) else {}
        f_mode = str(fuzzy.get("mode", info.get("platform_mode", "PATROL"))).upper()
        has_land = bool(kalman.get("has_landing", False))
        kvx = float(kalman.get("vx", 0.0))
        kvy = float(kalman.get("vy", 0.0))
        kttl = float(kalman.get("ttl", 0.0))
        kgain = clamp(float(kalman.get("gain_pos", 0.0)), 0.0, 1.0)
        kerr = max(0.0, float(kalman.get("innovation_px", 0.0)))

        surface.blit(f_sec.render("PLATFORM", True, _TEXT_HI), (px, y))
        mode_col = _CYAN if f_mode == "PATROL" else _GOLD
        ms = f_tiny.render(f_mode, True, mode_col)
        surface.blit(ms, ms.get_rect(topright=(pr, y + 1)))
        y += 13

        ttl_str = f"{kttl:.2f}s" if has_land else "--"
        k_line = f"v {kvx:+.0f},{kvy:+.0f}  ttl {ttl_str}  K {kgain:.2f}  e {kerr:.0f}px"
        surface.blit(f_tiny.render(k_line, True, _TEXT_DIM), (px, y))
        y += 14

        mu_rows = (
            ("land", clamp(float(fuzzy.get("mu_land", 0.0)), 0.0, 1.0), _CYAN, None),
            ("air", clamp(float(fuzzy.get("mu_air", 0.0)), 0.0, 1.0), _CYAN, None),
            ("near", clamp(float(fuzzy.get("mu_near", 0.0)), 0.0, 1.0), _CYAN, None),
            ("disrupt", clamp(float(fuzzy.get("disrupt", 0.0)), 0.0, 1.0), _TERRA, 0.32),
        )
        mbar_x = px + 48
        mbar_w = _PANEL_INNER_W - 82
        for m_lbl, m_val, active_col, thresh in mu_rows:
            is_trip = thresh is not None and m_val > thresh
            surface.blit(f_tiny.render(m_lbl, True, _TEXT_DIM), (px, y - 1))
            brect = pygame.Rect(mbar_x, y + 2, mbar_w, 4)
            pygame.draw.rect(surface, _GRID, brect)
            fw = int(round(brect.w * m_val))
            if fw > 0:
                fill_col = active_col if (thresh is None or is_trip) else _SLATE_BAR
                pygame.draw.rect(surface, fill_col, pygame.Rect(brect.x, brect.y, fw, brect.h))
            if thresh is not None:
                tx = brect.x + int(round(brect.w * thresh))
                pygame.draw.line(surface, _GOLD, (tx, brect.y - 2), (tx, brect.bottom + 1), 1)
            val_col = _TERRA if is_trip else _TEXT_DIM
            vs = f_tiny.render(f"{m_val:.2f}", True, val_col)
            surface.blit(vs, vs.get_rect(topright=(pr, y - 1)))
            y += 12

        y += 3
        self._draw_divider(surface, px, _PANEL_INNER_W, y)

        # ---- 4. Stair MCTS (UCB1 visit bars) ----
        y += 6
        stair_cfg = str(info.get("stair_config", "Full Steps"))
        stair_score = float(info.get("stair_score", 0.0))
        raw_visits = info.get("stair_visits")
        visits = [0] * 5
        if isinstance(raw_visits, list):
            for i in range(min(5, len(raw_visits))):
                try:
                    visits[i] = max(0, int(raw_visits[i]))
                except (TypeError, ValueError):
                    visits[i] = 0

        surface.blit(f_sec.render("STAIR MCTS", True, _TEXT_HI), (px, y))
        mc_s = f_tiny.render(f"{stair_cfg}  Q={stair_score:.2f}", True, _GOLD)
        surface.blit(mc_s, mc_s.get_rect(topright=(pr, y + 1)))
        y += 14

        chart_rect = pygame.Rect(px, y, _PANEL_INNER_W, 44)
        pygame.draw.rect(surface, _PLOT_BG, chart_rect)
        base_y = chart_rect.bottom - 13
        pygame.draw.line(surface, _HAIRLINE, (chart_rect.x + 2, base_y), (chart_rect.right - 2, base_y), 1)

        max_v = max(1, max(visits))
        slot_w = (_PANEL_INNER_W - 10) // 5
        self._stair_bar_rects.clear()
        hover_idx = -1
        for i in range(5):
            bx = chart_rect.x + 5 + i * slot_w + 8
            bw = max(14, slot_w - 16)
            bh = int(round((visits[i] / max_v) * 18)) if visits[i] > 0 else 1
            brect = pygame.Rect(bx, base_y - bh, bw, bh)
            hit_rect = pygame.Rect(chart_rect.x + 5 + i * slot_w, chart_rect.y, slot_w, chart_rect.h)
            self._stair_bar_rects.append(hit_rect)
            is_sel = _STAIR_FULL_NAMES[i].lower() == stair_cfg.lower() or stair_cfg.lower().startswith(
                _STAIR_SHORT_NAMES[i].lower()
            )
            if hit_rect.collidepoint(self._mouse_pos):
                hover_idx = i
            bcol = _GOLD if is_sel else _SLATE_BAR
            if hover_idx == i:
                bcol = _TEXT_HI
            pygame.draw.rect(surface, bcol, brect)
            cnt_s = f_tiny.render(str(visits[i]), True, _TEXT_HI if is_sel else _TEXT_DIM)
            surface.blit(cnt_s, cnt_s.get_rect(midbottom=(brect.centerx, brect.y - 1)))
            nl_s = f_tiny.render(_STAIR_SHORT_NAMES[i], True, _GOLD if is_sel else _TEXT_FAINT)
            surface.blit(nl_s, nl_s.get_rect(midtop=(brect.centerx, base_y + 1)))

        if hover_idx >= 0:
            ht_s = f_tiny.render(f"{_STAIR_FULL_NAMES[hover_idx]}: {visits[hover_idx]}", True, _TEXT_HI)
            pw_h = ht_s.get_width() + 8
            tip_r = pygame.Rect(chart_rect.right - pw_h - 2, chart_rect.y + 2, pw_h, 12)
            pygame.draw.rect(surface, (24, 30, 42), tip_r)
            surface.blit(ht_s, (tip_r.x + 4, tip_r.y + 1))

        pygame.draw.rect(surface, _HAIRLINE, chart_rect, width=1)
        y += chart_rect.h + 6
        self._draw_divider(surface, px, _PANEL_INNER_W, y)

        # ---- 5. A* Fairness Gate ----
        y += 6
        approved = max(0, int(info.get("approved", 0)))
        vetoed = max(0, int(info.get("vetoed", 0)))
        verify_ms = max(0.0, float(info.get("verify_ms", 0.0)))
        total_chk = approved + vetoed
        app_rate = (approved / total_chk) if total_chk > 0 else 1.0

        surface.blit(f_sec.render("FAIRNESS GATE", True, _TEXT_HI), (px, y))
        fm_s = f_tiny.render(f"{approved} ok  {vetoed} veto  {verify_ms:.1f}ms", True, _TEXT_DIM)
        surface.blit(fm_s, fm_s.get_rect(topright=(pr, y + 1)))
        y += 14

        ab_rect = pygame.Rect(px, y + 2, _PANEL_INNER_W - 44, 5)
        pygame.draw.rect(surface, _GRID, ab_rect)
        if total_chk > 0:
            ok_w = int(round(ab_rect.w * app_rate))
            veto_w = ab_rect.w - ok_w
            if ok_w > 0:
                pygame.draw.rect(surface, _SAGE, pygame.Rect(ab_rect.x, ab_rect.y, ok_w, ab_rect.h))
            if veto_w > 0:
                pygame.draw.rect(
                    surface, _TERRA, pygame.Rect(ab_rect.x + ok_w, ab_rect.y, veto_w, ab_rect.h)
                )
        else:
            pygame.draw.rect(surface, (62, 92, 78), ab_rect)

        pct_s = f_mono.render(f"{app_rate * 100.0:5.1f}%", True, _SAGE if app_rate >= 0.6 else _GOLD)
        surface.blit(pct_s, pct_s.get_rect(midright=(pr, ab_rect.centery)))
        y += 14

        if bot_on:
            self._render_clipped_text(surface, f"BOT  {bot_status}", f_tiny, _CYAN, (px, y), _PANEL_INNER_W)
            y += 13

        # Inline vector key
        lx = px
        for scol, slbl in ((_CYAN, "Arc"), (_SAGE, "Path"), (_GOLD, "Stairs")):
            pygame.draw.line(surface, scol, (lx, y + 5), (lx + 10, y + 5), 2)
            ls = f_tiny.render(slbl, True, _TEXT_FAINT)
            surface.blit(ls, (lx + 13, y))
            lx += 13 + ls.get_width() + 12

        # Assert clean separation line above footer controls
        self._draw_divider(surface, px, _PANEL_INNER_W, self.bot_btn.rect.top - 8)

        # Flat understated footer utility buttons
        self._draw_utility_button(surface, self.bot_btn, f_tiny, _SAGE if bot_on else None)
        self._draw_utility_button(surface, self.replan_btn, f_tiny, None)
