"""Keep the player's weapons and shields repaired between fights.

Training swings the weapon thousands of times, and a broken weapon deals almost
no damage, so every episode starts by setting each weapon/shield in the
inventory back to its maximum durability.

Layout (DSR, found by scanning a live game):
  GameDataMan  = [module + 0x1C8A530]   (the cheat table's "GetB" base)
  PlayerGameData = [GameDataMan + 0x10]
  inventory      = PlayerGameData + 0x680, entries of 0x1C bytes:
      +0x00 category (0 weapon/shield, 0x10000000 armor, 0x20000000 ring,
            0x40000000 goods, 0xFFFFFFFF empty slot)
      +0x04 item id (base id + upgrade level, e.g. Broadsword 202000)
      +0x08 quantity
      +0x14 durability (the instruction the cheat table's "Stop Durability
            Damage" script patches writes here)
  Maximum durability comes from the EQUIP_PARAM_WEAPON_ST param: row table of
  (id, data offset, name offset) after a 0x30-byte header, durabilityMax is a
  u16 at +0xBE of the row data.
"""
import ctypes
import re
import struct
from ctypes import wintypes

GAME_DATA_MAN = 0x1C8A530
PLAYER_GAME_DATA = 0x10
INVENTORY = 0x680
ENTRY_SIZE = 0x1C
MAX_ENTRIES = 2048
DURABILITY = 0x14
WEAPON_CATEGORY = 0
EMPTY_CATEGORY = 0xFFFFFFFF
KNOWN_CATEGORIES = {0, 0x10000000, 0x20000000, 0x40000000, EMPTY_CATEGORY}

PARAM_NAME = b"EQUIP_PARAM_WEAPON_ST"
PARAM_NAME_OFFSET = 0xC
PARAM_HEADER_SIZE = 0x30
PARAM_ROW_COUNT = 0xA
PARAM_DURABILITY_MAX = 0xBE
SCAN_CHUNK = 16 * 1024 * 1024


class _MemoryInfo(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", wintypes.DWORD), ("PartitionId", wintypes.WORD),
                ("RegionSize", ctypes.c_size_t), ("State", wintypes.DWORD),
                ("Protect", wintypes.DWORD), ("Type", wintypes.DWORD)]


class Equipment:
    def __init__(self, memory, module_base):
        self.memory = memory
        self.module_base = module_base
        self._max_durability = None  # weapon id -> durabilityMax

    # ---- weapon params ------------------------------------------------------
    def _find_weapon_param(self):
        """Scan committed readable memory once for the weapon param file."""
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.VirtualQueryEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p,
                                            ctypes.POINTER(_MemoryInfo), ctypes.c_size_t]
        kernel32.VirtualQueryEx.restype = ctypes.c_size_t
        address = 0
        while address < 0x7FFFFFFFFFFF:
            info = _MemoryInfo()
            if not kernel32.VirtualQueryEx(self.memory.handle, ctypes.c_void_p(address),
                                           ctypes.byref(info), ctypes.sizeof(info)):
                break
            size = info.RegionSize
            if info.State == 0x1000 and info.Protect in (0x02, 0x04, 0x40):
                # Heaps can be hundreds of MB: read in chunks that overlap by the name length.
                for chunk in range(address, address + size, SCAN_CHUNK):
                    length = min(SCAN_CHUNK + len(PARAM_NAME), address + size - chunk)
                    try:
                        data = self.memory.read(chunk, length)
                    except OSError:
                        continue
                    for match in re.finditer(re.escape(PARAM_NAME), data):
                        table = self._read_param(chunk + match.start() - PARAM_NAME_OFFSET)
                        if table:
                            return table
            address += size
        raise RuntimeError("EQUIP_PARAM_WEAPON_ST not found in game memory.")

    def _read_param(self, base):
        try:
            header = self.memory.read(base, PARAM_HEADER_SIZE)
            rows = struct.unpack_from("<H", header, PARAM_ROW_COUNT)[0]
            if not 0 < rows < 10000:
                return None
            table = self.memory.read(base + PARAM_HEADER_SIZE, rows * 12)
            entries = [struct.unpack_from("<II", table, i * 12) for i in range(rows)]
            end = max(offset for _, offset in entries) + PARAM_DURABILITY_MAX + 2
            data = self.memory.read(base, end)
            return {row_id: struct.unpack_from("<H", data, offset + PARAM_DURABILITY_MAX)[0]
                    for row_id, offset in entries}
        except (OSError, struct.error):
            return None

    def max_durability(self, item_id):
        if self._max_durability is None:
            self._max_durability = self._find_weapon_param()
        return self._max_durability.get(item_id)

    # ---- inventory ----------------------------------------------------------
    def inventory_address(self):
        game_data_man = self.memory.pointer(self.module_base + GAME_DATA_MAN)
        return self.memory.pointer(game_data_man + PLAYER_GAME_DATA) + INVENTORY

    def weapons(self):
        """Yield (entry address, item id, durability) for each weapon/shield held."""
        start = self.inventory_address()
        data = self.memory.read(start, MAX_ENTRIES * ENTRY_SIZE)
        for i in range(MAX_ENTRIES):
            category, item_id, quantity = struct.unpack_from("<Iii", data, i * ENTRY_SIZE)
            if category not in KNOWN_CATEGORIES:
                break  # past the end of the inventory
            if category == WEAPON_CATEGORY and quantity > 0:
                durability = struct.unpack_from("<i", data, i * ENTRY_SIZE + DURABILITY)[0]
                yield start + i * ENTRY_SIZE, item_id, durability

    def repair(self):
        """Set every weapon/shield to its maximum durability; return what changed."""
        repaired = []
        for address, item_id, durability in self.weapons():
            maximum = self.max_durability(item_id)
            if maximum and durability < maximum:
                self.memory.write(address + DURABILITY, struct.pack("<i", maximum))
                repaired.append((item_id, durability, maximum))
        return repaired
