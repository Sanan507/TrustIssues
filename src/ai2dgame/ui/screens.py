"""Headless-testable screen flow controller and level metadata models."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path


class ScreenMode(StrEnum):
    """Active UI screen state."""

    TITLE = "title"
    LEVEL_SELECT = "level_select"
    PLAYING = "playing"
    PAUSED = "paused"
    LEVEL_CLEAR = "level_clear"
    VICTORY = "victory"


@dataclass(slots=True)
class LevelStats:
    """Per-level completion and attempt stats for the active session."""

    cleared: bool = False
    best_time: float | None = None
    deaths: int = 0


@dataclass(frozen=True, slots=True)
class LevelCardMeta:
    """Display metadata shown on level select cards."""

    path: Path
    name: str
    subtitle: str
    theme: str


@dataclass
class GameFlowController:
    """Manages menu navigation, pause, level clear, and campaign victory transitions."""

    levels: list[Path]
    selected_index: int = 0
    active_index: int = 0
    mode: ScreenMode = ScreenMode.TITLE
    stats: list[LevelStats] = field(init=False)
    total_deaths: int = 0
    total_time: float = 0.0
    last_clear_time: float = 0.0
    last_clear_deaths: int = 0

    def __post_init__(self) -> None:
        self.stats = [LevelStats() for _ in self.levels]
        if self.levels:
            self.selected_index = max(0, min(self.selected_index, len(self.levels) - 1))
            self.active_index = max(0, min(self.active_index, len(self.levels) - 1))

    def start_from_title(self) -> int:
        """Start playing from Level 01."""
        self.active_index = 0
        self.selected_index = 0
        self.mode = ScreenMode.PLAYING
        return self.active_index

    def open_level_select(self) -> None:
        """Open the level selection grid."""
        self.selected_index = self.active_index
        self.mode = ScreenMode.LEVEL_SELECT

    def move_selection(self, delta: int) -> int:
        """Move highlighted level card with wrap-around for any level count."""
        if not self.levels:
            return 0
        self.selected_index = (self.selected_index + delta) % len(self.levels)
        return self.selected_index

    def select_current_level(self) -> int:
        """Confirm highlighted level card and begin playing."""
        self.active_index = self.selected_index
        self.mode = ScreenMode.PLAYING
        return self.active_index

    def toggle_pause(self) -> ScreenMode:
        """Toggle between PLAYING and PAUSED."""
        if self.mode == ScreenMode.PLAYING:
            self.mode = ScreenMode.PAUSED
        elif self.mode == ScreenMode.PAUSED:
            self.mode = ScreenMode.PLAYING
        return self.mode

    def on_level_cleared(self, elapsed_time: float, deaths: int) -> ScreenMode:
        """Record clear stats and transition to LEVEL_CLEAR or VICTORY."""
        self.last_clear_time = elapsed_time
        self.last_clear_deaths = deaths
        self.total_time += elapsed_time
        self.total_deaths += deaths

        if 0 <= self.active_index < len(self.stats):
            st = self.stats[self.active_index]
            st.cleared = True
            st.deaths += deaths
            if st.best_time is None or elapsed_time < st.best_time:
                st.best_time = elapsed_time

        if self.active_index + 1 < len(self.levels):
            self.mode = ScreenMode.LEVEL_CLEAR
        else:
            self.mode = ScreenMode.VICTORY
        return self.mode

    def advance_next_level(self) -> int | None:
        """Advance to the next campaign level or VICTORY if on the final level."""
        if self.active_index + 1 < len(self.levels):
            self.active_index += 1
            self.selected_index = self.active_index
            self.mode = ScreenMode.PLAYING
            return self.active_index
        self.mode = ScreenMode.VICTORY
        return None

    def return_to_title(self) -> None:
        """Return to the title screen."""
        self.mode = ScreenMode.TITLE

    def restart_campaign(self) -> int:
        """Reset campaign aggregates and start again from Level 01."""
        self.active_index = 0
        self.selected_index = 0
        self.total_deaths = 0
        self.total_time = 0.0
        self.last_clear_time = 0.0
        self.last_clear_deaths = 0
        self.mode = ScreenMode.PLAYING
        return self.active_index
