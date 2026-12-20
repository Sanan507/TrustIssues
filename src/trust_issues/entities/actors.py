"""Interactive level actors: TrapAgent, AgentSpeechBubble, HelperNPC, GoldenGear, ExitPortal."""

from __future__ import annotations

import math
import random
import threading
from enum import IntEnum
from typing import TYPE_CHECKING, Callable

import pygame

from ..config import VIEWPORT_W
from ..math_utils import RectF, Vec2, clamp, ease_out_back, ease_out_cubic, lerpf

if TYPE_CHECKING:
    from ..assets import AssetManager
    from ..audio import AudioManager
    from ..game_state import GameState


class AgentType(IntEnum):
    SPIKE = 0
    WALL = 1
    HOLE = 2


TAUNT_POOLS: dict[AgentType, dict[str, list[str]]] = {
    AgentType.SPIKE: {
        "trap": ["Gotcha!", "Sharp move!", "Pointy surprise!", "Hehe!", "Watch the edge!"],
        "combo": ["Spike combo!", "Right on cue!", "Two-piece!", "Hehe!"],
        "kill": ["Gotcha!", "Too sharp!", "Ouch—hehe!", "Nailed it!"],
        "gravity": ["Upside down!", "Haha! Flip!", "Ceiling spikes!", "Flippy time!"],
        "surprise": ["Aha! Surprise!", "Nice dodge—NOT!", "Hehe!"],
    },
    AgentType.WALL: {
        "trap": ["Bonk!", "Blocked!", "Oops!", "Dead end!", "Surprise wall!"],
        "combo": ["Pinched ya!", "Nice try!", "No shortcut!", "Blocked!"],
        "kill": ["Bonk! Haha!", "Smack!", "Wall wins!", "Oops! Haha!"],
        "gravity": ["Upside down!", "Haha! Flip!", "Up is down!", "Flip it!"],
        "surprise": ["Not so fast!", "Bonk!", "Haha!"],
    },
    AgentType.HOLE: {
        "trap": ["Watch your step!", "Going down?", "Haha!", "Floor's gone!", "Mind the gap!"],
        "combo": ["Drop in!", "See ya!", "Falling for it?", "Haha!"],
        "kill": ["Going down!", "Bye-bye!", "Haha! Pit!", "Watch your step!"],
        "gravity": ["Upside down!", "Haha! Fall up!", "Gravity who?", "Flip time!"],
        "surprise": ["Sneaky, right?", "Oopsie!", "Haha!"],
    },
}


class AgentSpeechBubble:
    """Clean 2D vector speech bubble with rounded pill, pointer tail, and HUD clearance."""

    SAFE_TOP = 104.0
    SAFE_BOTTOM = 696.0
    SAFE_MARGIN_X = 16.0
    TAIL_HEIGHT = 10.0
    CORNER_RADIUS = 12
    FONT_SIZE = 15
    FADE_IN_TIME = 0.08
    FADE_OUT_TIME = 0.28

    DEFAULT_BG_COLOR: tuple[int, int, int] = (22, 27, 40)
    DEFAULT_TEXT_COLOR: tuple[int, int, int] = (245, 246, 250)
    OUTER_STROKE_COLOR: tuple[int, int, int] = (10, 12, 18)

    def __init__(self) -> None:
        self.visible: bool = False
        self.text: str = ""
        self._bubble_size: Vec2 = Vec2(92.0, 32.0)
        self._border_color: tuple[int, int, int] = (242, 92, 79)
        self._bg_color: tuple[int, int, int] = self.DEFAULT_BG_COLOR
        self._text_color: tuple[int, int, int] = self.DEFAULT_TEXT_COLOR
        self._tail_tip_x: float = 0.0
        self._point_up: bool = False
        self._age: float = 0.0
        self._duration: float = 1.75
        self._alpha: float = 1.0
        self._scale: float = 1.0
        self._is_laugh: bool = False
        self._global_pos: Vec2 = Vec2(0.0, 0.0)
        self._needs_measure: bool = False

    def show_bubble(
        self,
        text: str,
        accent_color: tuple[int, int, int],
        duration: float = 1.75,
        is_laugh: bool = False,
        bg_tint: tuple[int, int, int] = (22, 27, 40),
        font: pygame.font.Font | None = None,
    ) -> None:
        if not text:
            return
        self.text = text
        self._border_color = accent_color
        self._bg_color = bg_tint
        self._is_laugh = is_laugh
        self._duration = max(0.85, duration)
        self._age = 0.0

        if font is not None:
            tw, th = font.size(text)
            self._needs_measure = False
        else:
            tw, th = len(text) * 9, 18
            self._needs_measure = True
        w = clamp(float(tw) + 28.0, 70.0, 244.0)
        h = max(float(th) + 12.0, 32.0)
        self._bubble_size = Vec2(w, h)
        self.visible = True
        self._scale = 0.32
        self._alpha = 0.0

    def hide_immediate(self) -> None:
        self.visible = False
        self._scale = 1.0
        self._alpha = 1.0

    def update(self, delta: float, parent_pos: Vec2) -> None:
        if not self.visible:
            return
        self._age += delta
        if self._age >= self._duration:
            self.hide_immediate()
            return

        if self._age < 0.19:
            self._scale = lerpf(0.32, 1.0, ease_out_back(self._age / 0.19))
        else:
            self._scale = 1.0

        fade_start = self._duration - self.FADE_OUT_TIME
        if self._age < self.FADE_IN_TIME:
            self._alpha = clamp(self._age / self.FADE_IN_TIME, 0.0, 1.0)
        elif self._age > fade_start:
            fade_t = clamp((self._age - fade_start) / self.FADE_OUT_TIME, 0.0, 1.0)
            self._alpha = 1.0 - fade_t
            self._scale = lerpf(1.0, 0.90, fade_t)
        else:
            self._alpha = 1.0

        bob_speed = 5.2 if self._is_laugh else 3.3
        bob_amp = 3.6 if self._is_laugh else 2.2
        bob_y = math.sin(self._age * bob_speed) * bob_amp

        half_w = self._bubble_size.x * 0.5
        clamped_x = clamp(parent_pos.x, half_w + self.SAFE_MARGIN_X, VIEWPORT_W - half_w - self.SAFE_MARGIN_X)
        center_top_zone = abs(clamped_x - 640.0) < (290.0 + half_w)
        safe_top_y = 132.0 if center_top_zone else self.SAFE_TOP

        desired_tip_y = parent_pos.y - 26.0 + bob_y
        top_edge = desired_tip_y - self.TAIL_HEIGHT - self._bubble_size.y
        if top_edge < safe_top_y:
            self._point_up = True
            desired_tip_y = min(
                parent_pos.y + 26.0 - bob_y, self.SAFE_BOTTOM - self.TAIL_HEIGHT - self._bubble_size.y
            )
        else:
            self._point_up = False

        self._global_pos = Vec2(clamped_x, desired_tip_y)
        self._tail_tip_x = clamp(parent_pos.x - clamped_x, -half_w + 15.0, half_w - 15.0)

    def get_screen_rect(self) -> RectF:
        w = self._bubble_size.x * max(0.5, self._scale)
        h = self._bubble_size.y * max(0.5, self._scale)
        tail_h = self.TAIL_HEIGHT * max(0.5, self._scale)
        left = self._global_pos.x - w * 0.5
        if self._point_up:
            top = self._global_pos.y + tail_h
        else:
            top = self._global_pos.y - tail_h - h
        return RectF(left, top, w, h)

    def set_screen_rect_pos(self, left: float, top: float, parent_pos: Vec2) -> None:
        w = self._bubble_size.x * max(0.5, self._scale)
        h = self._bubble_size.y * max(0.5, self._scale)
        tail_h = self.TAIL_HEIGHT * max(0.5, self._scale)
        half_w = w * 0.5
        cx = clamp(left + half_w, half_w + self.SAFE_MARGIN_X, VIEWPORT_W - half_w - self.SAFE_MARGIN_X)
        center_top_zone = abs(cx - 640.0) < (290.0 + half_w)
        safe_top_y = 132.0 if center_top_zone else self.SAFE_TOP
        clamped_top = clamp(top, safe_top_y, self.SAFE_BOTTOM - h - tail_h)
        if self._point_up:
            tip_y = clamped_top - tail_h
        else:
            tip_y = clamped_top + h + tail_h
        self._global_pos = Vec2(cx, tip_y)
        self._tail_tip_x = clamp(parent_pos.x - cx, -half_w + 15.0, half_w - 15.0)

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        if not self.visible or self._alpha <= 0.01:
            return
        if self._needs_measure:
            font_m = assets.get_font("display", self.FONT_SIZE)
            tw, th = font_m.size(self.text)
            self._bubble_size = Vec2(clamp(float(tw) + 28.0, 70.0, 244.0), max(float(th) + 12.0, 32.0))
            self._needs_measure = False
        w = int(round(self._bubble_size.x * self._scale))
        h = int(round(self._bubble_size.y * self._scale))
        if w < 10 or h < 10:
            return
        tail_h = int(round(self.TAIL_HEIGHT * self._scale))
        alpha_i = int(clamp(self._alpha, 0.0, 1.0) * 250)

        surf_w = w + 16
        surf_h = h + tail_h + 16
        tmp = pygame.Surface((surf_w, surf_h), pygame.SRCALPHA)
        cx = surf_w // 2
        if self._point_up:
            rect_top = 8 + tail_h
            tip_y = 8
        else:
            rect_top = 8
            tip_y = 8 + h + tail_h
        box = pygame.Rect(cx - w // 2, rect_top, w, h)

        # Shadow
        shadow_box = box.move(0, 3)
        pygame.draw.rect(tmp, (8, 10, 16, int(0.42 * alpha_i)), shadow_box, border_radius=self.CORNER_RADIUS)

        # Dark obsidian slate fill, dark outer stroke & vivid agent-colored border
        pygame.draw.rect(tmp, (*self._bg_color, alpha_i), box, border_radius=self.CORNER_RADIUS)
        pygame.draw.rect(
            tmp,
            (*self.OUTER_STROKE_COLOR, alpha_i),
            box.inflate(4, 4),
            width=3,
            border_radius=self.CORNER_RADIUS + 1,
        )
        pygame.draw.rect(tmp, (*self._border_color, alpha_i), box, width=2, border_radius=self.CORNER_RADIUS)

        # Pointer tail
        tx = int(round(cx + self._tail_tip_x * self._scale))
        base_x = clamp(tx * 0.45 + cx * 0.55, box.left + 14.0, box.right - 14.0)
        base_y = box.top + 1 if self._point_up else box.bottom - 1
        pts = [(int(base_x - 6), base_y), (int(base_x + 6), base_y), (tx, tip_y)]
        pygame.draw.polygon(tmp, (*self._bg_color, alpha_i), pts)
        stroke_tip_y = tip_y + (-1 if self._point_up else 1)
        pygame.draw.lines(
            tmp,
            (*self.OUTER_STROKE_COLOR, alpha_i),
            False,
            [(int(base_x - 7), base_y), (tx, stroke_tip_y), (int(base_x + 7), base_y)],
            3,
        )
        pygame.draw.lines(
            tmp,
            (*self._border_color, alpha_i),
            False,
            [(int(base_x - 6), base_y), (tx, tip_y), (int(base_x + 6), base_y)],
            2,
        )

        font = assets.get_font("display", self.FONT_SIZE)
        txt_surf = font.render(self.text, True, self._text_color)
        if alpha_i < 250:
            txt_surf.set_alpha(alpha_i)
        txt_rect = txt_surf.get_rect(center=box.center)
        tmp.blit(txt_surf, txt_rect)

        blit_y = int(round(self._global_pos.y - tip_y))
        blit_x = int(round(self._global_pos.x - cx))
        surface.blit(tmp, (blit_x, blit_y))


class TrapAgent:
    """Floating AI trap agent (Spike, Wall, or Hole) that relocates and taunts."""

    BASE_SCALE = 0.21

    def __init__(
        self,
        agent_type: AgentType,
        agent_name: str,
        pos: Vec2,
        audio: AudioManager | None = None,
        assets: AssetManager | None = None,
    ) -> None:
        self.agent_type = agent_type
        self.agent_name = agent_name
        self.position = pos
        self._anchor_pos = pos
        self._target_anchor = pos
        self.patrol_radius = Vec2(28.0, 12.0)
        self.audio = audio
        self.assets = assets

        self.is_confused: bool = False
        self._time: float = random.uniform(0.0, math.tau)
        self._confused_timer: float = 0.0
        self._taunt_cooldown: float = 0.0
        self._last_taunts: dict[str, str] = {}
        self._facing: int = 1
        self._rotation_rad: float = 0.0
        self._pop_t: float = 1.0
        self._modulate: tuple[int, int, int, int] = (255, 255, 255, 255)
        self.speech_bubble = AgentSpeechBubble()

    def get_accent_color(self) -> tuple[int, int, int]:
        if self.agent_type == AgentType.SPIKE:
            return (242, 92, 79)
        if self.agent_type == AgentType.WALL:
            return (97, 143, 209)
        return (245, 148, 41)

    def _sprite_path(self) -> str:
        if self.agent_type == AgentType.SPIKE:
            return "sprites/agent_spike.png"
        if self.agent_type == AgentType.WALL:
            return "sprites/agent_wall.png"
        return "sprites/agent_hole.png"

    def set_anchor_immediate(self, new_pos: Vec2) -> None:
        self._anchor_pos = new_pos
        self._target_anchor = new_pos
        self.position = new_pos

    def relocate_to(self, new_pos: Vec2, callout_text: str = "", callout_duration: float = 1.6) -> None:
        self._target_anchor = Vec2(clamp(new_pos.x, 95.0, 1185.0), clamp(new_pos.y, 195.0, 460.0))
        if callout_text and not self.is_confused:
            self.show_callout(callout_text, callout_duration, False, True)

    def face_target(self, target_x: float) -> None:
        if self.is_confused:
            return
        self._facing = -1 if target_x < self.position.x else 1

    def can_taunt(self) -> bool:
        return not self.is_confused and self._taunt_cooldown <= 0.0

    def _pick_taunt(self, category: str) -> str:
        agent_dict = TAUNT_POOLS.get(self.agent_type, TAUNT_POOLS[AgentType.SPIKE])
        pool = agent_dict.get(category, agent_dict["trap"])
        if not pool:
            return "Hehe!"
        if len(pool) == 1:
            return pool[0]
        last_line = self._last_taunts.get(category, "")
        candidates = [line for line in pool if line != last_line]
        chosen = random.choice(candidates) if candidates else pool[0]
        self._last_taunts[category] = chosen
        return chosen

    def show_callout(
        self,
        text: str,
        duration: float = 1.65,
        is_laugh: bool = False,
        force: bool = False,
        custom_accent: tuple[int, int, int] | None = None,
    ) -> bool:
        if self.is_confused and not force:
            return False
        if not force and self._taunt_cooldown > 0.0:
            return False
        if not force:
            self._taunt_cooldown = 1.15

        accent = custom_accent if custom_accent is not None else self.get_accent_color()
        bg_tint = AgentSpeechBubble.DEFAULT_BG_COLOR
        if custom_accent is not None and custom_accent[2] > 204 and custom_accent[0] > 128:
            bg_tint = (38, 22, 54)

        is_main = threading.current_thread() is threading.main_thread()
        font = (
            self.assets.get_font("display", AgentSpeechBubble.FONT_SIZE)
            if (self.assets and is_main)
            else None
        )
        self.speech_bubble.show_bubble(text, accent, duration, is_laugh, bg_tint, font)
        self._pop_t = 0.0
        return True

    def taunt_trap(self, category: str = "trap", force: bool = False, duration: float = 1.65) -> bool:
        return self.show_callout(self._pick_taunt(category), duration, False, force)

    def laugh(self, quip: str = "", play_sound: bool = True) -> None:
        line = quip if quip else self._pick_taunt("surprise")
        self.show_callout(line, 1.75, True, True)
        if play_sound and self.audio is not None:
            self.audio.play_sfx("laugh", 0.08, -2.0)

    def laugh_on_kill(self, play_sound: bool = True) -> None:
        self.show_callout(self._pick_taunt("kill"), 1.80, True, True)
        if play_sound and self.audio is not None:
            self.audio.play_sfx("laugh", 0.08, -1.5)

    def laugh_gravity_flip(self) -> None:
        self.show_callout(self._pick_taunt("gravity"), 1.85, True, True, (173, 64, 235))
        if self.audio is not None:
            self.audio.play_sfx("laugh", 0.08, -1.5)

    def enter_rewind_confusion(self, duration: float = 1.65) -> None:
        self.is_confused = True
        self._confused_timer = duration
        self._taunt_cooldown = 0.5
        self._modulate = (191, 240, 255, 255)
        self.show_callout("?! REWIND?!", duration, False, True, (71, 189, 242))

    def update(self, delta: float) -> None:
        self._time += delta
        if self._taunt_cooldown > 0.0:
            self._taunt_cooldown = max(0.0, self._taunt_cooldown - delta)
        if self._pop_t < 1.0:
            self._pop_t = min(1.0, self._pop_t + delta / 0.22)

        move_speed = 3.2 if self.is_confused else 5.2
        self._anchor_pos = self._anchor_pos.lerp(self._target_anchor, clamp(move_speed * delta, 0.0, 1.0))

        if self.is_confused:
            self._confused_timer -= delta
            self.position = self._anchor_pos + Vec2(
                math.sin(self._time * 18.0) * 9.0, math.cos(self._time * 15.0) * 6.0
            )
            self._rotation_rad = math.sin(self._time * 14.0) * 0.28
            if self._confused_timer <= 0.0:
                self.is_confused = False
                self._rotation_rad = 0.0
                self._modulate = (255, 255, 255, 255)
        else:
            self.position = self._anchor_pos + Vec2(
                math.sin(self._time * 1.6) * self.patrol_radius.x,
                math.sin(self._time * 2.7) * self.patrol_radius.y,
            )
            self._rotation_rad = math.sin(self._time * 1.6) * 0.07

        self.speech_bubble.update(delta, self.position)

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        raw = assets.get_image(self._sprite_path())
        rw, rh = raw.get_size()
        pop_mult = lerpf(1.18, 1.0, ease_out_back(self._pop_t)) if self._pop_t < 1.0 else 1.0
        w = max(4, int(round(rw * self.BASE_SCALE * pop_mult)))
        h = max(4, int(round(rh * self.BASE_SCALE * pop_mult)))
        sp = assets.get_scaled(self._sprite_path(), w, h, flip_x=(self._facing < 0))
        if self._modulate != (255, 255, 255, 255):
            sp = assets.tint_surface(sp, self._modulate)
        if abs(self._rotation_rad) > 0.005:
            sp = pygame.transform.rotozoom(sp, -math.degrees(self._rotation_rad), 1.0)
        rect = sp.get_rect(center=self.position.as_int_tuple())
        surface.blit(sp, rect)

    def render_bubble(self, surface: pygame.Surface, assets: AssetManager) -> None:
        self.speech_bubble.render(surface, assets)


class HelperNPC:
    """Friendly-looking NPC that cheers before cheekily pressing a trap button."""

    def __init__(
        self,
        pos: Vec2,
        cheer_text: str = "Go explorer! Let me help!",
        prank_text: str = "Oops! Wrong button, hehe!",
        rewind_text: str = "Wait... didn't I just press that?!",
        button_offset: Vec2 = Vec2(0.0, 62.0),
        trigger_distance: float = 175.0,
        target_group_id: str = "npc_wave",
        audio: AudioManager | None = None,
    ) -> None:
        self.position = pos
        self.cheer_text = cheer_text
        self.prank_text = prank_text
        self.rewind_text = rewind_text
        self.button_offset = button_offset
        self.trigger_distance = trigger_distance
        self.target_group_id = target_group_id
        self.audio = audio

        self.has_pressed: bool = False
        self.is_acting: bool = False
        self.is_cheeky: bool = False
        self._bob_t: float = 0.0
        self._npc_local: Vec2 = Vec2(0.0, 0.0)
        self._btn_scale_y: float = 0.24
        self._bubble_text: str = ""
        self._bubble_visible: bool = False
        self._act_phase: str = ""
        self._act_t: float = 0.0
        self._rewind_bubble_timer: float = 0.0
        self.on_button_pressed: list[Callable[[str, HelperNPC], None]] = []

    def evaluate_player(self, player_pos: Vec2) -> None:
        if self.has_pressed or self.is_acting:
            return
        if self.position.distance_to(player_pos) <= self.trigger_distance:
            self.is_acting = True
            self._bubble_text = self.cheer_text
            self._bubble_visible = True
            self._act_phase = "wait"
            self._act_t = 0.0

    def rewind_reset(self) -> None:
        self.has_pressed = False
        self.is_acting = False
        self.is_cheeky = False
        self._btn_scale_y = 0.24
        self._bubble_text = self.rewind_text
        self._bubble_visible = True
        self._act_phase = "rewind"
        self._act_t = 0.0
        self._rewind_bubble_timer = 1.45

    def update(self, delta: float) -> None:
        self._bob_t += delta
        if not self.is_acting and self._act_phase == "":
            self._npc_local = Vec2(0.0, math.sin(self._bob_t * 3.1) * 6.0)
            if self._rewind_bubble_timer > 0.0:
                self._rewind_bubble_timer -= delta
                if self._rewind_bubble_timer <= 0.0:
                    self._bubble_visible = False
        elif self._act_phase == "wait":
            self._act_t += delta
            if self._act_t >= 0.55:
                self._act_phase = "dive"
                self._act_t = 0.0
        elif self._act_phase == "dive":
            self._act_t = min(1.0, self._act_t + delta / 0.22)
            target = self.button_offset + Vec2(0.0, -24.0)
            self._npc_local = Vec2(0.0, 0.0).lerp(target, self._act_t * self._act_t)
            if self._act_t >= 1.0:
                self.has_pressed = True
                self.is_cheeky = True
                self._bubble_text = self.prank_text
                self._btn_scale_y = 0.16
                if self.audio is not None:
                    self.audio.play_sfx("button", 0.05)
                    self.audio.play_sfx("laugh", 0.06, -2.0)
                for cb in self.on_button_pressed:
                    cb(self.target_group_id, self)
                self._act_phase = "return"
                self._act_t = 0.0
        elif self._act_phase == "return":
            self._act_t = min(1.0, self._act_t + delta / 0.28)
            start = self.button_offset + Vec2(0.0, -24.0)
            self._npc_local = start.lerp(Vec2(0.0, -10.0), ease_out_back(self._act_t))
            if self._act_t >= 1.0:
                self.is_acting = False
                self._act_phase = ""
        elif self._act_phase == "rewind":
            self._act_t = min(1.0, self._act_t + delta / 0.35)
            self._npc_local = self._npc_local.lerp(Vec2(0.0, 0.0), ease_out_back(self._act_t))
            if self._act_t >= 1.0:
                self._act_phase = ""

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        # Button sprite
        btn_raw = assets.get_image("sprites/trap_button.png")
        bw = max(4, int(round(btn_raw.get_width() * 0.24)))
        bh = max(4, int(round(btn_raw.get_height() * self._btn_scale_y)))
        btn_surf = assets.get_scaled("sprites/trap_button.png", bw, bh)
        btn_pos = self.position + self.button_offset
        surface.blit(btn_surf, btn_surf.get_rect(center=btn_pos.as_int_tuple()))

        # NPC sprite
        npc_path = "sprites/helper_npc_cheeky.png" if self.is_cheeky else "sprites/helper_npc.png"
        npc_raw = assets.get_image(npc_path)
        nw = max(4, int(round(npc_raw.get_width() * 0.18)))
        nh = max(4, int(round(npc_raw.get_height() * 0.18)))
        npc_surf = assets.get_scaled(npc_path, nw, nh)
        npc_pos = self.position + self._npc_local
        surface.blit(npc_surf, npc_surf.get_rect(center=npc_pos.as_int_tuple()))

        # Bubble
        if self._bubble_visible and self._bubble_text:
            font = assets.get_font("body", 14)
            tw, th = font.size(self._bubble_text)
            bw_box = max(140, tw + 22)
            bh_box = max(32, th + 12)
            bx = int(round(clamp(npc_pos.x - bw_box * 0.5, 16.0, VIEWPORT_W - bw_box - 16.0)))
            by = int(round(npc_pos.y - 66.0))
            box = pygame.Rect(bx, by, bw_box, bh_box)
            pygame.draw.rect(surface, (252, 247, 235), box, border_radius=10)
            pygame.draw.rect(surface, (41, 43, 54), box, width=2, border_radius=10)
            txt = font.render(self._bubble_text, True, (36, 38, 48))
            surface.blit(txt, txt.get_rect(center=box.center))


class GoldenGear:
    """Optional collectible Golden Gear placed in tricky spots."""

    def __init__(
        self,
        gear_id: str,
        level_number: int,
        pos: Vec2,
        game_state: GameState | None = None,
        audio: AudioManager | None = None,
    ) -> None:
        self.gear_id = gear_id
        self.level_number = level_number
        self.position = pos
        self.game_state = game_state
        self.audio = audio

        self.visible: bool = True
        self.collected: bool = False
        self.already_banked: bool = (
            game_state.is_gear_banked(level_number, gear_id) if game_state is not None else False
        )
        self._time: float = random.uniform(0.0, math.tau)
        self._collect_t: float = 0.0
        self._sparkles: list[dict[str, float | Vec2]] = []

    @property
    def pickup_rect(self) -> RectF:
        return RectF(self.position.x - 18.0, self.position.y - 18.0, 36.0, 36.0)

    def check_pickup(self, player_aabb: RectF, player_dead: bool, player_locked: bool) -> bool:
        if self.collected or player_dead or player_locked:
            return False
        if not player_aabb.intersects(self.pickup_rect):
            return False
        self.collected = True
        self._collect_t = 0.0
        if self.audio is not None:
            self.audio.play_sfx("gear", 0.06)
        if self.game_state is not None:
            self.game_state.collect_temp_gear(self.gear_id)
            self.game_state.post_agent_feed(
                "Golden Gear!",
                "Snagged a gear — reach the portal to bank it!",
                (250, 209, 61),
            )
        for i in range(8):
            ang = (float(i) / 8.0) * math.tau + random.uniform(-0.2, 0.2)
            dist = random.uniform(24.0, 44.0)
            self._sparkles.append(
                {
                    "end": self.position + Vec2(math.cos(ang) * dist, math.sin(ang) * dist),
                    "t": 0.0,
                }
            )
        return True

    def rewind_reset(self) -> None:
        self.collected = False
        self.visible = True
        self._sparkles.clear()
        if self.game_state is not None:
            self.already_banked = self.game_state.is_gear_banked(self.level_number, self.gear_id)

    def update(self, delta: float) -> None:
        self._time += delta
        if self.collected and self.visible:
            self._collect_t += delta / 0.18
            if self._collect_t >= 1.0:
                self.visible = False
        for sp in self._sparkles:
            sp["t"] = float(sp["t"]) + delta / 0.28
        self._sparkles = [sp for sp in self._sparkles if float(sp["t"]) < 1.0]

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        for sp in self._sparkles:
            t = ease_out_cubic(float(sp["t"]))
            p = self.position.lerp(sp["end"], t)  # type: ignore[arg-type]
            alpha = int((1.0 - float(sp["t"])) * 255)
            col = (140, 235, 255, alpha) if self.already_banked else (255, 224, 76, alpha)
            dot = pygame.Surface((7, 7), pygame.SRCALPHA)
            dot.fill(col)
            surface.blit(dot, (int(round(p.x - 3.5)), int(round(p.y - 3.5))))

        if not self.visible:
            return
        raw = assets.get_image("sprites/golden_gear.png")
        rw, rh = raw.get_size()
        if self.collected:
            t = clamp(self._collect_t, 0.0, 1.0)
            sc = lerpf(0.138, 0.22, ease_out_back(t))
            alpha = int((1.0 - t) * 255)
            y_off = 0.0
            rot = 0.0
        else:
            sc = 0.138 + 0.008 * math.sin(self._time * 4.2)
            alpha = 148 if self.already_banked else 255
            y_off = math.sin(self._time * 3.4) * 5.0
            rot = math.sin(self._time * 1.8) * 0.22

        sp = assets.get_scaled(
            "sprites/golden_gear.png", max(4, int(round(rw * sc))), max(4, int(round(rh * sc)))
        )
        tint = (209, 240, 255, alpha) if self.already_banked else (255, 245, 204, alpha)
        sp = assets.tint_surface(sp, tint)
        if abs(rot) > 0.01:
            sp = pygame.transform.rotozoom(sp, -math.degrees(rot), 1.0)
        rect = sp.get_rect(center=(int(round(self.position.x)), int(round(self.position.y + y_off))))
        surface.blit(sp, rect)


class ExitPortal:
    """Arched emerald exit portal that transitions to the next stage or victory."""

    def __init__(
        self,
        pos: Vec2,
        rotation: float = 0.0,
        dodge_once: bool = False,
        dodge_offset: Vec2 = Vec2(-80.0, 0.0),
        game_state: GameState | None = None,
        audio: AudioManager | None = None,
    ) -> None:
        self.position = pos
        self.rotation = rotation
        self.dodge_once = dodge_once
        self.dodge_offset = dodge_offset
        self.game_state = game_state
        self.audio = audio

        self._dodged: bool = False
        self._cleared: bool = False
        self._pulse_t: float = 0.0
        self._dodge_anim_t: float = 1.0
        self._dodge_from: Vec2 = pos
        self._dodge_to: Vec2 = pos
        self.on_dodged: list[Callable[[ExitPortal], None]] = []
        self.on_cleared: list[Callable[[ExitPortal], None]] = []

    @property
    def is_inverted(self) -> bool:
        return abs(self.rotation) > 1.5

    @property
    def hitbox(self) -> RectF:
        if self.is_inverted:
            return RectF(self.position.x - 20.0, self.position.y + 2.0, 40.0, 62.0)
        return RectF(self.position.x - 20.0, self.position.y - 64.0, 40.0, 62.0)

    def check_enter(self, player_aabb: RectF, player_dead: bool) -> bool:
        if self._cleared or player_dead:
            return False
        if not player_aabb.intersects(self.hitbox):
            return False
        if self.dodge_once and not self._dodged:
            self._dodged = True
            if self.audio is not None:
                self.audio.play_sfx("laugh", 0.06)
            if self.game_state is not None:
                self.game_state.post_agent_feed("Portal Trick", "Thought it'd stay put?!", (76, 217, 166))
            self._dodge_from = self.position
            self._dodge_to = self.position + self.dodge_offset
            self._dodge_anim_t = 0.0
            for cb in self.on_dodged:
                cb(self)
            return False

        self._cleared = True
        for cb in self.on_cleared:
            cb(self)
        return True

    def rewind_reset(self) -> None:
        self._cleared = False

    def update(self, delta: float) -> None:
        self._pulse_t += delta
        if self._dodge_anim_t < 1.0:
            self._dodge_anim_t = min(1.0, self._dodge_anim_t + delta / 0.22)
            self.position = self._dodge_from.lerp(self._dodge_to, ease_out_back(self._dodge_anim_t))

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        raw = assets.get_image("sprites/portal.png")
        rw, rh = raw.get_size()
        sx = 0.30 + 0.008 * math.sin(self._pulse_t * 3.5)
        sy = 0.30 - 0.006 * math.sin(self._pulse_t * 3.5)
        sp = assets.get_scaled(
            "sprites/portal.png",
            max(4, int(round(rw * sx))),
            max(4, int(round(rh * sy))),
            flip_y=self.is_inverted,
        )
        cy = self.position.y + (38.0 if self.is_inverted else -38.0)
        rect = sp.get_rect(center=(int(round(self.position.x)), int(round(cy))))
        surface.blit(sp, rect)
