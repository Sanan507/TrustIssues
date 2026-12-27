"""End-to-end PPO with the same observations and JSON weights as the game."""

import torch
from torch import nn
from torch.nn import functional as F

from .ppo import TEMP

DTYPE = torch.float64


class ActorCritic(nn.Module):
    def __init__(self, record):
        super().__init__()
        self.layers = nn.ParameterList(
            nn.Parameter(torch.tensor(layer, dtype=DTYPE)) for layer in record["weights"]
        )
        self.value = nn.Parameter(torch.tensor(record["critic"], dtype=DTYPE))

    def forward(self, obs, landing, blocked):
        base, actions, offsets, vision, middle, adjustment = self.layers
        ones = obs.new_ones((len(obs), 1))
        left = torch.cat((torch.tanh(obs[:, :38] @ base.T), ones), dim=1)
        wide = torch.cat((torch.tanh(obs[:, 38:] @ vision.T), ones), dim=1)
        right = torch.cat((torch.tanh(wide @ middle.T), ones), dim=1)
        scores = left @ actions.T + right @ adjustment.T
        if offsets.numel():
            scores = scores + offsets[landing]
            heights = F.one_hot(landing, 18).to(obs.dtype)
        else:
            heights = obs.new_zeros((len(obs), 18))
        values = torch.cat((left, right, heights), dim=1) @ self.value
        illegal = torch.cat((blocked.new_zeros((len(obs), 3)), blocked.repeat_interleave(2, dim=1)), dim=1)
        return (scores / TEMP).masked_fill(illegal, -torch.inf), values


def update(record, steps, rng):
    """Recompute both branches from raw observations on every minibatch."""
    if not steps:
        raise RuntimeError("No decisions recorded")
    model = ActorCritic(record)
    optimizer = torch.optim.Adam(
        [
            {"params": model.layers, "lr": 0.0003},
            {"params": [model.value], "lr": 0.003},
        ]
    )
    # Only load numeric JSON, including Adam moments from earlier full-network updates.
    for name, param in model.named_parameters():
        saved = record.get("moments", {}).get(name)
        if saved:
            optimizer.state[param] = {
                k: torch.tensor(v, dtype=torch.float32 if k == "step" else DTYPE) for k, v in saved.items()
            }
    obs = torch.tensor([s.features for s in steps], dtype=DTYPE)
    landing = torch.tensor([s.landing for s in steps])
    blocked = torch.tensor([s.mask for s in steps], dtype=torch.bool)
    actions = torch.tensor([s.action for s in steps])
    log_old = torch.tensor([s.old for s in steps], dtype=DTYPE).log()
    adv = torch.tensor([s.advantage for s in steps], dtype=DTYPE)
    adv = (adv - adv.mean()) / (adv.std(unbiased=False) + 1e-8)
    target = torch.tensor([s.target for s in steps], dtype=DTYPE)
    indices = list(range(len(steps)))
    for _ in range(4):
        rng.shuffle(indices)
        for j in range(0, len(indices), 64):
            idx = indices[j : j + 64]
            logits, values = model(obs[idx], landing[idx], blocked[idx])
            dist = torch.distributions.Categorical(logits=logits)
            ratio = (dist.log_prob(actions[idx]) - log_old[idx]).exp()
            gain = torch.minimum(ratio * adv[idx], ratio.clamp(0.8, 1.2) * adv[idx])
            # Limit value-loss influence on the shared policy features.
            loss = -gain.mean() + 0.1 * F.smooth_l1_loss(values, target[idx]) - 0.005 * dist.entropy().mean()
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 0.5, error_if_nonfinite=True)
            optimizer.step()
    record["weights"] = [param.detach().tolist() for param in model.layers]
    record["critic"] = model.value.detach().tolist()
    record["moments"] = {
        name: {k: v.tolist() for k, v in optimizer.state[param].items()}
        for name, param in model.named_parameters()
        if param in optimizer.state
    }
