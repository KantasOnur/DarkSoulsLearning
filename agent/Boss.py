from Entity import Entity
from utils import mem_offsets


class Boss(Entity):
    _anim_frame = 0
    _prev_animation = -1

    def __init__(self, memory, base_pointer, definition: mem_offsets.BossDefinition):
        self.arena = definition.arena
        self.defeat_flag = definition.defeat_flag
        self._defeated = None
        pointer_path = f"{mem_offsets.MANAGER} {definition.offsets}"
        super().__init__(memory, base_pointer, pointer_path)

    def refresh(self):
        super().refresh()
        flag_address = self._resolve_field_address(self.base_pointer, self.defeat_flag)
        flag_byte = self._read_field(flag_address, "<B")
        self._defeated = bool(flag_byte & 0x80) if flag_byte is not None else None

        if self._animation == -1:
            self._anim_frame = 0
        elif self._prev_animation == self._animation:
            self._anim_frame += 1
        else:
            self._anim_frame = 1
        
        self._prev_animation = self._animation
        
