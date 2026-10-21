from utils import proc_utils, mem_utils
from client import Network
from state import State

def main():
    pid, module_base = proc_utils.find_game()
    memory = mem_utils.ProcessMemory(pid)
    network = Network()

    state = State(memory, module_base)

    try:
        while network.wait_for_frame():
            state.refresh()
            state.print()
            network.acknowledge_frame()
    except KeyboardInterrupt:
        print()
    finally:
        network.close()
        memory.close()

if __name__ == "__main__":
    main()
