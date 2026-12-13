"""A Controller whose input comes from a PPO policy.

Movement and "none" are held for HOLD_FRAMES valid frames per decision (strafes
STRAFE_HOLD_FRAMES) while the boss is idle, so exploration walks somewhere instead of jittering and there
are fewer decisions to learn from. While the boss attacks the hold is
ATTACK_HOLD_FRAMES: a roll still starts within a frame of when it should, but a
fight is not twice as many decisions (deciding every frame took a fight from
~440 decisions to ~1000, so a rollout held 2 fights, and wins dropped). A hold
also ends, with a new decision on that very frame, when the boss animation
changes or the frame is invalid. LEFT_CLICK lasts one frame.

SPACE actions are rolls in one decision: SPACE (+ direction) for one frame,
then the direction alone on the next valid frame, whatever happens. The game
starts a roll when SPACE is released, so this used to take two decisions in a
row (press, then anything without SPACE); picking a SPACE action twice delayed
the roll or turned it into a run, which made dodge timing hard to learn.
"""

from dataclasses import replace

import numpy as np

from Actions import ACTIONS
from Controller import Controller, Input
from Observation import ObservationEncoder
from Rewarder import is_boss_attack
from ppo import PPO, RolloutBuffer

STAMINA_ACTIONS = np.array(["SPACE" in name or name == "LEFT_CLICK" for name, _ in ACTIONS])
HOLD_FRAMES = 4         # boss idle
# Strafes (A/D) are held longer while the boss is idle: getting behind it takes
# a long circle, which at 4 frames a decision was dozens of the same choice in a
# row and exploration almost never found it. The agent still picks how many
# strafes in a row, and a new boss animation still ends the hold at once.
STRAFE_HOLD_FRAMES = 12
ATTACK_HOLD_FRAMES = 2  # boss attacking (any action: keeps roll timing within a frame or two)
HOLD_ACTIONS = ~STAMINA_ACTIONS  # none, W, A, S, D
STRAFE_ACTIONS = np.array([name in ("A", "D") for name, _ in ACTIONS])


class AgentController(Controller):
    def __init__(self, agent: PPO, encoder: ObservationEncoder, maxes: dict,
                 learning=True, deterministic=False):
        self.agent = agent
        self.encoder = encoder
        self.maxes = maxes
        self.learning = learning
        self.deterministic = deterministic
        self.buffer = RolloutBuffer()
        self.viz = None  # optional Visualizer window; set by train.py --viz
        self._input = Input()
        self.begin_episode()

    def begin_episode(self):
        if self.viz is not None:
            self.viz.new_episode()  # points count from 0 each fight
        self._pending = None  # (obs, anim, mask, action, logp, value) awaiting its reward
        self._prev_action = None
        self._prev_boss_position = None
        self._hold = 0  # further frames the current input is kept without a decision
        self._release = None  # a roll's SPACE release, sent on the next valid frame
        self._hold_boss_animation = None

    def _observe(self, state):
        for key, value in (("player_hp", state.player._health),
                           ("player_stamina", state.player._stamina),
                           ("boss_hp", state.boss._health)):
            if value is not None and value > self.maxes[key]:
                self.maxes[key] = value
        return self.encoder.encode(state, self.maxes, self._prev_action, self._prev_boss_position)

    def action_mask(self, state):
        stamina = state.player._stamina
        if stamina is None or stamina > 0:
            return np.ones(len(ACTIONS), dtype=bool)
        return ~STAMINA_ACTIONS

    def record(self, reward, frames, done=False):
        """Close the previous decision with the reward it earned over `frames` frames."""
        if self._pending is not None and self.viz is not None:
            self.viz.reward(reward)
        if self._pending is not None and self.learning:
            self.buffer.add(*self._pending, reward, frames, done)
        self._pending = None

    def getInput(self, state) -> Input:
        obs, anim = self._observe(state)
        mask = self.action_mask(state)
        action, logp, value = self.agent.model.act(obs, anim, mask, self.deterministic)
        self._pending = (obs, anim, mask, action, logp, value)
        if self.viz is not None:
            self.viz.decision(obs, anim, mask)
        self._prev_action = action
        self._prev_boss_position = state.boss._position
        self._input = ACTIONS[action][1]
        if is_boss_attack(state.boss._animation):
            hold = ATTACK_HOLD_FRAMES
        else:
            hold = STRAFE_HOLD_FRAMES if STRAFE_ACTIONS[action] else HOLD_FRAMES
        self._hold = hold - 1 if HOLD_ACTIONS[action] else 0
        self._release = replace(self._input, SPACE=False) if self._input.SPACE else None
        self._hold_boss_animation = state.boss._animation
        return self._input

    def continue_hold(self, state) -> bool:
        """True if this valid frame keeps the last input instead of deciding again."""
        if self._release is not None and self._pending is not None:
            self._input, self._release = self._release, None  # release SPACE: the roll starts
            return True
        if (self._hold <= 0 or self._pending is None
                or state.boss._animation != self._hold_boss_animation):
            self._hold = 0
            return False
        self._hold -= 1
        return True

    def cancel_hold(self):
        self._hold = 0
        self._release = None  # the frame sends no keys, which releases SPACE too

    def bootstrap_value(self, state):
        obs, anim = self._observe(state)
        return self.agent.model.act(obs, anim, self.action_mask(state))[2]
