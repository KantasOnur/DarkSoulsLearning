import socket

HOST = "127.0.0.1"
PORT = 8080

MAX_SPEED = 63  # the speed shares the ACK byte: bits 0-1 ACK, bits 2-7 speed


class Network:
    def __init__(self, speed=1):
        """speed: how many times faster than real time the game runs (1-63).

        Each frame is still 1/60 s of game time; the hook only shortens the
        game's wait between frames, so frame counts mean the same at any speed.
        """
        if not 1 <= speed <= MAX_SPEED:
            raise ValueError(f"speed must be 1-{MAX_SPEED}")
        self.speed = speed
        self.is_loading = None
        self._load_check_requested = False
        self.client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.client_socket.connect((HOST, PORT))
        print(f"Connected to DSR at {HOST}:{PORT}")

    def wait_for_frame(self):
        signal = self.client_socket.recv(1)
        # 1 = gameplay (also legacy hook), 2 = loading/black transition,
        # 3 = capture unavailable. Unknown is never reported as gameplay.
        self.is_loading = {b"\x01": False, b"\x02": True}.get(signal)
        return bool(signal)

    def acknowledge_frame(self):
        # One response per frame: 2 both acknowledges and requests loading checks.
        ack = 2 if self._load_check_requested else 1
        self.client_socket.sendall(bytes([ack | self.speed << 2]))
        self._load_check_requested = False

    def initiate_load_check(self):
        # Queue the request until ACK, otherwise a second byte releases the next frame.
        self._load_check_requested = True

    def close(self):
        self.client_socket.close()
