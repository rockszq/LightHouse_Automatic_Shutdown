# -*- coding: utf-8 -*-
"""Cloud instance traffic guard with pluggable providers."""

import os
import time

import requests

from providers import get_provider

GB = 1024 ** 3
DEFAULT_TGBOT_URL = "https://tgbot-red.vercel.app/api"


def read_percent():
    raw = os.environ.get("PERCENT", "").strip()
    if not raw:
        return 0.95
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError("PERCENT must be a number between 0 and 1") from exc
    if not 0 < value <= 1:
        raise ValueError("PERCENT must be greater than 0 and at most 1")
    return value


def notify(message, tg_token, tg_url):
    if not tg_token:
        print("[WARN] tgToken is empty, notification skipped")
        return
    try:
        response = requests.get(
            tg_url,
            params={"token": tg_token, "message": message},
            timeout=10,
        )
        response.raise_for_status()
        print(response.text)
    except requests.RequestException as exc:
        print(f"[ERROR] notification failed: {exc}")


def check():
    provider = get_provider()
    percent = read_percent()
    tg_token = os.environ.get("tgToken", "").strip().strip('"').strip("'")
    tg_url = os.environ.get("tgBotUrl", "").strip() or DEFAULT_TGBOT_URL
    auto_start = (os.environ.get("AUTO_START", "") or "1") == "1"

    for instance in provider.list_instances():
        if instance.used_bytes is None or instance.total_bytes is None:
            print(f"[{instance.id}] traffic data unavailable, skipped")
            continue
        if instance.total_bytes <= 0:
            print(f"[{instance.id}] invalid traffic quota, skipped")
            continue

        ratio = instance.used_bytes / instance.total_bytes
        remaining_gb = round((instance.total_bytes - instance.used_bytes) / GB, 2)
        used_gb = round(instance.used_bytes / GB, 2)
        total_gb = round(instance.total_bytes / GB, 2)
        print(
            f"[{instance.id}] state={instance.state} "
            f"used={used_gb}GB total={total_gb}GB ratio={ratio:.2%}"
        )

        if instance.state == "RUNNING":
            if ratio < percent:
                print("remaining traffic is sufficient")
                continue
            print(f"{instance.id}: quota exceeded, stopping instance")
            provider.stop(instance)
            notify(
                f"{instance.id} ：流量超出限制，即将自动关机。剩余流量：{remaining_gb}GB",
                tg_token,
                tg_url,
            )
        elif auto_start and ratio < percent:
            print(f"{instance.id}: traffic available, starting instance")
            provider.start(instance)
            notify(
                f"{instance.id} ：流量有剩余，即将自动开机。剩余流量：{remaining_gb}GB",
                tg_token,
                tg_url,
            )
        else:
            print(f"{instance.id}: traffic exhausted or auto start disabled, keep stopped")

        print(time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()))
        print("--------------------")


doCheck = check


if __name__ == "__main__":
    try:
        check()
    except (KeyError, ValueError, RuntimeError) as exc:
        raise SystemExit(f"[ERROR] invalid configuration: {exc}") from exc
