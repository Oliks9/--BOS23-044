import argparse
import csv
import os
import socket
import subprocess
import threading
import time
from contextlib import ExitStack
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("delay", type=int, choices=[0, 1, 5, 15])
delay = parser.parse_args().delay

if os.geteuid() != 0:
    parser.exit(1, "Для захвата памяти запусти сценарий через root.\n")

os.umask(0o077)
lab = Path(__file__).resolve().parent
run = lab / f"run_{delay}min_{time.time_ns()}"
run.mkdir()
print(f"Каталог замера: {run}", flush=True)

with ExitStack() as stack:
    sockets = []
    with (run / "control.csv").open("w", newline="") as log:
        writer = csv.writer(log)
        writer.writerow(["type", "name", "pid", "src_ip", "src_port",
                         "dst_ip", "dst_port"])

        for number in range(1, 6):
            sock = stack.enter_context(
                socket.create_connection(("192.168.38.4", 38038), timeout=5)
            )
            sockets.append(sock)
            writer.writerow(["tcp", f"conn{number}", "",
                             *sock.getsockname(), *sock.getpeername()])

        for number in range(1, 6):
            name = f"lab38p{number}"
            program = run / name
            program.symlink_to("/bin/true")
            process = subprocess.Popen([str(program)])
            if process.wait() != 0:
                raise RuntimeError(f"Ошибка тестового процесса {name}")
            writer.writerow(["process", name, process.pid, "", "", "", ""])

    # В этот момент все пять соединений открыты, а все пять процессов завершены.
    start = time.monotonic()

    def close_connections():
        for sock in sockets:
            sock.close()

    timer = threading.Timer(120, close_connections)
    timer.daemon = True
    timer.start()
    try:
        time.sleep(max(0, start + delay * 60 - time.monotonic()))
        elapsed = time.monotonic() - start
        print(f"Запуск AVML через {elapsed:.3f} с", flush=True)
        (run / "timing.txt").write_text(
            f"requested_delay_min={delay}\nactual_delay_sec={elapsed:.3f}\n"
            "planned_tcp_lifetime_sec=120\n"
        )
        subprocess.run([str(lab / "avml"), str(run / "ram.lime")], check=True)
        print(f"Дамп записан: {run / 'ram.lime'}", flush=True)
        timer.join()
    finally:
        timer.cancel()
