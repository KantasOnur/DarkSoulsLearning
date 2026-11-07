from utils import proc_utils, mem_utils
from client import Network
from state import State
from Controller import PlayerController
from Rewarder import Rewarder
from Event import TeleportArena

import os
def main():
    pid, module_base = proc_utils.find_game()
    memory = mem_utils.ProcessMemory(pid)
    network = Network()

    state = State(memory, module_base)
    controller = PlayerController()

    rewarder = Rewarder()
    reward = 0
    total_reward = 0
    events = []
    next_display = 0.0
    try:
        while network.wait_for_frame():
            os.system('cls' if os.name == 'nt' else 'clear')
            state.refresh()
            if state.player._health is None or state.player._health == 0: 
                network.initiate_load_check()
                network.acknowledge_frame()
                if not events:
                    events.append(TeleportArena(state))
                continue

            if network.is_loading is True or state.player.address is None:
                print("loading", flush=True)
                network.acknowledge_frame()
                continue
            if network.is_loading is None:
                print("frame capture unavailable", flush=True)
                network.acknowledge_frame()
                continue

            while events:
                events.pop().handle()

            state.print(0, 0)
            # Withhold ACK while waiting in a valid state. Invalid states
            # acknowledge immediately so the animation can reach frame 44.
            if state.is_valid:
                inputs = controller.getInput(state)
            network.acknowledge_frame()
    except KeyboardInterrupt:
        pass
    finally:
        network.close()
        memory.close()

if __name__ == "__main__":
    main()
