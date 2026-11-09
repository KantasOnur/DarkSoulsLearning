"""Log your keyboard and mouse input next to the game's memory state, per frame.

By default the probe first enters the arena the same way training does
(respawn, teleport, face the fog gate, press E until the boss wakes) and then
hands control to you; pass --no-entry to start logging right away. Frames are
acknowledged immediately, so the game runs normally while you play.

Mouse movement is read with Windows raw input, so camera turns are recorded
even though the game captures the cursor. dx > 0 is a rightward mouse move.

Stop the trainer first (the hook serves one client), load the save, focus the
game, then run with your configured Python interpreter:
    py agent/input_probe.py
The console prints a line on every key press/release and every 30 frames while
the mouse moves; every frame is saved to a CSV under out/. Stop with Ctrl+C.
"""

import argparse
import csv
import ctypes
import math
import threading
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

KEYS = {"W": ord("W"), "A": ord("A"), "S": ord("S"), "D": ord("D"), "Q": ord("Q"), "E": ord("E"),
        "R": ord("R"), "F": ord("F"), "SPACE": 0x20, "LSHIFT": 0xA0, "LEFT_CLICK": 0x01,
        "RIGHT_CLICK": 0x02, "MIDDLE_CLICK": 0x04}

WM_INPUT = 0x00FF
RIDEV_INPUTSINK = 0x00000100
RID_INPUT = 0x10000003
RIM_TYPEMOUSE = 0
MOUSE_MOVE_ABSOLUTE = 0x01
HWND_MESSAGE = wintypes.HWND(-3)
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", wintypes.USHORT), ("usUsage", wintypes.USHORT),
                ("dwFlags", wintypes.DWORD), ("hwndTarget", wintypes.HWND)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", wintypes.DWORD), ("dwSize", wintypes.DWORD),
                ("hDevice", wintypes.HANDLE), ("wParam", wintypes.WPARAM)]


class RAWMOUSE(ctypes.Structure):
    _fields_ = [("usFlags", wintypes.USHORT), ("ulButtons", wintypes.ULONG),
                ("ulRawButtons", wintypes.ULONG), ("lLastX", wintypes.LONG),
                ("lLastY", wintypes.LONG), ("ulExtraInformation", wintypes.ULONG)]


class RAWINPUT(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("mouse", RAWMOUSE)]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


class RawMouse:
    """Accumulate relative mouse movement from raw input on a background thread."""

    def __init__(self):
        self.dx = 0
        self.dy = 0
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self.error = None
        threading.Thread(target=self._run, daemon=True).start()
        self._ready.wait(5)
        if self.error:
            raise OSError(self.error)

    def take(self):
        with self._lock:
            dx, dy = self.dx, self.dy
            self.dx = self.dy = 0
        return dx, dy

    def _run(self):
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        user32.GetRawInputData.argtypes = [wintypes.HANDLE, wintypes.UINT, ctypes.c_void_p,
                                           ctypes.POINTER(wintypes.UINT), wintypes.UINT]
        user32.GetRawInputData.restype = wintypes.UINT
        user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                           ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                           wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_INPUT:
                data = RAWINPUT()
                size = wintypes.UINT(ctypes.sizeof(data))
                if user32.GetRawInputData(lparam, RID_INPUT, ctypes.byref(data), ctypes.byref(size),
                                          ctypes.sizeof(RAWINPUTHEADER)) != 0xFFFFFFFF:
                    if (data.header.dwType == RIM_TYPEMOUSE
                            and not data.mouse.usFlags & MOUSE_MOVE_ABSOLUTE):
                        with self._lock:
                            self.dx += data.mouse.lLastX
                            self.dy += data.mouse.lLastY
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc = WNDPROC(wndproc)  # keep a reference alive
        instance = kernel32.GetModuleHandleW(None)
        cls = WNDCLASSW(lpfnWndProc=self._wndproc, hInstance=instance, lpszClassName="DsrInputProbe")
        user32.RegisterClassW(ctypes.byref(cls))
        hwnd = user32.CreateWindowExW(0, "DsrInputProbe", None, 0, 0, 0, 0, 0,
                                      HWND_MESSAGE, None, instance, None)
        device = RAWINPUTDEVICE(0x01, 0x02, RIDEV_INPUTSINK, hwnd)  # generic desktop mouse
        if not hwnd or not user32.RegisterRawInputDevices(ctypes.byref(device), 1, ctypes.sizeof(device)):
            self.error = f"raw mouse input unavailable (error {ctypes.get_last_error()})"
            self._ready.set()
            return
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


def boss_geometry(player, boss):
    """Distance to the boss and signed angle from player facing to the boss, in degrees."""
    if player._position is None or boss._position is None or player._rotation is None:
        return None, None
    dx = boss._position[0] - player._position[0]
    dz = boss._position[2] - player._position[2]
    to_boss = math.atan2(-dx, -dz)  # facing r points along (-sin r, -cos r)
    error = (to_boss - player._rotation + math.pi) % (2 * math.pi) - math.pi
    return math.hypot(dx, dz), math.degrees(error)


def fmt(values):
    return "None" if values is None else "(" + ", ".join(f"{v:.2f}" for v in values) + ")"


def num(value, spec=".2f"):
    return "None" if value is None else format(value, spec)


def main():
    from Event import EnterFogGate, TeleportArena
    from VirtualKeyboard import VirtualKeyboard
    from client import Network
    from state import State
    from utils import mem_utils, proc_utils

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-entry", action="store_true", help="log right away without entering the arena")
    parser.add_argument("--output", type=Path,
                        default=Path("out") / f"input-probe-{datetime.now():%Y%m%d-%H%M%S-%f}.csv")
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)

    get_key = ctypes.WinDLL("user32").GetAsyncKeyState
    get_key.argtypes = [ctypes.c_int]
    get_key.restype = ctypes.c_short
    mouse = RawMouse()
    pid, module_base = proc_utils.find_game()
    memory = mem_utils.ProcessMemory(pid)
    keyboard = VirtualKeyboard(pid)
    network = Network()
    state = State(memory, module_base)
    print(f"Logging every frame to {args.output.resolve()}", flush=True)

    entering = not args.no_entry
    events, fog = [], None
    if entering and state.player._health:
        state.player.kill()
    frame, logged_frames, held = 0, 0, set()
    mouse_total = [0, 0]
    try:
        with args.output.open("x", newline="", encoding="utf-8") as output:
            writer = None
            while network.wait_for_frame():
                state.refresh()
                frame += 1
                p, b = state.player, state.boss
                gameplay = (network.is_loading is False and p.address is not None and p._health)
                if entering:
                    if not gameplay:
                        network.initiate_load_check()
                        if not events and fog is None:
                            events.append(TeleportArena(state))
                    else:
                        if events:
                            while events:
                                events.pop().handle()
                            fog = EnterFogGate(state, keyboard, lock_on=False)
                        if fog is not None and fog.handle():
                            keyboard.release_all()
                            entering = False
                            mouse.take()
                            print("\n=== in the arena: YOUR CONTROL - lock on manually; Ctrl+C to stop ===\n"
                                  if fog.entered else "fog gate not entered; take over manually", flush=True)
                            fog = None
                    network.acknowledge_frame()
                    continue

                dx, dy = mouse.take()
                mouse_total[0] += dx
                mouse_total[1] += dy
                now = {name for name, vk in KEYS.items() if get_key(vk) & 0x8000}
                pressed, released = sorted(now - held), sorted(held - now)
                held = now
                distance, error = boss_geometry(p, b)
                row = {"frame": frame, "keys": "+".join(sorted(now)), "mouse_dx": dx, "mouse_dy": dy,
                       "x": p._position and p._position[0], "y": p._position and p._position[1],
                       "z": p._position and p._position[2], "rotation": p._rotation,
                       "boss_distance": distance, "facing_error_deg": error, "health": p._health,
                       "stamina": p._stamina, "player_animation": p._animation, "anim_frame": p._anim_frame,
                       "boss_x": b._position and b._position[0], "boss_y": b._position and b._position[1],
                       "boss_z": b._position and b._position[2], "boss_rotation": b._rotation,
                       "boss_animation": b._animation, "boss_health": b._health}
                if writer is None:
                    writer = csv.DictWriter(output, fieldnames=list(row))
                    writer.writeheader()
                writer.writerow(row)
                logged_frames += 1
                edges = [f"PRESS {k}" for k in pressed] + [f"RELEASE {k}" for k in released]
                if edges or (logged_frames % 30 == 0 and any(mouse_total)):
                    output.flush()
                    print(f"frame {frame} | {' '.join(edges) or 'held ' + ('+'.join(sorted(now)) or '-')} | "
                          f"mouse dx {mouse_total[0]:+d} dy {mouse_total[1]:+d} | "
                          f"player {fmt(p._position)} rot {num(p._rotation)} anim {p._animation} | "
                          f"boss {fmt(b._position)} rot {num(b._rotation)} anim {b._animation} | "
                          f"boss {num(distance, '.1f')} m, {num(error, '+.0f')} deg from facing", flush=True)
                    mouse_total = [0, 0]
                network.acknowledge_frame()
    except KeyboardInterrupt:
        print("\nProbe stopped.", flush=True)
    finally:
        keyboard.release_all()
        network.close()
        memory.close()


if __name__ == "__main__":
    main()
