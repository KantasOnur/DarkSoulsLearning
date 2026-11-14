import math
from abc import ABC, abstractmethod
from state import State

class Event(ABC):
    @abstractmethod
    def __init__(self, state: State):
        pass
    @abstractmethod
    def handle(self):
        pass


class TeleportArena(Event):

    def __init__(self, state: State):
        super()
        self.arenaLocation = state.boss.arena
        self.player = state.player

    def handle(self):
        self.player.setPosition(self.arenaLocation)


class EnterFogGate(Event):
    """Turn to the fog gate, press interact until the boss fight starts, then lock on.

    Handled once per frame, starting on the frame of TeleportArena: the rotation
    write, like the position write, only sticks on the first frame after a respawn.
    handle() returns True when finished; check `entered` for success.

    Lock-on sequence, from a manual run recorded frame by frame with step_probe:
    the boss can wake while the player is still in the fog walk (which ignores
    input), so first wait until the player stands still. Then tap lock-on once
    with no target in view, which resets the camera behind the player (facing
    the boss horizontally). The boss is about 12 m below the ledge: tilt the
    camera down gradually (about 2300 counts over a second in the recording),
    take a short step forward, and hold lock-on for a few frames (a 1-2 frame
    tap is too short to register reliably).
    """
    TAP_EVERY = 8
    TAP_FRAMES = 2
    TIMEOUT_FRAMES = 900
    STILL_FRAMES = 10        # frames without movement that end the fog walk
    RESET_WAIT_FRAMES = 20   # after the camera-reset tap, before tilting
    PITCH_FRAMES = 40        # the camera tilt is spread over this many frames
    PITCH_COUNTS = 2400      # mouse counts down; the game clamps pitch, so extra is harmless
    STEP_FRAMES = 3          # short W tap toward the ledge
    WAIT_FRAMES = 10         # pause after the step before pressing lock-on
    LOCK_FRAMES = 4          # lock-on is held this long (the recording held 4-9 frames)

    def __init__(self, state: State, keyboard, interact_key="E", lock_on_key="Q",
                 forward_key="W", step_frames=None, pitch_counts=None, lock_on=True):
        self.player = state.player
        self.boss = state.boss
        self.keyboard = keyboard
        self.interact_key = interact_key
        self.lock_on_key = lock_on_key
        self.forward_key = forward_key
        self.step_frames = self.STEP_FRAMES if step_frames is None else step_frames
        self.pitch_counts = self.PITCH_COUNTS if pitch_counts is None else pitch_counts
        self.lock_on = lock_on  # False: finish once the fight starts and the fog walk ends
        self.frame = 0
        self.stage = "fog"
        self.stage_frame = 0      # frames spent in the current stage
        self.still = 0
        self.last_position = None
        self.entered = False

    def _next(self, stage):
        self.stage, self.stage_frame = stage, 0

    def phase(self):
        return self.stage

    def handle(self):
        stage_before = self.stage
        if self.frame == 0:
            self.player.setRotation((self.player._rotation or 0.0) + math.pi)
        position = self.player._position
        moved = (position is None or self.last_position is None
                 or max(abs(a - b) for a, b in zip(position, self.last_position)) > 1e-3)
        self.still = 0 if moved else self.still + 1
        self.last_position = position

        keys = set()
        if self.stage == "fog":
            if self.frame % self.TAP_EVERY < self.TAP_FRAMES:
                keys = {self.interact_key}
            # The boss leaves its dormant animation (-1) once the fog is crossed.
            if self.boss._animation not in (-1, None):
                self._next("settle")
        elif self.stage == "settle":
            if self.still >= self.STILL_FRAMES:
                self._next("reset" if self.lock_on else "done")
        elif self.stage == "reset":
            if self.stage_frame < self.TAP_FRAMES:
                keys = {self.lock_on_key}
            if self.stage_frame + 1 >= self.TAP_FRAMES + self.RESET_WAIT_FRAMES:
                self._next("pitch")
        elif self.stage == "pitch":
            self.keyboard.move_mouse(0, self.pitch_counts / self.PITCH_FRAMES)
            if self.stage_frame + 1 >= self.PITCH_FRAMES:
                self._next("step")
        elif self.stage == "step":
            keys = {self.forward_key}
            if self.stage_frame + 1 >= self.step_frames:
                self._next("wait")
        elif self.stage == "wait":
            if self.stage_frame + 1 >= self.WAIT_FRAMES:
                self._next("lock")
        elif self.stage == "lock":
            keys = {self.lock_on_key}
            if self.stage_frame + 1 >= self.LOCK_FRAMES:
                self._next("done")
        self.keyboard.apply(keys)
        self.frame += 1
        # A new stage starts counting at 0 on its first handled frame.
        if self.stage == stage_before:
            self.stage_frame += 1
        if self.stage == "done":
            self.entered = True
        return self.entered or (self.stage == "fog" and self.frame >= self.TIMEOUT_FRAMES)
