import ctypes
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

TRACKED_KEYS = ("W", "A", "S", "D", "L", "Q", "SPACE", "LEFT_CLICK")

@dataclass
class Input:
    W: bool = False
    A: bool = False
    S: bool = False
    D: bool = False
    L: bool = False
    Q: bool = False
    SPACE: bool = False
    LEFT_CLICK: bool = False

    def __str__(self):
        return "Input | " + " | ".join(
            f"{key}: {'DOWN' if getattr(self, key) else '----'}" for key in TRACKED_KEYS)


class Controller(ABC):
    @abstractmethod
    def getInput(self, state) -> Input:
        pass

    def printInput(self):
        print(self._input, flush=True)

class PlayerController(Controller):
    def __init__(self):
        self._key_state = ctypes.WinDLL("user32").GetAsyncKeyState
        self._key_state.argtypes = [ctypes.c_int]
        self._key_state.restype = ctypes.c_short
        self._input = Input()

    def getInput(self, state) -> Input:
        """Wait for a tracked key; the caller only calls this in valid states."""
        while True:
            self._input = Input(**{**{key: bool(self._key_state(ord(key)) & 0x8000) for key in "WASDLQ"},
                                   "SPACE": bool(self._key_state(0x20) & 0x8000),
                                   "LEFT_CLICK": bool(self._key_state(0x01) & 0x8000)})
            if any(getattr(self._input, key) for key in TRACKED_KEYS):
                return self._input
            time.sleep(0.01)

