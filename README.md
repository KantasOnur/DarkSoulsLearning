# Xolotl

An AI that learned to beat the Asylum Demon in Dark Souls Remastered!


![Xolotl landing the last hits on the Asylum Demon, with its network running live next to the game](footage/fight.webp)

*The end of a winning fight. On the right is what its network is doing at that moment, and the points it's getting.*

It has around 70% win rate, fails to dodge heavy attacks most of the time, and misses hits quite often at times.

## Training footage

I livestreamed most of the training to document it. You can watch it here:

1. [Training an agent to beat asylum demon](https://www.youtube.com/watch?v=n0CU6LreTBw)
2. [More training](https://www.youtube.com/watch?v=-W-AVBRSWFI)
3. [and more training](https://www.youtube.com/watch?v=N9HDWF5rJHE)

## How it works

There are two halves: a C++ DLL that lives inside the game, and a Python agent that lives outside of it. They talk over a local socket, one byte at a time.

```
        game (C++ hook)                          agent (Python)
 ┌───────────────────────────┐          ┌─────────────────────────────┐
 │ finishes a frame          │          │                             │
 │ "safe to read" ───────────┼─────────►│ read the game's memory      │
 │                           │          │ valid state? pick an action │
 │ (paused, waiting)         │          │ press the keys              │
 │ shows it, starts the next │◄─────────┼─ "go ahead"                 │
 └───────────────────────────┘          └─────────────────────────────┘
```

### The hook

The DLL is a proxy `dxgi.dll`. The game loads it thinking it's the real one, and it hijacks `Present`, the function that puts a finished frame on the screen. Every frame, it pauses the game, tells the agent the state is safe to read, and doesn't let go until the agent answers.

This is what makes everything else possible. The agent never reads half-updated memory, and it never misses a frame because it was too slow. The game just waits for it.

The hook does two other things:

- **Speeds up the game.** Training in real time takes forever, so it scales the clock the game reads. Training runs at 3x, and every frame is still 1/60 s of game time, so nothing changes from the agent's point of view.
- **Detects loading screens**, so the agent doesn't try to fight one.

### Valid and invalid states

At 60 fps the agent could make 60 decisions a second. That's a lot, especially since most of them do nothing: the game ignores your input in the middle of an attack, a roll or getting hit.

So I manually timed how long these animations last, and the agent only gets to decide when its input can actually change something:

| Animation | Accepts input again after |
|---|---|
| Attack | 42 frames |
| Roll | 46 frames |
| Backstep | 38 frames |
| Getting hit | 41 to 223 frames, depending on the hit |

Everything in between is an invalid state and never gets fed to the agent.

Movement is also held for a few frames per decision (4 normally, 12 for strafing, 2 while the boss is attacking), otherwise it just jitters in place. If the boss starts a new animation, the hold ends and the agent decides again right away.

### What it sees

58 numbers:

- health and stamina, and the boss's health
- where the player is, where the boss is relative to them, and which way both are facing
- how fast the boss is moving and turning
- what animation the player is in, and how far into it both of them are
- the last action it took
- the boss's current animation, as 16 numbers the network learns by itself

It doesn't look at the screen at all, everything is read straight from memory.

### What it can do

11 actions: do nothing, move (W/A/S/D), dodge (a roll in any of those directions, or a backstep), and attack. It can't sprint, block or heal. Lock-on is handled for it at the start of the fight.

### How it learns

It's PPO, written from scratch in PyTorch (`agent/ppo.py`), with two small networks of 2 x 256 each. One picks the action, the other estimates how well the fight is going.

The only unusual part is that decisions don't all last the same amount of time. One can be a single frame and the next a whole 42 frame swing, so rewards are discounted per frame instead of per decision.

It learns between fights, while the player is dead.

### Rewards

| What happened | Points |
|---|---|
| Damaging the boss | up to +20 for the whole health bar (about +1.5 a hit with my sword) |
| Taking damage | up to -13 for the whole health bar |
| Winning | +10 |
| Dying | -5 |
| Avoiding a boss attack and hitting back | +0.76 |
| Getting hit in the middle of your own swing | -1.53 |
| Staying unhurt while fighting | +0.2 per second |
| Not hurting the boss for 7 seconds | -0.1 every half second after that |

This was the most painful part of the whole project. The agent will find every way to misread what you want:

- When getting hit was too cheap, it just traded hits with the boss, because that paid off.
- When missing an attack cost points, it only swung when it was sure, and went 337 fights without a win.
- When dodging paid too much, it stopped attacking.

The comments in `agent/Rewarder.py` have the full story.

### The training loop

Every fight starts the same way, with nobody touching the keyboard:

1. Kill the player so they respawn.
2. Teleport them to the fog gate, walk through it and lock on.
3. Fight until somebody dies.
4. Learn from it if there's enough data, then repeat.

If the agent wins, the boss gets revived for the next round. Weapons are also repaired before every fight, because swinging the same sword thousands of times breaks it.

## Running it

You need:

- Windows and Dark Souls Remastered on Steam
- Visual Studio 2022 C++ build tools and CMake 3.21+
- 64-bit Python (I used 3.12) with `numpy` and `torch`

> **Before you start:** this writes to the game's memory and kills your character over and over. Back up your save, use a character you don't care about, and stay offline.

**1. Build the hook.** Close the game first. This also copies the DLL into the game folder and launches the game through Steam.

```powershell
cmake --preset vs2022-x64
cmake --build --preset release
```

If your game isn't in the default Steam folder, configure with this instead:

```powershell
cmake --preset vs2022-x64 -DDSR_LOCATION="D:/SteamLibrary/steamapps/common/DARK SOULS REMASTERED"
```

**2. Load a save** where your last bonfire is in the Undead Asylum. The agent uses the default keyboard controls: WASD, Space to roll, left click to attack, Q to lock on and E to interact.

**3. Train it**, then click on the game window. Keys only reach the focused window, so the game slows to a crawl until you do.

```powershell
pip install numpy torch
python agent/train.py
```

Stop with Ctrl+C. It saves when it exits and picks up where it left off next time. Checkpoints go to `out/rl/`, and I haven't included mine, so you'll be starting from zero.

| Command | What it does |
|---|---|
| `python agent/train.py` | train, continuing from the last checkpoint |
| `python agent/train.py --play` | watch it fight at normal speed, without learning |
| `python agent/train.py --eval 20` | run 20 fights and print the win rate |
| `python agent/train.py --checkpoint best` | load the best checkpoint instead of the latest |
| `python agent/train.py --fresh` | ignore the checkpoints and start over |
| `python agent/train.py --viz` | open a window with the network and its points, live |

To get your normal game back, delete `dxgi.dll` from the game folder.

## Where things are

| | |
|---|---|
| `dxgiHook/src/` | the hook: pausing frames, the game clock, loading screens |
| `agent/train.py` | the training loop |
| `agent/ppo.py` | the network and PPO |
| `agent/Rewarder.py` | the rewards |
| `agent/Observation.py` | turns the game state into numbers |
| `agent/Player.py`, `agent/Boss.py` | reading the player and the boss, and the valid/invalid timings |
| `agent/AgentController.py` | turns decisions into held keys |
| `agent/Visualizer.py` | the live network window |
| `agent/*_probe.py` | the tools I used to time the animations |

## Known issues

- It only knows the Asylum Demon.
- Memory addresses are hardcoded, so a game update can break everything.
- A few of the hurt animations aren't timed yet, so it sometimes gets asked to decide when it can't really do anything.

I'm not planning on optimizing it any further. Feel free to mess around with it! 