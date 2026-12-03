# -*- coding: utf-8 -*-
"""Bounded CPU, memory and network workload for Oracle Cloud VMs."""

import argparse
import base64
import os
import platform

REMOTE_TEMPLATE = """import os
import tempfile
import threading
import time
import urllib.request

try:
    import fcntl
except ImportError:
    fcntl = None

CPU_SECONDS = __CPU_SECONDS__
CPU_THREADS = __CPU_THREADS__
CPU_TARGET = __CPU_TARGET__
MEMORY_RATIO = __MEMORY_RATIO__
NETWORK_INTERVAL = __NETWORK_INTERVAL__
URLS = __URLS__

try:
    os.nice(19)
except Exception:
    pass

lock_path = os.path.join(tempfile.gettempdir(), "lh_oracle_keepalive.lock")
lock = open(lock_path, "w")
if fcntl is not None:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("already running")
        raise SystemExit(0)

deadline = time.time() + CPU_SECONDS
workers = CPU_THREADS if CPU_THREADS > 0 else (os.cpu_count() or 1)


def memory_kb():
    values = {}
    with open("/proc/meminfo") as handle:
        for line in handle:
            parts = line.split()
            if len(parts) >= 2:
                values[parts[0].rstrip(":")] = int(parts[1])
    return values.get("MemTotal", 0), values.get(
        "MemAvailable", values.get("MemFree", 0)
    )


def spin():
    counter = 0
    period = 1.0
    busy = period * CPU_TARGET
    while time.time() < deadline:
        start = time.time()
        while time.time() - start < busy:
            counter += 1
        time.sleep(max(0.0, period - (time.time() - start)))


print("workers:", workers, "cpu target:", CPU_TARGET, "seconds:", CPU_SECONDS)
threads = [threading.Thread(target=spin, daemon=True) for _ in range(workers)]
for thread in threads:
    thread.start()

buffer = None
reserve_bytes = 512 * 1024 * 1024
if MEMORY_RATIO > 0:
    try:
        total_kb, available_kb = memory_kb()
        if total_kb:
            reserve_kb = max(int(total_kb * 0.10), 512 * 1024)
            target_kb = int(total_kb * MEMORY_RATIO)
            organic_kb = max(0, total_kb - available_kb)
            size_kb = max(0, min(target_kb - organic_kb, available_kb - reserve_kb))
            if size_kb > 0:
                buffer = bytearray(size_kb * 1024)
                print("memory bytes:", size_kb * 1024)
    except Exception as exc:
        print("memory load skipped:", exc)

next_network = 0.0
while time.time() < deadline:
    if buffer is not None:
        try:
            _, available_kb = memory_kb()
            if available_kb * 1024 < reserve_bytes:
                buffer = None
                print("memory released: low available memory")
        except Exception:
            pass
    if URLS and time.time() >= next_network:
        for url in URLS:
            try:
                with urllib.request.urlopen(url, timeout=5) as response:
                    response.read(1024)
            except Exception:
                pass
        next_network = time.time() + NETWORK_INTERVAL
    time.sleep(1)

print("keepalive finished")
"""


def build_script(cpu_seconds, cpu_threads, cpu_target, memory_ratio, network_interval, urls):
    script = REMOTE_TEMPLATE
    replacements = {
        "__CPU_SECONDS__": str(cpu_seconds),
        "__CPU_THREADS__": str(cpu_threads),
        "__CPU_TARGET__": str(cpu_target),
        "__MEMORY_RATIO__": str(memory_ratio),
        "__NETWORK_INTERVAL__": str(network_interval),
        "__URLS__": repr(urls),
    }
    for key, value in replacements.items():
        script = script.replace(key, value)
    return script


def read_float(name, default):
    raw = os.environ.get(name, "").strip()
    return float(raw) if raw else default


def read_int(name, default):
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def read_config():
    config = {
        "cpu_seconds": read_int("ORACLE_CPU_SECONDS", 7200),
        "cpu_threads": read_int("ORACLE_CPU_THREADS", 0),
        "cpu_target": read_float("ORACLE_CPU_TARGET", 0.30),
        "memory_ratio": read_float("ORACLE_MEMORY_RATIO", 0.25),
        "network_interval": read_int("ORACLE_NETWORK_INTERVAL", 3600),
        "urls": [
            item.strip()
            for item in os.environ.get(
                "ORACLE_NETWORK_URLS", "https://www.oracle.com,https://www.google.com"
            ).split(",")
            if item.strip()
        ],
    }
    if config["cpu_seconds"] <= 0:
        raise SystemExit("[ERROR] ORACLE_CPU_SECONDS must be positive")
    if config["cpu_threads"] < 0:
        raise SystemExit("[ERROR] ORACLE_CPU_THREADS must be non-negative")
    if not 0 < config["cpu_target"] <= 1:
        raise SystemExit("[ERROR] ORACLE_CPU_TARGET must be in (0, 1]")
    if not 0 <= config["memory_ratio"] <= 1:
        raise SystemExit("[ERROR] ORACLE_MEMORY_RATIO must be between 0 and 1")
    if config["network_interval"] < 1:
        raise SystemExit("[ERROR] ORACLE_NETWORK_INTERVAL must be at least 1 second")
    return config


def show_status(config):
    print("[OK] Oracle keepalive settings")
    print("  CPU seconds:      ", config["cpu_seconds"])
    print("  CPU threads:      ", config["cpu_threads"], "(0 = all logical CPUs)")
    print("  CPU target:       ", config["cpu_target"])
    print("  Memory ratio:     ", config["memory_ratio"])
    print("  Network interval: ", config["network_interval"], "seconds")
    print("  Network URLs:     ", ",".join(config["urls"]) or "(disabled)")
    print("  Architecture:     ", platform.machine())
    print("  Logical CPUs:     ", os.cpu_count() or "(unknown)")
    if os.path.exists("/proc/meminfo"):
        try:
            values = {}
            with open("/proc/meminfo") as handle:
                for line in handle:
                    parts = line.split()
                    if len(parts) >= 2:
                        values[parts[0].rstrip(":")] = int(parts[1])
            total = values.get("MemTotal", 0)
            available = values.get("MemAvailable", values.get("MemFree", 0))
            print("  Memory total/available MB:", total // 1024, "/", available // 1024)
        except OSError as exc:
            print("  [WARN] cannot read /proc/meminfo:", exc)


def run_local(config):
    source = build_script(**config)
    exec(compile(source, "<oracle-keepalive>", "exec"), {"__name__": "__main__"})


def run_remote(config):
    try:
        import paramiko
    except ImportError as exc:
        raise SystemExit("[ERROR] Oracle keepalive requires paramiko") from exc

    from providers.ssh import connect_ssh, parse_targets

    targets = parse_targets(
        os.environ.get("ORACLE_SSH_TARGETS") or os.environ.get("SSH_TARGETS", ""),
        "ORACLE_SSH_TARGETS",
    )
    if not targets:
        raise SystemExit("[ERROR] ORACLE_SSH_TARGETS is empty")

    key_path = os.environ.get("SSH_KEY_PATH", "")
    password = os.environ.get("SSH_PASSWORD", "")
    timeout = float(os.environ.get("SSH_TIMEOUT", "10"))
    strict = (os.environ.get("SSH_STRICT_HOST_KEY", "") or "1") == "1"

    script = build_script(**config)
    payload = base64.b64encode(script.encode("utf-8")).decode("ascii")
    command = (
        "printf '%s' '" + payload + "' | base64 -d | "
        "nohup python3 - >/tmp/lh_oracle_keepalive.log 2>&1 & echo started"
    )

    for target in targets:
        client = connect_ssh(target, paramiko, key_path, password, timeout, strict)
        try:
            _, stdout, stderr = client.exec_command(command, timeout=timeout)
            output = stdout.read().decode("utf-8", "replace").strip()
            error = stderr.read().decode("utf-8", "replace").strip()
            print(f"[{target.label}] {output}")
            if error:
                print(f"[WARN] {target.label}: {error}")
        finally:
            client.close()


def main():
    parser = argparse.ArgumentParser(description="Oracle Always Free keepalive")
    parser.add_argument("--local", action="store_true", help="run on this machine")
    parser.add_argument("--status", action="store_true", help="print effective settings")
    args = parser.parse_args()

    config = read_config()
    if args.status:
        show_status(config)
        return
    if args.local or os.environ.get("ORACLE_LOCAL", "0") == "1":
        run_local(config)
        return
    run_remote(config)


if __name__ == "__main__":
    main()
