import socketserver


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        ip, port = self.client_address
        print(f"Подключение от {ip}:{port}", flush=True)
        while self.request.recv(1024):
            pass


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


with Server(("192.168.38.4", 38038), Handler) as server:
    print("Ожидаю соединения на 192.168.38.4:38038", flush=True)
    server.serve_forever()
