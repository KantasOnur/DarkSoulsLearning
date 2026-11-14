"""Probe arena entry and lock-on: respawn, teleport, enter the fog, tilt the camera, walk, lock on.

Lock state is not read from memory, so it is inferred: after locking on, the
probe strafes left (A). While locked, the player keeps facing the boss and
circles it; unlocked, the player turns to face the strafe direction. The
facing error is the angle between the player's facing and the boss.

Stop the trainer first (the hook serves one client), load the save, focus the
game, then run with your configured Python interpreter:
    py agent/lock_probe.py --trials 3
Each trial respawns the player (health set to zero). Every frame goes to a CSV
under out/; a summary line is printed per trial.
"""

import argparse
import csv
import math
from datetime import datetime
from pathlib import Path


def facing_error(player, boss):
    """Signed angle from the player's facing to the boss; facing r points along (-sin r, -cos r)."""
    if player._position is None or boss._position is None or player._rotation is None:
        return None
    dx = boss._position[0] - player._position[0]
    dz = boss._position[2] - player._position[2]
    to_boss = math.atan2(-dx, -dz)
    return (to_boss - player._rotation + math.pi) % (2 * math.pi) - math.pi


def distance(player, boss):
    if player._position is None or boss._position is None:
        return None
    return math.hypot(boss._position[0] - player._position[0], boss._position[2] - player._position[2])


def main():
    from Event import EnterFogGate, TeleportArena
    from VirtualKeyboard import VirtualKeyboard
    from client import Network
    from state import State
    from utils import mem_utils, proc_utils

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--step-frames", type=int, default=EnterFogGate.STEP_FRAMES,
                        help="frames of W after tilting the camera, before waiting and locking on")
    parser.add_argument("--pitch-counts", type=int, default=EnterFogGate.PITCH_COUNTS,
                        help="mouse counts to tilt the camera down before walking")
    parser.add_argument("--hold-frames", type=int, default=0,
                        help="frames with no input after locking on, before strafing (to look at the screen)")
    parser.add_argument("--strafe-frames", type=int, default=90, help="frames of A after locking on")
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--output", type=Path,
                        default=Path("out") / f"lock-probe-{datetime.now():%Y%m%d-%H%M%S-%f}.csv")
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)

    pid, module_base = proc_utils.find_game()
    memory = mem_utils.ProcessMemory(pid)
    keyboard = VirtualKeyboard(pid)
    network = Network()
    state = State(memory, module_base)
    print(f"Logging every frame to {args.output.resolve()}", flush=True)
    try:
        with args.output.open("x", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=[
                "trial", "phase", "frame", "x", "y", "z", "rotation", "facing_error", "boss_distance",
                "health", "player_animation", "boss_animation"])
            writer.writeheader()
            trial, frame, phase = 1, 0, "respawn"
            events, fog, strafe, hold = [], None, [], 0
            if state.player._health:
                state.player.kill()
            while trial <= args.trials and network.wait_for_frame():
                state.refresh()
                frame += 1
                p, b = state.player, state.boss
                health = p._health
                if health is None or health == 0 or network.is_loading is not False or p.address is None:
                    keyboard.release_all()
                    network.initiate_load_check()
                    network.acknowledge_frame()
                    if not events and fog is None and phase == "respawn":
                        events.append(TeleportArena(state))
                    continue
                if events:
                    while events:
                        events.pop().handle()
                    fog = EnterFogGate(state, keyboard, step_frames=args.step_frames, pitch_counts=args.pitch_counts)
                    phase = "fog"
                    print(f"trial {trial}: teleported", flush=True)
                keys = set()
                if fog is not None:
                    if not keyboard.game_focused():
                        print("focus the game window", flush=True)
                        while not keyboard.game_focused():
                            pass
                    phase = fog.phase()
                    if fog.handle():
                        if not fog.entered:
                            print(f"trial {trial}: fog gate not entered", flush=True)
                        else:
                            print(f"trial {trial}: entered; stepped to "
                                  f"{tuple(round(v, 2) for v in p._position)}, "
                                  f"{distance(p, b):.1f} m from the boss; locking on", flush=True)
                        fog, phase, strafe, hold = None, "strafe", [], 0
                elif phase == "strafe" and hold < args.hold_frames:
                    hold += 1
                elif phase == "strafe":
                    keys = {"A"}
                    strafe.append((facing_error(p, b), distance(p, b)))
                    if len(strafe) >= args.strafe_frames:
                        errors = [abs(e) for e, _ in strafe[30:] if e is not None]
                        dists = [d for _, d in strafe if d is not None]
                        mean_error = sum(errors) / len(errors) if errors else float("nan")
                        verdict = "LOCKED" if mean_error < 0.35 else "NOT LOCKED"
                        print(f"trial {trial}: {verdict} - mean facing error {math.degrees(mean_error):.0f} deg "
                              f"while strafing, boss distance {dists[0]:.1f} -> {dists[-1]:.1f} m", flush=True)
                        trial += 1
                        phase = "respawn"
                        keyboard.release_all()
                        if trial <= args.trials:
                            p.kill()
                if fog is None and phase == "strafe":
                    keyboard.apply(keys)
                err = facing_error(p, b)
                writer.writerow({
                    "trial": trial, "phase": phase, "frame": frame,
                    "x": p._position and round(p._position[0], 3), "y": p._position and round(p._position[1], 3),
                    "z": p._position and round(p._position[2], 3), "rotation": p._rotation,
                    "facing_error": err and round(err, 3), "boss_distance": distance(p, b),
                    "health": health, "player_animation": p._animation, "boss_animation": b._animation})
                network.acknowledge_frame()
    except KeyboardInterrupt:
        print("\nProbe stopped.", flush=True)
    finally:
        keyboard.release_all()
        network.close()
        memory.close()


if __name__ == "__main__":
    main()
