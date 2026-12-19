"""Visual AI Debug View & Engineered Telemetry HUD overlay."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Callable

import pygame

from ..config import CYAN_ACCENT, DANGER_ACCENT, EMERALD_ACCENT, GOLD_ACCENT, VIEWPORT_H, VIEWPORT_W
from ..math_utils import clamp
from .widgets import Button, draw_glass_panel

if TYPE_CHECKING:
    from ..assets import AssetManager
    from ..director import TrapDirector
    from ..game_state import GameState

_DEFAULT_ARM_NAMES = ("Preempt", "Ambush", "LateBait", "ApexCatch")
_STAIR_SHORT_NAMES = ("Full", "Gap", "High", "Drop", "Stag")
_STAIR_FULL_NAMES = ("Full Steps", "Mid-Gap", "High-Shift", "Drop-Lead", "Staggered")
_PANEL_W = 344
_PANEL_PAD = 12
_PANEL_INNER_W = _PANEL_W - _PANEL_PAD * 2
_PANEL_BG = (11, 16, 26, 238)
_PANEL_BORDER = (66, 199, 235, 205)
_INSET_BG = (8, 12, 20)
_GRID_LINE = (38, 52, 74)
_DIVIDER = (52, 70, 96)
_TEXT_HI = (232, 240, 250)
_TEXT_DIM = (142, 160, 184)
_PURPLE = (214, 158, 250)
_AMBER = (250, 189, 71)


class AIDebugOverlay:
    """Renders verified A* path, Kalman trajectory arc, agent vectors, and telemetry dashboard."""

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

        self.panel_rect = pygame.Rect(VIEWPORT_W - _PANEL_W - 14, 56, _PANEL_W, 496)
        self.bot_btn = Button(
            rect=pygame.Rect(self.panel_rect.x + _PANEL_PAD, self.panel_rect.bottom - 40, 198, 30),
            text="Bot: OFF (B)",
            on_click=self.on_bot_toggle,
            style="gold",
            font_size=12,
        )
        self.replan_btn = Button(
            rect=pygame.Rect(self.panel_rect.x + _PANEL_PAD + 206, self.panel_rect.bottom - 40, 114, 30),
            text="Re-Plan",
            on_click=self.on_replan,
            style="glass",
            accent=(71, 219, 250, 215),
            font_size=12,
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

        # 1. Verified Solvable Path (Emerald polyline + waypoint dots)
        path_pts = director.verified_path_points
        if len(path_pts) >= 2:
            pts = [p.as_int_tuple() for p in path_pts]
            pygame.draw.lines(overlay, (61, 235, 168, 200), False, pts, 3)
            for i, p in enumerate(pts):
                r = 5 if (i == 0 or i == len(pts) - 1) else 3
                pygame.draw.circle(overlay, (87, 250, 189, 230), p, r)

        # 2. Predicted Player Trajectory Arc (Cyan dashed curve + landing reticle)
        pred = director.predictor
        if len(pred.predicted_points) >= 2:
            ppts = pred.predicted_points
            for i in range(0, len(ppts) - 1, 2):
                pygame.draw.line(
                    overlay,
                    (66, 224, 255, 230),
                    ppts[i].as_int_tuple(),
                    ppts[i + 1].as_int_tuple(),
                    3,
                )
            land = pred.predicted_landing.as_int_tuple()
            pygame.draw.circle(overlay, (66, 224, 255, 240), land, 11, width=2)
            pygame.draw.line(
                overlay, (66, 224, 255, 190), (land[0] - 15, land[1]), (land[0] + 15, land[1]), 1
            )
            pygame.draw.line(
                overlay, (66, 224, 255, 190), (land[0], land[1] - 15), (land[0], land[1] + 15), 1
            )

        # 3. Active Agent -> Trap Decision Vectors
        for ag in director.agents:
            col = (*ag.get_accent_color(), 110)
            for tr in director.get_agent_traps(ag.agent_type):
                if tr.visible:
                    pygame.draw.line(overlay, col, ag.position.as_int_tuple(), tr.position.as_int_tuple(), 2)
                    pygame.draw.circle(overlay, (*ag.get_accent_color(), 205), tr.position.as_int_tuple(), 4)

        # 4. Moving Platform rails
        for pl in director.platforms:
            if pl.visible:
                a = (pl.home_position - pl.patrol_range).as_int_tuple()
                b = (pl.home_position + pl.patrol_range).as_int_tuple()
                pygame.draw.line(overlay, (82, 219, 245, 128), a, b, 2)
                pygame.draw.circle(overlay, (250, 199, 77, 220), pl.position.as_int_tuple(), 5)

        # 5. Stair Manipulator bounding zone
        for st in director.stairs:
            if st.visible:
                r = pygame.Rect(int(st.position.x - 68), int(st.position.y - 42), 136, 84)
                pygame.draw.rect(overlay, (214, 158, 250, 145), r, width=2)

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
    def _draw_pill(
        surface: pygame.Surface,
        rect: pygame.Rect,
        text: str,
        font: pygame.font.Font,
        fg: tuple[int, int, int],
        bg: tuple[int, int, int, int],
        border: tuple[int, int, int, int],
    ) -> None:
        pill = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
        pygame.draw.rect(pill, bg, pygame.Rect(0, 0, rect.w, rect.h), border_radius=rect.h // 2)
        pygame.draw.rect(pill, border, pygame.Rect(0, 0, rect.w, rect.h), width=1, border_radius=rect.h // 2)
        surface.blit(pill, rect.topleft)
        ts = font.render(text, True, fg)
        surface.blit(ts, ts.get_rect(center=rect.center))

    @staticmethod
    def _draw_divider(surface: pygame.Surface, x: int, w: int, y: int) -> None:
        pygame.draw.line(surface, _DIVIDER, (x, y), (x + w, y), 1)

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

    def render_card(self, surface: pygame.Surface, director: TrapDirector, assets: AssetManager) -> None:
        if not self.game_state.ai_debug_enabled:
            return
        info = director.get_debug_telemetry()
        if not isinstance(info, dict):
            info = {}

        verified = bool(info.get("path_verified", True))
        strategy = str(info.get("strategy", "Sync")).upper()
        bot_on = bool(self.game_state.bot_player_enabled)
        bot_status = str(info.get("bot_status", "Pathing"))

        panel_h = 510 if bot_on else 496
        max_h = VIEWPORT_H - self.panel_rect.y - 12
        panel_h = min(panel_h, max_h)
        self.panel_rect.width = _PANEL_W
        self.panel_rect.x = VIEWPORT_W - _PANEL_W - 14
        self.panel_rect.height = panel_h

        self.bot_btn.rect = pygame.Rect(self.panel_rect.x + _PANEL_PAD, self.panel_rect.bottom - 39, 198, 29)
        self.replan_btn.rect = pygame.Rect(
            self.panel_rect.x + _PANEL_PAD + 206, self.panel_rect.bottom - 39, 114, 29
        )

        draw_glass_panel(
            surface,
            self.panel_rect,
            bg_rgba=_PANEL_BG,
            border_rgba=_PANEL_BORDER,
            radius=9,
            top_accent=True,
        )

        f_disp = assets.get_font("display", 14)
        f_btn = assets.get_font("display", 12)
        f_sec = assets.get_font("display", 10)
        f_mono = assets.get_font("mono", 10)
        f_tiny = assets.get_font("mono", 9)

        px = self.panel_rect.x + _PANEL_PAD
        pr = self.panel_rect.right - _PANEL_PAD
        y = self.panel_rect.y

        # ---- Header ----
        surface.blit(f_disp.render("AI TELEMETRY", True, CYAN_ACCENT), (px, y + 9))
        pill_txt = "PATH VERIFIED" if verified else "RE-CHECKING"
        pill_fg = EMERALD_ACCENT if verified else _AMBER
        pill_bg = (14, 48, 38, 225) if verified else (54, 40, 14, 225)
        pill_br = (87, 240, 173, 210) if verified else (250, 189, 71, 210)
        pw = f_tiny.size(pill_txt)[0] + 14
        pill_rect = pygame.Rect(pr - pw, y + 9, pw, 18)
        self._draw_pill(surface, pill_rect, pill_txt, f_tiny, pill_fg, pill_bg, pill_br)

        # Compact strategy badge tucked right after title (word-boundary safe)
        strat_lbl = self._short_strategy_label(strategy)
        sw = f_tiny.size(strat_lbl)[0] + 10
        strat_x = px + f_disp.size("AI TELEMETRY")[0] + 8
        if strat_x + sw < pr - pw - 6:
            self._draw_pill(
                surface,
                pygame.Rect(strat_x, y + 10, sw, 16),
                strat_lbl,
                f_tiny,
                GOLD_ACCENT,
                (38, 32, 16, 220),
                (219, 179, 77, 170),
            )

        y += 33
        self._draw_divider(surface, px, _PANEL_INNER_W, y)

        # ---- 1. Thompson Sampling (Spikes) ----
        y += 6
        spike_arms = self._normalize_spike_arms(info)
        spike_sample = clamp(float(info.get("spike_sample", 0.5)), 0.0, 1.0)
        surface.blit(f_sec.render("THOMPSON SAMPLING", True, _TEXT_HI), (px, y))
        ts_meta = f"SPIKES  p={spike_sample:.2f}"
        tm_s = f_tiny.render(ts_meta, True, _TEXT_DIM)
        surface.blit(tm_s, tm_s.get_rect(topright=(pr, y + 1)))
        y += 15

        bar_x = px + 62
        bar_w = 172
        bar_h = 12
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

            lbl_col = GOLD_ACCENT if active else _TEXT_DIM
            surface.blit(f_mono.render(name, True, lbl_col), (px, y))

            trect = pygame.Rect(bar_x, y + 1, bar_w, bar_h)
            pygame.draw.rect(surface, _INSET_BG, trect, border_radius=3)
            # Subtle quarter grid ticks
            for frac in (0.25, 0.5, 0.75):
                gx = trect.x + int(round(trect.w * frac))
                pygame.draw.line(surface, _GRID_LINE, (gx, trect.y + 1), (gx, trect.bottom - 2), 1)

            fill_w = max(2, int(round((trect.w - 2) * clamp(mean, 0.0, 1.0))))
            bar_col = (242, 92, 79) if active else (76, 114, 152)
            pygame.draw.rect(
                surface, bar_col, pygame.Rect(trect.x + 1, trect.y + 1, fill_w, trect.h - 2), border_radius=2
            )

            # ±1σ Beta posterior uncertainty whisker
            lo_x = trect.x + 1 + int(round((trect.w - 2) * clamp(mean - std, 0.0, 1.0)))
            hi_x = trect.x + 1 + int(round((trect.w - 2) * clamp(mean + std, 0.0, 1.0)))
            cy = trect.centery
            w_col = (255, 224, 145) if active else (164, 194, 224)
            pygame.draw.line(surface, w_col, (lo_x, cy), (hi_x, cy), 1)
            pygame.draw.line(surface, w_col, (lo_x, cy - 3), (lo_x, cy + 3), 1)
            pygame.draw.line(surface, w_col, (hi_x, cy - 3), (hi_x, cy + 3), 1)

            # Exact posterior mean tick marker
            mx = trect.x + 1 + int(round((trect.w - 2) * clamp(mean, 0.0, 1.0)))
            m_col = (255, 255, 255) if active else _TEXT_HI
            pygame.draw.line(surface, m_col, (mx, trect.y), (mx, trect.bottom - 1), 2)

            bdr_col = GOLD_ACCENT if active else (50, 66, 90)
            pygame.draw.rect(surface, bdr_col, trect, width=1, border_radius=3)

            stat_txt = f"{mean:.2f} {hits:>2}/{pulls:<2}"
            st_s = f_tiny.render(stat_txt, True, _TEXT_HI if active else _TEXT_DIM)
            surface.blit(st_s, st_s.get_rect(topright=(pr, y + 1)))
            y += 17

        # Micro x-axis tick marks under Beta tracks
        for frac, lbl in ((0.0, "0"), (0.5, "0.5"), (1.0, "1.0")):
            ax = bar_x + int(round(bar_w * frac))
            ls = f_tiny.render(lbl, True, (104, 122, 146))
            if frac == 0.0:
                surface.blit(ls, (ax, y - 1))
            elif frac == 1.0:
                surface.blit(ls, ls.get_rect(topright=(ax, y - 1)))
            else:
                surface.blit(ls, ls.get_rect(midtop=(ax, y - 1)))
        y += 12
        self._draw_divider(surface, px, _PANEL_INNER_W, y)

        # ---- 2. Genetic Algorithm (Walls) ----
        y += 6
        wall_gen = int(info.get("wall_gen", 1))
        wall_fit = clamp(float(info.get("wall_fit", 0.5)), 0.0, 5.0)
        hist = self._normalize_fitness_history(info)
        genome = info.get("wall_genome") if isinstance(info.get("wall_genome"), dict) else {}

        surface.blit(f_sec.render("GENETIC ALGORITHM", True, _TEXT_HI), (px, y))
        ga_meta = f"WALLS  G{wall_gen}  F={wall_fit:.2f}"
        gm_s = f_tiny.render(ga_meta, True, GOLD_ACCENT)
        surface.blit(gm_s, gm_s.get_rect(topright=(pr, y + 1)))
        y += 15

        # Left: calibrated sparkline plot with auto-scaled axes & peak marker
        y_max = max(1.0, math.ceil(max(max(hist), wall_fit) * 2.0) / 2.0)
        y_max = min(5.0, y_max)
        axis_lbl_w = 24
        spark_w = 174
        spark_h = 58
        spark_rect = pygame.Rect(px + axis_lbl_w, y, spark_w, spark_h)
        self._spark_rect = spark_rect
        pygame.draw.rect(surface, _INSET_BG, spark_rect, border_radius=4)

        for frac in (0.0, 0.5, 1.0):
            y_val = y_max * frac
            gy = spark_rect.bottom - 5 - int(round((spark_rect.h - 10) * frac))
            pygame.draw.line(surface, _GRID_LINE, (spark_rect.x + 1, gy), (spark_rect.right - 2, gy), 1)
            yl = f_tiny.render(f"{y_val:.1f}", True, (104, 122, 146))
            surface.blit(yl, yl.get_rect(midright=(spark_rect.x - 3, gy)))

        n_pts = len(hist)
        plot_pts: list[tuple[int, int]] = []
        for idx, val in enumerate(hist):
            if n_pts == 1:
                sx = spark_rect.centerx
            else:
                sx = spark_rect.x + 6 + int(round((spark_rect.w - 12) * (idx / (n_pts - 1))))
            norm_val = clamp(val / y_max, 0.0, 1.0)
            sy = spark_rect.bottom - 5 - int(round((spark_rect.h - 10) * norm_val))
            plot_pts.append((sx, sy))

        if len(plot_pts) >= 2:
            # Shaded area under curve
            area = pygame.Surface((spark_rect.w, spark_rect.h), pygame.SRCALPHA)
            rel_pts = [(pt[0] - spark_rect.x, pt[1] - spark_rect.y) for pt in plot_pts]
            poly = [(rel_pts[0][0], spark_rect.h - 5), *rel_pts, (rel_pts[-1][0], spark_rect.h - 5)]
            pygame.draw.polygon(area, (242, 201, 87, 36), poly)
            surface.blit(area, spark_rect.topleft)
            pygame.draw.lines(surface, GOLD_ACCENT, False, plot_pts, 2)
        elif plot_pts:
            pygame.draw.line(
                surface,
                GOLD_ACCENT,
                (spark_rect.x + 6, plot_pts[0][1]),
                (spark_rect.right - 6, plot_pts[0][1]),
                2,
            )

        # Peak marker dot
        peak_idx = max(range(n_pts), key=lambda i: hist[i])
        peak_pt = plot_pts[peak_idx]
        pygame.draw.circle(surface, EMERALD_ACCENT, peak_pt, 4)
        pygame.draw.circle(surface, _INSET_BG, peak_pt, 2)

        # Latest point dot
        last_pt = plot_pts[-1]
        pygame.draw.circle(surface, (255, 240, 175), last_pt, 3)

        # Interactive hover crosshair over sparkline
        if spark_rect.collidepoint(self._mouse_pos) and n_pts >= 1:
            mx_rel = clamp((self._mouse_pos[0] - (spark_rect.x + 6)) / max(1, spark_rect.w - 12), 0.0, 1.0)
            hi = int(round(mx_rel * (n_pts - 1))) if n_pts > 1 else 0
            hx, hy = plot_pts[hi]
            pygame.draw.line(surface, (112, 168, 212), (hx, spark_rect.y + 2), (hx, spark_rect.bottom - 2), 1)
            pygame.draw.circle(surface, CYAN_ACCENT, (hx, hy), 4, width=1)
            tip = f"#{hi + 1}: {hist[hi]:.2f}"
            tip_s = f_tiny.render(tip, True, CYAN_ACCENT)
            max_tx = spark_rect.right - tip_s.get_width() - 3
            tip_x = min(max_tx, max(spark_rect.x + 3, hx - tip_s.get_width() // 2))
            surface.blit(tip_s, (tip_x, spark_rect.y + 2))

        pygame.draw.rect(surface, (52, 68, 92), spark_rect, width=1, border_radius=4)

        # Right: compact genome matrix
        gx = spark_rect.right + 8
        gw = pr - gx
        g_box = pygame.Rect(gx, y, gw, spark_h)
        pygame.draw.rect(surface, _INSET_BG, g_box, border_radius=4)
        pygame.draw.rect(surface, (48, 64, 88), g_box, width=1, border_radius=4)
        g_rows = (
            ("RNG", f"{float(genome.get('range_mult', 1.0)):.2f}x", (110, 174, 240)),
            ("TEL", f"{float(genome.get('telegraph_scale', 1.0)):.2f}x", _AMBER),
            ("CMB", f"{float(genome.get('combo_weight', 1.0)):.2f}", _PURPLE),
            ("LED", f"{float(genome.get('lead_time', 0.16)):.2f}s", EMERALD_ACCENT),
        )
        gy = g_box.y + 3
        for k, v, col in g_rows:
            surface.blit(f_tiny.render(k, True, _TEXT_DIM), (g_box.x + 6, gy))
            vs = f_tiny.render(v, True, col)
            surface.blit(vs, vs.get_rect(topright=(g_box.right - 6, gy)))
            gy += 13

        y += spark_h + 7
        self._draw_divider(surface, px, _PANEL_INNER_W, y)

        # ---- 3. Kalman Filter + Fuzzy Logic (Platforms) ----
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

        surface.blit(f_sec.render("KALMAN + FUZZY", True, _TEXT_HI), (px, y))
        mode_col = CYAN_ACCENT if f_mode == "PATROL" else _AMBER
        mode_bg = (14, 38, 52, 225) if f_mode == "PATROL" else (58, 38, 12, 225)
        mw = f_tiny.size(f_mode)[0] + 12
        self._draw_pill(
            surface,
            pygame.Rect(pr - mw, y - 2, mw, 15),
            f_mode,
            f_tiny,
            mode_col,
            mode_bg,
            (*mode_col, 200),
        )
        y += 16

        # 5 calibrated Kalman numeric cells
        chips = (
            ("VX", f"{kvx:+.0f}", CYAN_ACCENT),
            ("VY", f"{kvy:+.0f}", CYAN_ACCENT),
            ("TTL", f"{kttl:.2f}s" if has_land else "--", EMERALD_ACCENT if has_land else _TEXT_DIM),
            ("GAIN", f"{kgain:.2f}", GOLD_ACCENT),
            ("ERR", f"{kerr:.0f}px", DANGER_ACCENT if kerr > 18.0 else _TEXT_HI),
        )
        gap = 4
        chip_w = (_PANEL_INNER_W - gap * (len(chips) - 1)) // len(chips)
        cx = px
        for label, val, vcol in chips:
            crect = pygame.Rect(cx, y, chip_w, 28)
            pygame.draw.rect(surface, _INSET_BG, crect, border_radius=3)
            pygame.draw.rect(surface, (46, 62, 86), crect, width=1, border_radius=3)
            ls = f_tiny.render(label, True, _TEXT_DIM)
            vs = f_tiny.render(val, True, vcol)
            surface.blit(ls, (crect.x + 4, crect.y + 1))
            surface.blit(vs, (crect.x + 4, crect.y + 13))
            cx += chip_w + gap
        y += 34

        # 3 Fuzzy membership gauges (ASCII-safe labels)
        mu_items = (
            ("mu_land", clamp(float(fuzzy.get("mu_land", 0.0)), 0.0, 1.0), EMERALD_ACCENT),
            ("mu_air", clamp(float(fuzzy.get("mu_air", 0.0)), 0.0, 1.0), CYAN_ACCENT),
            ("mu_near", clamp(float(fuzzy.get("mu_near", 0.0)), 0.0, 1.0), _AMBER),
        )
        g_gap = 6
        gw3 = (_PANEL_INNER_W - g_gap * 2) // 3
        gx = px
        for m_lbl, m_val, m_col in mu_items:
            surface.blit(f_tiny.render(m_lbl, True, _TEXT_DIM), (gx, y))
            mv_s = f_tiny.render(f"{m_val:.2f}", True, _TEXT_HI)
            surface.blit(mv_s, mv_s.get_rect(topright=(gx + gw3, y)))
            brect = pygame.Rect(gx, y + 12, gw3, 8)
            pygame.draw.rect(surface, _INSET_BG, brect, border_radius=2)
            # 0.50 reference tick
            mid_x = brect.centerx
            pygame.draw.line(surface, _GRID_LINE, (mid_x, brect.y), (mid_x, brect.bottom - 1), 1)
            fw = int(round((brect.w - 2) * m_val))
            if fw > 0:
                pygame.draw.rect(
                    surface, m_col, pygame.Rect(brect.x + 1, brect.y + 1, fw, brect.h - 2), border_radius=1
                )
            pygame.draw.rect(surface, (48, 64, 88), brect, width=1, border_radius=2)
            gx += gw3 + g_gap
        y += 25

        # Disrupt rule activation gauge with 0.32 trigger threshold
        disrupt = clamp(float(fuzzy.get("disrupt", 0.0)), 0.0, 1.0)
        d_lbl = f_tiny.render("DISRUPT", True, _TEXT_DIM)
        surface.blit(d_lbl, (px, y))
        db_x = px + 50
        db_w = _PANEL_INNER_W - 88
        db_rect = pygame.Rect(db_x, y + 2, db_w, 7)
        pygame.draw.rect(surface, _INSET_BG, db_rect, border_radius=2)
        dw = int(round((db_rect.w - 2) * disrupt))
        if dw > 0:
            dcol = DANGER_ACCENT if disrupt > 0.32 else (112, 168, 212)
            pygame.draw.rect(
                surface, dcol, pygame.Rect(db_rect.x + 1, db_rect.y + 1, dw, db_rect.h - 2), border_radius=1
            )
        th_x = db_rect.x + 1 + int(round((db_rect.w - 2) * 0.32))
        pygame.draw.line(surface, GOLD_ACCENT, (th_x, db_rect.y - 1), (th_x, db_rect.bottom), 1)
        pygame.draw.rect(surface, (48, 64, 88), db_rect, width=1, border_radius=2)
        dv_s = f_tiny.render(f"{disrupt:.2f}", True, DANGER_ACCENT if disrupt > 0.32 else _TEXT_DIM)
        surface.blit(dv_s, dv_s.get_rect(topright=(pr, y)))

        y += 16
        self._draw_divider(surface, px, _PANEL_INNER_W, y)

        # ---- 4. UCB1 MCTS (Stairs) ----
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

        surface.blit(f_sec.render("UCB1 MCTS", True, _TEXT_HI), (px, y))
        mc_meta = f"{stair_cfg}  Q={stair_score:.2f}"
        mc_s = f_tiny.render(mc_meta, True, _PURPLE)
        surface.blit(mc_s, mc_s.get_rect(topright=(pr, y + 1)))
        y += 15

        chart_rect = pygame.Rect(px, y, _PANEL_INNER_W, 50)
        pygame.draw.rect(surface, _INSET_BG, chart_rect, border_radius=4)
        mid_cy = chart_rect.y + 23
        pygame.draw.line(surface, _GRID_LINE, (chart_rect.x + 2, mid_cy), (chart_rect.right - 2, mid_cy), 1)
        base_y = chart_rect.bottom - 15
        pygame.draw.line(
            surface, (66, 86, 114), (chart_rect.x + 4, base_y), (chart_rect.right - 4, base_y), 1
        )

        max_v = max(1, max(visits))
        slot_w = (_PANEL_INNER_W - 12) // 5
        self._stair_bar_rects.clear()
        hover_idx = -1
        for i in range(5):
            bx = chart_rect.x + 6 + i * slot_w + 8
            bw = max(16, slot_w - 16)
            bh = int(round((visits[i] / max_v) * 19)) if visits[i] > 0 else 2
            brect = pygame.Rect(bx, base_y - bh, bw, bh)
            hit_rect = pygame.Rect(chart_rect.x + 6 + i * slot_w, chart_rect.y, slot_w, chart_rect.h)
            self._stair_bar_rects.append(hit_rect)
            is_sel = _STAIR_FULL_NAMES[i].lower() == stair_cfg.lower() or stair_cfg.lower().startswith(
                _STAIR_SHORT_NAMES[i].lower()
            )
            if hit_rect.collidepoint(self._mouse_pos):
                hover_idx = i
            bcol = _PURPLE if is_sel else (96, 84, 134)
            if hover_idx == i:
                bcol = (242, 206, 255)
            pygame.draw.rect(surface, bcol, brect, border_radius=2)
            cnt_s = f_tiny.render(str(visits[i]), True, _TEXT_HI if is_sel else _TEXT_DIM)
            surface.blit(cnt_s, cnt_s.get_rect(midbottom=(brect.centerx, brect.y - 1)))
            nl_s = f_tiny.render(_STAIR_SHORT_NAMES[i], True, _PURPLE if is_sel else (112, 128, 152))
            surface.blit(nl_s, nl_s.get_rect(midtop=(brect.centerx, base_y + 1)))

        if hover_idx >= 0:
            ht = f"{_STAIR_FULL_NAMES[hover_idx]}: {visits[hover_idx]} visits"
            ht_s = f_tiny.render(ht, True, _TEXT_HI)
            pw_h = ht_s.get_width() + 8
            pill_r = pygame.Rect(chart_rect.right - pw_h - 2, chart_rect.y + 2, pw_h, 13)
            pygame.draw.rect(surface, (28, 22, 42), pill_r, border_radius=3)
            surface.blit(ht_s, (pill_r.x + 4, pill_r.y + 1))

        pygame.draw.rect(surface, (52, 68, 92), chart_rect, width=1, border_radius=4)
        y += chart_rect.h + 7
        self._draw_divider(surface, px, _PANEL_INNER_W, y)

        # ---- 5. A* Fairness Gate ----
        y += 6
        approved = max(0, int(info.get("approved", 0)))
        vetoed = max(0, int(info.get("vetoed", 0)))
        verify_ms = max(0.0, float(info.get("verify_ms", 0.0)))
        total_chk = approved + vetoed
        app_rate = (approved / total_chk) if total_chk > 0 else 1.0

        surface.blit(f_sec.render("A* FAIRNESS GATE", True, _TEXT_HI), (px, y))
        fg_meta = f"{approved} OK  {vetoed} VETO  {verify_ms:.1f}ms"
        fm_s = f_tiny.render(fg_meta, True, _TEXT_DIM)
        surface.blit(fm_s, fm_s.get_rect(topright=(pr, y + 1)))
        y += 15

        ab_w = _PANEL_INNER_W - 50
        ab_rect = pygame.Rect(px, y + 1, ab_w, 10)
        pygame.draw.rect(surface, _INSET_BG, ab_rect, border_radius=3)
        if total_chk > 0:
            ok_w = int(round((ab_rect.w - 2) * app_rate))
            veto_w = (ab_rect.w - 2) - ok_w
            if ok_w > 0:
                ok_rect = pygame.Rect(ab_rect.x + 1, ab_rect.y + 1, ok_w, ab_rect.h - 2)
                pygame.draw.rect(surface, EMERALD_ACCENT, ok_rect, border_radius=2)
            if veto_w > 0:
                pygame.draw.rect(
                    surface,
                    DANGER_ACCENT,
                    pygame.Rect(ab_rect.x + 1 + ok_w, ab_rect.y + 1, veto_w, ab_rect.h - 2),
                    border_radius=2,
                )
        else:
            full_rect = pygame.Rect(ab_rect.x + 1, ab_rect.y + 1, ab_rect.w - 2, ab_rect.h - 2)
            pygame.draw.rect(surface, (52, 82, 76), full_rect, border_radius=2)
        mid_ax = ab_rect.centerx
        pygame.draw.line(surface, (16, 22, 34), (mid_ax, ab_rect.y), (mid_ax, ab_rect.bottom - 1), 1)
        pygame.draw.rect(surface, (48, 64, 88), ab_rect, width=1, border_radius=3)

        pct_col = EMERALD_ACCENT if app_rate >= 0.6 else _AMBER
        pct_s = f_mono.render(f"{app_rate * 100.0:5.1f}%", True, pct_col)
        surface.blit(pct_s, pct_s.get_rect(midright=(pr, ab_rect.centery)))
        y += 17

        # Compact bot status line (only when enabled)
        if bot_on:
            self._render_clipped_text(
                surface, f"BOT ACTIVE: {bot_status}", f_tiny, CYAN_ACCENT, (px, y), _PANEL_INNER_W
            )
            y += 14

        # Vector swatch legend (no middots)
        sw_items = (
            (CYAN_ACCENT, "Arc"),
            (EMERALD_ACCENT, "Path"),
            (_PURPLE, "Stairs"),
        )
        lx = px
        for scol, slbl in sw_items:
            pygame.draw.line(surface, scol, (lx, y + 6), (lx + 11, y + 6), 2)
            ls = f_tiny.render(slbl, True, _TEXT_DIM)
            surface.blit(ls, (lx + 14, y))
            lx += 14 + ls.get_width() + 12

        self.bot_btn.render(surface, f_btn)
        self.replan_btn.render(surface, f_btn)

