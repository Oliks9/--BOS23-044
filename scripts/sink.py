import socket
import threading

HOST = "192.168.38.4"
PORT = 38038

server = socket.socket()
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind((HOST, PORT))
server.listen(128)
print("listening on %s:%d" % (HOST, PORT), flush=True)

lock = threading.Lock()
accepted = 0


def handle(conn: socket.socket) -> None:
    buf = bytearray(65536)
    try:
        while conn.recv_into(buf):
            pass
    except OSError:
        pass
    finally:
        conn.close()


while True:
    conn, addr = server.accept()
    with lock:
        accepted += 1
        number = accepted
    print("%d connection from %s:%d" % (number, addr[0], addr[1]), flush=True)
    threading.Thread(target=handle, args=(conn,), daemon=True).start()
