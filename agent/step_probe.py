"""Step the game one frame at a time on your input, logging the exact sequence.

The probe first enters the arena the same way training does (respawn,
teleport, face the fog gate, press E, wait for the fog walk to end); pass
--no-entry to start stepping right away. Then the game is held on every frame
until you give input:
  - hold keys: frames advance while any tracked key is held, one per poll
  - move the mouse: the movement is applied on the next frame
  - right Ctrl (by default): advance one frame with no input, for waits and
    releases; hold it to advance continuously
Each frame prints the keys held, the mouse movement applied, and the state
that followed. dx > 0 is a rightward mouse move, dy > 0 a downward one.

A held frame stops the game's message loop, so Windows may mark it "Not
Responding" after a few seconds of no input; tap right Ctrl now and then.

Stop the trainer first (the hook serves one client), load the save, focus the
game, then run with your configured Python interpreter:
    py agent/step_probe.py
Every frame is also saved to a CSV under out/. Stop with Ctrl+C.
"""

import argparse
import csv
import ctypes
import time
from datetime import datetime
from pathlib import Path

from input_probe import KEYS, RawMouse, boss_geometry, fmt, num

ADVANCE_KEYS = {"RCTRL": 0xA3, "RSHIFT": 0xA1, "NUMPAD0": 0x60}


def main():
    from Event import EnterFogGate, TeleportArena
    from VirtualKeyboard import VirtualKeyboard
    from client import Network
    from state import State
    from utils import mem_utils, proc_utils

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-entry", action="store_true", help="start stepping without entering the arena")
    parser.add_argument("--advance-key", choices=sorted(ADVANCE_KEYS), default="RCTRL",
                        help="key that advances a frame with no input")
    parser.add_argument("--output", type=Path,
                        default=Path("out") / f"step-probe-{datetime.now():%Y%m%d-%H%M%S-%f}.csv")
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    advance_vk = ADVANCE_KEYS[args.advance_key]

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
    step = 0
    try:
        with args.output.open("x", newline="", encoding="utf-8") as output:
            writer = None
            # Input chosen while frame N is held is applied when the game runs frame N+1.
            pending = {"keys": "", "dx": 0, "dy": 0}
            while network.wait_for_frame():
                state.refresh()
                p, b = state.player, state.boss
                if entering:
                    gameplay = network.is_loading is False and p.address is not None and p._health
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
                            print("\n=== fog walk done: the game now waits for your input each frame "
                                  f"({args.advance_key} = advance with no input) ===\n"
                                  if fog.entered else "fog gate not entered; stepping from here", flush=True)
                            fog = None
                    network.acknowledge_frame()
                    continue

                # Log the frame that resulted from the previous step's input.
                distance, error = boss_geometry(p, b)
                if step > 0:
                    row = {"step": step, "keys": pending["keys"], "mouse_dx": pending["dx"],
                           "mouse_dy": pending["dy"],
                           "x": p._position and p._position[0], "y": p._position and p._position[1],
                           "z": p._position and p._position[2], "rotation": p._rotation,
                           "boss_distance": distance, "facing_error_deg": error, "health": p._health,
                           "stamina": p._stamina, "player_animation": p._animation,
                           "anim_frame": p._anim_frame, "valid": state.is_valid,
                           "boss_animation": b._animation, "boss_health": b._health}
                    if writer is None:
                        writer = csv.DictWriter(output, fieldnames=list(row))
                        writer.writeheader()
                    writer.writerow(row)
                    output.flush()
                    print(f"step {step:4d} | keys {pending['keys'] or '-':14s} | mouse {pending['dx']:+5d} "
                          f"{pending['dy']:+5d} | player {fmt(p._position)} rot {num(p._rotation)} "
                          f"anim {p._animation} valid {int(state.is_valid)} | boss anim {b._animation} | "
                          f"{num(distance, '.1f')} m, {num(error, '+.0f')} deg", flush=True)

                # Hold this frame until there is input for the next one.
                mouse.take()
                while True:
                    held = sorted(name for name, vk in KEYS.items() if get_key(vk) & 0x8000)
                    advance = bool(get_key(advance_vk) & 0x8000)
                    with mouse._lock:
                        moved = mouse.dx or mouse.dy
                    if held or advance or moved:
                        break
                    time.sleep(0.005)
                time.sleep(0.02)  # let the mouse movement of this gesture accumulate
                dx, dy = mouse.take()
                held = sorted(name for name, vk in KEYS.items() if get_key(vk) & 0x8000)
                pending = {"keys": "+".join(held), "dx": dx, "dy": dy}
                step += 1
                network.acknowledge_frame()
    except KeyboardInterrupt:
        print("\nProbe stopped.", flush=True)
    finally:
        keyboard.release_all()
        network.close()
        memory.close()


if __name__ == "__main__":
    main()
