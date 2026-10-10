import ctypes
import json
import os
import struct
import time
from ctypes import wintypes


EXE = "DarkSoulsRemastered.exe"

MANAGER = "0x1C77E50"

HEALTH = "0x3E8"
STAMINA = "0x3F8"
POSITION = "0x18 0x28 0x10"
ROTATION = "0x18 0x28 0x4"
ANIMATION = "0x68 0x48 0x80"

PLAYER = "0x68"
ASYLUM_DEMON = "0x4C0 0x8 0x150"


class ProcessEntry32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


class ModuleEntry32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("th32ModuleID", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("GlblcntUsage", wintypes.DWORD),
        ("ProccntUsage", wintypes.DWORD),
        ("modBaseAddr", ctypes.c_void_p),
        ("modBaseSize", wintypes.DWORD),
        ("hModule", wintypes.HMODULE),
        ("szModule", wintypes.WCHAR * 256),
        ("szExePath", wintypes.WCHAR * 260),
    ]


def find_game():
    """Return the game PID and its ASLR-adjusted executable module base."""
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        raise RuntimeError("Run this reader with 64-bit Python.")

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    for name, entry_type in (("Process32FirstW", ProcessEntry32), ("Process32NextW", ProcessEntry32),
                             ("Module32FirstW", ModuleEntry32), ("Module32NextW", ModuleEntry32)):
        function = getattr(kernel32, name)
        function.argtypes = [wintypes.HANDLE, ctypes.POINTER(entry_type)]
        function.restype = wintypes.BOOL

    snapshot = kernel32.CreateToolhelp32Snapshot(0x2, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        raise OSError(ctypes.get_last_error(), "Could not list running processes.")
    try:
        entry = ProcessEntry32()
        entry.dwSize = ctypes.sizeof(entry)
        found_pids = []
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.lower() == EXE.lower():
                found_pids.append(entry.th32ProcessID)
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)

    if not found_pids:
        raise RuntimeError(f"{EXE} is not running.")
    if len(found_pids) != 1:
        raise RuntimeError(f"Found multiple {EXE} processes.")
    pid = found_pids[0]

    snapshot = kernel32.CreateToolhelp32Snapshot(0x18, pid)
    if snapshot == ctypes.c_void_p(-1).value:
        raise OSError(ctypes.get_last_error(), "Could not list game modules.")
    try:
        entry = ModuleEntry32()
        entry.dwSize = ctypes.sizeof(entry)
        ok = kernel32.Module32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            if entry.szModule.lower() == EXE.lower():
                return pid, entry.modBaseAddr
            ok = kernel32.Module32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    raise RuntimeError(f"Could not find {EXE} in the game process.")


class ProcessMemory:
    def __init__(self, pid):
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.ReadProcessMemory.argtypes = [
            wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
            ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
        ]
        kernel32.ReadProcessMemory.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        self.kernel32 = kernel32
        # PROCESS_VM_READ | PROCESS_QUERY_LIMITED_INFORMATION
        self.handle = kernel32.OpenProcess(0x10 | 0x1000, False, pid)
        if not self.handle:
            raise OSError(ctypes.get_last_error(), "Could not open the game for reading.")

    def read(self, address, size):
        buffer = ctypes.create_string_buffer(size)
        bytes_read = ctypes.c_size_t()
        ok = self.kernel32.ReadProcessMemory(
            self.handle, ctypes.c_void_p(address), buffer, size, ctypes.byref(bytes_read)
        )
        if not ok or bytes_read.value != size:
            raise OSError(ctypes.get_last_error(), f"Could not read memory at 0x{address:X}.")
        return buffer.raw

    def pointer(self, address):
        value = struct.unpack("<Q", self.read(address, 8))[0]
        if not 0x10000 <= value < 0x0000800000000000 or value % 8:
            raise RuntimeError(f"Invalid pointer read at 0x{address:X}.")
        return value

    def close(self):
        if self.handle:
            self.kernel32.CloseHandle(self.handle)
            self.handle = None


def offsets(path):
    # Keep offsets in dereference order: root toward the final value.
    # For a Cheat Engine list, this is its bottom-to-top order.
    return tuple(int(part, 0) for part in path.split())


class NPC:
    def __init__(self, memory, manager, entity_path):
        self.memory = memory
        self.manager = manager
        self.address = manager
        self.entity_path = entity_path
        self.refresh()

    def refresh(self):
        # Each offset is added to the current address, then dereferenced,
        # matching a Cheat Engine pointer chain from bottom to top.
        self.address = self.manager
        for offset in offsets(self.entity_path):
            self.address = self.memory.pointer(self.address + offset)

        self._health = self._read_field(HEALTH, "<i")
        self._stamina = self._read_field(STAMINA, "<i")
        self._position = struct.unpack("<3f", self.memory.read(self._field_address(POSITION), 12))
        self._rotation = self._read_field(ROTATION, "<f")
        self._animation = self._read_field(ANIMATION, "<i")

    def _field_address(self, field_path):
        field_offsets = offsets(field_path)
        address = self.address
        for offset in field_offsets[:-1]:
            address = self.memory.pointer(address + offset)
        return address + field_offsets[-1]

    def _read_field(self, field_path, data_format):
        address = self._field_address(field_path)
        value = struct.unpack(data_format, self.memory.read(address, struct.calcsize(data_format)))[0]
        return value


class Player(NPC):
    def __init__(self, memory, manager):
        super().__init__(memory, manager, PLAYER)


class Asylum_Demon(NPC):
    def __init__(self, memory, manager):
        super().__init__(memory, manager, ASYLUM_DEMON)


def main():
    pid, module_base = find_game()
    memory = ProcessMemory(pid)
    try:
        while True:
            try:
                manager = memory.pointer(module_base + int(MANAGER, 0))
                player = Player(memory, manager)
                demon = Asylum_Demon(memory, manager)
                output = {
                    "player": {
                        "position": player._position,
                        "rotation": player._rotation,
                        "health": player._health,
                        "stamina": player._stamina,
                        "animation": player._animation,
                    },
                    "asylum_demon": {
                        "health": demon._health,
                        "stamina": demon._stamina,
                        "position": demon._position,
                        "rotation": demon._rotation,
                        "animation": demon._animation,
                    },
                }
            except (OSError, RuntimeError) as error:
                output = {"status": "error", "error": str(error)}
            os.system("cls" if os.name == "nt" else "clear")
            print(json.dumps(output, indent=2), flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        print()
    finally:
        memory.close()


if __name__ == "__main__":
    main()
