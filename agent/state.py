import json
from dataclasses import dataclass

from Boss import Boss
from Player import Player
from utils import mem_offsets


@dataclass(frozen=True)
class EntitySnapshot:
    _health: int | None
    _stamina: int | None
    _position: tuple[float, ...] | None
    _rotation: float | None
    _animation: int | None
    _anim_frame: int

    @classmethod
    def capture(cls, entity):
        return cls(
            _health=entity._health,
            _stamina=entity._stamina,
            _position=tuple(entity._position) if entity._position is not None else None,
            _rotation=entity._rotation,
            _animation=entity._animation,
            _anim_frame=entity._anim_frame,
        )


@dataclass(frozen=True)
class BossSnapshot(EntitySnapshot):
    _defeated: bool | None = None

    @classmethod
    def capture(cls, boss):
        values = EntitySnapshot.capture(boss)
        return cls(**vars(values), _defeated=boss._defeated)


@dataclass(frozen=True)
class StateSnapshot:
    player: EntitySnapshot
    boss: BossSnapshot
    is_valid: bool


class State:
    DODGE_INPUT_FRAMES = 2

    def __init__(self, memory, module_base):
        self._last_display_text = None
        self._pending_input_frames = 0
        self._dodge_direction = ()
        self.player = Player(memory, module_base)
        self.boss = Boss(memory, module_base, mem_offsets.ASYLUM_DEMON)
        self.prev = None
        self.is_valid = self.player.canAcceptInput()

    def begin_action(self, inputs):
        """Keep a dodge's startup and direction sampling in one transition."""
        if inputs.SPACE:
            # Capture the decision state before marking startup frames invalid.
            self.prev = self.snapshot()
            self._pending_input_frames = self.DODGE_INPUT_FRAMES
            self._dodge_direction = tuple(key for key in "WASD" if getattr(inputs, key))
            self.is_valid = False

    def snapshot(self):
        """Copy observed values without retaining live entities or memory handles."""
        return StateSnapshot(
            player=EntitySnapshot.capture(self.player),
            boss=BossSnapshot.capture(self.boss),
            is_valid=self.is_valid,
        )

    def __str__(self):
        output = {
                "is_valid": self.is_valid,
                "pending_input_frames": self._pending_input_frames,
                "dodge_direction": self._dodge_direction,
                "input_status": "Waiting for keyboard or left click" if self.is_valid else "Advancing automatically",
                "player": {
                    "position": self.player._position,
                    "rotation": self.player._rotation,
                    "health": self.player._health,
                    "stamina": self.player._stamina,
                    "animation": self.player._animation,
                    "animation_frame": self.player._anim_frame,
                },
                "asylum_demon": {
                    "health": self.boss._health,
                    "stamina": self.boss._stamina,
                    "position": self.boss._position,
                    "rotation": self.boss._rotation,
                    "animation": self.boss._animation,
                    "defeated": self.boss._defeated,
                    "animation_frame": self.boss._anim_frame
                }
            }
        return json.dumps(output, indent=2)

    def print(self, reward=0, total_reward=0):
        status = "completed transition" if self.is_valid else "previous transition; current one pending"
        output = (f"{self}\n"
                  f"Reward: {reward} ({status})\n"
                  f"Total score: {total_reward}")
        # Complete blocks work in terminals and redirected logs without cursor
        # movement, clipping, or overwriting wrapped lines.
        if output != self._last_display_text:
            print(output, end="\n\n", flush=True)
            self._last_display_text = output

    def refresh(self):
        # Save the outgoing valid state before the live objects are mutated.
        # Invalid intermediate frames must not replace this decision point.
        if self.is_valid:
            self.prev = self.snapshot()
        self.player.refresh()
        self.boss.refresh()
        if self._pending_input_frames > 0:
            # ACK both frames without choosing again, including the second
            # frame where the game reads the held movement direction.
            self._pending_input_frames -= 1
            self.is_valid = False
        else:
            self.is_valid = self.player.canAcceptInput()
            if self.is_valid:
                self._dodge_direction = ()
