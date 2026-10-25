"""Measure attack animation timing against left mouse button presses."""

import csv
import ctypes
from datetime import datetime
from pathlib import Path
import time


ATTACK_ANIMATION_MIN = 234000
LEFT_MOUSE_BUTTON = 0x01


class AttackProbe:
    def __init__(self):
        self.frame = 0
        self.previous = None
        self.attack_start = None
        self.last_click = None

    def observe(self, animation, stamina, health, clicked):
        self.frame += 1
        previous = self.previous
        events = []
        offset = self.frame - self.attack_start if self.attack_start is not None else None
        click_edge = ""
        if previous is not None and clicked != previous[3]:
            click_edge = "PRESS" if clicked else "RELEASE"
            if clicked:
                self.last_click = self.frame
            since_start = self.frame - self.attack_start if self.attack_start is not None else None
            events.append(f"LEFT CLICK {click_edge}: attack offset={since_start}")

        is_attack = animation is not None and animation >= ATTACK_ANIMATION_MIN
        was_attack = previous is not None and previous[0] is not None and previous[0] >= ATTACK_ANIMATION_MIN
        changed = previous is not None and animation != previous[0]
        if previous is None:
            events.append(f"STARTUP animation={animation}; current action may be partial")
        elif changed:
            events.append(f"ANIMATION {previous[0]} -> {animation}")

        if is_attack and not was_attack:
            self.attack_start = self.frame
            click_age = self.frame - self.last_click if self.last_click is not None else None
            events.append(f"ATTACK START: animation={animation}; frames since left click={click_age}")
        elif is_attack and was_attack and changed:
            old_offset = offset
            self.attack_start = self.frame
            events.append(f"ATTACK ANIMATION CHANGE: {previous[0]} -> {animation}; "
                          f"previous attack offset={old_offset}")

        stamina_delta = None
        if previous is not None and stamina is not None and previous[1] is not None:
            stamina_delta = stamina - previous[1]
            if is_attack and stamina_delta != 0:
                events.append(f"STAMINA CHANGE during attack: {stamina_delta}; "
                              "not used to infer a new attack")

        row = {
            "frame": self.frame,
            "player_animation": animation,
            "attack_offset": (self.frame - self.attack_start
                              if self.attack_start is not None else None),
            "prior_attack_offset": offset,
            "health": health,
            "stamina": stamina,
            "stamina_delta": stamina_delta,
            "left_click_down": int(clicked),
            "click_edge": click_edge,
            "frames_since_left_click": (self.frame - self.last_click
                                         if self.last_click is not None else None),
            "events": " | ".join(events),
        }
        self.previous = (animation, stamina, health, clicked)
        return row


def main():
    # Game imports stay inside main so the probe can be imported for offline use.
    import argparse
    from client import Network
    from Player import Player
    from utils import proc_utils, mem_utils

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path,
                        default=Path("out") / f"attack-probe-{datetime.now():%Y%m%d-%H%M%S-%f}.csv")
    args = parser.parse_args()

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
        probe = AttackProbe()
        started = time.perf_counter()
        print(f"Logging every sampled frame to {args.output.resolve()}", flush=True)
        print("Keep the game focused. Start an attack, then click once at a chosen offset.\n"
              "Repeat trials with different click offsets. Offsets are sampled hook frames.\n"
              "Animation changes show attack phases; stamina changes are logged without inferring restarts.\n"
              "Ctrl+C stops the probe.", flush=True)
        with args.output.open("x", newline="", encoding="utf-8") as output:
            writer = None
            while network.wait_for_frame():
                try:
                    player.refresh()
                    row = probe.observe(player._animation, player._stamina, player._health,
                                        bool(get_key(LEFT_MOUSE_BUTTON) & 0x8000))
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
