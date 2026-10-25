"""Observe dodge timing without gating input or changing reward rules."""

import argparse
import csv
import ctypes
from datetime import datetime
from pathlib import Path
import time


DODGES = {680, 700, 701, 702, 703}


class DodgeProbe:
    def __init__(self):
        self.frame = 0
        self.previous = None
        self.dodge_start = None
        self.last_edge = None

    def observe(self, animation, stamina, health, key_down):
        self.frame += 1
        previous = self.previous
        events = []
        edge = ""
        # Frame zero is the first observed frame of a dodge animation ID.
        prior_age = (self.frame - self.dodge_start
                     if self.dodge_start is not None else None)
        if previous is not None and key_down != previous[3]:
            edge = "PRESS" if key_down else "RELEASE"
            self.last_edge = (self.frame, edge)
            events.append(f"{edge}: prior dodge offset={prior_age}")

        changed = previous is not None and animation != previous[0]
        if previous is None:
            events.append(f"STARTUP animation={animation}; an existing dodge is partial")
        elif changed:
            events.append(f"ANIMATION {previous[0]} -> {animation}")

        if animation in DODGES and changed:
            if previous[0] is None:
                events.append("DODGE observed after missing read; start timing unknown")
                self.dodge_start = None
            else:
                label = "CHAIN ID CHANGE" if previous[0] in DODGES else "DODGE START"
                age = self.frame - self.last_edge[0] if self.last_edge else None
                events.append(f"{label}: prior dodge offset={prior_age}; "
                              f"frames since last key edge={age}")
                self.dodge_start = self.frame
        elif animation not in DODGES:
            self.dodge_start = None

        stamina_delta = None
        if previous is not None and stamina is not None and previous[1] is not None:
            stamina_delta = stamina - previous[1]
            if (stamina_delta < 0 and animation in DODGES
                    and animation == previous[0]):
                events.append(f"POSSIBLE SAME-ID RESTART: stamina {stamina_delta}; "
                              f"dodge offset={prior_age} (not confirmed)")

        row = {
            "frame": self.frame,
            "player_animation": animation,
            "observed_dodge_offset": (self.frame - self.dodge_start
                                      if self.dodge_start is not None else None),
            "prior_dodge_offset": prior_age,
            "health": health,
            "stamina": stamina,
            "stamina_delta": stamina_delta,
            "dodge_key_down": int(key_down),
            "key_edge": edge,
            "frames_since_key_edge": (self.frame - self.last_edge[0]
                                      if self.last_edge else None),
            "events": " | ".join(events),
        }
        self.previous = (animation, stamina, health, key_down)
        return row


def virtual_key(value):
    value = value.upper()
    named = {"SPACE": 0x20, "SHIFT": 0x10, "CTRL": 0x11, "ALT": 0x12}
    if value in named:
        return named[value]
    if len(value) == 1 and value in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
        return ord(value)
    if value.startswith("0X"):
        try:
            number = int(value, 16)
            if 1 <= number <= 254:
                return number
        except ValueError:
            pass
    raise argparse.ArgumentTypeError("Use a letter, digit, SPACE, SHIFT, CTRL, ALT, or hex VK code")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dodge-key", required=True, type=virtual_key,
                        help="Your in-game keyboard dodge binding, e.g. SPACE or L")
    parser.add_argument("--output", type=Path,
                        default=Path("out") / f"dodge-probe-{datetime.now():%Y%m%d-%H%M%S-%f}.csv")
    args = parser.parse_args()

    # Defer game/Windows setup so --help and offline tests need no game process.
    from client import Network
    from Player import Player
    from utils import proc_utils, mem_utils

    get_key = ctypes.WinDLL("user32").GetAsyncKeyState
    get_key.argtypes = [ctypes.c_int]
    get_key.restype = ctypes.c_short
    args.output.parent.mkdir(parents=True, exist_ok=True)
    memory = None
    network = None
    try:
        pid, module_base = proc_utils.find_game()
        memory = mem_utils.ProcessMemory(pid)
        player = Player(memory, module_base)
        network = Network()
        probe = DodgeProbe()
        started = time.perf_counter()
        print(f"Logging every sampled frame to {args.output.resolve()}", flush=True)
        print("Keep the game focused. Tap/release dodge at different times during a roll.\n"
              "Offsets are sampled hook frames, not internal animation frames.\n"
              "Key edges are observations, not proof of input acceptance. Ctrl+C stops.", flush=True)
        with args.output.open("x", newline="", encoding="utf-8") as output:
            writer = None
            while network.wait_for_frame():
                try:
                    player.refresh()
                    row = probe.observe(player._animation, player._stamina, player._health,
                                        bool(get_key(args.dodge_key) & 0x8000))
                    row["elapsed_seconds"] = round(time.perf_counter() - started, 6)
                finally:
                    network.acknowledge_frame()
                if writer is None:
                    writer = csv.DictWriter(output, fieldnames=list(row))
                    writer.writeheader()
                writer.writerow(row)
                if row["events"]:
                    output.flush()
                    print(f"Frame {row['frame']}: {row['events']}", flush=True)
    except KeyboardInterrupt:
        print("\nProbe stopped.", flush=True)
    finally:
        if network is not None:
            network.close()
        if memory is not None:
            memory.close()


if __name__ == "__main__":
    main()
