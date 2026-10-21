from Entity import Entity
from utils import mem_offsets


class Player(Entity):
    def __init__(self, memory, base_pointer):
        pointer_path = f"{mem_offsets.MANAGER} {mem_offsets.PLAYER}"
        super().__init__(memory, base_pointer, pointer_path)
