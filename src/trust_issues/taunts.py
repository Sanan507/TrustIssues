"""Short, event-specific lines. Dialogue randomness is independent of the level RNG."""

import random

from .entities import AgentType

LINES = {
    "gap": (
        "Made you jump.",
        "The floor says hi.",
        "You skipped my bit.",
        "I left that open for you.",
        "Mind the... oh, fine.",
        "My pit has feelings.",
        "There goes my lunch.",
        "Rude. I dug that.",
        "Nice hop. Do it again.",
    ),
    "dodge": (
        "I meant to miss.",
        "That was a warning.",
        "Who moved my spike?",
        "I got your shadow.",
        "Dodging? How rude.",
        "That one was a test.",
        "I'm on my lunch break.",
        "Lag. Definitely lag.",
        "Missed by a pixel. Ish.",
    ),
    "wall": (
        "Push harder.",
        "Try the doorbell.",
        "I'm load-bearing, pal.",
        "Have you tried pull?",
        "Nice try, battering ram.",
        "Still a wall.",
        "That's my good side.",
        "You're making it worse.",
    ),
    "dash_wall": (
        "Zero to wall in 0.2s.",
        "Great brakes!",
        "Express delivery. Ouch.",
        "Did I look like a door?",
        "Speedrun to nowhere.",
        "You dented my ego.",
    ),
    "idle": (
        "Should I grab a chair?",
        "Big plans for today?",
        "We live here. You?",
        "Nice statue impression.",
        "Buffering again?",
        "Even the clock moved.",
    ),
    "gear": (
        "Ooh, shiny. Focus.",
        "That's coming off my pay.",
        "My spare parts!",
        "Hey! I was using that.",
        "Put that back.",
        "Loot first, live later.",
    ),
    "portal": (
        "It saw you coming.",
        "Even the door said no.",
        "The exit has standards.",
        "Oops. Wrong address.",
        "Catch the door!",
        "It needs some space.",
    ),
    "clear": (
        "Fine. You win this one.",
        "We let you win.",
        "Nobody saw that.",
        "I'm filing an appeal.",
        "Enjoy the next room.",
        "There goes my bonus.",
    ),
    "pit": (
        "Gravity sends its regards.",
        "Found the basement.",
        "Ten out of ten dive.",
        "No elevator, sorry.",
        "You fell for it.",
        "Free fall. No refunds.",
        "I said mind the gap.",
        "The floor quit first.",
    ),
    "spike": (
        "Point taken?",
        "That's one way to stop.",
        "You hugged the sharp end.",
        "I knew we'd click.",
        "My first autograph!",
        "Told you so.",
        "The point was to dodge.",
        "Right on the point.",
    ),
    "crush": (
        "Now you're travel size.",
        "Personal space, please.",
        "You look flatter.",
        "Free compression!",
        "That's a tight fit.",
        "Meet my other side.",
    ),
    "repeat": (
        "Again? Seriously?",
        "Same trick. Same result.",
        "We rehearsed this.",
        "Are you farming deaths?",
        "Deja vu with extra steps.",
        "I'll start a tab.",
        "You know the drill.",
        "Want a loyalty card?",
        "We've met. A lot.",
        "At least you're consistent.",
        "Same time next rewind?",
        "Missed me already?",
    ),
    "gravity": (
        "Floor's upstairs now.",
        "Ceiling's hiring.",
        "Hold on to your lunch.",
        "Wrong way up!",
        "How's the view?",
        "Let's flip the lease.",
    ),
}


class LineDeck:
    """Use every line once per event, with no repeats across the shuffle boundary."""

    def __init__(self):
        self.rng = random.Random()
        self.bags = {}
        self.last = {}

    def draw(self, event):
        bag = self.bags.setdefault(event, [])
        if not bag:
            bag.extend(LINES[event])
            self.rng.shuffle(bag)
            if bag[-1] == self.last.get(event):
                bag[0], bag[-1] = bag[-1], bag[0]
        self.last[event] = bag.pop()
        return self.last[event]


class Banter:
    def __init__(self, agents, deck):
        self.agents = agents
        self.deck = deck
        self.next_line = 0
        self.previous_death = None
        self.reset_attempt()

    def reset_attempt(self):
        self.takeoff = None
        self.dash_until = -1
        self.idle = self.push = 0
        self.dangers = {}
        self.used = set()

    def say(self, event, now, kind=None, *, urgent=False):
        if not urgent and (now < self.next_line or event in self.used):
            return
        speaker = next((a for a in self.agents if kind is None or a.agent_type == kind), None)
        if speaker is None or (speaker.is_confused and not urgent):
            return
        for agent in self.agents:
            agent.speech_bubble.hide_immediate()
        line = self.deck.draw(event)
        speaker.show_callout(line, 1.9, True, True)
        if urgent:
            # The transition captures the frame before the next simulation update.
            speaker.speech_bubble.update(0.2, speaker.position)
        self.used.add(event)
        self.next_line = now + 2.7
        return line

    def death(self, reason, now, agent):
        event = {"wall": "crush", "pit": "pit", "spike": "spike"}.get(reason, "crush")
        if reason == self.previous_death:
            event = "repeat"
        self.previous_death = reason
        return self.say(event, now, agent.agent_type, urgent=True)

    def jump(self, pos, gravity):
        self.takeoff = (pos.x, pos.y, gravity)

    def observe(self, player, now, dt, move, solids, spikes, walls):
        body = player.aabb
        x = player.position.x
        # Remember an active hazard only while the player's body is passing over it.
        for spike in spikes:
            r = spike.hurt_rect
            if (
                spike.visible
                and spike.state in ("TELEGRAPH", "EXTENDED")
                and body.right > r.left
                and body.left < r.right
            ):
                if 0 <= max(r.top - body.bottom, body.top - r.bottom) <= 120:
                    self.dangers[spike] = (r, now)
        for spike, (r, seen) in list(self.dangers.items()):
            if now - seen > 0.4:
                del self.dangers[spike]
            elif body.left >= r.right or body.right <= r.left:
                del self.dangers[spike]
                self.say("dodge", now, AgentType.SPIKE)

        if self.takeoff and player.on_floor:
            start, height, gravity = self.takeoff
            self.takeoff = None
            if gravity == player.gravity_dir and abs(x - start) >= 60:
                left, right = sorted((start, x))
                # Only count a missing stretch of support between takeoff and landing.
                support = [r for r, _ in solids if r.top <= height + gravity * 4 < r.bottom]
                if any(
                    not any(r.left <= px < r.right for r in support)
                    for px in range(int(left + 15), int(right - 14), 10)
                ):
                    self.say("gap", now, AgentType.HOLE)

        blocked = abs(move) > 0.1 and any(
            w.visible
            and w.solid_rect.top < body.bottom - 3
            and w.solid_rect.bottom > body.top + 3
            and abs(w.solid_rect.left - body.right if move > 0 else w.solid_rect.right - body.left) < 3
            for w in walls
        )
        self.push = self.push + dt if blocked else 0
        if blocked and now <= self.dash_until:
            self.say("dash_wall", now, AgentType.WALL)
        elif self.push >= 0.18:
            self.say("wall", now, AgentType.WALL)
        still = player.on_floor and abs(move) < 0.1 and abs(player.velocity.x) < 5
        self.idle = self.idle + dt if still else 0
        if self.idle >= 4:
            self.say("idle", now, AgentType.WALL)
