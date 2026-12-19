"""Reusable Pygame UI widgets matching Trust-Issues' obsidian-gold glass style."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import pygame

from ..config import (
    GLASS_ACCENT_DEFAULT,
    GLASS_HOVER,
    GLASS_NORMAL,
    GLASS_PRESSED,
    GOLD_BORDER,
    GOLD_HOVER,
    GOLD_NORMAL,
    GOLD_PRESSED,
    GOLD_TEXT,
    PANEL_BG,
    PANEL_BORDER,
    TEXT_LIGHT,
)


def draw_glass_panel(
    surface: pygame.Surface,
    rect: pygame.Rect,
    bg_rgba: tuple[int, int, int, int] = PANEL_BG,
    border_rgba: tuple[int, int, int, int] = PANEL_BORDER,
    radius: int = 10,
    top_accent: bool = True,
) -> None:
    """Draw a rounded semi-transparent card with subtle drop shadow and optional gold top edge."""
    shadow_surf = pygame.Surface((rect.w + 16, rect.h + 16), pygame.SRCALPHA)
    pygame.draw.rect(
        shadow_surf,
        (0, 0, 0, 105),
        pygame.Rect(8, 12, rect.w, rect.h),
        border_radius=radius,
    )
    surface.blit(shadow_surf, (rect.x - 8, rect.y - 6))

    panel_surf = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    pygame.draw.rect(panel_surf, bg_rgba, pygame.Rect(0, 0, rect.w, rect.h), border_radius=radius)
    pygame.draw.rect(
        panel_surf,
        border_rgba,
        pygame.Rect(0, 0, rect.w, rect.h),
        width=1 if top_accent else 2,
        border_radius=radius,
    )
    if top_accent:
        pygame.draw.line(
            panel_surf,
            border_rgba,
            (radius, 1),
            (max(radius, rect.w - radius), 1),
            width=2,
        )
    surface.blit(panel_surf, rect.topleft)


def draw_outlined_text(
    surface: pygame.Surface,
    text: str,
    font: pygame.font.Font,
    color: tuple[int, int, int],
    outline_color: tuple[int, int, int],
    pos: tuple[int, int],
    center: bool = False,
    outline_px: int = 2,
) -> pygame.Rect:
    """Render crisp outlined text onto `surface`."""
    main = font.render(text, True, color)
    out = font.render(text, True, outline_color)
    rect = main.get_rect(center=pos) if center else main.get_rect(topleft=pos)
    for dx in (-outline_px, 0, outline_px):
        for dy in (-outline_px, 0, outline_px):
            if dx == 0 and dy == 0:
                continue
            surface.blit(out, rect.move(dx, dy))
    surface.blit(main, rect)
    return rect


def wrap_text(text: str, font: pygame.font.Font, max_width: int) -> list[str]:
    """Word-wrap text to fit within `max_width` pixels."""
    words = text.split(" ")
    lines: list[str] = []
    cur = ""
    for word in words:
        cand = word if not cur else f"{cur} {word}"
        if font.size(cand)[0] <= max_width:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines or [""]


@dataclass
class Button:
    """Interactive UI button supporting primary gold and dark glass styles."""

    rect: pygame.Rect
    text: str
    on_click: Callable[[], None] | None = None
    style: str = "glass"  # "gold", "glass", or "danger"
    accent: tuple[int, int, int, int] = GLASS_ACCENT_DEFAULT
    font_size: int = 15
    disabled: bool = False
    visible: bool = True
    hovered: bool = False
    pressed: bool = False

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if not self.visible or self.disabled:
            self.hovered = False
            self.pressed = False
            return False
        self.hovered = self.rect.collidepoint(mouse_pos)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.hovered:
            self.pressed = True
            return True
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            was_pressed = self.pressed
            self.pressed = False
            if was_pressed and self.hovered:
                if self.on_click is not None:
                    self.on_click()
                return True
        return False

    def update_hover(self, mouse_pos: tuple[int, int]) -> None:
        if not self.visible or self.disabled:
            self.hovered = False
            self.pressed = False
            return
        self.hovered = self.rect.collidepoint(mouse_pos)

    def render(self, surface: pygame.Surface, font: pygame.font.Font) -> None:
        if not self.visible:
            return
        btn_surf = pygame.Surface((self.rect.w, self.rect.h), pygame.SRCALPHA)
        if self.style == "gold":
            if self.disabled:
                bg = (56, 64, 79, 200)
                border = (77, 87, 107, 180)
                fg = (163, 173, 189)
            elif self.pressed:
                bg = (*GOLD_PRESSED, 255)
                border = (*GOLD_BORDER, 255)
                fg = GOLD_TEXT
            elif self.hovered:
                bg = (*GOLD_HOVER, 255)
                border = (255, 235, 158, 255)
                fg = GOLD_TEXT
            else:
                bg = (*GOLD_NORMAL, 255)
                border = (*GOLD_BORDER, 217)
                fg = GOLD_TEXT
            pygame.draw.rect(btn_surf, bg, pygame.Rect(0, 0, self.rect.w, self.rect.h), border_radius=8)
            pygame.draw.rect(
                btn_surf, border, pygame.Rect(0, 0, self.rect.w, self.rect.h), width=1, border_radius=8
            )
        elif self.style == "danger":
            if self.disabled:
                bg = (52, 34, 38, 195)
                border = (89, 64, 68, 170)
                fg = (158, 140, 144)
            elif self.pressed:
                bg = (88, 20, 28, 245)
                border = (219, 76, 88, 255)
                fg = (240, 208, 212)
            elif self.hovered:
                bg = (150, 36, 48, 240)
                border = (255, 118, 128, 255)
                fg = (255, 255, 255)
            else:
                bg = (115, 28, 38, 225)
                border = (219, 76, 88, 210)
                fg = (255, 232, 234)
            pygame.draw.rect(btn_surf, bg, pygame.Rect(0, 0, self.rect.w, self.rect.h), border_radius=7)
            pygame.draw.rect(
                btn_surf, border, pygame.Rect(0, 0, self.rect.w, self.rect.h), width=1, border_radius=7
            )
        else:
            if self.disabled:
                bg = (32, 37, 48, 195)
                border = (64, 72, 89, 170)
                fg = (140, 148, 165)
            elif self.pressed:
                bg = GLASS_PRESSED
                border = self.accent
                fg = (214, 224, 240)
            elif self.hovered:
                bg = GLASS_HOVER
                border = (
                    min(255, self.accent[0] + 50),
                    min(255, self.accent[1] + 50),
                    min(255, self.accent[2] + 50),
                    255,
                )
                fg = (255, 255, 255)
            else:
                bg = GLASS_NORMAL
                border = self.accent
                fg = TEXT_LIGHT
            pygame.draw.rect(btn_surf, bg, pygame.Rect(0, 0, self.rect.w, self.rect.h), border_radius=7)
            pygame.draw.rect(
                btn_surf, border, pygame.Rect(0, 0, self.rect.w, self.rect.h), width=1, border_radius=7
            )

        surface.blit(btn_surf, self.rect.topleft)
        lbl = font.render(self.text, True, fg)
        surface.blit(lbl, lbl.get_rect(center=self.rect.center))
