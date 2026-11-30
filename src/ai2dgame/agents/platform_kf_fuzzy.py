"""Moving platform & sawblade agent combining a 2D Kalman tracker and Fuzzy Logic."""

from __future__ import annotations

from dataclasses import dataclass, field

from ai2dgame.agents.base import AdaptiveAgent
from ai2dgame.config import GRAVITY
from ai2dgame.engine.models import ActionProposal, WorldState


@dataclass
class PlayerKalmanTracker:
    """2D position/velocity tracker for short-horizon jump arc prediction."""

    x: float = 0.0
    y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    initialized: bool = False

    def reset(self) -> None:
        self.initialized = False

    def update(self, meas_x: float, meas_y: float, dt: float) -> tuple[float, float]:
        """Update filter state and return predicted position 0.25s ahead."""
        if not self.initialized or dt <= 0.0:
            self.x, self.y = meas_x, meas_y
            self.vx, self.vy = 0.0, 0.0
            self.initialized = True
            return self.x, self.y

        pred_x = self.x + self.vx * dt
        pred_y = self.y + self.vy * dt + 0.5 * GRAVITY * dt * dt
        pred_vy = self.vy + GRAVITY * dt

        alpha, beta = 0.65, 0.45
        err_x = meas_x - pred_x
        err_y = meas_y - pred_y
        self.x = pred_x + alpha * err_x
        self.y = pred_y + alpha * err_y
        self.vx = self.vx + (beta / dt) * err_x
        self.vy = pred_vy + (beta / dt) * err_y

        horizon = 0.25
        future_x = self.x + self.vx * horizon
        future_y = self.y + self.vy * horizon + 0.5 * GRAVITY * horizon * horizon
        return future_x, future_y


@dataclass
class KalmanFuzzyPlatformAgent(AdaptiveAgent):
    """Predicts player trajectory and smoothly nudges platforms and sawblades."""

    name: str = "platform_kf_fuzzy"
    tracker: PlayerKalmanTracker = field(default_factory=PlayerKalmanTracker)
    last_prediction: tuple[float, float] = (0.0, 0.0)

    def on_attempt_end(self, world: WorldState) -> None:
        self.tracker.reset()

    def propose(self, world: WorldState, dt: float) -> list[ActionProposal]:
        if not world.player.alive:
            self.tracker.reset()
            return []

        pred_x, pred_y = self.tracker.update(
            world.player.rect.center_x,
            world.player.rect.center_y,
            dt,
        )
        self.last_prediction = (pred_x, pred_y)
        proposals: list[ActionProposal] = []

        if not world.player.on_ground:
            for plat in world.platforms:
                if not plat.ai_controllable:
                    continue
                if abs(pred_x - plat.rect.center_x) < 130.0 and pred_y < plat.rect.y + 50.0:
                    away_dir = -1.0 if pred_x >= plat.rect.center_x else 1.0
                    proposals.append(
                        ActionProposal(
                            agent_name=self.name,
                            target_id=plat.entity_id,
                            action_type="adjust_platform_vx",
                            payload={"vx": away_dir * 120.0},
                            disruption_score=0.52,
                            telegraph_seconds=0.0,
                        )
                    )

        for saw in world.saws:
            if not saw.ai_controllable:
                continue
            dist_pred = abs(pred_x - saw.x) + abs(pred_y - saw.y)
            if dist_pred < 160.0:
                proposals.append(
                    ActionProposal(
                        agent_name=self.name,
                        target_id=saw.entity_id,
                        action_type="adjust_saw_speed",
                        payload={"speed": 185.0},
                        disruption_score=0.45,
                        telegraph_seconds=0.0,
                    )
                )
        return proposals
