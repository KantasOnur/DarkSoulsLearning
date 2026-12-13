"""Train a PPO agent to defeat the Asylum Demon, one decision per valid frame.

Same loop as dsr_reader: the hook says a frame is ready, Python reads the
state, and on a valid state the agent chooses the keys held for the next frame
before acknowledging (movement is held for a few frames per decision; see
AgentController). Invalid frames are acknowledged with no keys held. On a
valid frame the acknowledgement waits while the game window is unfocused, so
the game pauses whenever the agent cannot send input.

Start the game with the hook, load the save, focus the game window, then:
    python agent/train.py                 # train (resumes from the latest checkpoint)
    python agent/train.py --play          # run the trained policy without learning
    python agent/train.py --eval 20       # 20 fights, most likely action, then report the win rate
    python agent/train.py --checkpoint best   # resume (or --eval) from the best checkpoint
    python agent/train.py --action-test   # press some inputs and print the animations
Stop with Ctrl+C; a checkpoint is saved on exit.
"""

import argparse
import csv
import os
import time
from collections import deque
from pathlib import Path

import torch

from Actions import ACTION_NAMES, ACTIONS
from AgentController import AgentController
from Controller import Input
from Equipment import Equipment
from Event import EnterFogGate, TeleportArena
from Observation import AnimationVocabulary, ObservationEncoder
from Rewarder import Rewarder
from VirtualKeyboard import VirtualKeyboard
from Visualizer import Visualizer
from client import Network
from ppo import PPO, PPOConfig, config_from
from state import State
from utils import mem_utils, proc_utils

ROOT = Path(__file__).resolve().parent.parent
SPEED = 3  # game clock multiplier; each frame is still 1/60 s of game time. 4 ran at
           # 215 of 240 fps in the arena, so SpeedGuard dropped it to 3 anyway.


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", default="asylum_demon", help="run name under out/rl/")
    parser.add_argument("--play", action="store_true", help="act with the saved policy, no learning")
    parser.add_argument("--deterministic", action="store_true", help="pick the most likely action")
    parser.add_argument("--action-test", action="store_true", help="press some inputs and report")
    parser.add_argument("--fresh", action="store_true", help="ignore existing checkpoints")
    parser.add_argument("--no-teleport", action="store_true",
                        help="fight wherever the player is instead of respawning at the arena")
    parser.add_argument("--quiet", action="store_true",
                        help="no per-action lines and no clearing the console between episodes")
    parser.add_argument("--trace", action="store_true",
                        help="log every episode frame to out/rl/<run>/trace/episode-N.csv")
    parser.add_argument("--viz", action="store_true",
                        help="open a window showing the policy network and the points it earns")
    parser.add_argument("--speed", type=int, default=SPEED,
                        help="run the game this many times faster than real time (1 = normal)")
    # 4096: ~6 fights per update at ~650 decisions a fight (2048 held 2 once the
    # agent decided every frame during boss attacks, and updates got noisy).
    parser.add_argument("--rollout", type=int, default=4096, help="decisions per PPO update")
    parser.add_argument("--eval", type=int, metavar="FIGHTS",
                        help="no learning, most likely action, at --speed; stop after FIGHTS fights "
                             "and report the win rate")
    parser.add_argument("--checkpoint", choices=("latest", "best"), default="latest",
                        help="which checkpoint to load (best: highest win rate over BEST_WINDOW fights)")
    args = parser.parse_args()
    if args.eval:
        args.play = args.deterministic = True
    return args


# best.pt is saved whenever the last BEST_WINDOW fights set a record: most wins,
# then most boss damage. Return is not compared: it changes whenever the reward
# does, wins and damage do not.
BEST_WINDOW = 20


class Checkpoints:
    def __init__(self, run):
        self.dir = ROOT / "out" / "rl" / run
        self.dir.mkdir(parents=True, exist_ok=True)
        self.latest = self.dir / "latest.pt"
        self.best = self.dir / "best.pt"

    def save(self, agent, encoder, maxes, progress, path=None):
        path = path or self.latest
        data = {**agent.state_dict(), "vocab": encoder.vocab.ids(), "maxes": maxes,
                "progress": progress, "actions": ACTION_NAMES}
        tmp = path.with_suffix(".tmp")
        torch.save(data, tmp)
        tmp.replace(path)

    def _read(self, path):
        data = torch.load(path, weights_only=False)
        if tuple(data.get("actions", ())) != ACTION_NAMES:
            raise RuntimeError(f"{path} was trained with different actions; use --fresh.")
        return data

    def load(self, which="latest"):
        path = self.best if which == "best" else self.latest
        if not path.exists():
            if which == "best":
                raise SystemExit(f"No checkpoint at {path} yet.")
            return None
        data = self._read(path)
        data["path"] = path
        if which == "best" and self.latest.exists():
            # Keep counting episodes and updates from where the run is, and keep
            # the record to beat, so the log does not repeat episode numbers.
            data["progress"] = {**data["progress"], **self._read(self.latest)["progress"]}
        return data


FOCUS_WAIT_SECONDS = 0.5


def wait_for_focus(keyboard):
    """Hold the current frame until the game is focused; True once it is.

    Gives up after FOCUS_WAIT_SECONDS so the caller can ACK the frame with no
    input: a game held for ~5 s stops pumping window messages, Windows swaps in
    a "Not Responding" ghost window, and clicking that never focuses the game.
    Unfocused, the game crawls at about 2 fps and stays clickable.
    """
    if keyboard.game_focused():
        return True
    keyboard.release_all()
    if not getattr(keyboard, "_unfocused_notice", False):
        print("game window is not focused; slowed down until it is (click the game)", flush=True)
        keyboard._unfocused_notice = True
    deadline = time.monotonic() + FOCUS_WAIT_SECONDS
    while time.monotonic() < deadline:
        time.sleep(0.02)
        if keyboard.game_focused():
            keyboard._unfocused_notice = False
            return True
    return False


class SpeedGuard:
    """Lower the game speed when the machine cannot keep up with it.

    The hooked clock makes the game wait 1/(60*speed) s per frame. If a frame
    takes longer than that, the game simulates a longer time step to catch up,
    so a frame stops being 1/60 s of game time (measured: 60 frames of walking
    covered 3.0 m at speeds 1-4 but 5.5 m at speed 8, which ran at 220 fps
    instead of 480). The median frame time over a window ignores one-off stalls
    such as PPO updates and focus waits.
    """

    WINDOW = 300
    TOLERANCE = 1.1

    def __init__(self, network):
        self.network = network
        self.times = []
        self.last = None

    def frame(self):
        now = time.perf_counter()
        if self.last is not None:
            self.times.append(now - self.last)
        self.last = now
        if len(self.times) < self.WINDOW:
            return
        median = sorted(self.times)[len(self.times) // 2]
        self.times = []
        speed = self.network.speed
        if speed > 1 and median > self.TOLERANCE / (60 * speed):
            self.network.speed = speed - 1
            print(f"game cannot keep up with speed {speed} ({1 / median:.0f} fps of {60 * speed}); "
                  f"speed {speed - 1} now", flush=True)


class Trainer:
    def __init__(self, args, network, state, keyboard, controller, agent, checkpoints, progress):
        self.args = args
        self.network = network
        self.state = state
        self.keyboard = keyboard
        self.controller = controller
        self.agent = agent
        self.checkpoints = checkpoints
        self.progress = progress
        self.rewarder = Rewarder()
        self.speed_guard = SpeedGuard(network)
        self.wins = 0
        self.fights = 0  # fights finished this session
        self.done = False  # --eval ran its fights
        self._boss_revive_notice = False
        self.in_episode = False
        self.trace = None
        self.last_lines = []  # previous episode summary and update, kept across the clear
        self.equipment = None  # set by main(); repairs weapons before each fight

    def repair_equipment(self):
        """Max out weapon/shield durability so a long run never fights with a broken sword."""
        if self.equipment is None:
            return
        try:
            repaired = self.equipment.repair()
        except (OSError, RuntimeError) as error:
            print(f"could not repair equipment: {error}", flush=True)
            return
        for item_id, before, after in repaired:
            line = f"repaired weapon {item_id}: durability {before} -> {after}"
            print(line, flush=True)
            self.last_lines.append(line)

    def revive_boss(self):
        """Clear the boss's defeat flag while the player is dead or loading.

        The game sets the flag during its victory sequence, a moment after the
        boss's HP reaches 0, so clearing it on the killing blow is undone.
        Clearing it on every frame until the area reloads always wins, and the
        reload then brings the boss back at full health.
        """
        if not self.state.boss._defeated:
            return
        try:
            self.state.boss.revive()
        except (OSError, RuntimeError):
            return
        if not self._boss_revive_notice:
            print("boss defeat flag cleared; it is back after the respawn", flush=True)
            self._boss_revive_notice = True

    def print_actions(self):
        tracker = self.rewarder.actions
        for message in tracker.messages:
            print(f"[{tracker.frame / 60:6.2f}s] {message}", flush=True)

    # ---- per-frame trace (--trace) -----------------------------------------
    TRACE_FIELDS = ("frame", "valid", "player_animation", "player_anim_frame", "player_health",
                    "stamina", "boss_animation", "boss_health", "keys", "events")

    def open_trace(self):
        folder = self.checkpoints.dir / "trace"
        folder.mkdir(parents=True, exist_ok=True)
        self.trace_file = (folder / f"episode-{self.progress['episodes']}.csv").open(
            "w", newline="", encoding="utf-8")
        self.trace = csv.DictWriter(self.trace_file, fieldnames=self.TRACE_FIELDS)
        self.trace.writeheader()
        self.trace_frames = 0

    def trace_frame(self, state):
        player, boss = state.player, state.boss
        self.trace_frames += 1
        self.trace.writerow({
            "frame": self.trace_frames, "valid": int(bool(state.is_valid)),
            "player_animation": player._animation, "player_anim_frame": player._anim_frame,
            "player_health": player._health, "stamina": player._stamina,
            "boss_animation": boss._animation, "boss_health": boss._health,
            "keys": "+".join(sorted(getattr(self.keyboard, "held", ()) or ())),
            "events": " ".join(self.rewarder.actions.events),
        })

    def close_trace(self):
        if self.trace is not None:
            self.trace_file.close()
            self.trace = None

    # ---- episode bookkeeping ---------------------------------------------
    def start_episode(self):
        self.in_episode = True
        self._boss_revive_notice = False
        self.controller.begin_episode()
        self.rewarder.begin_episode()
        self.progress["episodes"] += 1
        if self.args.trace:
            self.open_trace()
        if not self.args.quiet:
            os.system("cls" if os.name == "nt" else "clear")
            for line in self.last_lines:
                print(line)
            self.last_lines = []
            print(f"--- episode {self.progress['episodes']} ---", flush=True)
        self.ep = {"return": 0.0, "decisions": 0, "frames": 0,
                   "boss": self.state.boss._health, "player": self.state.player._health}

    def finish_episode(self, frames, outcome):
        self.rewarder.track(self.state)  # a hit that ends the fight can still fail a roll
        if not self.args.quiet:
            self.print_actions()
        has_decision = self.controller._pending is not None and self.state.prev is not None
        reward = self.rewarder.calculate_reward(self.state, frames) if has_decision else 0.0
        self.controller.record(reward, frames, done=True)
        self.in_episode = False
        self.close_trace()
        self.keyboard.release_all()
        ep = self.ep
        ep["return"] += reward
        ep["frames"] += frames
        boss_damage = (ep["boss"] or 0) - (self.state.boss._health or 0)
        player_damage = (ep["player"] or 0) - (self.state.player._health or 0)
        counts = self.rewarder.actions.counts
        summary = (f"episode {self.progress['episodes']}: {outcome}, return {ep['return']:.2f}, "
                   f"boss damage {boss_damage}/{self.rewarder.max_boss_health}, "
                   f"{ep['decisions']} decisions, {ep['frames'] / 60:.1f}s, hits {counts['hits']}, "
                   f"missed attacks {counts['missed_attacks']}, exhaustions {counts['exhaustions']}, "
                   f"stall penalties {counts['stalls']}, attacks avoided {counts['avoided']}, "
                   f"traded hits {counts['traded_hits']}")
        print(summary, flush=True)
        self.last_lines.append(summary)
        stats = self.rewarder.actions.attack_stats
        if stats:
            line = "boss attacks: " + "; ".join(
                f"{anim} avoided {s['avoided']}, hit {s['attacking'] + s['rolling'] + s['other']}"
                + "".join(f" {kind} {s[kind]}" for kind in ("attacking", "rolling", "other") if s[kind])
                for anim, s in sorted(stats.items(), key=lambda item: -sum(item[1].values())))
            print(line, flush=True)
            self.last_lines.append(line)
        if outcome != "interrupted":
            self.fights += 1
            self.wins += outcome == "won"
            self.track_best(outcome == "won", boss_damage / max(self.rewarder.max_boss_health, 1))
        if self.args.eval and self.fights >= self.args.eval:
            print(f"evaluation: won {self.wins} of {self.fights} fights "
                  f"({100 * self.wins / self.fights:.0f}%)", flush=True)
            self.done = True
            return
        # Learn between fights, while the player is dead.
        if not self.args.play and len(self.controller.buffer) >= self.args.rollout:
            self.learn(0.0)

    def track_best(self, won, boss_damage):
        """Save best.pt when the last BEST_WINDOW fights beat the best window so far."""
        if self.args.play:
            return
        recent = self.progress.setdefault("recent", [])
        recent.append([int(won), round(boss_damage, 4)])
        del recent[:-BEST_WINDOW]
        if len(recent) < BEST_WINDOW:
            return
        score = [sum(r[0] for r in recent), round(sum(r[1] for r in recent) / BEST_WINDOW, 4)]
        best = self.progress.get("best")
        if best is not None and score <= best:
            return
        self.progress["best"] = score
        self.checkpoints.save(self.agent, self.controller.encoder, self.controller.maxes,
                              self.progress, self.checkpoints.best)
        line = (f"best checkpoint: {score[0]}/{BEST_WINDOW} wins, {100 * score[1]:.0f}% boss damage "
                f"on average (episode {self.progress['episodes']})")
        print(line, flush=True)
        self.last_lines.append(line)

    def learn(self, last_value):
        self.keyboard.release_all()
        started = time.perf_counter()
        stats = self.agent.update(self.controller.buffer, last_value)
        self.controller.buffer.clear()
        self.progress["updates"] += 1
        self.save()
        line = (f"update {self.progress['updates']} ({time.perf_counter() - started:.1f}s): "
                f"policy {stats['policy_loss']:.3f}, value {stats['value_loss']:.3f}, "
                f"entropy {stats['entropy']:.3f}, kl {stats['approx_kl']:.4f}")
        print(line, flush=True)
        self.last_lines.append(line)

    def save(self):
        if not self.args.play:
            self.checkpoints.save(self.agent, self.controller.encoder, self.controller.maxes, self.progress)

    # ---- the frame loop (same shape as dsr_reader) ------------------------
    def run(self):
        state, network, keyboard = self.state, self.network, self.keyboard
        events = []
        fog = None
        frames = 0  # frames since the last decision
        teleport = not self.args.no_teleport
        if teleport and state.player._health:
            state.player.kill()  # a teleport only sticks on the first frame after a respawn

        while not self.done and network.wait_for_frame():
            self.speed_guard.frame()
            state.refresh()
            self.rewarder.observe(state)
            frames += 1

            health = state.player._health
            if health is None or health == 0:
                if self.in_episode:
                    self.finish_episode(frames, "died" if health == 0 else "interrupted")
                self.revive_boss()
                keyboard.release_all()
                network.initiate_load_check()
                network.acknowledge_frame()
                if teleport and not events and fog is None:
                    events.append(TeleportArena(state))
                continue
            if network.is_loading is not False or state.player.address is None:
                network.acknowledge_frame()
                continue

            # First gameplay frame after a respawn: teleport and start entering the fog.
            if events:
                while events:
                    events.pop().handle()
                self.repair_equipment()
                if state.boss._defeated or not state.boss._health:
                    # The game set the defeat flag again after it was cleared (its
                    # victory sequence was still running). Respawn again: the flag
                    # is cleared while dead, and this time it stays cleared.
                    print("boss still defeated after the respawn; respawning again", flush=True)
                    state.player.kill()
                    network.acknowledge_frame()
                    continue
                fog = EnterFogGate(state, keyboard)
            if fog is not None:
                # The first handle() must run on this frame (the rotation write only
                # sticks now); after that, pause the sequence while unfocused.
                if not wait_for_focus(keyboard) and fog.frame > 0:
                    network.acknowledge_frame()
                    continue
                if fog.handle():
                    keyboard.release_all()
                    if fog.entered:
                        self.start_episode()
                        frames = 0
                    else:
                        print("fog gate not entered; respawning to retry", flush=True)
                        state.player.kill()
                    fog = None
                network.acknowledge_frame()
                continue
            if not self.in_episode:
                if teleport:
                    network.acknowledge_frame()
                    continue
                self.start_episode()
                frames = 0

            self.rewarder.track(state)
            if not self.args.quiet:
                self.print_actions()
            if self.trace is not None:
                self.trace_frame(state)
            if self.rewarder.is_boss_dead(state):
                self.finish_episode(frames, "won")
                if self.done:
                    break
                line = f"Asylum Demon defeated! ({self.wins} of {self.fights} fights this session)"
                print(line, flush=True)
                self.last_lines.append(line)
                self.save()
                # Respawn for the next fight; revive_boss() clears the defeat flag
                # while the player is dead, so the reload brings the boss back.
                state.player.kill()
                keyboard.release_all()
                network.acknowledge_frame()
                continue

            if state.is_valid and not wait_for_focus(keyboard):
                self.controller.cancel_hold()
                keyboard.send(Input())  # no decision while unfocused
            elif state.is_valid and self.controller.continue_hold(state):
                keyboard.send(self.controller._input)  # same decision, its frames keep counting
            elif state.is_valid:
                if self.controller._pending is not None:
                    reward = self.rewarder.calculate_reward(state, frames)
                    self.controller.record(reward, frames)
                    self.ep["return"] += reward
                    self.ep["frames"] += frames
                # A long fight still learns; the game stays frozen during the update.
                if not self.args.play and len(self.controller.buffer) >= 2 * self.args.rollout:
                    self.learn(self.controller.bootstrap_value(state))
                keyboard.send(self.controller.getInput(state))
                self.ep["decisions"] += 1
                self.progress["decisions"] += 1
                frames = 0
            else:
                self.controller.cancel_hold()
                keyboard.send(Input())
            network.acknowledge_frame()


ACTION_TESTS = (
    ("walk forward", [Input(W=True)] * 30),
    ("roll (SPACE tap)", [Input(SPACE=True)] * 2),
    ("roll back (S+SPACE tap)", [Input(S=True, SPACE=True)] * 2 + [Input(S=True)]),
    ("attack", [Input(LEFT_CLICK=True)] * 2),
    ("lock on", [Input(Q=True)] * 2),
)


def action_test(network, state, keyboard):
    print("Pressing test inputs. Watch the game and compare the reported animations.")
    for name, inputs in ACTION_TESTS:
        network.wait_for_frame(); state.refresh()
        start = (state.player._animation, state.player._stamina, state.player._position)
        seen = []
        for i in range(len(inputs) + 60):
            while not wait_for_focus(keyboard):
                network.acknowledge_frame(); network.wait_for_frame()
            keyboard.send(inputs[i] if i < len(inputs) else Input())
            network.acknowledge_frame(); network.wait_for_frame(); state.refresh()
            if state.player._animation not in seen:
                seen.append(state.player._animation)
        moved = [round(b - a, 2) for a, b in zip(start[2], state.player._position)]
        print(f"{name:24s} animations {start[0]} -> {seen}, stamina {start[1]} -> "
              f"{state.player._stamina}, moved {moved}", flush=True)
    keyboard.release_all()
    network.acknowledge_frame()


def main():
    args = parse_args()
    checkpoints = Checkpoints(args.run)
    saved = None if args.fresh else checkpoints.load(args.checkpoint)
    if args.play and saved is None:
        raise SystemExit(f"No checkpoint at {checkpoints.latest}; train first.")

    pid, module_base = proc_utils.find_game()
    memory = mem_utils.ProcessMemory(pid)
    keyboard = VirtualKeyboard(pid)
    network = None
    try:
        network = Network(speed=1 if args.play and not args.eval else args.speed)
        state = State(memory, module_base)
        if args.action_test:
            action_test(network, state, keyboard)
            return
        encoder = ObservationEncoder(len(ACTIONS), state.boss.arena,
                                     AnimationVocabulary(saved["vocab"]) if saved else None)
        agent = PPO(encoder.size, len(ACTIONS), config_from(saved["config"]) if saved else PPOConfig())
        maxes = saved["maxes"] if saved else {"player_hp": 1, "player_stamina": 1, "boss_hp": 1}
        progress = {"episodes": 0, "decisions": 0, "updates": 0}
        if saved:
            added = agent.load_state_dict(saved)
            progress.update(saved["progress"])
            print(f"Resumed from {saved['path']} ({progress['updates']} updates, "
                  f"{progress['episodes']} episodes)", flush=True)
        controller = AgentController(agent, encoder, maxes, learning=not args.play,
                                     deterministic=args.deterministic)
        if args.viz:
            controller.viz = Visualizer(agent.model, ACTION_NAMES)
        trainer = Trainer(args, network, state, keyboard, controller, agent, checkpoints, progress)
        trainer.equipment = Equipment(memory, module_base)
        trainer.repair_equipment()  # also finds the weapon params once, before the game is held
        try:
            trainer.run()
        except KeyboardInterrupt:
            print("\nStopping.")
        finally:
            trainer.save()
            if not args.play:
                print(f"Checkpoint saved to {checkpoints.latest}")
    finally:
        keyboard.release_all()
        if network is not None:
            network.close()
        memory.close()


if __name__ == "__main__":
    main()
