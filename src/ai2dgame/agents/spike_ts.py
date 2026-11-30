"""Spike trap agent powered by Thompson Sampling (Beta-Bernoulli bandit)."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from ai2dgame.agents.base import AdaptiveAgent
from ai2dgame.config import MIN_TELEGRAPH_SECONDS
from ai2dgame.engine.models import ActionProposal, HazardPhase, WorldEvent, WorldState


@dataclass(slots=True)
class BanditArmStats:
    """Beta posterior parameters for a trigger-proximity arm."""

    trigger_distance_px: float
    alpha: float = 1.0
    beta: float = 1.0


@dataclass
class ThompsonSamplingSpikeAgent(AdaptiveAgent):
    """Learns effective spike trigger distances online via Thompson Sampling."""

    name: str = "spike_ts"
    arms: list[BanditArmStats] = field(
        default_factory=lambda: [
            BanditArmStats(trigger_distance_px=42.0),
            BanditArmStats(trigger_distance_px=76.0),
            BanditArmStats(trigger_distance_px=112.0),
            BanditArmStats(trigger_distance_px=150.0),
        ]
    )
    rng: random.Random = field(default_factory=random.Random)
    active_arm_by_spike: dict[str, int] = field(default_factory=dict)
    engaged_spikes: set[str] = field(default_factory=set)

    def select_arm(self, spike_id: str) -> int:
        """Sample from each arm's Beta posterior and select the highest sample."""
        samples = [self.rng.betavariate(arm.alpha, arm.beta) for arm in self.arms]
        chosen = max(range(len(self.arms)), key=lambda idx: samples[idx])
        self.active_arm_by_spike[spike_id] = chosen
        return chosen

    def record_outcome(self, spike_id: str, caught_player: bool) -> None:
        """Update Beta posterior after a spike engagement window completes."""
        arm_idx = self.active_arm_by_spike.get(spike_id)
        if arm_idx is None:
            return
        if caught_player:
            self.arms[arm_idx].alpha += 1.0
        else:
            self.arms[arm_idx].beta += 1.0

    def on_events(self, world: WorldState, events: list[WorldEvent]) -> None:
        """Observe spike engagements and deaths to update Beta posteriors online."""
        for spike in world.spikes:
            if spike.phase in (HazardPhase.WARNING, HazardPhase.ACTIVE):
                self.engaged_spikes.add(spike.entity_id)

        for ev in events:
            if ev.kind == "death" and ev.detail == "impaled_by_spike":
                for spike in world.spikes:
                    if spike.phase == HazardPhase.ACTIVE and world.player.rect.intersects(spike.rect):
                        self.record_outcome(spike.entity_id, caught_player=True)
                        self.engaged_spikes.discard(spike.entity_id)
                        self.active_arm_by_spike.pop(spike.entity_id, None)

        for spike in world.spikes:
            if spike.entity_id in self.engaged_spikes and spike.phase in (
                HazardPhase.COOLDOWN,
                HazardPhase.IDLE,
            ):
                self.record_outcome(spike.entity_id, caught_player=False)
                self.engaged_spikes.discard(spike.entity_id)
                self.active_arm_by_spike.pop(spike.entity_id, None)

    def on_attempt_end(self, world: WorldState) -> None:
        self.engaged_spikes.clear()
        self.active_arm_by_spike.clear()

    def propose(self, world: WorldState, dt: float) -> list[ActionProposal]:
        """Propose spike warning activation when player enters sampled trigger zone."""
        proposals: list[ActionProposal] = []
        px = world.player.rect.center_x
        py = world.player.rect.center_y

        for spike in world.spikes:
            if not spike.ai_controllable or spike.phase != HazardPhase.IDLE:
                continue
            arm_idx = self.active_arm_by_spike.get(spike.entity_id)
            if arm_idx is None:
                arm_idx = self.select_arm(spike.entity_id)
            threshold = self.arms[arm_idx].trigger_distance_px

            dx = abs(px - spike.rect.center_x)
            dy = abs(py - spike.rect.center_y)
            if dx <= threshold and dy <= 110.0:
                proposals.append(
                    ActionProposal(
                        agent_name=self.name,
                        target_id=spike.entity_id,
                        action_type="trigger_spike",
                        payload={"arm_idx": arm_idx, "trigger_distance_px": threshold},
                        disruption_score=0.72,
                        telegraph_seconds=MIN_TELEGRAPH_SECONDS,
                    )
                )
        return proposals
