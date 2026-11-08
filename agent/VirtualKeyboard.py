"""Virtual keyboard and mouse that injects input into Dark Souls Remastered.

Keys are sent with SendInput using hardware scan codes, which DirectInput
games read the same way as a physical keyboard. Input only goes to the
foreground window, so every press is gated on the game having focus: when
another window is in front, all held keys are released and nothing is sent.
"""

import atexit
import ctypes
from ctypes import wintypes

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010

# Set 1 scan codes, as used by DirectInput.
SCAN_CODES = {
    **{key: code for key, code in zip("1234567890", range(0x02, 0x0C))},
    **{key: code for key, code in zip("QWERTYUIOP", range(0x10, 0x1A))},
    **{key: code for key, code in zip("ASDFGHJKL", range(0x1E, 0x27))},
    **{key: code for key, code in zip("ZXCVBNM", range(0x2C, 0x33))},
    "SPACE": 0x39,
    "TAB": 0x0F,
    "LSHIFT": 0x2A,
    "LCTRL": 0x1D,
    "LALT": 0x38,
}
MOUSE_BUTTONS = {
    "LEFT_CLICK": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "RIGHT_CLICK": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
}
SUPPORTED_KEYS = frozenset(SCAN_CODES) | frozenset(MOUSE_BUTTONS)

ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def validate_key(key):
    if key not in SUPPORTED_KEYS:
        raise ValueError(f"Unsupported key {key!r}. Choose one of: {', '.join(sorted(SUPPORTED_KEYS))}")
    return key


class VirtualKeyboard:
    def __init__(self, game_pid):
        self.game_pid = game_pid
        self.held = set()
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
        user32.SendInput.restype = wintypes.UINT
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int
        self._user32 = user32
        atexit.register(self.release_all)

    def game_focused(self):
        hwnd = self._user32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = wintypes.DWORD()
        self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value != self.game_pid:
            return False
        # The hook's log console belongs to the game process too; keys sent to it are lost.
        name = ctypes.create_unicode_buffer(256)
        self._user32.GetClassNameW(hwnd, name, len(name))
        return name.value != "ConsoleWindowClass"

    def apply(self, keys):
        """Hold exactly `keys`, pressing new ones and releasing the rest.

        Returns False, with every key released, when the game is not focused.
        """
        keys = frozenset(keys)
        if not self.game_focused():
            self.release_all()
            return False
        events = [self._event(key, down=False) for key in self.held - keys]
        events += [self._event(key, down=True) for key in keys - self.held]
        self._send(events)
        self.held = set(keys)
        return True

    def send(self, inputs):
        """Hold exactly the keys set in a Controller.Input for the next frame."""
        from Controller import TRACKED_KEYS
        return self.apply({key for key in TRACKED_KEYS if getattr(inputs, key)})

    def move_mouse(self, dx, dy=0):
        """Send a relative mouse movement (turns the camera). Requires focus."""
        if not self.game_focused():
            self.release_all()
            return False
        event = INPUT()
        event.type = INPUT_MOUSE
        event.mi = MOUSEINPUT(int(dx), int(dy), 0, MOUSEEVENTF_MOVE, 0, 0)
        self._send([event])
        return True

    def release_all(self):
        # Key-ups are always safe to send, even without focus.
        if self.held:
            self._send([self._event(key, down=False) for key in self.held])
            self.held.clear()

    def _event(self, key, down):
        event = INPUT()
        if key in MOUSE_BUTTONS:
            event.type = INPUT_MOUSE
            down_flag, up_flag = MOUSE_BUTTONS[key]
            event.mi = MOUSEINPUT(0, 0, 0, down_flag if down else up_flag, 0, 0)
        else:
            event.type = INPUT_KEYBOARD
            flags = KEYEVENTF_SCANCODE | (0 if down else KEYEVENTF_KEYUP)
            event.ki = KEYBDINPUT(0, SCAN_CODES[validate_key(key)], flags, 0, 0)
        return event

    def _send(self, events):
        if not events:
            return
        array = (INPUT * len(events))(*events)
        sent = self._user32.SendInput(len(events), array, ctypes.sizeof(INPUT))
        if sent != len(events):
            raise OSError(ctypes.get_last_error(), "SendInput was blocked; run the agent at the game's privilege level.")
