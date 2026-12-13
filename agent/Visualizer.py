"""A live window showing the policy network and the points it earns.

Runs in its own process so drawing never slows the game loop. The trainer
sends each decision's inputs (obs, anim, mask) and each reward; the window
redoes the policy's forward pass in numpy and colours every node by its value,
0 (or less) black to 1 (or more) white. Hidden layers show only their first and
last HIDDEN_SHOWN nodes, with a vertical ellipsis for the rest. Edges join the
nodes shown, brighter the bigger their |weight|, refreshed every WEIGHTS_EVERY
decisions so they follow training. Points count from 0 each episode.
"""

import multiprocessing as mp
import queue

import numpy as np

WEIGHTS_EVERY = 1000  # decisions between weight snapshots sent to the window
POPUP_MIN = 0.005      # smaller rewards still count, but get no +/- popup
HIDDEN_SHOWN = 8       # hidden nodes drawn at the top and at the bottom of each hidden layer


class Visualizer:
    def __init__(self, model, action_names):
        self.model = model
        self.queue = mp.Queue(maxsize=200)
        self.process = mp.Process(target=_window, args=(self.queue, list(action_names)), daemon=True)
        self.process.start()
        self.decisions = 0
        self._send_weights()

    def _put(self, item):
        try:
            self.queue.put_nowait(item)
        except queue.Full:
            pass  # the window is behind; drop it rather than stall the game

    def _send_weights(self):
        state = self.model.state_dict()
        keys = ("anim_embed.weight", "policy.0.weight", "policy.0.bias", "policy.2.weight",
                "policy.2.bias", "policy.4.weight", "policy.4.bias")
        self._put(("weights", {key: state[key].detach().cpu().numpy().copy() for key in keys}))

    def decision(self, obs, anim, mask):
        self.decisions += 1
        if self.decisions % WEIGHTS_EVERY == 0:
            self._send_weights()
        self._put(("decision", (np.asarray(obs, dtype=np.float32), int(anim), np.asarray(mask, dtype=bool))))

    def reward(self, value):
        self._put(("reward", float(value)))

    def new_episode(self):
        try:
            self.queue.put(("episode", None), timeout=0.5)  # unlike a frame, a reset must not be dropped
        except queue.Full:
            pass


def _forward(w, obs, anim, mask):
    """The policy head's activations per layer: input, hidden 1, hidden 2, action probabilities."""
    x = np.concatenate([obs, w["anim_embed.weight"][anim]])
    h1 = np.tanh(w["policy.0.weight"] @ x + w["policy.0.bias"])
    h2 = np.tanh(w["policy.2.weight"] @ h1 + w["policy.2.bias"])
    logits = w["policy.4.weight"] @ h2 + w["policy.4.bias"]
    logits = np.where(mask, logits, -1e9)
    probs = np.exp(logits - logits.max())
    return [x, h1, h2, probs / probs.sum()]


def _gray(value):
    level = int(255 * min(max(float(value), 0.0), 1.0))
    return f"#{level:02x}{level:02x}{level:02x}"


def _window(q, action_names):
    import tkinter as tk

    width, height = 900, 760
    top, bottom = 70, 20
    label_space = 140  # room for action names right of the output column
    root = tk.Tk()
    root.title("Policy network")
    canvas = tk.Canvas(root, width=width, height=height, bg="#3a3a3a", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    total_text = canvas.create_text(20, 30, anchor="w", fill="white", font=("Consolas", 20, "bold"),
                                    text="points: 0.00")

    st = {"weights": None, "sizes": None, "nodes": [], "positions": [], "shown": [],
          "total": 0.0, "popups": []}

    def layout(sizes):
        canvas.delete("node", "edge", "label")
        columns = len(sizes)
        usable_w = width - 80 - label_space
        st["positions"], st["nodes"], st["shown"] = [], [], []
        for c, n in enumerate(sizes):
            hidden = 0 < c < columns - 1 and n > 2 * HIDDEN_SHOWN
            shown = (list(range(HIDDEN_SHOWN)) + list(range(n - HIDDEN_SHOWN, n))) if hidden else list(range(n))
            x = 40 + usable_w * c / (columns - 1)
            step = (height - top - bottom) / (len(shown) + (2 if hidden else 0))  # 2 slots for the ellipsis
            size = max(min(step * 0.8, 14), 2.5)
            slots = [k + (2 if hidden and k >= HIDDEN_SHOWN else 0) for k in range(len(shown))]
            ys = [top + step * (slot + 0.5) for slot in slots]
            if hidden:
                canvas.create_text(x, top + step * (HIDDEN_SHOWN + 1), fill="#ddd", font=("Consolas", 22),
                                   text="⋮", tags="label")
            st["shown"].append(shown)
            st["positions"].append((x, ys))
            st["nodes"].append([canvas.create_rectangle(x - size / 2, y - size / 2, x + size / 2, y + size / 2,
                                                        fill="black", outline="#666" if size > 4 else "",
                                                        tags="node") for y in ys])
        x, ys = st["positions"][-1]
        for name, y in zip(action_names, ys):
            canvas.create_text(x + 14, y, anchor="w", fill="#ddd", font=("Consolas", 10), text=name, tags="label")

    def draw_edges(w):
        canvas.delete("edge")
        mats = [w["policy.0.weight"], w["policy.2.weight"], w["policy.4.weight"]]
        for layer, m in enumerate(mats):
            strength = np.abs(m[np.ix_(st["shown"][layer + 1], st["shown"][layer])])
            strength /= strength.max() or 1.0
            (x0, ys0), (x1, ys1) = st["positions"][layer], st["positions"][layer + 1]
            for out, y1 in enumerate(ys1):
                for inp, y0 in enumerate(ys0):
                    level = int(70 + 150 * strength[out, inp])
                    canvas.create_line(x0, y0, x1, y1, fill=f"#{level:02x}{level:02x}{level:02x}", tags="edge")
        canvas.tag_lower("edge")

    def tick():
        latest = None
        try:
            while True:
                kind, payload = q.get_nowait()
                if kind == "weights":
                    w = payload
                    sizes = [w["policy.0.weight"].shape[1], w["policy.0.weight"].shape[0],
                             w["policy.2.weight"].shape[0], w["policy.4.weight"].shape[0]]
                    if st["weights"] is None or st["sizes"] != sizes:
                        layout(sizes)
                        st["sizes"] = sizes
                    st["weights"] = w
                    draw_edges(w)
                elif kind == "decision":
                    latest = payload
                elif kind == "episode":
                    st["total"] = 0.0
                    for item, _ in st["popups"]:
                        canvas.delete(item)
                    st["popups"].clear()
                elif kind == "reward":
                    st["total"] += payload
                    if abs(payload) >= POPUP_MIN:
                        popup(payload)
        except queue.Empty:
            pass
        except (EOFError, OSError):
            root.destroy()  # the trainer exited
            return
        if latest is not None and st["weights"] is not None:
            for layer, values in enumerate(_forward(st["weights"], *latest)):
                for item, value in zip(st["nodes"][layer], values[st["shown"][layer]]):
                    canvas.itemconfigure(item, fill=_gray(value))
        canvas.itemconfigure(total_text, text=f"points: {st['total']:.2f}")
        fade()
        root.after(33, tick)

    def popup(value):
        color = "#7CFC7C" if value > 0 else "#FF7070"
        item = canvas.create_text(250, 30, anchor="w", fill=color, font=("Consolas", 16, "bold"),
                                  text=f"{value:+.2f}")
        for other in st["popups"]:
            canvas.move(other[0], 90, 0)  # older popups slide right
        st["popups"].append([item, 30])
        while len(st["popups"]) > 6:
            canvas.delete(st["popups"].pop(0)[0])

    def fade():
        for p in st["popups"][:]:
            p[1] -= 1
            if p[1] <= 0:
                canvas.delete(p[0])
                st["popups"].remove(p)

    root.after(33, tick)
    root.mainloop()
