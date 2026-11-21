"""Per-frame actions: each valid frame the agent picks which keys are held.

Movement keys are held a few frames per decision (AgentController). A SPACE
action is a whole roll: SPACE for one frame, then released on the next, so the
agent rolls (in the held direction) in one decision and never sprints. Lock-on is not an action: EnterFogGate locks onto the
boss when the fight starts, so the agent never toggles it.
"""

from Controller import Input

ACTIONS = (
    ("none", Input()),
    ("W", Input(W=True)),
    ("S", Input(S=True)),
    ("A", Input(A=True)),
    ("D", Input(D=True)),
    ("SPACE", Input(SPACE=True)),
    ("W+SPACE", Input(W=True, SPACE=True)),
    ("S+SPACE", Input(S=True, SPACE=True)),
    ("A+SPACE", Input(A=True, SPACE=True)),
    ("D+SPACE", Input(D=True, SPACE=True)),
    ("LEFT_CLICK", Input(LEFT_CLICK=True)),
)
ACTION_NAMES = tuple(name for name, _ in ACTIONS)
