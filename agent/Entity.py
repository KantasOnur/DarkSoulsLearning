import struct

from utils import mem_offsets
from utils import mem_utils

class Entity:
    def __init__(self, memory, base_pointer, pointer_path):
        self.memory = memory
        self.base_pointer = base_pointer
        self.pointer_path = pointer_path
        self.address = None
        self._health = None
        self._stamina = None
        self._position = None
        self._rotation = None
        self._animation = None
        self.refresh()

    def _resolve_pointer_chain(self, base, path):
        if base is None:
            return None
        address = base
        try:
            # Each offset is added, then dereferenced, as in a CE pointer chain.
            for offset in mem_utils.offsets(path):
                address = self.memory.pointer(address + offset)
            return address
        except (OSError, RuntimeError, ValueError):
            return None

    def _resolve_field_address(self, base, path):
        if base is None:
            return None
        try:
            field_offsets = mem_utils.offsets(path)
            address = base
            for offset in field_offsets[:-1]:
                address = self.memory.pointer(address + offset)
            return address + field_offsets[-1]
        except (OSError, RuntimeError, ValueError):
            return None

    def _read_field(self, address, data_format):
        if address is None:
            return None
        try:
            data = self.memory.read(address, struct.calcsize(data_format))
            return struct.unpack(data_format, data)[0]
        except (OSError, RuntimeError, struct.error):
            return None

    def refresh(self):
        # Re-resolve the entity and field paths each update; DSR may replace actors.
        self.address = self._resolve_pointer_chain(self.base_pointer, self.pointer_path)
        health_address = self._resolve_field_address(self.address, mem_offsets.HEALTH)
        stamina_address = self._resolve_field_address(self.address, mem_offsets.STAMINA)
        position_address = self._resolve_field_address(self.address, mem_offsets.POSITION)
        rotation_address = self._resolve_field_address(self.address, mem_offsets.ROTATION)
        animation_address = self._resolve_field_address(self.address, mem_offsets.ANIMATION)

        self._health = self._read_field(health_address, "<i")
        self._stamina = self._read_field(stamina_address, "<i")
        self._rotation = self._read_field(rotation_address, "<f")
        self._animation = self._read_field(animation_address, "<i")
        if position_address is None:
            self._position = None
        else:
            try:
                self._position = struct.unpack("<3f", self.memory.read(position_address, 12))
            except (OSError, RuntimeError, struct.error):
                self._position = None
