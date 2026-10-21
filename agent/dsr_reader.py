import json
import os

from Boss import Boss
from Player import Player
from utils import mem_offsets, proc_utils, mem_utils


def main():
    pid, module_base = proc_utils.find_game()
    memory = mem_utils.ProcessMemory(pid)
    try:
        player = Player(memory, module_base)
        boss = Boss(memory, module_base, mem_offsets.ASYLUM_DEMON)
        while True:
            player.refresh()
            boss.refresh()
            output = {
                "player": {
                    "position": player._position,
                    "rotation": player._rotation,
                    "health": player._health,
                    "stamina": player._stamina,
                    "animation": player._animation,
                },
                "asylum_demon": {
                    "health": boss._health,
                    "stamina": boss._stamina,
                    "position": boss._position,
                    "rotation": boss._rotation,
                    "animation": boss._animation,
                    "defeated": boss._defeated,
                }
            }
            os.system("cls" if os.name == "nt" else "clear")
            print(json.dumps(output, indent=2), flush=True)
    except KeyboardInterrupt:
        print()
    finally:
        memory.close()

if __name__ == "__main__":
    main()
