# -*- coding: utf-8 -*-
"""Start a bounded CPU, memory and network workload on Oracle Cloud VMs."""

import base64
import os

from providers.ssh import connect_ssh, parse_targets

REMOTE_TEMPLATE = """import fcntl
import shutil
import threading
import time
import urllib.request

CPU_SECONDS = __CPU_SECONDS__
CPU_THREADS = __CPU_THREADS__
MEMORY_RATIO = __MEMORY_RATIO__
URLS = __URLS__

lock = open("/tmp/lh_oracle_keepalive.lock", "w")
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    print("already running")
    raise SystemExit(0)

deadline = time.time() + CPU_SECONDS


def spin():
    counter = 0
    while time.time() < deadline:
        counter += 1


threads = [threading.Thread(target=spin, daemon=True) for _ in range(max(1, CPU_THREADS))]
for thread in threads:
    thread.start()

buffer = None
if MEMORY_RATIO > 0:
    try:
        with open("/proc/meminfo") as handle:
            total_kb = int(handle.readline().split()[1])
        free = shutil.disk_usage("/tmp").free
        size = min(int(total_kb * 1024 * MEMORY_RATIO), int(free * 0.5))
        buffer = bytearray(size)
        print("memory bytes:", size)
    except Exception as exc:
        print("memory load skipped:", exc)

while time.time() < deadline:
    for url in URLS:
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                response.read(1024)
        except Exception:
            pass
    time.sleep(1)

print("keepalive finished")
"""


def build_script(cpu_seconds, cpu_threads, memory_ratio, urls):
    script = REMOTE_TEMPLATE
    script = script.replace("__CPU_SECONDS__", str(cpu_seconds))
    script = script.replace("__CPU_THREADS__", str(cpu_threads))
    script = script.replace("__MEMORY_RATIO__", str(memory_ratio))
    script = script.replace("__URLS__", repr(urls))
    return script


def read_float(name, default):
    raw = os.environ.get(name, "").strip()
    return float(raw) if raw else default


def read_int(name, default):
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def main():
    try:
        import paramiko
    except ImportError as exc:
        raise SystemExit("[ERROR] Oracle keepalive requires paramiko") from exc

    raw_targets = os.environ.get("ORACLE_SSH_TARGETS") or os.environ.get("SSH_TARGETS", "")
    targets = parse_targets(raw_targets, "ORACLE_SSH_TARGETS")
    if not targets:
        raise SystemExit("[ERROR] ORACLE_SSH_TARGETS is empty")

    cpu_seconds = read_int("ORACLE_CPU_SECONDS", 7200)
    cpu_threads = read_int("ORACLE_CPU_THREADS", 2)
    memory_ratio = read_float("ORACLE_MEMORY_RATIO", 0.25)
    urls = [
        item.strip()
        for item in os.environ.get(
            "ORACLE_NETWORK_URLS", "https://www.oracle.com,https://www.google.com"
        ).split(",")
        if item.strip()
    ]

    key_path = os.environ.get("SSH_KEY_PATH", "")
    password = os.environ.get("SSH_PASSWORD", "")
    timeout = float(os.environ.get("SSH_TIMEOUT", "10"))
    strict = os.environ.get("SSH_STRICT_HOST_KEY", "1") == "1"

    script = build_script(cpu_seconds, cpu_threads, memory_ratio, urls)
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


if __name__ == "__main__":
    main()
