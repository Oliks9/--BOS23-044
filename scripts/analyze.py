import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

PATTERN = r"L38(PROC|NET)[0-9]{3}:[0-9]{2}:[0-9a-f]{12}"
MARK = re.compile(rb"L38(PROC|NET)(\d{3}):(\d{2}):[0-9a-f]{12}")
TAG_PATTERN = r"L38[0-9a-f]{4}(PROC|NET)[0-9]{3}:[0-9]{2}:[0-9a-f]{12}"
TAG_MARK = re.compile(rb"L38([0-9a-f]{4})(PROC|NET)(\d{3}):(\d{2}):[0-9a-f]{12}")
TOTAL = {"PROC": 64, "NET": 8}
BINS = ((0, 30), (30, 60), (60, 120), (120, 180), (180, 300),
        (300, 600), (600, 1200), (1200, 10 ** 9))


def parse_line(payload: bytes, tag):
    """payload is either b'<offset>:<marker>' or b'<marker>'."""
    if b":" in payload[:12]:
        payload = payload.partition(b":")[2]
    if tag:
        match = TAG_MARK.match(payload)
        if match and match.group(1).decode() == tag:
            return (match.group(2).decode(), int(match.group(3)),
                    int(match.group(4)))
        return None
    match = MARK.match(payload)
    if match:
        return (match.group(1).decode(), int(match.group(2)),
                int(match.group(3)))
    return None


def scan_dump(path: Path, tag=None) -> set:
    found = set()
    pattern = TAG_PATTERN if tag else PATTERN
    proc = subprocess.run(["grep", "-aobE", pattern, str(path)],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    for line in proc.stdout.splitlines():
        item = parse_line(line, tag)
        if item:
            found.add(item)
    return found


def read_markers(path: Path, tag=None) -> set:
    found = set()
    for line in path.read_text(errors="replace").splitlines():
        item = parse_line(line.encode(), tag)
        if item:
            found.add(item)
    return found


def psscan_pids(vol: str, symbols: str, dump: Path) -> set:
    out = subprocess.run([vol, "-s", symbols, "-f", str(dump),
                          "linux.psscan"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         text=True, errors="replace")
    pids = set()
    for line in out.stdout.splitlines():
        match = re.match(r"\s*(0x[0-9a-fA-F]+)\s+(\d+)\s+", line)
        if match:
            pids.add(int(match.group(2)))
    return pids


def bucket(age: float):
    for low, high in BINS:
        if low <= age < high:
            return "%d-%ds" % (low, high) if high < 10 ** 9 else "%d+s" % low
    return "?"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--vol")
    ap.add_argument("--symbols")
    ap.add_argument("--csv", default="markers.csv")
    a = ap.parse_args()

    rows = []
    for name in a.runs:
        run = Path(name)
        meta = json.loads((run / "meta.json").read_text())
        tag = meta.get("tag")
        dump = run / "ram.lime"
        markers = run / "markers.txt"
        if dump.exists():
            found = scan_dump(dump, tag)
        elif markers.exists():
            found = read_markers(markers, tag)
        else:
            print("skip %s: no ram.lime and no markers.txt" % run,
                  file=sys.stderr)
            continue
        pids = None
        if a.vol and a.symbols and dump.exists():
            pids = psscan_pids(a.vol, a.symbols, dump)
        # AVML reads 2 GB over tens of seconds: the middle of the acquisition
        # window is a better age estimate than its start.
        begin = meta["capture_start"]
        end = meta.get("capture_end") or begin
        capture = (begin + end) / 2.0

        for art in meta["artifacts"]:
            kind = "PROC" if art["kind"] == "proc" else "NET"
            index = art["index"]
            parts = {p for (k, i, p) in found if k == kind and i == index}
            age = capture - art["exit"]
            rows.append({
                "run": meta["run"], "kind": kind, "index": index,
                "pid": art["pid"], "age_sec": round(age, 1),
                "parts_found": len(parts), "parts_total": TOTAL[kind],
                "share": round(len(parts) / TOTAL[kind], 3),
                "psscan": "-" if pids is None else int(art["pid"] in pids),
            })

    if not rows:
        sys.exit("nothing to analyze")

    rows.sort(key=lambda r: (r["kind"], r["age_sec"]))
    with open(a.csv, "w", encoding="utf-8") as fh:
        fields = ("run", "kind", "index", "pid", "age_sec", "parts_found",
                  "parts_total", "share", "psscan")
        fh.write(",".join(fields) + "\n")
        for row in rows:
            fh.write(",".join(str(row[f]) for f in fields) + "\n")

    print("%-10s %-5s %6s %5s %6s %7s %6s" % (
        "age,s", "kind", "found", "total", "share", "pid", "psscan"))
    for row in rows:
        print("%-10.1f %-5s %6d %5d %6.2f %7d %6s" % (
            row["age_sec"], row["kind"], row["parts_found"],
            row["parts_total"], row["share"], row["pid"], row["psscan"]))

    print("\nmean survival by age bin (n in brackets)")
    print("%-10s %-8s %-8s" % ("bin", "proc", "net"))
    for low, high in BINS:
        cells = []
        for kind in ("PROC", "NET"):
            values = [r["share"] for r in rows
                      if r["kind"] == kind and low <= r["age_sec"] < high]
            cells.append("%.2f (%d)" % (sum(values) / len(values),
                                        len(values)) if values else "-")
        print("%-10s %-8s %-8s" % (
            "%d-%ds" % (low, high) if high < 10 ** 9 else "%d+s" % low,
            cells[0], cells[1]))
    print("\nwrote %s" % a.csv)


if __name__ == "__main__":
    main()
