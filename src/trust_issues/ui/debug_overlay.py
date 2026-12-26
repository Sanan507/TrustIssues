"""Human-readable AI Brain overlay: plain-English Live summary + roomy CS-272 Charts."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Callable

import pygame

from ..config import VIEWPORT_H, VIEWPORT_W
from ..game_state import format_key_name
from ..math_utils import clamp
from .widgets import Button, draw_glass_panel

if TYPE_CHECKING:
    from ..assets import AssetManager
    from ..director import TrapDirector
    from ..game_state import GameState

_DEFAULT_ARM_NAMES = ("Preempt", "Ambush", "LateBait", "ApexCatch")
_ARM_FRIENDLY = {
    "Preempt": "Early Trigger",
    "Ambush": "Ambush",
    "LateBait": "Late Bait",
    "ApexCatch": "Air Catch",
}
_STAIR_SHORT_NAMES = ("Full", "Gap", "High", "Drop", "Stag")
_STAIR_FULL_NAMES = ("Full Steps", "Mid-Gap", "High-Shift", "Drop-Lead", "Staggered")
_SUBTABS = (("spikes", "Spikes"), ("walls", "Walls"), ("platform", "Platform"), ("stairs", "Stairs"))

_PANEL_W = 336
_PANEL_PAD = 12
_PANEL_INNER_W = _PANEL_W - _PANEL_PAD * 2

# Cohesive Brass & Stone Vault palette
_PANEL_BG = (18, 22, 32, 236)
_PANEL_BORDER = (214, 173, 76, 190)
_DIVIDER = (52, 60, 76)
_TRACK_BG = (12, 16, 24)
_GRID = (38, 46, 62)

_TEXT_HI = (242, 236, 224)
_TEXT_BODY = (206, 212, 224)
_TEXT_DIM = (142, 152, 170)

# Clear semantic dot colors
_CORAL = (232, 102, 92)
_GOLD = (236, 190, 74)
_CYAN = (96, 194, 222)
_LAVENDER = (188, 148, 236)
_SAGE = (104, 200, 148)
_TERRA = (218, 102, 92)


class AIDebugOverlay:
    """Renders verified A* path, Kalman jump arc, in-world AI tags, and agent decision panel."""

    def __init__(
        self,
        game_state: GameState,
        on_bot_toggle: Callable[[], None],
        on_replan: Callable[[], None],
    ) -> None:
        self.game_state = game_state
        self.on_bot_toggle = on_bot_toggle
        self.on_replan = on_replan

        self.active_tab: str = "live"  # "live" | "charts" | "agents"
        self.detail_subtab: str = "spikes"  # "spikes" | "walls" | "platform" | "stairs"

        self._mouse_pos: tuple[int, int] = (-1, -1)
        self._spark_rect = pygame.Rect(0, 0, 1, 1)
        self._stair_bar_rects: list[pygame.Rect] = []
        self._tab_live_rect = pygame.Rect(0, 0, 1, 1)
        self._tab_charts_rect = pygame.Rect(0, 0, 1, 1)
        self._tab_agents_rect = pygame.Rect(0, 0, 1, 1)
        self._close_rect = pygame.Rect(0, 0, 1, 1)
        self._subtab_rects: dict[str, pygame.Rect] = {}
        self._card_cache: pygame.Surface | None = None
        self._card_cache_key: tuple[Any, ...] | None = None
        self._world_tag_cache: dict[tuple[str, tuple[int, int, int]], pygame.Surface] = {}
        self._world_overlay: pygame.Surface | None = None

        self.panel_rect = pygame.Rect(VIEWPORT_W - _PANEL_W - 14, 56, _PANEL_W, 356)
        self.bot_btn = Button(
            rect=pygame.Rect(self.panel_rect.x + _PANEL_PAD, self.panel_rect.bottom - 38, 190, 28),
            text="Bot: OFF (B)",
            on_click=self.on_bot_toggle,
            style="glass",
            font_size=12,
        )
        self.replan_btn = Button(
            rect=pygame.Rect(self.panel_rect.x + _PANEL_PAD + 198, self.panel_rect.bottom - 38, 96, 28),
            text="Re-Plan",
            on_click=self.on_replan,
            style="glass",
            font_size=12,
        )

    def _compute_panel_x(self, director: TrapDirector) -> int:
        # Auto-anchor to top-left when an exit portal sits in the upper-right quadrant
        portals = getattr(director, "exit_portals", ())
        for p in portals:
            pos = getattr(p, "position", None)
            if pos is not None and pos.x > VIEWPORT_W * 0.62 and pos.y < VIEWPORT_H * 0.58:
                return 14
        return VIEWPORT_W - _PANEL_W - 14

    def _sync_chrome_rects(self, panel_h: int, panel_x: int | None = None) -> None:
        if panel_x is not None:
            self.panel_rect.x = panel_x
        self.panel_rect.width = _PANEL_W
        self.panel_rect.y = 84
        self.panel_rect.height = min(panel_h, VIEWPORT_H - 96)

        px = self.panel_rect.x + _PANEL_PAD
        pr = self.panel_rect.right - _PANEL_PAD
        self._close_rect = pygame.Rect(pr - 24, self.panel_rect.y + 4, 28, 28)
        tab_y = self.panel_rect.y + 34
        width = (_PANEL_INNER_W - 12) // 3
        self._tab_live_rect = pygame.Rect(px, tab_y, width, 24)
        self._tab_charts_rect = pygame.Rect(px + width + 6, tab_y, width, 24)
        self._tab_agents_rect = pygame.Rect(pr - width, tab_y, width, 24)

        btn_y = self.panel_rect.bottom - 38
        self.bot_btn.rect = pygame.Rect(px, btn_y, 190, 28)
        self.replan_btn.rect = pygame.Rect(px + 198, btn_y, _PANEL_INNER_W - 198, 28)

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if not self.game_state.ai_debug_enabled:
            return False
        self._mouse_pos = mouse_pos
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self._close_rect.collidepoint(mouse_pos):
                self.game_state.set_ai_debug_enabled(False)
                return True
            if self._tab_live_rect.collidepoint(mouse_pos):
                self.active_tab = "live"
                return True
            if self._tab_agents_rect.collidepoint(mouse_pos):
                self.active_tab = "agents"
                return True
            if self._tab_charts_rect.collidepoint(mouse_pos):
                self.active_tab = "charts"
                return True
            if self.active_tab == "charts":
                for key, rect in self._subtab_rects.items():
                    if rect.collidepoint(mouse_pos):
                        self.detail_subtab = key
                        return True
        if self.bot_btn.handle_event(event, mouse_pos):
            return True
        if self.replan_btn.handle_event(event, mouse_pos):
            return True
        return False

    def update(self, mouse_pos: tuple[int, int]) -> None:
        if not self.game_state.ai_debug_enabled:
            return
        self._mouse_pos = mouse_pos
        self._sync_bot_label()
        self.bot_btn.update_hover(mouse_pos)
        self.replan_btn.update_hover(mouse_pos)

    def _sync_bot_label(self) -> None:
        bot_key = format_key_name(self.game_state.key_bindings.get("bot_toggle", pygame.K_b))
        self.bot_btn.text = f"Bot: {'ON' if self.game_state.bot_player_enabled else 'OFF'} ({bot_key})"

    def _draw_world_tag(
        self,
        surface: pygame.Surface,
        text: str,
        pos: tuple[int, int],
        color: tuple[int, int, int],
        font: pygame.font.Font,
    ) -> None:
        key = (text, color)
        tag_surf = self._world_tag_cache.get(key)
        if tag_surf is None:
            ts = font.render(text, True, color)
            w, h = ts.get_width() + 10, ts.get_height() + 4
            tag_surf = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.rect(tag_surf, (16, 20, 30, 218), pygame.Rect(0, 0, w, h), border_radius=4)
            pygame.draw.rect(tag_surf, (*color, 185), pygame.Rect(0, 0, w, h), width=1, border_radius=4)
            tag_surf.blit(ts, (5, 2))
            if len(self._world_tag_cache) >= 48:
                self._world_tag_cache.clear()
            self._world_tag_cache[key] = tag_surf
        w, h = tag_surf.get_size()
        x = int(clamp(pos[0] - w // 2, 6, VIEWPORT_W - w - 6))
        y = int(clamp(pos[1] - h // 2, 54, VIEWPORT_H - h - 6))
        surface.blit(tag_surf, (x, y))

    def render_world_vectors(self, surface: pygame.Surface, director: TrapDirector) -> None:
        if not self.game_state.ai_debug_enabled:
            return

        sz = surface.get_size()
        if self._world_overlay is None or self._world_overlay.get_size() != sz:
            self._world_overlay = pygame.Surface(sz, pygame.SRCALPHA)
        else:
            self._world_overlay.fill((0, 0, 0, 0))
        overlay = self._world_overlay
        tag_font: pygame.font.Font | None = None
        if pygame.font.get_init():
            try:
                tag_font = pygame.font.SysFont("consolas", 11, bold=True)
            except pygame.error:
                tag_font = None

        # 1. Verified solvable A* path (sage green)
        path_pts = director.verified_path_points
        if len(path_pts) >= 2:
            pts = [p.as_int_tuple() for p in path_pts]
            pygame.draw.lines(overlay, (*_SAGE, 200), False, pts, 3)
            for i, p in enumerate(pts):
                r = 5 if (i == 0 or i == len(pts) - 1) else 3
                pygame.draw.circle(overlay, (*_SAGE, 235), p, r)

        # 2. Kalman predicted trajectory arc (cyan) + landing reticle
        pred = director.predictor
        if len(pred.predicted_points) >= 2:
            ppts = pred.predicted_points
            for i in range(0, len(ppts) - 1, 2):
                pygame.draw.line(
                    overlay, (*_CYAN, 225), ppts[i].as_int_tuple(), ppts[i + 1].as_int_tuple(), 2
                )
            land = pred.predicted_landing.as_int_tuple()
            pygame.draw.circle(overlay, (*_CYAN, 230), land, 10, width=2)
            pygame.draw.line(overlay, (*_CYAN, 185), (land[0] - 14, land[1]), (land[0] + 14, land[1]), 1)
            pygame.draw.line(overlay, (*_CYAN, 185), (land[0], land[1] - 14), (land[0], land[1] + 14), 1)
            if tag_font is not None and pred.is_airborne and pred.has_landing:
                ttl = float(getattr(pred, "time_to_landing", 0.0))
                self._draw_world_tag(overlay, f"Landing {ttl:.1f}s", (land[0], land[1] - 24), _CYAN, tag_font)

        # 3. Subtle agent -> assigned trap links
        for ag in director.agents:
            col = (*ag.get_accent_color(), 88)
            for tr in director.get_agent_traps(ag.agent_type):
                if tr.visible:
                    pygame.draw.line(overlay, col, ag.position.as_int_tuple(), tr.position.as_int_tuple(), 1)
                    pygame.draw.circle(overlay, (*ag.get_accent_color(), 185), tr.position.as_int_tuple(), 3)

        # 4. Moving platform rails + live fuzzy action callout
        fuzzy_labels = {"DISRUPT-SLIDE": "Fuzzy: Dodge", "CARRY": "Fuzzy: Carry", "LURE-DRIFT": "Fuzzy: Lure"}
        for pl in director.platforms:
            if pl.visible:
                a = (pl.home_position - pl.patrol_range).as_int_tuple()
                b = (pl.home_position + pl.patrol_range).as_int_tuple()
                pygame.draw.line(overlay, (*_CYAN, 125), a, b, 2)
                pygame.draw.circle(overlay, (*_GOLD, 220), pl.position.as_int_tuple(), 4)
                mode = str(getattr(pl, "fuzzy_mode", "PATROL")).upper()
                if tag_font is not None and mode in fuzzy_labels:
                    pos = pl.position.as_int_tuple()
                    self._draw_world_tag(overlay, fuzzy_labels[mode], (pos[0], pos[1] - 26), _CYAN, tag_font)

        # 5. Stair manipulator frame + MCTS label when active
        for st in director.stairs:
            if st.visible:
                r = pygame.Rect(int(st.position.x - 68), int(st.position.y - 42), 136, 84)
                pygame.draw.rect(overlay, (*_LAVENDER, 130), r, width=1)
                state = str(getattr(st, "state", "READY"))
                if tag_font is not None and state in ("TELEGRAPH", "SHIFTED"):
                    cfg_name = str(getattr(st, "active_config_name", "Shift"))
                    self._draw_world_tag(
                        overlay, f"MCTS: {cfg_name}", (int(st.position.x), r.top - 14), _LAVENDER, tag_font
                    )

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
    def _draw_tab(
        surface: pygame.Surface,
        rect: pygame.Rect,
        label: str,
        active: bool,
        hovered: bool,
        font: pygame.font.Font,
    ) -> None:
        if active:
            bg = (40, 48, 66)
            br = (224, 182, 76)
            fg = _TEXT_HI
        elif hovered:
            bg = (30, 36, 50)
            br = (92, 106, 130)
            fg = _TEXT_BODY
        else:
            bg = (20, 24, 34)
            br = (48, 56, 72)
            fg = _TEXT_DIM
        pygame.draw.rect(surface, bg, rect, border_radius=5)
        pygame.draw.rect(surface, br, rect, width=1, border_radius=5)
        if active:
            pygame.draw.line(
                surface, _GOLD, (rect.x + 8, rect.bottom - 2), (rect.right - 8, rect.bottom - 2), 2
            )
        ts = font.render(label, True, fg)
        surface.blit(ts, ts.get_rect(center=rect.center))

    @staticmethod
    def _render_clipped(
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
    def _parse_visits(info: dict[str, Any]) -> list[int]:
        raw_visits = info.get("stair_visits")
        visits = [0] * 5
        if isinstance(raw_visits, list):
            for i in range(min(5, len(raw_visits))):
                try:
                    visits[i] = max(0, int(raw_visits[i]))
                except (TypeError, ValueError):
                    visits[i] = 0
        return visits

    def _render_live_tab(
        self,
        surface: pygame.Surface,
        director: TrapDirector,
        info: dict[str, Any],
        px: int,
        pr: int,
        y: int,
        f_sec: pygame.font.Font,
        f_body: pygame.font.Font,
        f_small: pygame.font.Font,
    ) -> int:
        # Subtle inset Active Strategy banner
        strategy = str(info.get("strategy", "Ambush Sync")).strip() or "Ambush Sync"
        strat_box = pygame.Rect(px, y, _PANEL_INNER_W, 24)
        pygame.draw.rect(surface, (24, 29, 42), strat_box, border_radius=4)
        pygame.draw.rect(surface, (46, 54, 70), strat_box, width=1, border_radius=4)
        surface.blit(f_small.render("ACTIVE STRATEGY", True, _TEXT_DIM), (strat_box.x + 8, strat_box.y + 5))
        st_s = f_sec.render(strategy, True, _GOLD)
        surface.blit(st_s, st_s.get_rect(midright=(strat_box.right - 8, strat_box.centery)))
        y += 30

        # 1. Spike Agent (Bandit Learning)
        spike_arms = self._normalize_spike_arms(info)
        active_arm = next((a for a in spike_arms if a["active"]), spike_arms[0])
        a_total = float(active_arm["alpha"]) + float(active_arm["beta"])
        a_pct = int(round((float(active_arm["alpha"]) / a_total) * 100.0)) if a_total > 0 else 50
        arm_friendly = _ARM_FRIENDLY.get(str(active_arm["name"]), str(active_arm["name"]))
        hits_i, pulls_i = active_arm["hits"], active_arm["pulls"]
        spike_badge = f"{arm_friendly}  {a_pct}%"
        spike_desc = f"Learning best strike timing ({hits_i}/{pulls_i} hits)"

        # 2. Wall Agent (Genetic Evolution)
        wall_gen = int(info.get("wall_gen", 1))
        wall_fit = clamp(float(info.get("wall_fit", 0.5)), 0.0, 5.0)
        genome = info.get("wall_genome") if isinstance(info.get("wall_genome"), dict) else {}
        lead_s = float(genome.get("lead_time", 0.16))
        wall_badge = f"Gen {wall_gen}  {wall_fit:.2f}"
        wall_desc = f"Evolving wall ambush ({lead_s:.2f}s lead)"

        # 3. Platforms (Kalman + Fuzzy Logic)
        kalman = info.get("kalman") if isinstance(info.get("kalman"), dict) else {}
        fuzzy = info.get("fuzzy") if isinstance(info.get("fuzzy"), dict) else {}
        f_mode = str(fuzzy.get("mode", info.get("platform_mode", "PATROL"))).upper()
        has_land = bool(kalman.get("has_landing", False))
        ttl = float(kalman.get("ttl", 0.0))
        if f_mode == "DISRUPT-SLIDE":
            plat_badge, plat_desc = "Dodging", "Sliding away from your landing"
        elif f_mode == "CARRY":
            plat_badge, plat_desc = "Carrying", "Moving smoothly underneath you"
        elif f_mode == "LURE-DRIFT":
            plat_badge, plat_desc = "Luring", "Drifting closer to tempt a jump"
        elif has_land:
            plat_badge, plat_desc = f"Land {ttl:.1f}s", "Tracking your jump trajectory"
        else:
            plat_badge, plat_desc = "Patrolling", "Watching your jump path"

        # 4. Stairs (MCTS Search)
        visits = self._parse_visits(info)
        stair_cfg = str(info.get("stair_config", "Full Steps"))
        has_stairs = any(getattr(s, "visible", False) for s in getattr(director, "stairs", ()))
        if has_stairs or sum(visits) > 0:
            stair_badge = stair_cfg
            stair_desc = f"{sum(visits)} layouts simulated by search"
            stair_active = True
        else:
            stair_badge = "Idle"
            stair_desc = "No shifting stairs in this room"
            stair_active = False

        # 5. Fairness (A* Solvability)
        approved = max(0, int(info.get("approved", 0)))
        vetoed = max(0, int(info.get("vetoed", 0)))
        total_chk = approved + vetoed
        pct = int(round((approved / total_chk) * 100.0)) if total_chk > 0 else 100
        fair_badge = f"{pct}% Safe"
        fair_desc = f"{approved} approved, {vetoed} unfair blocked"

        cards = (
            (_CORAL, "Spike Agent", spike_badge, spike_desc, True),
            (_GOLD, "Wall Agent", wall_badge, wall_desc, True),
            (_CYAN, "Platforms", plat_badge, plat_desc, True),
            (_LAVENDER, "Stairs", stair_badge, stair_desc, stair_active),
            (_SAGE, "Fairness", fair_badge, fair_desc, True),
        )
        card_h = 40
        for stripe_col, title, badge_txt, desc, is_active in cards:
            crect = pygame.Rect(px, y, _PANEL_INNER_W, card_h)
            pygame.draw.rect(surface, (23, 28, 40) if is_active else (19, 23, 32), crect, border_radius=4)
            pygame.draw.rect(surface, (44, 52, 68), crect, width=1, border_radius=4)
            stripe = pygame.Rect(crect.x, crect.y + 4, 3, crect.h - 8)
            pygame.draw.rect(surface, stripe_col if is_active else (74, 82, 98), stripe, border_radius=2)

            t_s = f_sec.render(title, True, _TEXT_HI if is_active else _TEXT_DIM)
            surface.blit(t_s, (crect.x + 11, crect.y + 5))
            bs = f_small.render(badge_txt, True, stripe_col if is_active else _TEXT_DIM)
            surface.blit(bs, bs.get_rect(topright=(crect.right - 8, crect.y + 5)))
            self._render_clipped(
                surface,
                desc,
                f_small,
                _TEXT_BODY if is_active else _TEXT_DIM,
                (crect.x + 11, crect.y + 21),
                crect.w - 18,
            )
            y += card_h + 5

        if self.game_state.bot_player_enabled:
            bot_st = str(info.get("bot_status", "Pathing"))
            bot_txt = f"Bot status: {bot_st}"
            self._render_clipped(surface, bot_txt, f_small, _SAGE, (px, y + 1), _PANEL_INNER_W)
            y += 16

        # Readable color key
        lx = px + 2
        for col, lbl in ((_SAGE, "Green: Safe Path"), (_CYAN, "Blue: Jump Prediction")):
            pygame.draw.line(surface, col, (lx, y + 8), (lx + 12, y + 8), 2)
            ls = f_small.render(lbl, True, _TEXT_DIM)
            surface.blit(ls, (lx + 16, y + 1))
            lx += 16 + ls.get_width() + 14
        return y + 18

    def _render_charts_tab(
        self,
        surface: pygame.Surface,
        info: dict[str, Any],
        px: int,
        pr: int,
        y: int,
        f_sec: pygame.font.Font,
        f_small: pygame.font.Font,
        f_tiny: pygame.font.Font,
    ) -> None:
        # 4 clean sub-tab buttons
        gap = 4
        sw = (_PANEL_INNER_W - gap * 3) // 4
        sx = px
        self._subtab_rects.clear()
        for key, lbl in _SUBTABS:
            r = pygame.Rect(sx, y, sw, 22)
            self._subtab_rects[key] = r
            self._draw_tab(
                surface, r, lbl, self.detail_subtab == key, r.collidepoint(self._mouse_pos), f_tiny
            )
            sx += sw + gap
        y += 30

        self._spark_rect = pygame.Rect(0, 0, 1, 1)
        self._stair_bar_rects.clear()

        if self.detail_subtab == "spikes":
            cap = "Higher % = timing the AI trusts most to hit you"
            surface.blit(f_tiny.render(cap, True, _TEXT_DIM), (px, y))
            y += 18
            arms = self._normalize_spike_arms(info)
            for arm in arms:
                alpha = float(arm["alpha"])
                beta = float(arm["beta"])
                total = alpha + beta
                mean = alpha / total if total > 0.0 else 0.5
                pct = int(round(mean * 100.0))
                active = bool(arm["active"])
                name = _ARM_FRIENDLY.get(str(arm["name"]), str(arm["name"]))

                surface.blit(f_sec.render(name, True, _GOLD if active else _TEXT_BODY), (px, y))
                stat = f"{pct}%   {arm['hits']}/{arm['pulls']} hits"
                st_s = f_tiny.render(stat, True, _TEXT_HI if active else _TEXT_DIM)
                surface.blit(st_s, st_s.get_rect(topright=(pr, y + 1)))
                y += 16

                trect = pygame.Rect(px, y, _PANEL_INNER_W, 11)
                pygame.draw.rect(surface, _TRACK_BG, trect, border_radius=3)
                for frac in (0.5,):
                    gx = trect.x + int(trect.w * frac)
                    pygame.draw.line(surface, _GRID, (gx, trect.y + 1), (gx, trect.bottom - 2), 1)
                fw = max(2, int(round((trect.w - 2) * clamp(mean, 0.0, 1.0))))
                bar_col = _GOLD if active else _CORAL
                if not active:
                    bar_col = (118, 128, 148)
                pygame.draw.rect(
                    surface, bar_col, pygame.Rect(trect.x + 1, trect.y + 1, fw, trect.h - 2), border_radius=2
                )
                pygame.draw.rect(surface, _GOLD if active else _GRID, trect, width=1, border_radius=3)
                y += 22

            for frac, lbl in ((0.0, "0%"), (0.5, "50%"), (1.0, "100%")):
                ax = px + int(round(_PANEL_INNER_W * frac))
                ls = f_tiny.render(lbl, True, _TEXT_DIM)
                if frac == 0.0:
                    surface.blit(ls, (ax, y - 4))
                elif frac == 1.0:
                    surface.blit(ls, ls.get_rect(topright=(ax, y - 4)))
                else:
                    surface.blit(ls, ls.get_rect(midtop=(ax, y - 4)))

        elif self.detail_subtab == "walls":
            cap = "Wall effectiveness over attempts (higher is better)"
            surface.blit(f_tiny.render(cap, True, _TEXT_DIM), (px, y))
            y += 18
            hist = self._normalize_fitness_history(info)
            wall_gen = int(info.get("wall_gen", 1))
            wall_fit = clamp(float(info.get("wall_fit", 0.5)), 0.0, 5.0)
            y_max = min(5.0, max(1.0, math.ceil(max(max(hist), wall_fit) * 2.0) / 2.0))

            spark_rect = pygame.Rect(px + 28, y, _PANEL_INNER_W - 28, 96)
            self._spark_rect = spark_rect
            pygame.draw.rect(surface, _TRACK_BG, spark_rect, border_radius=4)
            for frac in (0.0, 0.5, 1.0):
                gy = spark_rect.bottom - 8 - int(round((spark_rect.h - 16) * frac))
                pygame.draw.line(surface, _GRID, (spark_rect.x + 2, gy), (spark_rect.right - 2, gy), 1)
                yl = f_tiny.render(f"{y_max * frac:.1f}", True, _TEXT_DIM)
                surface.blit(yl, yl.get_rect(midright=(spark_rect.x - 4, gy)))

            n_pts = len(hist)
            pts: list[tuple[int, int]] = []
            for idx, val in enumerate(hist):
                sx_p = (
                    spark_rect.centerx
                    if n_pts == 1
                    else spark_rect.x + 8 + int(round((spark_rect.w - 16) * (idx / (n_pts - 1))))
                )
                sy_p = spark_rect.bottom - 8 - int(round((spark_rect.h - 16) * clamp(val / y_max, 0.0, 1.0)))
                pts.append((sx_p, sy_p))
            if len(pts) >= 2:
                pygame.draw.lines(surface, _GOLD, False, pts, 2)
            elif pts:
                pygame.draw.line(
                    surface, _GOLD, (spark_rect.x + 8, pts[0][1]), (spark_rect.right - 8, pts[0][1]), 2
                )
            peak_idx = max(range(n_pts), key=lambda i: hist[i])
            pygame.draw.circle(surface, _TRACK_BG, pts[peak_idx], 4)
            pygame.draw.circle(surface, _GOLD, pts[peak_idx], 3, width=1)
            pygame.draw.circle(surface, _TEXT_HI, pts[-1], 2)

            if spark_rect.collidepoint(self._mouse_pos) and n_pts >= 1:
                span = max(1, spark_rect.w - 16)
                mx_rel = clamp((self._mouse_pos[0] - (spark_rect.x + 8)) / span, 0.0, 1.0)
                hi = int(round(mx_rel * (n_pts - 1))) if n_pts > 1 else 0
                hx, hy = pts[hi]
                pygame.draw.line(surface, _TEXT_DIM, (hx, spark_rect.y + 2), (hx, spark_rect.bottom - 2), 1)
                pygame.draw.circle(surface, _TEXT_HI, (hx, hy), 4, width=1)
                tip_s = f_tiny.render(f"Attempt {hi + 1}: {hist[hi]:.2f}", True, _TEXT_HI)
                tx = min(spark_rect.right - tip_s.get_width() - 4, max(spark_rect.x + 4, hx - 28))
                surface.blit(tip_s, (tx, spark_rect.y + 3))

            pygame.draw.rect(surface, _DIVIDER, spark_rect, width=1, border_radius=4)
            y += spark_rect.h + 10

            genome = info.get("wall_genome") if isinstance(info.get("wall_genome"), dict) else {}
            reach = float(genome.get("range_mult", 1.0))
            warn = float(genome.get("telegraph_scale", 1.0))
            lead = float(genome.get("lead_time", 0.16))
            surface.blit(f_small.render(f"Generation {wall_gen}  Best: {wall_fit:.2f}", True, _GOLD), (px, y))
            y += 17
            traits = f"Reach: {reach:.2f}x   Warning: {warn:.2f}x   Lead: {lead:.2f}s"
            self._render_clipped(surface, traits, f_tiny, _TEXT_BODY, (px, y), _PANEL_INNER_W)

        elif self.detail_subtab == "platform":
            cap = "Predicts your jump; dodges when Trigger passes 32%"
            surface.blit(f_tiny.render(cap, True, _TEXT_DIM), (px, y))
            y += 18
            kalman = info.get("kalman") if isinstance(info.get("kalman"), dict) else {}
            fuzzy = info.get("fuzzy") if isinstance(info.get("fuzzy"), dict) else {}
            vx = float(kalman.get("vx", 0.0))
            vy = float(kalman.get("vy", 0.0))
            has_land = bool(kalman.get("has_landing", False))
            ttl_txt = f"{float(kalman.get('ttl', 0.0)):.2f}s" if has_land else "--"
            spd_txt = f"Speed: {vx:+.0f}, {vy:+.0f} px/s   Landing: {ttl_txt}"
            surface.blit(f_small.render(spd_txt, True, _CYAN), (px, y))
            y += 22

            rows = (
                ("Landing Near Platform", clamp(float(fuzzy.get("mu_land", 0.0)), 0.0, 1.0), _CYAN, None),
                ("Jump Committed", clamp(float(fuzzy.get("mu_air", 0.0)), 0.0, 1.0), _CYAN, None),
                ("Player Close By", clamp(float(fuzzy.get("mu_near", 0.0)), 0.0, 1.0), _CYAN, None),
                ("Dodge Trigger", clamp(float(fuzzy.get("disrupt", 0.0)), 0.0, 1.0), _TERRA, 0.32),
            )
            for lbl, val, col, thresh in rows:
                tripped = thresh is not None and val > thresh
                surface.blit(f_small.render(lbl, True, _TEXT_BODY), (px, y))
                vs = f_tiny.render(f"{int(round(val * 100))}%", True, _TERRA if tripped else _TEXT_HI)
                surface.blit(vs, vs.get_rect(topright=(pr, y + 1)))
                y += 15
                brect = pygame.Rect(px, y, _PANEL_INNER_W, 8)
                pygame.draw.rect(surface, _TRACK_BG, brect, border_radius=3)
                fw = int(round((brect.w - 2) * val))
                if fw > 0:
                    fill_c = col if (thresh is None or tripped) else (102, 114, 134)
                    fill_r = pygame.Rect(brect.x + 1, brect.y + 1, fw, brect.h - 2)
                    pygame.draw.rect(surface, fill_c, fill_r, border_radius=2)
                if thresh is not None:
                    tx = brect.x + 1 + int(round((brect.w - 2) * thresh))
                    pygame.draw.line(surface, _GOLD, (tx, brect.y - 2), (tx, brect.bottom + 1), 2)
                pygame.draw.rect(surface, _GRID, brect, width=1, border_radius=3)
                y += 16

        else:  # stairs
            cap = "Simulations run to pick the trickiest fair stair layout"
            surface.blit(f_tiny.render(cap, True, _TEXT_DIM), (px, y))
            y += 18
            visits = self._parse_visits(info)
            stair_cfg = str(info.get("stair_config", "Full Steps"))
            chart_rect = pygame.Rect(px, y, _PANEL_INNER_W, 112)
            pygame.draw.rect(surface, _TRACK_BG, chart_rect, border_radius=4)
            base_y = chart_rect.bottom - 22
            pygame.draw.line(surface, _DIVIDER, (chart_rect.x + 6, base_y), (chart_rect.right - 6, base_y), 1)

            max_v = max(1, max(visits))
            slot_w = (_PANEL_INNER_W - 12) // 5
            hover_idx = -1
            for i in range(5):
                bx = chart_rect.x + 6 + i * slot_w + 10
                bw = max(18, slot_w - 20)
                bh = int(round((visits[i] / max_v) * 62)) if visits[i] > 0 else 2
                brect = pygame.Rect(bx, base_y - bh, bw, bh)
                hit_r = pygame.Rect(chart_rect.x + 6 + i * slot_w, chart_rect.y, slot_w, chart_rect.h)
                self._stair_bar_rects.append(hit_r)
                is_sel = _STAIR_FULL_NAMES[i].lower() == stair_cfg.lower()
                if hit_r.collidepoint(self._mouse_pos):
                    hover_idx = i
                bcol = _GOLD if is_sel else (112, 102, 148)
                if hover_idx == i:
                    bcol = _TEXT_HI
                pygame.draw.rect(surface, bcol, brect, border_radius=2)
                cs = f_tiny.render(str(visits[i]), True, _TEXT_HI if is_sel else _TEXT_DIM)
                surface.blit(cs, cs.get_rect(midbottom=(brect.centerx, brect.y - 2)))
                ns = f_tiny.render(_STAIR_SHORT_NAMES[i], True, _GOLD if is_sel else _TEXT_DIM)
                surface.blit(ns, ns.get_rect(midtop=(brect.centerx, base_y + 4)))

            if hover_idx >= 0:
                tip_lbl = f"{_STAIR_FULL_NAMES[hover_idx]}: {visits[hover_idx]} sims"
                ht = f_tiny.render(tip_lbl, True, _TEXT_HI)
                pw_h = ht.get_width() + 8
                tr = pygame.Rect(chart_rect.right - pw_h - 4, chart_rect.y + 4, pw_h, 15)
                pygame.draw.rect(surface, (28, 34, 48), tr, border_radius=3)
                surface.blit(ht, (tr.x + 4, tr.y + 2))
            pygame.draw.rect(surface, _DIVIDER, chart_rect, width=1, border_radius=4)
            y += chart_rect.h + 8
            info_txt = f"Selected: {stair_cfg}" if sum(visits) > 0 else "No active stairs on this stage yet"
            surface.blit(f_small.render(info_txt, True, _LAVENDER if sum(visits) > 0 else _TEXT_DIM), (px, y))

    def _sync_chart_hit_rects(self, px: int, body_y: int) -> None:
        gap = 4
        sw = (_PANEL_INNER_W - gap * 3) // 4
        sx = px
        self._subtab_rects.clear()
        for key, _lbl in _SUBTABS:
            self._subtab_rects[key] = pygame.Rect(sx, body_y, sw, 22)
            sx += sw + gap
        cy = body_y + 48
        self._spark_rect = pygame.Rect(0, 0, 1, 1)
        self._stair_bar_rects.clear()
        if self.detail_subtab == "walls":
            self._spark_rect = pygame.Rect(px + 28, cy, _PANEL_INNER_W - 28, 96)
        elif self.detail_subtab == "stairs":
            slot_w = (_PANEL_INNER_W - 12) // 5
            for i in range(5):
                self._stair_bar_rects.append(pygame.Rect(px + 6 + i * slot_w, cy, slot_w, 112))

    def _render_agents_tab(
        self, card: pygame.Surface, team: dict[str, Any], x: int, right: int, y: int,
        heading: pygame.font.Font, body: pygame.font.Font, mono: pygame.font.Font,
    ) -> None:
        colors = {"hole": _GOLD, "spike": _CORAL, "wall": _CYAN, "gate": _LAVENDER}
        jumps, dashes, landings = team.get("profile", (0, 0, 0))
        card.blit(heading.render("STAGE MEMORY", True, _GOLD), (x, y))
        line = f"{jumps} jumps     {dashes} dashes     {landings} landings"
        self._render_clipped(card, line, body, _TEXT_BODY, (x, y + 18), right - x)
        y += 46
        for key, result, title in (
            ("sites", "placed", "PLACEMENT BIDS"),
            ("bids", "winner", "ACTIVATION BIDS"),
        ):
            card.blit(heading.render(title, True, _GOLD), (x, y))
            label = "Selected" if team.get(result) else "Held" if team.get(key) else "Watching"
            status = body.render(label, True, _SAGE if team.get(result) else _TEXT_DIM)
            card.blit(status, (right - status.get_width(), y))
            bids = {kind: (reason, score) for kind, reason, score in team.get(key, ())}
            for i, kind in enumerate(("hole", "spike", "wall")):
                row = y + 21 + i * 24
                won = team.get(result) == kind
                if won:
                    pygame.draw.rect(card, (38, 58, 58), (x - 3, row - 3, right - x + 6, 21), border_radius=4)
                card.blit(heading.render(kind.title(), True, colors[kind]), (x, row))
                reason, score = bids.get(kind, ("No bid", 0))
                self._render_clipped(card, reason, body, _TEXT_BODY, (x + 49, row), 142)
                pygame.draw.rect(card, _TRACK_BG, (right - 112, row + 5, 72, 6), border_radius=3)
                if kind in bids:
                    bar = (right - 112, row + 5, int(72 * score), 6)
                    pygame.draw.rect(card, colors[kind], bar, border_radius=3)
                    card.blit(mono.render(f"{score:.2f}", True, _TEXT_HI), (right - 31, row + 1))
            y += 101
        pygame.draw.line(card, _DIVIDER, (x, y), (right, y))
        card.blit(heading.render("TEAM ACTIVITY", True, _GOLD), (x, y + 9))
        events = team.get("events", ())
        if not events:
            card.blit(body.render("Waiting for the first proposal", True, _TEXT_DIM), (x, y + 31))
        for i, (time, kind, message) in enumerate(reversed(events)):
            row = y + 30 + i * 19
            card.blit(mono.render(f"{time:5.1f}s", True, _TEXT_DIM), (x, row + 1))
            card.blit(heading.render(kind.title(), True, colors[kind]), (x + 53, row))
            self._render_clipped(card, message, body, _TEXT_BODY, (x + 100, row), right - x - 100)

    def _build_card_cache_key(
        self,
        director: TrapDirector,
        info: dict[str, Any],
        panel_h: int,
        bot_on: bool,
    ) -> tuple[Any, ...]:
        spike_arms = self._normalize_spike_arms(info)
        arms_sig = tuple(
            (
                str(a["name"]),
                round(float(a["alpha"]), 1),
                round(float(a["beta"]), 1),
                int(a["pulls"]),
                int(a["hits"]),
                bool(a["active"]),
            )
            for a in spike_arms
        )
        hist = self._normalize_fitness_history(info)
        hist_sig = tuple(round(v, 2) for v in hist)
        genome = info.get("wall_genome") if isinstance(info.get("wall_genome"), dict) else {}
        kalman = info.get("kalman") if isinstance(info.get("kalman"), dict) else {}
        fuzzy = info.get("fuzzy") if isinstance(info.get("fuzzy"), dict) else {}
        visits = tuple(self._parse_visits(info))
        has_stairs = any(getattr(s, "visible", False) for s in getattr(director, "stairs", ()))

        close_hov = self._close_rect.collidepoint(self._mouse_pos)
        tab_live_hov = self._tab_live_rect.collidepoint(self._mouse_pos)
        tab_charts_hov = self._tab_charts_rect.collidepoint(self._mouse_pos)
        subtab_hov = ""
        spark_hi = -1
        stair_hi = -1
        if self.active_tab == "charts":
            for key, r in self._subtab_rects.items():
                if r.collidepoint(self._mouse_pos):
                    subtab_hov = key
                    break
            if self.detail_subtab == "walls" and self._spark_rect.collidepoint(self._mouse_pos) and hist:
                span = max(1, self._spark_rect.w - 16)
                mx_rel = clamp((self._mouse_pos[0] - (self._spark_rect.x + 8)) / span, 0.0, 1.0)
                spark_hi = int(round(mx_rel * (len(hist) - 1))) if len(hist) > 1 else 0
            elif self.detail_subtab == "stairs":
                for i, hr in enumerate(self._stair_bar_rects):
                    if hr.collidepoint(self._mouse_pos):
                        stair_hi = i
                        break

        return (
            self.active_tab,
            self.detail_subtab,
            panel_h,
            bot_on,
            self.bot_btn.text,
            self.bot_btn.hovered,
            self.bot_btn.pressed,
            self.replan_btn.hovered,
            self.replan_btn.pressed,
            close_hov,
            tab_live_hov,
            tab_charts_hov,
            self._tab_agents_rect.collidepoint(self._mouse_pos),
            repr(info.get("team")) if self.active_tab == "agents" else "",
            subtab_hov,
            spark_hi,
            stair_hi,
            str(info.get("strategy", "Ambush Sync")).strip() or "Ambush Sync",
            bool(info.get("path_verified", True)),
            max(0, int(info.get("approved", 0))),
            max(0, int(info.get("vetoed", 0))),
            str(info.get("bot_status", "Pathing")) if bot_on else "",
            arms_sig,
            int(info.get("wall_gen", 1)),
            round(float(info.get("wall_fit", 0.5)), 2),
            hist_sig,
            round(float(genome.get("range_mult", 1.0)), 2),
            round(float(genome.get("telegraph_scale", 1.0)), 2),
            round(float(genome.get("lead_time", 0.16)), 2),
            int(round(float(kalman.get("vx", 0.0)) / 5.0)),
            int(round(float(kalman.get("vy", 0.0)) / 5.0)),
            bool(kalman.get("has_landing", False)),
            round(float(kalman.get("ttl", 0.0)), 1),
            str(fuzzy.get("mode", info.get("platform_mode", "PATROL"))).upper(),
            int(round(float(fuzzy.get("mu_land", 0.0)) * 100.0)),
            int(round(float(fuzzy.get("mu_air", 0.0)) * 100.0)),
            int(round(float(fuzzy.get("mu_near", 0.0)) * 100.0)),
            int(round(float(fuzzy.get("disrupt", 0.0)) * 100.0)),
            str(info.get("stair_config", "Full Steps")),
            visits,
            has_stairs,
        )

    def render_card(self, surface: pygame.Surface, director: TrapDirector, assets: AssetManager) -> None:
        if not self.game_state.ai_debug_enabled:
            return
        self._sync_bot_label()
        info = director.get_debug_telemetry()
        if not isinstance(info, dict):
            info = {}

        panel_x = self._compute_panel_x(director)
        bot_on = bool(self.game_state.bot_player_enabled)
        if self.active_tab == "live":
            panel_h = 408 if bot_on else 390
        elif self.active_tab == "agents":
            panel_h = 514
        else:
            panel_h = 342
        self._sync_chrome_rects(panel_h, panel_x=panel_x)

        px_scr = self.panel_rect.x + _PANEL_PAD
        body_y_scr = self._tab_live_rect.bottom + 10
        if self.active_tab == "charts":
            self._sync_chart_hit_rects(px_scr, body_y_scr)

        cache_key = self._build_card_cache_key(director, info, self.panel_rect.height, bot_on)
        if self._card_cache is not None and self._card_cache_key == cache_key:
            surface.blit(self._card_cache, (self.panel_rect.x - 10, self.panel_rect.y - 7))
            return

        # Render full panel card once onto cached offscreen surface (10px left/right, 7px top shadow pad)
        card = pygame.Surface((self.panel_rect.width + 20, self.panel_rect.height + 20), pygame.SRCALPHA)
        local_panel = pygame.Rect(10, 7, self.panel_rect.width, self.panel_rect.height)
        draw_glass_panel(card, local_panel, _PANEL_BG, _PANEL_BORDER, radius=9, top_accent=True)

        f_hdr = assets.get_font("display", 14)
        f_sec = assets.get_font("display", 12)
        f_body = assets.get_font("body", 12)
        f_small = assets.get_font("body", 11)
        f_tiny = assets.get_font("mono", 10)
        f_btn = assets.get_font("display", 12)

        off_x = 10 - self.panel_rect.x
        off_y = 7 - self.panel_rect.y
        px = local_panel.x + _PANEL_PAD
        pr = local_panel.right - _PANEL_PAD
        y = local_panel.y

        # Header: title | status dot | close (x) button
        card.blit(f_hdr.render("AI TELEMETRY", True, _GOLD), (px, y + 9))
        close_hov = self._close_rect.collidepoint(self._mouse_pos)
        local_close = self._close_rect.move(off_x, off_y)
        if close_hov:
            pygame.draw.rect(card, (46, 54, 72), local_close, border_radius=4)
        cc = _TEXT_HI if close_hov else _TEXT_DIM
        cx_c, cy_c = local_close.center
        pygame.draw.line(card, cc, (cx_c - 4, cy_c - 4), (cx_c + 4, cy_c + 4), 2)
        pygame.draw.line(card, cc, (cx_c + 4, cy_c - 4), (cx_c - 4, cy_c + 4), 2)

        verified = bool(info.get("path_verified", True))
        status_txt = "Solvable" if verified else "Checking"
        status_col = _SAGE if verified else _GOLD
        st_s = f_small.render(status_txt, True, status_col)
        st_r = st_s.get_rect(midright=(local_close.left - 8, local_close.centery))
        card.blit(st_s, st_r)
        pygame.draw.circle(card, status_col, (st_r.left - 7, st_r.centery), 3)

        # Tabs
        local_tab_live = self._tab_live_rect.move(off_x, off_y)
        local_tab_charts = self._tab_charts_rect.move(off_x, off_y)
        self._draw_tab(
            card,
            local_tab_live,
            "Overview",
            self.active_tab == "live",
            self._tab_live_rect.collidepoint(self._mouse_pos),
            f_btn,
        )
        self._draw_tab(
            card,
            local_tab_charts,
            "Analytics",
            self.active_tab == "charts",
            self._tab_charts_rect.collidepoint(self._mouse_pos),
            f_btn,
        )

        self._draw_tab(
            card, self._tab_agents_rect.move(off_x, off_y), "Agents",
            self.active_tab == "agents", self._tab_agents_rect.collidepoint(self._mouse_pos), f_btn,
        )
        body_y = local_tab_live.bottom + 10
        if self.active_tab == "live":
            self._render_live_tab(card, director, info, px, pr, body_y, f_sec, f_body, f_small)
        elif self.active_tab == "agents":
            self._render_agents_tab(card, info.get("team", {}), px, pr, body_y, f_sec, f_body, f_tiny)
        else:
            # Save screen mouse pos & temporarily map into card-local coords for hover checks inside charts
            orig_mouse = self._mouse_pos
            self._mouse_pos = (orig_mouse[0] + off_x, orig_mouse[1] + off_y)
            try:
                self._render_charts_tab(card, info, px, pr, body_y, f_sec, f_small, f_tiny)
            finally:
                self._mouse_pos = orig_mouse
            # Restore screen-space chart hit rects after local render
            self._sync_chart_hit_rects(px_scr, body_y_scr)

        # Footer divider + tactile vault buttons
        orig_bot_rect = self.bot_btn.rect
        orig_rep_rect = self.replan_btn.rect
        self.bot_btn.rect = orig_bot_rect.move(off_x, off_y)
        self.replan_btn.rect = orig_rep_rect.move(off_x, off_y)
        try:
            fy = self.bot_btn.rect.top - 7
            pygame.draw.line(card, _DIVIDER, (px, fy), (pr, fy), 1)
            self.bot_btn.accent = (104, 200, 148, 225) if bot_on else (112, 128, 152, 210)
            self.bot_btn.render(card, f_btn)
            self.replan_btn.render(card, f_btn)
        finally:
            self.bot_btn.rect = orig_bot_rect
            self.replan_btn.rect = orig_rep_rect

        self._card_cache = card
        self._card_cache_key = cache_key
        surface.blit(card, (self.panel_rect.x - 10, self.panel_rect.y - 7))
