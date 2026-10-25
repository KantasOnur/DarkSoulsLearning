from utils import proc_utils, mem_utils
from client import Network
from state import State
from Controller import PlayerController
from Rewarder import Rewarder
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
    try:
        while network.wait_for_frame():
            os.system('cls' if os.name == 'nt' else 'clear')
            state.refresh()
            frame_reward = rewarder.calculate_reward(state)
            if state.is_valid:
                reward = frame_reward
                total_reward += reward
            state.print(reward, total_reward)
            # Withhold ACK while waiting in a valid state. Invalid states
            # acknowledge immediately so the animation can reach frame 44.
            if state.is_valid:
                inputs = controller.getInput(state)
                state.begin_action(inputs)
            network.acknowledge_frame()
    except KeyboardInterrupt:
        pass
    finally:
        network.close()
        memory.close()

if __name__ == "__main__":
    main()
