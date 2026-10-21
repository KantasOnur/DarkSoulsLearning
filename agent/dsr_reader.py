import json
import os
import time

from Boss import Boss
from Player import Player
from utils import mem_offsets, proc_utils, mem_utils
from client import Network

def main():
    pid, module_base = proc_utils.find_game()
    memory = mem_utils.ProcessMemory(pid)
    network = Network()

    try:
        player = Player(memory, module_base)
        boss = Boss(memory, module_base, mem_offsets.ASYLUM_DEMON)
        while network.wait_for_frame():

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
                    "animation_frame": boss._anim_frame
                }
            }
            time.sleep(1/30)
            os.system("cls" if os.name == "nt" else "clear")
            print(json.dumps(output, indent=2), flush=True)
            network.acknowledge_frame()
    except KeyboardInterrupt:
        print()
    finally:
        network.close()
        memory.close()

if __name__ == "__main__":
    main()
