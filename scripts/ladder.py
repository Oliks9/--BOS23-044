import argparse
import json
import mmap
import os
import random
import secrets
import shlex
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARTIFACT = HERE / "artifact.py"
SLAB_KEYS = ("task_struct", "sock_inode_cache", "kmalloc-1k", "anon_vma")
DEFAULT_AVML = "/home/user/lab38/avml"
DEFAULT_OUT = "/home/user/lab38/v2_runs"
SINK = (os.environ.get("SINK_HOST", "192.168.38.4"),
        int(os.environ.get("SINK_PORT", "38038")))

BLOCK = 64 * mmap.PAGESIZE      # 256 KiB per proc artifact
BLOCK_PARTS = BLOCK // mmap.PAGESIZE
TOKENS = 8                      # TCP payloads per net artifact
HEX = b"0123456789abcdef"
KINDS = {b"PROC": b"PROC", b"NET": b"NET"}
TAG = b""            # 4 hex chars, set in main; makes every run distinguishable
ZEROS = b"\x00" * 32
SCRATCH = bytearray(32)


def set_marker(kind: bytes, index: int, part: int) -> int:
    """Fill SCRATCH with one marker and return its length.

    L38PROC007:03:<12 hex> is 26 bytes, L38NET007:03:<12 hex> is 25.
    """
    SCRATCH[0:3] = b"L38"
    SCRATCH[3:3 + len(TAG)] = TAG
    pos = 3 + len(TAG)
    prefix = KINDS[kind]
    SCRATCH[pos:pos + len(prefix)] = prefix
    pos += len(prefix)
    SCRATCH[pos] = 48 + index // 100
    SCRATCH[pos + 1] = 48 + (index // 10) % 10
    SCRATCH[pos + 2] = 48 + index % 10
    SCRATCH[pos + 3] = 58
    SCRATCH[pos + 4] = 48 + part // 10
    SCRATCH[pos + 5] = 48 + part % 10
    SCRATCH[pos + 6] = 58
    value = secrets.randbits(48)
    for position in range(12):
        SCRATCH[pos + 7 + position] = HEX[(value >> (44 - 4 * position)) & 0xF]
    return pos + 19


def put_marker(buf, offset: int, kind: bytes, index: int, part: int) -> None:
    """Write one marker into buf and wipe the scratch, so no heap copy stays."""
    length = set_marker(kind, index, part)
    buf[offset:offset + length] = memoryview(SCRATCH)[:length]
    SCRATCH[:] = ZEROS


def read_stat() -> dict:
    out = {}
    with open("/proc/stat") as fh:
        for line in fh:
            parts = line.split()
            if parts and parts[0] in ("processes", "procs_running", "procs_blocked"):
                out[parts[0]] = int(parts[1])
    return out


def read_meminfo() -> dict:
    keys = ("MemFree", "Cached", "Slab", "SReclaimable", "SUnreclaim")
    out = {}
    with open("/proc/meminfo") as fh:
        for line in fh:
            name, _, rest = line.partition(":")
            if name in keys:
                out[name] = rest.strip()
    return out


def read_slabinfo() -> dict:
    out = {}
    try:
        with open("/proc/slabinfo") as fh:
            for line in fh:
                parts = line.split()
                if parts and parts[0] in SLAB_KEYS:
                    out[parts[0]] = parts[1:4]
    except OSError:
        pass
    return out


def snapshot() -> dict:
    return {"stat": read_stat(), "mem": read_meminfo(), "slab": read_slabinfo()}


def churn_loop(per_minute: int, stop: threading.Event, counter: list) -> None:
    interval = 60.0 / per_minute
    while not stop.is_set():
        subprocess.run(["/bin/true"], check=False)
        counter[0] += 1
        stop.wait(interval)


def send_tokens(index: int) -> None:
    for part in range(TOKENS):
        length = set_marker(b"NET", index, part)
        sock = socket.create_connection(SINK, timeout=5)
        try:
            sock.sendall(memoryview(SCRATCH)[:length])
        finally:
            sock.close()
        SCRATCH[:] = ZEROS


def spawn_artifact(kind: str, index: int) -> dict:
    spawn = time.time()
    proc = subprocess.Popen([sys.executable, str(ARTIFACT), kind, str(index),
                             TAG.decode()])
    proc.wait()
    return {"kind": kind, "index": index, "pid": proc.pid, "spawn": spawn,
            "exit": time.time(), "rc": proc.returncode}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--span", type=float, default=300.0)
    ap.add_argument("--step", type=float, default=20.0)
    ap.add_argument("--kinds", default="proc,net")
    ap.add_argument("--mode", choices=("blocks", "exec"), default="blocks")
    ap.add_argument("--churn", type=int, default=0)
    ap.add_argument("--tag", default=None,
                    help="4 hex chars stamped into every marker; random by default")
    ap.add_argument("--no-shuffle", action="store_true",
                    help="free blocks in allocation order instead of random order")
    ap.add_argument("--avml", default=os.environ.get("AVML", DEFAULT_AVML))
    ap.add_argument("--out", default=os.environ.get("V2_OUT", DEFAULT_OUT))
    ap.add_argument("--remote", default=None,
                    help="user@host:/dir - stream the dump over SSH to the "
                         "analysis machine instead of writing it to the "
                         "target's own disk (page cache pollutes the dump)")
    args = ap.parse_args()

    if os.geteuid() != 0:
        sys.exit("run as root: AVML needs it")
    if not Path(args.avml).is_file():
        sys.exit("AVML not found: %s (use --avml)" % args.avml)

    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    for kind in kinds:
        if kind not in ("proc", "net"):
            sys.exit("unknown kind: %s" % kind)

    global TAG
    tag = args.tag or secrets.token_hex(2)
    TAG = tag.encode()
    run = Path(args.out) / ("run_" + time.strftime("%Y%m%d-%H%M%S"))
    run.mkdir(parents=True)
    meta = {
        "run": run.name, "tag": tag, "span": args.span, "step": args.step,
        "kinds": kinds, "mode": args.mode, "churn_per_min": args.churn,
        "churn_forks": 0, "artifacts": [], "start": None,
        "capture_start": None, "capture_end": None, "avml_rc": None,
        "dump_bytes": None, "before": None, "after": None,
        "uname": os.uname().release,
    }

    blocks = []
    if args.mode == "blocks" and "proc" in kinds:
        count = int(args.span // args.step) + 1
        for index in range(count):
            buf = mmap.mmap(-1, BLOCK,
                            flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS)
            for part in range(BLOCK_PARTS):
                put_marker(buf, part * mmap.PAGESIZE, b"PROC", index, part)
            blocks.append(buf)
        print("blocks ready: %d x %d KiB" % (len(blocks), BLOCK // 1024),
              flush=True)

    stop = threading.Event()
    forked = [0]
    if args.churn:
        threading.Thread(target=churn_loop, args=(args.churn, stop, forked),
                         daemon=True).start()

    meta["before"] = snapshot()
    t0 = time.monotonic()
    meta["start"] = time.time()
    print("run dir: %s" % run, flush=True)

    count = int(args.span // args.step) + 1
    order = list(range(count))
    if not args.no_shuffle:
        random.shuffle(order)
        meta["free_order"] = order
    for step_index in range(count):
        wait = (t0 + step_index * args.step) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        if args.mode == "exec":
            for kind in kinds:
                meta["artifacts"].append(spawn_artifact(kind, index))
        else:
            stamp = time.time()
            block_index = order[step_index]
            if blocks:
                blocks[block_index].close()
                meta["artifacts"].append({
                    "kind": "proc", "index": block_index, "pid": os.getpid(),
                    "spawn": stamp, "exit": time.time(), "rc": 0})
            if "net" in kinds:
                rc = 0
                try:
                    send_tokens(step_index)
                except OSError as exc:
                    rc = 1
                    print("net %02d failed: %s" % (step_index, exc), flush=True)
                meta["artifacts"].append({
                    "kind": "net", "index": step_index, "pid": os.getpid(),
                    "spawn": stamp, "exit": time.time(), "rc": rc})
        print("[%6.1fs] artifact %02d: %s" % (time.monotonic() - t0,
                                              step_index, ", ".join(kinds)),
              flush=True)

    wait = (t0 + args.span) - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    stop.set()
    meta["churn_forks"] = forked[0]
    meta["after"] = snapshot()

    dump = run / "ram.lime"
    meta["capture_start"] = time.time()
    if args.remote:
        userhost, _, remote_root = args.remote.partition(":")
        remote_dir = "%s/%s" % (remote_root.rstrip("/"), run.name)
        subprocess.run(["ssh", userhost, "mkdir", "-p", remote_dir],
                       check=True)
        remote_dump = remote_dir + "/ram.lime"
        command = "set -o pipefail; %s /dev/stdout | ssh %s %s" % (
            shlex.quote(args.avml), userhost,
            shlex.quote("cat > " + remote_dump))
        print("AVML -> %s:%s" % (userhost, remote_dump), flush=True)
        meta["avml_rc"] = subprocess.run(command, shell=True,
                                         executable="/bin/bash").returncode
        meta["capture_end"] = time.time()
        size = subprocess.run(["ssh", userhost, "stat", "-c", "%s",
                               remote_dump], stdout=subprocess.PIPE,
                              text=True)
        meta["dump_bytes"] = int(size.stdout.strip() or 0)
        meta["remote_dump"] = "%s:%s" % (userhost, remote_dump)
    else:
        print("AVML -> %s" % dump, flush=True)
        meta["avml_rc"] = subprocess.run([args.avml, str(dump)]).returncode
        meta["capture_end"] = time.time()
        meta["dump_bytes"] = dump.stat().st_size if dump.exists() else 0

    (run / "meta.json").write_text(json.dumps(meta, indent=1,
                                              ensure_ascii=False))
    os.chmod(run, 0o755)
    for item in run.iterdir():
        os.chmod(item, 0o644)
    print("done: %s (%.1f s dump, %d bytes)" % (
        run, meta["capture_end"] - meta["capture_start"],
        meta["dump_bytes"] or 0), flush=True)


if __name__ == "__main__":
    main()
