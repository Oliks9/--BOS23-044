import mmap
import os
import secrets
import socket
import sys

PAGES = 64   # kind=proc: 64 marked 4 KiB pages = 256 KiB, one marker per page
TOKENS = 8   # kind=net: 8 connections, one marker per connection
SINK = (os.environ.get("SINK_HOST", "192.168.38.4"),
        int(os.environ.get("SINK_PORT", "38038")))


def marker(kind: str, index: int, part: int, tag: bytes) -> bytes:
    return b"L38" + tag + kind.encode() + b"%03d:%02d:%s" % (
        index, part, secrets.token_hex(6).encode())


def make_proc(index: int, tag: bytes) -> None:
    buf = mmap.mmap(-1, PAGES * mmap.PAGESIZE,
                    flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS)
    for part in range(PAGES):
        text = marker("PROC", index, part, tag)
        offset = part * mmap.PAGESIZE
        buf[offset:offset + len(text)] = text
    os._exit(0)


def make_net(index: int, tag: bytes) -> None:
    for part in range(TOKENS):
        sock = socket.create_connection(SINK, timeout=5)
        try:
            sock.sendall(marker("NET", index, part, tag) + b"\n")
        finally:
            sock.close()
    os._exit(0)


def main() -> None:
    if len(sys.argv) not in (3, 4):
        sys.exit("usage: artifact.py proc|net INDEX [TAG]")
    kind, index = sys.argv[1], int(sys.argv[2])
    tag = sys.argv[3].encode() if len(sys.argv) == 4 else b""
    if kind == "proc":
        make_proc(index, tag)
    elif kind == "net":
        make_net(index, tag)
    else:
        sys.exit("unknown kind: %s" % kind)


if __name__ == "__main__":
    main()
