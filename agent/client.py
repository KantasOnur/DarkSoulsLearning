import socket

HOST = "127.0.0.1"
PORT = 8080

def main():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.connect((HOST, PORT))
        print(f"Connected to DSR at {HOST}:{PORT}")
        while True:
            data = s.recv(1024)
            if not data:
                break
            print(data.decode("utf-8", errors="replace"))
            s.sendall(b"done")

if __name__ == "__main__":
    main()
