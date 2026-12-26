"""In-game HUD: stage badges, dash bar, AI toggle & pause buttons, feed toast, intro, and control strip."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

import pygame

from ..config import CYAN_ACCENT, GEARS_PER_LEVEL, VIEWPORT_H, VIEWPORT_W
from ..game_state import format_key_name
from ..math_utils import clamp
from .widgets import Button, draw_glass_panel, wrap_text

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
            rect=pygame.Rect(VIEWPORT_W - 62, 12, 44, 40),
            text="",
            on_click=on_pause,
            style="glass",
            font_size=14,
        )
        self.ai_toggle_btn = Button(
            rect=pygame.Rect(VIEWPORT_W - 172, 12, 100, 40),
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
        f_key = assets.get_font("mono", 13)
        f_lbl = assets.get_font("body", 14)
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
        gs = self.game_state
        white, muted, cyan = (242, 241, 234), (165, 176, 195), (104, 215, 220)
        digits = assets.get_font("display", 20)
        small = assets.get_font("display", 15)
        f_body = assets.get_font("body", 15)
        surface.fill("#101522", (0, 0, VIEWPORT_W, 78))
        for x, name, value in (
            (40, f"STAGE  {gs.current_level:02}", gs.get_level_info(gs.current_level)["name"]),
            (391, "TIME", gs.format_time(gs.level_elapsed_time)),
            (528, "DEATHS", gs.deaths),
            (645, "GEARS", f"{gs.get_current_attempt_gear_count()} / {GEARS_PER_LEVEL}"),
        ):
            surface.blit(small.render(name, True, muted), (x, 12))
            surface.blit(digits.render(str(value), True, white), (x, 33))
        surface.blit(small.render("DASH", True, muted), (774, 12))
        surface.fill("#313b4e", (774, 43, 112, 5))
        surface.fill(cyan if self._dash_ready else muted, (774, 43, round(112 * self._dash_ratio), 5))
        ai_key = format_key_name(gs.key_bindings.get("ai_debug", pygame.K_F3))
        self.ai_toggle_btn.text = f"AI ({ai_key})"
        ai_w = max(100, small.size(self.ai_toggle_btn.text)[0] + 38)
        self.ai_toggle_btn.rect = pygame.Rect(self.pause_btn.rect.left - 10 - ai_w, 12, ai_w, 40)
        if gs.bot_player_enabled:
            label = small.render("BOT ON", True, (130, 243, 180))
            surface.blit(label, label.get_rect(midright=(self.ai_toggle_btn.rect.left - 23, 32)))
        for button in (self.ai_toggle_btn, self.pause_btn):
            active = button is self.ai_toggle_btn and gs.ai_debug_enabled
            bg = (52, 66, 88) if button.hovered else (32, 43, 63)
            pygame.draw.rect(surface, bg, button.rect, border_radius=4)
            border = cyan if active or button.hovered else (82, 101, 124)
            pygame.draw.rect(surface, border, button.rect, 1, border_radius=4)
        ai = self.ai_toggle_btn.rect
        pygame.draw.circle(surface, cyan if gs.ai_debug_enabled else (137, 153, 174), (ai.x + 17, 32), 4)
        label = small.render(self.ai_toggle_btn.text, True, white)
        surface.blit(label, label.get_rect(center=(ai.centerx + 8, 32)))
        for off in (-6, 2):
            pygame.draw.rect(surface, white, (self.pause_btn.rect.centerx + off, 24, 4, 16), border_radius=1)

        if self._feed_timer > 0 and self._feed_text and not self._intro_active:
            message = self._feed_text
            if f_body.size(message)[0] > 702:
                message = wrap_text(message, f_body, 682)[0] + "..."
            label = f_body.render(message, True, white)
            rect = label.get_rect(center=(VIEWPORT_W // 2, VIEWPORT_H - 37)).inflate(34, 16)
            pygame.draw.rect(surface, "#101522", rect, border_radius=4)
            surface.blit(label, label.get_rect(center=rect.center))

        # Stage-start story beat (bottom-center so top-half agents and gears stay unobstructed)
        if self._intro_active and self._intro_info:
            card_w = 560
            card_h = 114
            crect = pygame.Rect((VIEWPORT_W - card_w) // 2, VIEWPORT_H - 134, card_w, card_h)
            self.intro_rect = crect
            accent = self._intro_info.get("color", (242, 199, 61))
            pygame.draw.rect(surface, "#101522", crect, border_radius=5)
            pygame.draw.rect(surface, accent, (crect.x, crect.y + 12, 3, crect.height - 24))
            portrait_path = str(self._intro_info.get("portrait", "sprites/agent_spike.png"))
            psurf = assets.get_scaled(portrait_path, 58, 58)
            surface.blit(psurf, psurf.get_rect(center=(crect.x + 44, crect.centery)))

            f_spk = assets.get_font("display", 17)
            f_bdy = assets.get_font("body", 15)
            f_hint = assets.get_font("body", 14)
            spk = f"{self._intro_info.get('speaker', '')} — {self._intro_info.get('subtitle', '')}"
            surface.blit(f_spk.render(spk, True, accent), (crect.x + 86, crect.y + 12))  # type: ignore[arg-type]

            body_lines = wrap_text(str(self._intro_info.get("intro", "")), f_bdy, card_w - 106)
            by = crect.y + 38
            for line in body_lines[:2]:
                surface.blit(f_bdy.render(line, True, (242, 240, 232)), (crect.x + 86, by))
                by += 20

            hint = f_hint.render("Timer paused — move or jump to start", True, (158, 173, 199))
            surface.blit(hint, (crect.x + 86, crect.bottom - 24))
        elif gs.current_level == 1 and not gs.bot_player_enabled and self._feed_timer <= 0:
            self._render_control_strip(surface, assets)
