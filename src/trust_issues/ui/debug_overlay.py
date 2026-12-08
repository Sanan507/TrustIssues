"""Visual AI Debug View & Telemetry HUD overlay."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

import pygame

from ..config import CYAN_ACCENT, EMERALD_ACCENT, VIEWPORT_W
from .widgets import Button, draw_glass_panel

if TYPE_CHECKING:
    from ..assets import AssetManager
    from ..director import TrapDirector
    from ..game_state import GameState


class AIDebugOverlay:
    """Renders verified A* path, Kalman trajectory arc, agent vectors, and telemetry card."""

    def __init__(
        self,
        game_state: GameState,
        on_bot_toggle: Callable[[], None],
        on_replan: Callable[[], None],
    ) -> None:
        self.game_state = game_state
        self.on_bot_toggle = on_bot_toggle
        self.on_replan = on_replan

        self.panel_rect = pygame.Rect(VIEWPORT_W - 334, 62, 318, 226)
        self.bot_btn = Button(
            rect=pygame.Rect(self.panel_rect.x + 12, self.panel_rect.y + 182, 184, 32),
            text="Bot: OFF (B)",
            on_click=self.on_bot_toggle,
            style="gold",
            font_size=13,
        )
        self.replan_btn = Button(
            rect=pygame.Rect(self.panel_rect.x + 204, self.panel_rect.y + 182, 102, 32),
            text="Re-Plan",
            on_click=self.on_replan,
            style="gold",
            font_size=13,
        )

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if not self.game_state.ai_debug_enabled:
            return False
        if self.bot_btn.handle_event(event, mouse_pos):
            return True
        if self.replan_btn.handle_event(event, mouse_pos):
            return True
        return False

    def update(self, mouse_pos: tuple[int, int]) -> None:
        if not self.game_state.ai_debug_enabled:
            return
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

    def render_card(self, surface: pygame.Surface, director: TrapDirector, assets: AssetManager) -> None:
        if not self.game_state.ai_debug_enabled:
            return
        info = director.get_debug_telemetry()
        verified = bool(info.get("path_verified", True))

        stair_cfg = info.get("stair_config", "Full Steps")
        stair_sc = float(info.get("stair_score", 0.0))
        app_cnt = int(info.get("approved", 0))
        veto_cnt = int(info.get("vetoed", 0))
        ver_ms = float(info.get("verify_ms", 0.0))
        lines = [
            f"Strategy : {info.get('strategy', 'Sync')}",
            f"Walls GA : Gen #{info.get('wall_gen', 1)} | Fit {float(info.get('wall_fit', 0.5)):.2f}",
            f"Spike TS : {info.get('spike_arm', 'Ambush')} (p={float(info.get('spike_sample', 0.5)):.2f})",
            f"Platform : {info.get('platform_mode', 'PATROL')} (Kalman+Fuzzy)",
            f"Stairs   : {stair_cfg} (MCTS {stair_sc:.2f})",
            f"Fairness : {app_cnt} OK / {veto_cnt} Veto ({ver_ms:.1f}ms)",
        ]
        if self.game_state.bot_player_enabled:
            lines.append(f"Bot Mode : ACTIVE ({info.get('bot_status', 'Pathing')})")

        card_h = 128 + len(lines) * 18
        self.panel_rect.height = card_h
        self.bot_btn.rect.y = self.panel_rect.y + card_h - 42
        self.replan_btn.rect.y = self.panel_rect.y + card_h - 42

        draw_glass_panel(
            surface,
            self.panel_rect,
            bg_rgba=(15, 20, 31, 232),
            border_rgba=(66, 199, 235, 200),
            radius=8,
            top_accent=True,
        )

        f_disp = assets.get_font("display", 15)
        f_mono = assets.get_font("mono", 11)
        f_body = assets.get_font("body", 11)

        surface.blit(
            f_disp.render("AI TELEMETRY", True, CYAN_ACCENT), (self.panel_rect.x + 12, self.panel_rect.y + 10)
        )
        pill_txt = "PATH VERIFIED" if verified else "RE-CHECKING"
        pill_col = EMERALD_ACCENT if verified else (250, 189, 71)
        pill_surf = f_mono.render(pill_txt, True, pill_col)
        surface.blit(
            pill_surf, pill_surf.get_rect(topright=(self.panel_rect.right - 12, self.panel_rect.y + 12))
        )

        pygame.draw.line(
            surface,
            (61, 82, 112),
            (self.panel_rect.x + 12, self.panel_rect.y + 34),
            (self.panel_rect.right - 12, self.panel_rect.y + 34),
            1,
        )

        y = self.panel_rect.y + 42
        for line in lines:
            surface.blit(f_mono.render(line, True, (219, 230, 242)), (self.panel_rect.x + 12, y))
            y += 18

        leg = f_body.render("Cyan: Kalman Arc  |  Emerald: Verified Path", True, (153, 173, 199))
        surface.blit(leg, (self.panel_rect.x + 12, y + 6))

        self.bot_btn.render(surface, f_disp)
        self.replan_btn.render(surface, f_disp)
