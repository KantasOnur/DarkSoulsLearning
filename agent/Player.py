import math
import struct

from Entity import Entity
from utils import mem_offsets


class Player(Entity):
    HURT_READY_FRAMES = {
        2016: 223,
        2040: 121,
        2002: 41,
    }
    HURT_ANIMATIONS = frozenset(HURT_READY_FRAMES)
    ATTACK_ANIMATION_MIN = 234000
    ATTACK_READY_FRAME = 42
    DODGE_READY_FRAMES = {
        680: 38,
        700: 46,
        701: 46,
        702: 46,
        703: 46,
    }
    _anim_frame = 0
    _prev_animation = -1

    def __init__(self, memory, base_pointer):
        self._anim_frame = 0
        self._prev_animation = None
        self._prev_stamina = None
        pointer_path = f"{mem_offsets.MANAGER} {mem_offsets.PLAYER}"
        super().__init__(memory, base_pointer, pointer_path)

    def refresh(self):
        super().refresh()
        same_id_restart = (self._animation in (680, 700, 701, 702, 703)
                           and self._animation == self._prev_animation
                           and self._stamina is not None and self._prev_stamina is not None
                           and self._stamina < self._prev_stamina)
        if self._animation in (None, -1) or same_id_restart:
            self._anim_frame = 0
        elif self._prev_animation == self._animation:
            self._anim_frame += 1
        else:
            # Match the probe: first observed frame is offset zero.
            self._anim_frame = 0
        self._prev_animation = self._animation
        self._prev_stamina = self._stamina

    def canAcceptInput(self):
        if self._animation is None:
            return False
        ready_frame = self.HURT_READY_FRAMES.get(self._animation)
        if ready_frame is not None:
            return self._anim_frame >= ready_frame
        ready_frame = self.DODGE_READY_FRAMES.get(self._animation)
        if ready_frame is not None:
            return self._anim_frame >= ready_frame
        if self._animation >= self.ATTACK_ANIMATION_MIN:
            return self._anim_frame >= self.ATTACK_READY_FRAME
        # otherwise it can accept input
        return True

    def setPosition(self, position: tuple[float, float, float]) -> None:
        """Write (x, y, z) to the player's current position in game memory."""
        if position is None or len(position) != 3:
            raise ValueError("Position must contain three coordinates (x, y, z).")
        coordinates = tuple(float(value) for value in position)
        if not all(math.isfinite(value) for value in coordinates):
            raise ValueError("Position coordinates must be finite.")
        data = struct.pack("<3f", *coordinates)
        address = self._resolve_pointer_chain(self.base_pointer, self.pointer_path)
        position_address = self._resolve_field_address(address, mem_offsets.POSITION)
        if position_address is None:
            raise RuntimeError("Cannot set position while the player position is unavailable.")
        self.memory.write(position_address, data)
        self.address = address
        self._position = struct.unpack("<3f", data)
