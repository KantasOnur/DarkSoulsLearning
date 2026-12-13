"""Proximal Policy Optimization for frame-locked, variable-length decisions.

Each decision can span a different number of frames, so the discount for a
transition is gamma_per_frame ** frames (a semi-Markov decision process).
"""

from dataclasses import dataclass, asdict

import numpy as np
import torch
from torch import nn

from Observation import ANIM_VOCAB_SIZE


@dataclass
class PPOConfig:
    # ~17 s horizon. At 0.997 (~5 s) a death 10 s away counted only 17% of one
    # now, so backing off to postpone it paid; at 0.999 it counts 55%.
    gamma_per_frame: float = 0.999
    # Per frame, like gamma: a per-decision lambda would trace a 1-frame step and a
    # 42-frame swing equally far back. 0.99 ** 100 frames ~ 0.37, so a hit's reward
    # reaches the approach that set it up about 1.5 s earlier.
    gae_lambda_per_frame: float = 0.99
    lr: float = 3e-4
    clip: float = 0.2
    epochs: int = 4
    minibatch: int = 512
    ent_coef: float = 0.01
    vf_coef: float = 0.5
    max_grad_norm: float = 0.5
    target_kl: float = 0.03
    hidden: int = 256
    anim_embed: int = 16


# Settings that shape the network's weights; everything else (gamma, lr, ...)
# comes from the code, so changing a default applies when a run is resumed.
ARCHITECTURE = ("hidden", "anim_embed")


def config_from(saved: dict) -> PPOConfig:
    """Rebuild a resumed run's config: its saved architecture, current hyperparameters."""
    return PPOConfig(**{key: saved[key] for key in ARCHITECTURE if key in saved})


def _mlp(in_dim, hidden, out_dim, out_gain):
    layers = [nn.Linear(in_dim, hidden), nn.Tanh(), nn.Linear(hidden, hidden), nn.Tanh(),
              nn.Linear(hidden, out_dim)]
    for layer in layers:
        if isinstance(layer, nn.Linear):
            nn.init.orthogonal_(layer.weight, np.sqrt(2))
            nn.init.zeros_(layer.bias)
    nn.init.orthogonal_(layers[-1].weight, out_gain)
    return nn.Sequential(*layers)


class ActorCritic(nn.Module):
    def __init__(self, obs_dim, n_actions, config: PPOConfig):
        super().__init__()
        self.anim_embed = nn.Embedding(ANIM_VOCAB_SIZE, config.anim_embed)
        in_dim = obs_dim + config.anim_embed
        self.policy = _mlp(in_dim, config.hidden, n_actions, 0.01)
        self.value = _mlp(in_dim, config.hidden, 1, 1.0)

    def forward(self, obs, anim, mask):
        x = torch.cat([obs, self.anim_embed(anim)], dim=-1)
        logits = self.policy(x).masked_fill(~mask, -1e9)
        return torch.distributions.Categorical(logits=logits), self.value(x).squeeze(-1)

    @torch.no_grad()
    def act(self, obs, anim, mask, deterministic=False):
        dist, value = self(torch.as_tensor(obs)[None], torch.as_tensor([anim]),
                           torch.as_tensor(mask)[None])
        action = dist.probs.argmax(-1) if deterministic else dist.sample()
        return int(action), float(dist.log_prob(action)), float(value)


class RolloutBuffer:
    def __init__(self):
        self.clear()

    def clear(self):
        self.obs, self.anim, self.mask, self.action = [], [], [], []
        self.logp, self.value, self.reward, self.frames, self.done = [], [], [], [], []

    def add(self, obs, anim, mask, action, logp, value, reward, frames, done):
        for name, item in zip(("obs", "anim", "mask", "action", "logp", "value", "reward", "frames", "done"),
                              (obs, anim, mask, action, logp, value, reward, frames, done)):
            getattr(self, name).append(item)

    def __len__(self):
        return len(self.action)


class PPO:
    def __init__(self, obs_dim, n_actions, config: PPOConfig = PPOConfig()):
        self.config = config
        self.model = ActorCritic(obs_dim, n_actions, config)
        self.optimizer = torch.optim.Adam(self.model.parameters(), lr=config.lr, eps=1e-5)

    def advantages(self, buffer, last_value):
        c = self.config
        rewards = np.asarray(buffer.reward, dtype=np.float32)
        values = np.asarray(buffer.value, dtype=np.float32)
        frames = np.asarray(buffer.frames, dtype=np.float32)
        discounts = c.gamma_per_frame ** frames
        lambdas = c.gae_lambda_per_frame ** frames
        not_done = 1.0 - np.asarray(buffer.done, dtype=np.float32)
        adv = np.zeros_like(rewards)
        running = 0.0
        next_value = last_value
        for t in reversed(range(len(rewards))):
            delta = rewards[t] + discounts[t] * next_value * not_done[t] - values[t]
            running = delta + discounts[t] * lambdas[t] * not_done[t] * running
            adv[t] = running
            next_value = values[t]
        return adv, adv + values

    def update(self, buffer, last_value=0.0):
        c = self.config
        adv, returns = self.advantages(buffer, last_value)
        obs = torch.as_tensor(np.stack(buffer.obs))
        anim = torch.as_tensor(buffer.anim, dtype=torch.long)
        mask = torch.as_tensor(np.stack(buffer.mask))
        actions = torch.as_tensor(buffer.action, dtype=torch.long)
        old_logp = torch.as_tensor(buffer.logp, dtype=torch.float32)
        adv_t = torch.as_tensor(adv)
        ret_t = torch.as_tensor(returns)
        n = len(buffer)
        stats = {"policy_loss": 0.0, "value_loss": 0.0, "entropy": 0.0, "approx_kl": 0.0, "updates": 0}
        for _ in range(c.epochs):
            kls = []
            for idx in torch.randperm(n).split(c.minibatch):
                dist, value = self.model(obs[idx], anim[idx], mask[idx])
                logp = dist.log_prob(actions[idx])
                ratio = (logp - old_logp[idx]).exp()
                a = adv_t[idx]
                a = (a - a.mean()) / (a.std(unbiased=False) + 1e-8)
                policy_loss = -torch.min(ratio * a, ratio.clamp(1 - c.clip, 1 + c.clip) * a).mean()
                value_loss = 0.5 * (value - ret_t[idx]).pow(2).mean()
                entropy = dist.entropy().mean()
                loss = policy_loss + c.vf_coef * value_loss - c.ent_coef * entropy
                self.optimizer.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(self.model.parameters(), c.max_grad_norm)
                self.optimizer.step()
                with torch.no_grad():
                    kls.append(float((old_logp[idx] - logp).mean()))
                stats["policy_loss"] += float(policy_loss)
                stats["value_loss"] += float(value_loss)
                stats["entropy"] += float(entropy)
                stats["updates"] += 1
            stats["approx_kl"] = float(np.mean(kls))
            if stats["approx_kl"] > c.target_kl:
                break
        for key in ("policy_loss", "value_loss", "entropy"):
            stats[key] /= max(stats["updates"], 1)
        return stats

    def state_dict(self):
        return {"model": self.model.state_dict(), "optimizer": self.optimizer.state_dict(),
                "config": asdict(self.config)}

    def load_state_dict(self, data):
        """Load a checkpoint; one saved with fewer observation features is widened.

        New features are appended to the observation (before the animation
        embedding in the network input), so the first layer of each head gets
        zero-weight columns for them: the loaded network acts exactly as it did
        and learns to use the new inputs. Adam's moments no longer match those
        layers, so the optimizer starts fresh then. Returns the number of
        features added.
        """
        model = dict(data["model"])
        added = 0
        for head in ("policy", "value"):
            key = f"{head}.0.weight"
            weight, current = model[key], self.model.state_dict()[key]
            added = current.shape[1] - weight.shape[1]
            if added < 0:
                raise RuntimeError("The checkpoint has more observation features than the encoder.")
            if added:
                old_obs = weight.shape[1] - self.config.anim_embed
                wide = torch.zeros_like(current)
                wide[:, :old_obs] = weight[:, :old_obs]
                wide[:, old_obs + added:] = weight[:, old_obs:]
                model[key] = wide
        self.model.load_state_dict(model)
        if not added:
            self.optimizer.load_state_dict(data["optimizer"])
        return added
