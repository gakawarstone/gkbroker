"""Compares gkbroker servers: throughput, latency, CPU, memory and startup.

    python bench/run.py --out results.json blood=./gkbroker 'python=sh -c "exec uvicorn ..."'

Every command gets its port in $PORT. Each server is pinned to one CPU and the load generator
to others. Rounds are interleaved and nothing else runs beside a measurement; the table shows
medians. Linux only (needs /proc, taskset and Go).
"""

import argparse
import json
import os
import shlex
import socket
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TICKS = os.sysconf("SC_CLK_TCK")


def start(command, cpu):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    began = time.perf_counter()
    process = subprocess.Popen(
        ["taskset", "-c", cpu, *shlex.split(command)],
        env={**os.environ, "PORT": str(port)},
        stderr=subprocess.DEVNULL,
    )
    while True:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
                sock.sendall(b"GET /result/x HTTP/1.1\r\nHost: b\r\nConnection: close\r\n\r\n")
                assert sock.recv(64).startswith(b"HTTP/1.1 404")
            return process, port, (time.perf_counter() - began) * 1000
        except ConnectionRefusedError:
            assert process.poll() is None, f"{command} exited"
            time.sleep(0.0005)


def rss_mb(pid):
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmRSS"):
            return int(line.split()[1]) / 1024


def cpu_seconds(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / TICKS


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("servers", nargs="+", metavar="NAME=COMMAND")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--seconds", type=float, default=4)
    parser.add_argument("--conns", type=int, default=64)
    parser.add_argument("--fill", type=int, default=100_000)
    parser.add_argument("--server-cpu", default="2")
    parser.add_argument("--client-cpus", default="4-11")
    parser.add_argument("--out")
    args = parser.parse_args()
    servers = dict(item.split("=", 1) for item in args.servers)
    samples = {name: [] for name in servers}

    with tempfile.TemporaryDirectory() as tmp:
        load = f"{tmp}/load"
        subprocess.run(["go", "build", "-o", load, str(HERE / "load.go")], check=True)

        def client(port, *flags):
            command = ["taskset", "-c", args.client_cpus, load, "-addr", f"127.0.0.1:{port}", *flags]
            return subprocess.run(command, check=True, capture_output=True, text=True).stdout

        for _ in range(args.rounds):
            for name, command in servers.items():
                process, port, startup_ms = start(command, args.server_cpu)
                try:
                    sample = {"startup_ms": startup_ms, "idle_mb": rss_mb(process.pid)}
                    client(port, "-fill", str(args.fill))
                    sample["filled_mb"] = rss_mb(process.pid)
                finally:
                    process.terminate()
                    process.wait()
                process, port, _ = start(command, args.server_cpu)
                try:
                    before = cpu_seconds(process.pid)
                    flags = ["-conns", str(args.conns), "-dur", f"{args.seconds}s"]
                    sample.update(json.loads(client(port, *flags)))
                    used = cpu_seconds(process.pid) - before
                    sample["cpu_us_per_request"] = used * 1e6 / sample["requests"]
                    sample["cpu_percent"] = used * 100 / args.seconds
                finally:
                    process.terminate()
                    process.wait()
                samples[name].append(sample)

    keys = list(next(iter(samples.values()))[0])
    print("| metric | " + " | ".join(samples) + " |")
    print("|---" * (len(samples) + 1) + "|")
    for key in keys:
        cells = []
        for runs in samples.values():
            values = [run[key] for run in runs]
            cells.append(f"{statistics.median(values):,.3g} ({min(values):,.3g}..{max(values):,.3g})"
                         if statistics.median(values) < 100
                         else f"{statistics.median(values):,.0f} ({min(values):,.0f}..{max(values):,.0f})")
        print(f"| {key} | " + " | ".join(cells) + " |")
    if args.out:
        Path(args.out).write_text(json.dumps(samples, indent=2) + "\n")


if __name__ == "__main__":
    main()
