"""Feedback skills for the mirrored climbing stages."""


def control(bot, p, dt, spikes, solids, portal):
    """Mirror the run into left-to-right coordinates. Change sections only on landing."""
    cfg = bot.record["climb"]
    sign = 1 if p.spawn_position.x < 640 else -1

    def axis(x):
        return x if sign > 0 else 1280 - x

    x, y = axis(p.position.x), p.position.y
    vx, vy = p.velocity.x * sign, p.velocity.y
    if bot.section < 0:
        bot.section = 0
        bot.launch_y = y
    stage = bot.section
    if p.on_floor:
        if y > 555:
            stage = 0
        elif y > 465:
            stage = 1 if x > 835 else 0
        elif y > 400:
            stage = 2 if x > 1030 else 0
        elif y > 307:
            stage = 3 if x > 710 else 4
        elif y > 255 and x < 405:
            stage = 5
        else:
            stage = 6
    if stage != bot.section or not bot.events:
        bot.events.append((stage, 0))
        bot.section = stage
        bot.best = max(bot.best, stage)
    ready = p.on_floor or p._coyote_timer > dt
    can_dash = p._dash_timer <= 0 and p._dash_cooldown_timer <= dt
    ahead = 1 if stage in (0, 1, 5, 6) else -1
    jump = dash = False
    stuck = abs(vx) < 2
    initial = ahead
    danger = False
    for s in spikes:
        if not s.visible or s.state not in ("TELEGRAPH", "EXTENDED") or s.direction != 0:
            continue
        dist = (axis(s.position.x) - x) * ahead
        if -10 <= dist < 72 and abs(s.position.y - y) < 26:
            danger = True
    if stage == 0:
        if ready:
            jump = x >= cfg["first"] and (
                x < 360 or cfg["second"] <= x < 655 or x >= cfg["third"] or stuck or y < 550 and x > 710
            )
        elif x < 650 and vy >= (-60 if x > 470 and y < 510 else cfg["trigger"]) and y < bot.launch_y - 24:
            dash = True
        if not ready and vy >= 0 and x > 778 and (y > 520 or (stuck and 848 < x <= 878)):
            ahead = -1 if x > 814 or vx > 30 else 0
        # Brake before dropping into the gap under the first staircase.
        if 830 < x < 850 and y > 520 and vy > 0 and not ready and can_dash:
            ahead = -1
            dash = True
    elif stage == 1:
        jump = ready and (x >= cfg["lift"] or stuck)
    elif stage == 2:
        jump = ready and x <= cfg["turn"]
    elif stage == 3:
        jump = ready and (x <= cfg["middle"] or stuck)
        dash = not ready and vy >= -65 and y < 355 and 670 < x < 844
    elif stage == 4:
        jump = ready and (x <= 382 or stuck or (not p.on_floor and x < 520))
        if x < 333 and not ready and y < 330:
            ahead = 1
        if y > 310 and x < 525 and x > 410 and p.on_floor and vx < -100 and can_dash and not danger:
            dash = True
    elif stage == 5:
        # Clear the moving overhead platform before jumping from the mirrored ledge.
        jump = ready and (x >= cfg.get("upper", 365) if sign < 0 else (x >= 310 or (stuck and x > 260)))
    else:
        goal = axis(portal.center.x) if portal else 1150
        ahead = 1 if goal > x else -1
        distance = abs(goal - x)
        jump = ready and (distance > cfg["finish"] or stuck)
        dash = not ready and vy >= -165 and distance > 140 and y < 215
        if ready and distance <= cfg["finish"] and distance > 80 and not stuck and can_dash:
            dash = True
    if ready and danger and stage not in (1, 2, 5):
        jump = True
        dash = False
    if ready and danger and stage == 3 and x > 895:
        jump = False
        ahead = 0 if vx >= -5 else 1
    if stage == 3 and not ready and 845 < x < 885 and 326 <= y <= 351 and vy >= 0 and can_dash:
        if any(
            s.visible
            and s.direction == 0
            and s.state in ("TELEGRAPH", "EXTENDED")
            and 0 < x - axis(s.position.x) < 32
            and abs(s.position.y - 360) < 5
            for s in spikes
        ):
            dash = True

    if not ready and vy > 0 and 3 <= stage <= 4 and x < 435 and x > 400 and y > 334:
        ahead = 1 if vx < 0 else 0
    if not ready and vy > 0 and can_dash and stage not in (1, 2, 3) and not (stage == 0 and x > 700):
        for s in spikes:
            if (
                s.visible
                and s.direction == 0
                and s.state in ("EXTENDED", "TELEGRAPH")
                and 18 < s.position.y - y < 78
                and -14 < (axis(s.position.x) - x) * ahead < 82
            ):
                dash = True
    # Only brake for a spike if there is a solid landing on its near side.
    if not ready and not (dash and can_dash) and vy > 0:
        for s in spikes:
            if not s.visible or s.direction != 0 or s.state not in ("EXTENDED", "TELEGRAPH"):
                continue
            dist = (axis(s.position.x) - x) * initial
            if 12 < dist < 70 and 0 < s.position.y - y < 70:
                safe_x = s.position.x - initial * sign * (s.hurt_rect.w / 2 + 20)
                if any(
                    r.left - 5 < safe_x < r.right + 5 and abs(r.top - s.position.y) < 4 for r, _ in solids
                ):
                    ahead = -initial if vx * initial > 10 else 0

    if stage == 1 and x > 1120 and y <= 440 and not ready:
        ahead = -1
    if stage == 1 and vy >= 0 and y > 440 and x > 995 and not ready:
        ahead = -1 if vx > 25 or x > 1030 else 0
    if (
        stage == 6
        and jump
        and x > 800
        and distance < 345
        and any(
            s.visible and s.direction == 1 and s.position.y < 105 and 0 < axis(s.position.x) - x < 285
            for s in spikes
        )
    ):
        jump = False
        dash = can_dash
    if jump:
        bot.launch_y = y
    return dict(move=sign * ahead, jump_pressed=jump, dash_pressed=dash and can_dash, jump_released=False)
