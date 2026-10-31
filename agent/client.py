import socket

HOST = "127.0.0.1"
PORT = 8080

class Network:
    def __init__(self):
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
        signal = b"\x02" if self._load_check_requested else b"\x01"
        self.client_socket.sendall(signal)
        self._load_check_requested = False

    def initiate_load_check(self):
        # Queue the request until ACK, otherwise a second byte releases the next frame.
        self._load_check_requested = True

    def close(self):
        self.client_socket.close()
