import math

from Entity import Entity
from utils import mem_offsets


class Boss(Entity):
    _anim_frame = 0
    _prev_animation = -1
    _prev_position = None
    _prev_rotation = None
    _velocity = (0.0, 0.0)  # (x, z) metres moved since the last frame
    _turn = 0.0             # radians turned since the last frame, in [-pi, pi)

    def __init__(self, memory, base_pointer, definition: mem_offsets.BossDefinition):
        self.arena = definition.arena
        self.defeat_flag = definition.defeat_flag
        self._defeated = None
        pointer_path = f"{mem_offsets.MANAGER} {definition.offsets}"
        super().__init__(memory, base_pointer, pointer_path)

    def revive(self):
        """Clear the defeat flag; the boss is back (full health) after the next area reload."""
        flag_address = self._resolve_field_address(self.base_pointer, self.defeat_flag)
        if flag_address is None:
            raise RuntimeError("Cannot find the boss defeat flag.")
        flag = self.memory.read(flag_address, 1)[0]
        self.memory.write(flag_address, bytes([flag & 0x7F]))
        self._defeated = False

    def refresh(self):
        super().refresh()
        flag_address = self._resolve_field_address(self.base_pointer, self.defeat_flag)
        flag_byte = self._read_field(flag_address, "<B")
        self._defeated = bool(flag_byte & 0x80) if flag_byte is not None else None

        # Frames spent in the current animation, idle (-1) included: how long the
        # boss has been walking or standing is a cue for when it attacks next.
        if self._animation is None:
            self._anim_frame = 0
        elif self._prev_animation == self._animation:
            self._anim_frame += 1
        else:
            self._anim_frame = 1
        
        self._prev_animation = self._animation

        # Movement and turning over the last frame: a boss turning towards the
        # player or stepping in is a cue for which attack comes and where.
        position, rotation = self._position, self._rotation
        if position is not None and self._prev_position is not None:
            self._velocity = (position[0] - self._prev_position[0], position[2] - self._prev_position[2])
        else:
            self._velocity = (0.0, 0.0)
        if rotation is not None and self._prev_rotation is not None:
            self._turn = (rotation - self._prev_rotation + math.pi) % (2 * math.pi) - math.pi
        else:
            self._turn = 0.0
        self._prev_position, self._prev_rotation = position, rotation
        
