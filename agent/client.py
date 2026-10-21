import socket

HOST = "127.0.0.1"
PORT = 8080

class Network:
    def __init__(self):
        self.client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.client_socket.connect((HOST, PORT))
        print(f"Connected to DSR at {HOST}:{PORT}")

    def wait_for_frame(self):
        return bool(self.client_socket.recv(1))

    def acknowledge_frame(self):
        self.client_socket.sendall(b"\x01")

    def close(self):
        self.client_socket.close()
