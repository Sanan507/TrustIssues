"""Color palettes and atmospheric theme presets for campaign levels."""

from __future__ import annotations

from dataclasses import dataclass

Color = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class LevelTheme:
    """Visual palette driving background, terrain, hazards, and HUD accents."""

    key: str
    display_name: str
    bg_top: Color
    bg_bottom: Color
    pillar_far: Color
    pillar_near: Color
    grid_line: Color
    dust_color: Color
    solid_fill: Color
    solid_seam: Color
    solid_top: Color
    solid_shadow: Color
    solid_outline: Color
    floor_fill: Color
    floor_trim: Color
    floor_warning: Color
    wall_fill: Color
    wall_stripe: Color
    wall_warning: Color
    wall_outline: Color
    platform_fill: Color
    platform_highlight: Color
    platform_rail: Color
    stair_fill: Color
    stair_outline: Color
    spike_metal: Color
    spike_highlight: Color
    spike_warning: Color
    spike_active: Color
    saw_body: Color
    saw_teeth: Color
    door_frame: Color
    door_inner: Color
    door_glow: Color
    checkpoint_idle: Color
    checkpoint_lit: Color
    hud_accent: Color


THEMES: dict[str, LevelTheme] = {
    "amber_crypt": LevelTheme(
        key="amber_crypt",
        display_name="Amber Crypt",
        bg_top=(22, 20, 30),
        bg_bottom=(38, 30, 38),
        pillar_far=(30, 26, 38),
        pillar_near=(38, 33, 46),
        grid_line=(44, 38, 52),
        dust_color=(214, 178, 128),
        solid_fill=(76, 68, 78),
        solid_seam=(58, 51, 61),
        solid_top=(148, 126, 114),
        solid_shadow=(44, 38, 48),
        solid_outline=(30, 26, 34),
        floor_fill=(118, 92, 86),
        floor_trim=(232, 188, 134),
        floor_warning=(242, 166, 68),
        wall_fill=(146, 68, 152),
        wall_stripe=(194, 108, 202),
        wall_warning=(252, 194, 72),
        wall_outline=(48, 24, 54),
        platform_fill=(74, 148, 224),
        platform_highlight=(182, 222, 255),
        platform_rail=(66, 86, 118),
        stair_fill=(218, 170, 74),
        stair_outline=(78, 60, 32),
        spike_metal=(126, 112, 126),
        spike_highlight=(224, 214, 226),
        spike_warning=(255, 198, 68),
        spike_active=(238, 66, 86),
        saw_body=(214, 68, 88),
        saw_teeth=(248, 214, 220),
        door_frame=(176, 242, 198),
        door_inner=(42, 158, 102),
        door_glow=(88, 228, 148),
        checkpoint_idle=(126, 132, 154),
        checkpoint_lit=(96, 232, 156),
        hud_accent=(242, 186, 94),
    ),
    "cobalt_vault": LevelTheme(
        key="cobalt_vault",
        display_name="Cobalt Vault",
        bg_top=(15, 22, 38),
        bg_bottom=(24, 36, 58),
        pillar_far=(21, 30, 50),
        pillar_near=(28, 40, 64),
        grid_line=(34, 48, 76),
        dust_color=(142, 206, 244),
        solid_fill=(56, 72, 98),
        solid_seam=(42, 56, 78),
        solid_top=(118, 156, 196),
        solid_shadow=(30, 40, 58),
        solid_outline=(20, 28, 42),
        floor_fill=(78, 108, 138),
        floor_trim=(168, 222, 248),
        floor_warning=(248, 178, 74),
        wall_fill=(136, 78, 184),
        wall_stripe=(186, 126, 232),
        wall_warning=(255, 200, 78),
        wall_outline=(44, 26, 68),
        platform_fill=(64, 178, 236),
        platform_highlight=(202, 242, 255),
        platform_rail=(56, 86, 122),
        stair_fill=(104, 198, 224),
        stair_outline=(38, 72, 92),
        spike_metal=(126, 142, 168),
        spike_highlight=(224, 236, 250),
        spike_warning=(255, 202, 74),
        spike_active=(244, 76, 104),
        saw_body=(222, 76, 104),
        saw_teeth=(252, 222, 230),
        door_frame=(176, 248, 228),
        door_inner=(40, 168, 138),
        door_glow=(86, 236, 196),
        checkpoint_idle=(116, 138, 168),
        checkpoint_lit=(94, 238, 202),
        hud_accent=(106, 208, 250),
    ),
    "crimson_forge": LevelTheme(
        key="crimson_forge",
        display_name="Crimson Forge",
        bg_top=(28, 16, 20),
        bg_bottom=(48, 24, 26),
        pillar_far=(38, 20, 24),
        pillar_near=(48, 26, 30),
        grid_line=(58, 32, 36),
        dust_color=(248, 152, 92),
        solid_fill=(74, 58, 62),
        solid_seam=(56, 42, 46),
        solid_top=(154, 106, 94),
        solid_shadow=(42, 30, 34),
        solid_outline=(26, 18, 22),
        floor_fill=(124, 78, 66),
        floor_trim=(246, 164, 106),
        floor_warning=(255, 206, 76),
        wall_fill=(178, 72, 76),
        wall_stripe=(232, 118, 102),
        wall_warning=(255, 212, 82),
        wall_outline=(58, 20, 24),
        platform_fill=(228, 126, 66),
        platform_highlight=(255, 212, 158),
        platform_rail=(96, 60, 52),
        stair_fill=(232, 148, 78),
        stair_outline=(88, 48, 26),
        spike_metal=(146, 128, 132),
        spike_highlight=(238, 220, 222),
        spike_warning=(255, 208, 74),
        spike_active=(252, 68, 78),
        saw_body=(236, 72, 76),
        saw_teeth=(255, 222, 216),
        door_frame=(192, 248, 198),
        door_inner=(48, 164, 96),
        door_glow=(106, 236, 146),
        checkpoint_idle=(142, 120, 128),
        checkpoint_lit=(118, 238, 154),
        hud_accent=(250, 136, 86),
    ),
    "emerald_ruins": LevelTheme(
        key="emerald_ruins",
        display_name="Emerald Ruins",
        bg_top=(16, 26, 24),
        bg_bottom=(24, 42, 36),
        pillar_far=(22, 34, 30),
        pillar_near=(28, 46, 40),
        grid_line=(36, 56, 48),
        dust_color=(162, 236, 182),
        solid_fill=(62, 78, 72),
        solid_seam=(48, 62, 56),
        solid_top=(122, 168, 136),
        solid_shadow=(34, 46, 42),
        solid_outline=(22, 30, 26),
        floor_fill=(88, 114, 96),
        floor_trim=(182, 232, 186),
        floor_warning=(248, 194, 74),
        wall_fill=(136, 98, 168),
        wall_stripe=(182, 142, 216),
        wall_warning=(252, 204, 78),
        wall_outline=(44, 30, 58),
        platform_fill=(76, 174, 156),
        platform_highlight=(186, 246, 232),
        platform_rail=(56, 86, 78),
        stair_fill=(196, 186, 92),
        stair_outline=(72, 68, 34),
        spike_metal=(126, 142, 136),
        spike_highlight=(224, 238, 232),
        spike_warning=(255, 204, 76),
        spike_active=(242, 74, 92),
        saw_body=(222, 76, 96),
        saw_teeth=(252, 224, 228),
        door_frame=(204, 252, 204),
        door_inner=(48, 176, 116),
        door_glow=(114, 244, 168),
        checkpoint_idle=(122, 146, 136),
        checkpoint_lit=(118, 242, 168),
        hud_accent=(126, 232, 166),
    ),
    "obsidian_citadel": LevelTheme(
        key="obsidian_citadel",
        display_name="Obsidian Citadel",
        bg_top=(18, 14, 28),
        bg_bottom=(32, 22, 48),
        pillar_far=(26, 20, 40),
        pillar_near=(34, 26, 52),
        grid_line=(42, 34, 64),
        dust_color=(244, 210, 126),
        solid_fill=(66, 58, 86),
        solid_seam=(50, 44, 68),
        solid_top=(152, 134, 186),
        solid_shadow=(36, 32, 52),
        solid_outline=(22, 18, 34),
        floor_fill=(102, 84, 126),
        floor_trim=(238, 206, 128),
        floor_warning=(255, 198, 72),
        wall_fill=(166, 74, 164),
        wall_stripe=(216, 122, 214),
        wall_warning=(255, 208, 78),
        wall_outline=(52, 22, 54),
        platform_fill=(114, 146, 242),
        platform_highlight=(210, 224, 255),
        platform_rail=(68, 74, 116),
        stair_fill=(238, 192, 84),
        stair_outline=(86, 66, 28),
        spike_metal=(136, 126, 152),
        spike_highlight=(234, 226, 246),
        spike_warning=(255, 206, 74),
        spike_active=(248, 72, 98),
        saw_body=(232, 72, 102),
        saw_teeth=(255, 224, 232),
        door_frame=(250, 234, 166),
        door_inner=(62, 178, 124),
        door_glow=(126, 244, 176),
        checkpoint_idle=(132, 126, 156),
        checkpoint_lit=(248, 214, 116),
        hud_accent=(246, 208, 102),
    ),
}


def get_theme(name: str) -> LevelTheme:
    """Return the matching LevelTheme or fall back to amber_crypt."""
    return THEMES.get(name, THEMES["amber_crypt"])
