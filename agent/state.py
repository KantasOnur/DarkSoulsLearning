import json

from Boss import Boss
from Player import Player
from utils import mem_offsets

class State:
    def __init__(self, memory, module_base):
        self._display_started = False
        self.player = Player(memory, module_base)
        self.boss = Boss(memory, module_base, mem_offsets.ASYLUM_DEMON)

    def __str__(self):
        output = {
                "player": {
                    "position": self.player._position,
                    "rotation": self.player._rotation,
                    "health": self.player._health,
                    "stamina": self.player._stamina,
                    "animation": self.player._animation,
                },
                "asylum_demon": {
                    "health": self.boss._health,
                    "stamina": self.boss._stamina,
                    "position": self.boss._position,
                    "rotation": self.boss._rotation,
                    "animation": self.boss._animation,
                    "defeated": self.boss._defeated,
                    "animation_frame": self.boss._anim_frame
                }
            }
        return json.dumps(output, indent=2)

    def print(self):
        output = "\n".join("\033[2K" + line for line in str(self).splitlines())
        # Clear once, then erase and rewrite individual lines on later frames.
        prefix = "\033[H" if self._display_started else "\033[2J\033[H"
        print(f"{prefix}{output}\033[J", end="", flush=True)
        self._display_started = True

    def refresh(self):
        self.player.refresh()
        self.boss.refresh()
