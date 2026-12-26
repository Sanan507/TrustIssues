"""In-game HUD: stage badges, dash bar, AI toggle & pause buttons, feed toast, intro, and control strip."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

import pygame

from ..config import CYAN_ACCENT, GEARS_PER_LEVEL, VIEWPORT_H, VIEWPORT_W
from ..game_state import format_key_name
from ..math_utils import clamp
from .widgets import Button, draw_glass_panel, draw_outlined_text, wrap_text

if TYPE_CHECKING:
    from ..assets import AssetManager
    from ..game_state import GameState


class GameHUD:
    """Renders and handles the top HUD bar, feed toast, stage intro card, and Stage 1 control strip."""

    def __init__(
        self,
        game_state: GameState,
        on_pause: Callable[[], None],
        on_toggle_ai_debug: Callable[[], None] | None = None,
    ) -> None:
        self.game_state = game_state
        self._on_toggle_ai_debug = on_toggle_ai_debug
        self._dash_ratio: float = 1.0
        self._dash_ready: bool = True

        self._feed_text: str = ""
        self._feed_accent: tuple[int, int, int] = (242, 107, 87)
        self._feed_timer: float = 0.0

        self._intro_active: bool = False
        self._intro_timer: float = 0.0
        self._intro_alpha: float = 1.0
        self._intro_info: dict[str, object] = {}
        self.intro_rect = pygame.Rect((VIEWPORT_W - 560) // 2, VIEWPORT_H - 134, 560, 114)

        self._controls_strip_alpha: float = 1.0
        self._controls_strip_fading: bool = False
        self._controls_strip_grace: float = 0.0
        self._last_level_seen: int = self.game_state.current_level

        self.pause_btn = Button(
            rect=pygame.Rect(VIEWPORT_W - 54, 12, 38, 34),
            text="",
            on_click=on_pause,
            style="glass",
            font_size=14,
        )
        self.ai_toggle_btn = Button(
            rect=pygame.Rect(VIEWPORT_W - 54 - 8 - 84, 12, 84, 34),
            text="AI (F3)",
            on_click=self._handle_ai_toggle,
            style="glass",
            font_size=12,
        )

        self.game_state.on_feed.append(self._on_feed)
        self.game_state.on_dash_state.append(self._on_dash_state)
        self.maybe_show_stage_intro()

    @property
    def is_intro_active(self) -> bool:
        return self._intro_active

    def _handle_ai_toggle(self) -> None:
        if self._on_toggle_ai_debug is not None:
            self._on_toggle_ai_debug()
        else:
            self.game_state.set_ai_debug_enabled(not self.game_state.ai_debug_enabled)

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
        self._last_level_seen = self.game_state.current_level
        if self.game_state.current_level == 1:
            self._controls_strip_alpha = 1.0
            self._controls_strip_fading = False
            self._controls_strip_grace = 0.0
        if not self.game_state.stage_intro_pending:
            return
        self.game_state.stage_intro_pending = False
        if self.game_state.bot_player_enabled:
            return
        self._intro_info = self.game_state.get_level_info(self.game_state.current_level)
        self._intro_active = True
        self._intro_timer = 5.5
        self._intro_alpha = 1.0

    def dismiss_stage_intro(self) -> None:
        if self._intro_active:
            self._intro_active = False
            self._controls_strip_grace = 0.25

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if self.ai_toggle_btn.handle_event(event, mouse_pos):
            return True
        return self.pause_btn.handle_event(event, mouse_pos)

    def update(self, delta: float, mouse_pos: tuple[int, int], dismiss_pressed: bool) -> None:
        if self.game_state.current_level != self._last_level_seen:
            self._last_level_seen = self.game_state.current_level
            if self.game_state.current_level == 1:
                self._controls_strip_alpha = 1.0
                self._controls_strip_fading = False
                self._controls_strip_grace = 0.0

        if self.game_state.bot_player_enabled:
            self.dismiss_stage_intro()
        self.pause_btn.update_hover(mouse_pos)
        self.ai_toggle_btn.update_hover(mouse_pos)

        if self._feed_timer > 0.0:
            self._feed_timer = max(0.0, self._feed_timer - delta)

        if self._intro_active:
            self._intro_timer -= delta
            if self._intro_timer <= 0.0 or dismiss_pressed:
                self._intro_active = False
                self._controls_strip_grace = 0.25
        elif self.game_state.current_level == 1:
            if self._controls_strip_grace > 0.0:
                self._controls_strip_grace = max(0.0, self._controls_strip_grace - delta)
            elif dismiss_pressed and not self._controls_strip_fading:
                self._controls_strip_fading = True
            if self._controls_strip_fading and self._controls_strip_alpha > 0.0:
                self._controls_strip_alpha = max(0.0, self._controls_strip_alpha - delta * 1.6)

    def _build_control_hints(self) -> list[tuple[str, str]]:
        kb = getattr(self.game_state, "key_bindings", {})
        lk = kb.get("move_left", pygame.K_a)
        rk = kb.get("move_right", pygame.K_d)
        if lk == pygame.K_a and rk == pygame.K_d:
            move_lbl = "A/D"
        else:
            move_lbl = f"{format_key_name(lk)}/{format_key_name(rk)}"
        jump_lbl = format_key_name(kb.get("jump", pygame.K_SPACE))
        raw_dash = kb.get("dash", pygame.K_LSHIFT)
        dash_lbl = "Shift" if raw_dash in (pygame.K_LSHIFT, pygame.K_RSHIFT) else format_key_name(raw_dash)
        retry_lbl = format_key_name(kb.get("retry", pygame.K_r))
        ai_lbl = format_key_name(kb.get("ai_debug", pygame.K_F3))
        bot_lbl = format_key_name(kb.get("bot_toggle", pygame.K_b))
        return [
            (move_lbl, "Move"),
            (jump_lbl, "Jump"),
            (dash_lbl, "Dash"),
            (retry_lbl, "Retry"),
            (ai_lbl, "AI Telemetry"),
            (bot_lbl, "Bot"),
        ]

    def _render_control_strip(self, surface: pygame.Surface, assets: AssetManager) -> None:
        if self._controls_strip_alpha <= 0.01:
            return
        hints = self._build_control_hints()
        f_key = assets.get_font("mono", 11)
        f_lbl = assets.get_font("body", 12)
        item_gap = 12
        pad_x = 14
        strip_h = 30

        item_widths: list[int] = []
        total_w = pad_x * 2 - item_gap
        for key_txt, desc_txt in hints:
            kw = f_key.size(key_txt)[0] + 10
            lw = f_lbl.size(desc_txt)[0]
            iw = kw + 5 + lw
            item_widths.append(iw)
            total_w += iw + item_gap

        strip_surf = pygame.Surface((total_w + 16, strip_h + 16), pygame.SRCALPHA)
        local_rect = pygame.Rect(8, 6, total_w, strip_h)
        draw_glass_panel(
            strip_surf,
            local_rect,
            (15, 20, 31, 224),
            (71, 219, 250, 145),
            radius=8,
            top_accent=True,
        )

        ix = local_rect.x + pad_x
        for (key_txt, desc_txt), iw in zip(hints, item_widths):
            kw = f_key.size(key_txt)[0] + 10
            krect = pygame.Rect(ix, local_rect.y + 6, kw, 18)
            pygame.draw.rect(strip_surf, (28, 38, 56), krect, border_radius=4)
            pygame.draw.rect(strip_surf, (94, 128, 168), krect, width=1, border_radius=4)
            ks = f_key.render(key_txt, True, CYAN_ACCENT)
            strip_surf.blit(ks, ks.get_rect(center=krect.center))
            ls = f_lbl.render(desc_txt, True, (224, 232, 242))
            strip_surf.blit(ls, ls.get_rect(midleft=(krect.right + 5, local_rect.centery)))
            ix += iw + item_gap

        strip_surf.set_alpha(int(round(clamp(self._controls_strip_alpha, 0.0, 1.0) * 255)))
        dest_x = (VIEWPORT_W - total_w) // 2 - 8
        dest_y = VIEWPORT_H - 46 - 6
        surface.blit(strip_surf, (dest_x, dest_y))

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
        g_cnt = self.game_state.get_current_attempt_gear_count()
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

        # Top-right AI quick-toggle pill (tracks configured ai_debug key binding)
        kb = getattr(self.game_state, "key_bindings", {})
        ai_key_lbl = format_key_name(kb.get("ai_debug", pygame.K_F3))
        ai_pill_label = f"AI ({ai_key_lbl})"
        f_ai = assets.get_font("display", 12)
        ai_w = max(84, 30 + f_ai.size(ai_pill_label)[0])
        ai_right = self.pause_btn.rect.left - 8
        self.ai_toggle_btn.rect = pygame.Rect(ai_right - ai_w, 12, ai_w, 34)
        self.ai_toggle_btn.text = ai_pill_label

        # Top-right AI Brain toggle plate (matches beveled slate-brass vault HUD)
        ai_on = bool(self.game_state.ai_debug_enabled)
        ai_rect = self.ai_toggle_btn.rect
        if ai_on:
            ai_bg = (30, 36, 46, 242)
            ai_br = (230, 184, 66, 235)
        elif self.ai_toggle_btn.hovered:
            ai_bg = (38, 44, 58, 240)
            ai_br = (214, 173, 76, 215)
        else:
            ai_bg = badge_bg
            ai_br = badge_border
        draw_glass_panel(surface, ai_rect, ai_bg, ai_br, radius=8, top_accent=ai_on)
        dot_col = (104, 194, 148) if ai_on else (118, 128, 146)
        pygame.draw.circle(surface, dot_col, (ai_rect.x + 13, ai_rect.centery), 3)
        if ai_on:
            pygame.draw.circle(surface, (186, 242, 212), (ai_rect.x + 13, ai_rect.centery), 1)
        ai_txt = f_ai.render(
            ai_pill_label, True, (245, 237, 219) if ai_on else (206, 212, 224)
        )
        surface.blit(ai_txt, ai_txt.get_rect(midleft=(ai_rect.x + 22, ai_rect.centery)))

        # Pause button
        f_btn = assets.get_font("display", 14)
        self.pause_btn.render(surface, f_btn)
        p_col = (216, 222, 232) if self.pause_btn.hovered else (168, 176, 190)
        pcx, pcy = self.pause_btn.rect.center
        pygame.draw.rect(surface, p_col, pygame.Rect(pcx - 5, pcy - 7, 4, 14), border_radius=1)
        pygame.draw.rect(surface, p_col, pygame.Rect(pcx + 1, pcy - 7, 4, 14), border_radius=1)

        # Agent feed toast
        if self._feed_timer > 0.0 and self._feed_text:
            fw = min(760, f_body.size(self._feed_text)[0] + 28)
            frect = pygame.Rect((VIEWPORT_W - fw) // 2, 54, fw, 30)
            draw_glass_panel(
                surface, frect, (33, 36, 48, 224), (*self._feed_accent, 255), radius=10, top_accent=False
            )
            ftxt = f_body.render(self._feed_text, True, (242, 244, 248))
            surface.blit(ftxt, ftxt.get_rect(center=frect.center))

        # Stage-start story beat (bottom-center so top-half agents and gears stay unobstructed)
        if self._intro_active and self._intro_info:
            card_w = 560
            card_h = 114
            crect = pygame.Rect((VIEWPORT_W - card_w) // 2, VIEWPORT_H - 134, card_w, card_h)
            self.intro_rect = crect
            accent = self._intro_info.get("color", (242, 199, 61))
            draw_glass_panel(
                surface,
                crect,
                (22, 27, 40, 240),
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

            hint = f_hint.render("Timer paused — move or jump to start", True, (158, 173, 199))
            surface.blit(hint, (crect.x + 86, crect.bottom - 24))
        elif self.game_state.current_level == 1:
            self._render_control_strip(surface, assets)
