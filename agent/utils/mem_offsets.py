from dataclasses import dataclass


@dataclass(frozen=True)
class BossDefinition:
    offsets: str
    arena: tuple[float, float, float] | None
    defeat_flag: str


MANAGER = "0x1C77E50"

HEALTH = "0x3E8"
STAMINA = "0x3F8"
POSITION = "0x18 0x28 0x10"
ROTATION = "0x18 0x28 0x4"
ANIMATION = "0x68 0x48 0x80"

PLAYER = "0x68"
ASYLUM_DEMON = BossDefinition(
    offsets="0x4C0 0x8 0x150",  # Relative to MANAGER.
    arena=(3.1996350288391113, 210.10792541503906, -34.71491241455078),
    defeat_flag="0x1C7C5F0 0x0 0x1",  # Pointer path relative to the module base.
)
