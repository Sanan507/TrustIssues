"""Global constants, stage metadata, and visual theme colors for Trust-Issues."""

from __future__ import annotations

VIEWPORT_W = 1280
VIEWPORT_H = 720
FPS = 60
FIXED_DT = 1.0 / 60.0

COLS = 32
ROWS = 18
TILE_SIZE = 40.0

GEARS_PER_LEVEL = 3
TOTAL_GEARS = 18
NUM_LEVELS = 6

#Maximum deaths and stage time for earning the final gear award on each level.
LEVEL_GEAR_THRESHOLDS: list[tuple[int, float]] = [
    (1, 60.0),
    (2, 35.0),
    (2, 40.0),
    (1, 30.0),
    (1, 30.0),
    (2, 45.0),
]

LEVEL_TITLES: list[str] = [
    "1. Warm Welcome",
    "2. Helpful Friends",
    "3. Pinch & Bait",
    "4. Shifting Gauntlet",
    "5. Topsy-Turvy",
    "6. Three-Tier Ascent",
]

LEVEL_DATA: list[dict[str, object]] = [
    {
        "num": 1,
        "name": "Warm Welcome",
        "subtitle": "The Threshold Hall",
        "speaker": "Spike Agent",
        "color": (242, 92, 79),
        "portrait": "sprites/agent_spike.png",
        "intro": "Welcome to the Shifting Vault, yellow coat! Watch for subtle tile tints before we spring!",
    },
    {
        "num": 2,
        "name": "Helpful Friends",
        "subtitle": "Button Gallery",
        "speaker": "Friendly Bot",
        "color": (71, 204, 173),
        "portrait": "sprites/helper_npc.png",
        "intro": "Oh, an explorer! Stay right there—I'll totally help by pressing this giant red switch!",
    },
    {
        "num": 3,
        "name": "Pinch & Bait",
        "subtitle": "Ambush Corridor",
        "speaker": "Wall Agent",
        "color": (115, 148, 199),
        "portrait": "sprites/agent_wall.png",
        "intro": "We synced our traps! Try dashing with Shift or K when the corridor pinches shut!",
    },
    {
        "num": 4,
        "name": "Shifting Gauntlet",
        "subtitle": "Ascending Chimneys",
        "speaker": "Hole Agent",
        "color": (245, 158, 51),
        "portrait": "sprites/agent_hole.png",
        "intro": "Climb all you want—even the exit portal refuses to sit still at the top!",
    },
    {
        "num": 5,
        "name": "Topsy-Turvy",
        "subtitle": "The Vault Core",
        "speaker": "Trap Squad",
        "color": (214, 107, 245),
        "portrait": "sprites/agent_spike.png",
        "intro": "The vault core! Every time one of us laughs, GRAVITY FLIPS upside down!",
    },
    {
        "num": 6,
        "name": "Three-Tier Ascent",
        "subtitle": "The Stacked Vault",
        "speaker": "Hole Agent",
        "color": (88, 191, 156),
        "portrait": "sprites/agent_hole.png",
        "intro": "Final climb! Three floors, one exit at the top! Take the stairs carefully, yellow coat!",
    },
]

# Color palette (0-255 RGB/RGBA) for the obsidian-slate and champagne-gold UI
BG_CLEAR = (242, 232, 214)
PANEL_BG = (20, 25, 36, 240)
PANEL_BORDER = (219, 179, 77, 217)
SUBPANEL_BG = (28, 31, 41, 230)
SUBPANEL_BORDER = (71, 79, 99, 255)

GOLD_NORMAL = (230, 184, 66)
GOLD_HOVER = (250, 207, 87)
GOLD_PRESSED = (194, 148, 46)
GOLD_BORDER = (250, 219, 122)
GOLD_TEXT = (18, 23, 33)

GLASS_NORMAL = (23, 28, 41, 230)
GLASS_HOVER = (36, 46, 64, 245)
GLASS_PRESSED = (18, 23, 33, 245)
GLASS_ACCENT_DEFAULT = (82, 102, 138, 224)

TEXT_LIGHT = (240, 240, 235)
TEXT_MUTED = (184, 190, 204)
CYAN_ACCENT = (71, 219, 250)
EMERALD_ACCENT = (87, 240, 173)
GOLD_ACCENT = (242, 201, 87)
PURPLE_ACCENT = (173, 64, 235)
DANGER_ACCENT = (219, 87, 87)
