"""Encode the live game state into a vector for the policy network."""

import math

import numpy as np

from Player import Player

ANIM_VOCAB_SIZE = 256  # index 0 is reserved for unknown or overflowing IDs


class AnimationVocabulary:
    """Map boss animation IDs to embedding indices as they are first seen."""

    def __init__(self, ids=()):
        self.index = {anim: i + 1 for i, anim in enumerate(ids)}

    def __call__(self, anim):
        if anim is None or anim < 0:
            return 0
        if anim not in self.index:
            if len(self.index) >= ANIM_VOCAB_SIZE - 1:
                return 0
            self.index[anim] = len(self.index) + 1
        return self.index[anim]

    def ids(self):
        return sorted(self.index, key=self.index.get)


def player_in_boss_frame(player_position, boss_position, boss_rotation):
    """The player's offset from the boss in metres: (ahead of it, to its side).

    Measured in game: facing angle r points along (-sin r, -cos r) in (x, z).
    """
    dx = boss_position[0] - player_position[0]
    dz = boss_position[2] - player_position[2]
    return (dx * math.sin(boss_rotation) + dz * math.cos(boss_rotation),
            dx * math.cos(boss_rotation) - dz * math.sin(boss_rotation))


def _player_anim_category(anim):
    if anim is None:
        return 4
    if anim in Player.HURT_READY_FRAMES:
        return 3
    if anim in Player.DODGE_READY_FRAMES:
        return 2
    if Player.is_attack(anim):
        return 1
    return 0


class ObservationEncoder:
    """Turn live game values into a fixed-size float vector plus a boss animation index."""

    BASE_FEATURES = 26
    # Added after the previous-action one-hot, so a checkpoint trained without
    # them loads with zero weights for them (PPO.load_state_dict widens it).
    EXTRA_FEATURES = 5

    def __init__(self, n_actions, arena, vocab=None):
        self.n_actions = n_actions
        self.arena = arena
        self.vocab = vocab or AnimationVocabulary()
        self.extra = self.BASE_FEATURES + n_actions
        self.size = self.extra + self.EXTRA_FEATURES

    def encode(self, state, maxes, prev_action, prev_boss_position):
        p, b = state.player, state.boss
        f = np.zeros(self.size, dtype=np.float32)
        f[0] = (p._health or 0) / max(maxes["player_hp"], 1)
        f[1] = (p._stamina or 0) / max(maxes["player_stamina"], 1)
        f[2] = (b._health or 0) / max(maxes["boss_hp"], 1)
        prot = p._rotation or 0.0
        f[3], f[4] = math.sin(prot), math.cos(prot)
        f[5 + _player_anim_category(p._animation)] = 1.0  # 5..9
        f[10] = min(p._anim_frame / 60.0, 3.0)
        f[11] = min(b._anim_frame / 60.0, 5.0)
        if p._position is not None and self.arena is not None:
            f[12] = (p._position[0] - self.arena[0]) / 20.0
            f[13] = (p._position[2] - self.arena[2]) / 20.0
        if p._position is not None and b._position is not None and b._health is not None:
            f[14] = 1.0  # boss present
            dx = b._position[0] - p._position[0]
            dy = b._position[1] - p._position[1]
            dz = b._position[2] - p._position[2]
            dist = math.hypot(dx, dz)
            f[15] = dist / 10.0
            f[16] = dy / 5.0
            # Measured in game: facing angle r points along (-sin r, -cos r) in (x, z).
            to_boss = math.atan2(-dx, -dz)
            f[17], f[18] = math.sin(to_boss - prot), math.cos(to_boss - prot)
            brot = b._rotation or 0.0
            to_player = math.atan2(dx, dz)
            f[19], f[20] = math.sin(to_player - brot), math.cos(to_player - brot)
            f[21], f[22] = math.sin(brot), math.cos(brot)
            # Boss position in the player's frame (ahead, sideways), and boss movement since the last decision.
            f[23] = (-dx * math.sin(prot) - dz * math.cos(prot)) / 10.0
            f[24] = (-dx * math.cos(prot) + dz * math.sin(prot)) / 10.0
            if prev_boss_position is not None:
                f[25] = math.hypot(b._position[0] - prev_boss_position[0],
                                   b._position[2] - prev_boss_position[2]) / 2.0
            # The player in the boss's frame (ahead of it, to its side): which side
            # of the boss the player is on decides whether a sweep reaches them.
            e = self.extra
            ahead, side = player_in_boss_frame(p._position, b._position, brot)
            f[e], f[e + 1] = ahead / 10.0, side / 10.0
            # The boss's movement over the last frame in the player's frame (m/s / 5:
            # ~0.6 walking), and how fast it turns (rad/s / pi).
            vx, vz = b._velocity
            f[e + 2] = max(-3.0, min(3.0, (-vx * math.sin(prot) - vz * math.cos(prot)) * 60 / 5.0))
            f[e + 3] = max(-3.0, min(3.0, (-vx * math.cos(prot) + vz * math.sin(prot)) * 60 / 5.0))
            f[e + 4] = max(-3.0, min(3.0, b._turn * 60 / math.pi))
        if prev_action is not None:
            f[self.BASE_FEATURES + prev_action] = 1.0
        return f, self.vocab(b._animation)
