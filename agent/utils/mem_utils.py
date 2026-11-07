import ctypes
import struct
from ctypes import wintypes
 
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
        kernel32.WriteProcessMemory.argtypes = [
            wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
            ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
        ]
        kernel32.WriteProcessMemory.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        self.kernel32 = kernel32
        # PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_VM_OPERATION |
        # PROCESS_QUERY_LIMITED_INFORMATION
        self.handle = kernel32.OpenProcess(0x10 | 0x20 | 0x08 | 0x1000, False, pid)
        if not self.handle:
            raise OSError(ctypes.get_last_error(), "Could not open the game for reading and writing.")

    def read(self, address, size):
        buffer = ctypes.create_string_buffer(size)
        bytes_read = ctypes.c_size_t()
        ok = self.kernel32.ReadProcessMemory(
            self.handle, ctypes.c_void_p(address), buffer, size, ctypes.byref(bytes_read)
        )
        if not ok or bytes_read.value != size:
            raise OSError(ctypes.get_last_error(), f"Could not read memory at 0x{address:X}.")
        return buffer.raw

    def write(self, address, data: bytes):
        buffer = ctypes.create_string_buffer(data, len(data))
        bytes_written = ctypes.c_size_t()
        ok = self.kernel32.WriteProcessMemory(
            self.handle, ctypes.c_void_p(address), buffer, len(data), ctypes.byref(bytes_written)
        )
        if not ok or bytes_written.value != len(data):
            raise OSError(ctypes.get_last_error(), f"Could not write memory at 0x{address:X}.")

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
