"""In-game HUD: stage badges, dash bar, top buttons, agent chatter feed, and stage intro."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

import pygame

from ..config import GEARS_PER_LEVEL, GLASS_ACCENT_DEFAULT, VIEWPORT_W
from ..math_utils import clamp
from .widgets import Button, draw_glass_panel, draw_outlined_text, wrap_text

if TYPE_CHECKING:
    from ..assets import AssetManager
    from ..game_state import GameState


class GameHUD:
    """Renders and handles the top HUD bar, feed toast, and stage-start story card."""

    def __init__(
        self,
        game_state: GameState,
        on_ai_toggle: Callable[[], None],
        on_retry: Callable[[], None],
        on_pause: Callable[[], None],
    ) -> None:
        self.game_state = game_state
        self._dash_ratio: float = 1.0
        self._dash_ready: bool = True

        self._feed_text: str = ""
        self._feed_accent: tuple[int, int, int] = (242, 107, 87)
        self._feed_timer: float = 0.0

        self._intro_active: bool = False
        self._intro_timer: float = 0.0
        self._intro_alpha: float = 1.0
        self._intro_info: dict[str, object] = {}

        self.ai_btn = Button(
            rect=pygame.Rect(VIEWPORT_W - 320, 12, 114, 34),
            text="AI View (F3)",
            on_click=on_ai_toggle,
            style="glass",
            font_size=14,
        )
        self.retry_btn = Button(
            rect=pygame.Rect(VIEWPORT_W - 198, 12, 92, 34),
            text="Retry (R)",
            on_click=on_retry,
            style="glass",
            font_size=14,
        )
        self.pause_btn = Button(
            rect=pygame.Rect(VIEWPORT_W - 98, 12, 82, 34),
            text="Pause",
            on_click=on_pause,
            style="glass",
            font_size=14,
        )

        self.game_state.on_feed.append(self._on_feed)
        self.game_state.on_dash_state.append(self._on_dash_state)
        self.maybe_show_stage_intro()

    def cleanup(self) -> None:
        if self._on_feed in self.game_state.on_feed:
            self.game_state.on_feed.remove(self._on_feed)
        if self._on_dash_state in self.game_state.on_dash_state:
            self.game_state.on_dash_state.remove(self._on_dash_state)

    def _on_feed(self, speaker: str, msg: str, accent: tuple[int, int, int]) -> None:
        self._feed_text = f"{speaker}: {msg}"
        self._feed_accent = accent
        self._feed_timer = 3.0

    def _on_dash_state(self, ratio: float, is_ready: bool) -> None:
        self._dash_ratio = clamp(ratio, 0.0, 1.0)
        self._dash_ready = is_ready

    def maybe_show_stage_intro(self) -> None:
        if not self.game_state.stage_intro_pending:
            return
        self.game_state.stage_intro_pending = False
        self._intro_info = self.game_state.get_level_info(self.game_state.current_level)
        self._intro_active = True
        self._intro_timer = 5.5
        self._intro_alpha = 1.0

    def dismiss_stage_intro(self) -> None:
        self._intro_active = False

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        for btn in (self.ai_btn, self.retry_btn, self.pause_btn):
            if btn.handle_event(event, mouse_pos):
                return True
        return False

    def update(self, delta: float, mouse_pos: tuple[int, int], dismiss_pressed: bool) -> None:
        self.ai_btn.text = "AI View: ON" if self.game_state.ai_debug_enabled else "AI View (F3)"
        self.ai_btn.accent = (71, 219, 250, 242) if self.game_state.ai_debug_enabled else GLASS_ACCENT_DEFAULT
        for btn in (self.ai_btn, self.retry_btn, self.pause_btn):
            btn.update_hover(mouse_pos)

        if self._feed_timer > 0.0:
            self._feed_timer = max(0.0, self._feed_timer - delta)

        if self._intro_active:
            self._intro_timer -= delta
            if self._intro_timer <= 0.0 or dismiss_pressed:
                self._intro_active = False

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        f_disp = assets.get_font("display", 15)
        f_mono = assets.get_font("mono", 14)
        f_dash = assets.get_font("display", 12)
        f_body = assets.get_font("body", 14)

        badge_bg = (20, 25, 36, 230)
        badge_border = (214, 173, 76, 158)

        # Left stats badges
        x = 16
        y = 12
        h = 34

        title = self.game_state.get_level_title(self.game_state.current_level)
        tw = f_disp.size(title)[0] + 22
        draw_glass_panel(surface, pygame.Rect(x, y, tw, h), badge_bg, badge_border, radius=8)
        draw_outlined_text(
            surface, title, f_disp, (245, 237, 219), (13, 18, 25), (x + 11, y + 7), outline_px=1
        )
        x += tw + 8

        # Deaths badge
        d_txt = str(self.game_state.deaths)
        dw = 34 + f_mono.size(d_txt)[0]
        draw_glass_panel(surface, pygame.Rect(x, y, dw, h), badge_bg, badge_border, radius=8)
        surface.blit(assets.get_scaled("sprites/icon_skull.png", 18, 18), (x + 8, y + 8))
        surface.blit(f_mono.render(d_txt, True, (242, 245, 250)), (x + 30, y + 7))
        x += dw + 8

        # Timer badge
        t_txt = self.game_state.format_time(self.game_state.level_elapsed_time)
        tiw = 34 + f_mono.size(t_txt)[0]
        draw_glass_panel(surface, pygame.Rect(x, y, tiw, h), badge_bg, badge_border, radius=8)
        surface.blit(assets.get_scaled("sprites/icon_timer.png", 18, 18), (x + 8, y + 8))
        surface.blit(f_mono.render(t_txt, True, (242, 245, 250)), (x + 30, y + 7))
        x += tiw + 8

        # Gears badge
        g_cnt = self.game_state.get_level_collected_gear_count(self.game_state.current_level)
        g_txt = f"{g_cnt}/{GEARS_PER_LEVEL}"
        gw = 34 + f_mono.size(g_txt)[0]
        draw_glass_panel(surface, pygame.Rect(x, y, gw, h), badge_bg, badge_border, radius=8)
        surface.blit(assets.get_scaled("sprites/golden_gear.png", 18, 18), (x + 8, y + 8))
        surface.blit(f_mono.render(g_txt, True, (242, 245, 250)), (x + 30, y + 7))
        x += gw + 8

        # Dash badge
        dash_w = 122
        draw_glass_panel(surface, pygame.Rect(x, y, dash_w, h), badge_bg, badge_border, radius=8)
        surface.blit(assets.get_scaled("sprites/icon_dash.png", 18, 18), (x + 8, y + 8))
        bar_rect = pygame.Rect(x + 30, y + 11, 46, 12)
        pygame.draw.rect(surface, (18, 23, 33), bar_rect, border_radius=4)
        fill_w = int(round((bar_rect.w - 2) * self._dash_ratio))
        if fill_w > 0:
            pygame.draw.rect(
                surface,
                (61, 214, 240),
                pygame.Rect(bar_rect.x + 1, bar_rect.y + 1, fill_w, bar_rect.h - 2),
                border_radius=3,
            )
        pygame.draw.rect(surface, (66, 82, 107), bar_rect, width=1, border_radius=4)
        dlbl = "DASH" if self._dash_ready else "..."
        dcol = (107, 240, 255) if self._dash_ready else (166, 173, 189)
        surface.blit(f_dash.render(dlbl, True, dcol), (x + 82, y + 9))

        # Right buttons
        f_btn = assets.get_font("display", 14)
        for btn in (self.ai_btn, self.retry_btn, self.pause_btn):
            btn.render(surface, f_btn)

        # Agent feed toast
        if self._feed_timer > 0.0 and self._feed_text:
            fw = min(760, f_body.size(self._feed_text)[0] + 28)
            frect = pygame.Rect((VIEWPORT_W - fw) // 2, 54, fw, 30)
            draw_glass_panel(
                surface, frect, (33, 36, 48, 224), (*self._feed_accent, 255), radius=10, top_accent=False
            )
            ftxt = f_body.render(self._feed_text, True, (242, 244, 248))
            surface.blit(ftxt, ftxt.get_rect(center=frect.center))

        # Stage-start story beat
        if self._intro_active and self._intro_info:
            card_w = 560
            card_h = 114
            crect = pygame.Rect((VIEWPORT_W - card_w) // 2, 92, card_w, card_h)
            accent = self._intro_info.get("color", (242, 199, 61))
            draw_glass_panel(
                surface,
                crect,
                (33, 36, 48, 238),
                (*accent, 255),  # type: ignore[misc]
                radius=14,
                top_accent=False,
            )
            portrait_path = str(self._intro_info.get("portrait", "sprites/agent_spike.png"))
            psurf = assets.get_scaled(portrait_path, 58, 58)
            surface.blit(psurf, psurf.get_rect(center=(crect.x + 44, crect.centery)))

            f_spk = assets.get_font("display", 17)
            f_bdy = assets.get_font("body", 15)
            f_hint = assets.get_font("body", 12)
            spk = f"{self._intro_info.get('speaker', '')} — {self._intro_info.get('subtitle', '')}"
            surface.blit(f_spk.render(spk, True, accent), (crect.x + 86, crect.y + 12))  # type: ignore[arg-type]

            body_lines = wrap_text(str(self._intro_info.get("intro", "")), f_bdy, card_w - 106)
            by = crect.y + 38
            for line in body_lines[:2]:
                surface.blit(f_bdy.render(line, True, (242, 240, 232)), (crect.x + 86, by))
                by += 20

            hint = f_hint.render("Move or jump to dismiss", True, (158, 173, 199))
            surface.blit(hint, (crect.x + 86, crect.bottom - 24))
