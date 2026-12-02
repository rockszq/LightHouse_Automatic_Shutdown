# -*- coding: utf-8 -*-
"""Monitor Tencent Cloud Lighthouse traffic and stop instances before quota overflow."""

import json
import os
import time

import requests
from tencentcloud.common import credential
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile
from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException
from tencentcloud.lighthouse.v20200324 import lighthouse_client, models

GB = 1024 ** 3
DEFAULT_TGBOT_URL = "https://tgbot-red.vercel.app/api"
FALLBACK_REGIONS = [
    "ap-beijing",
    "ap-chengdu",
    "ap-guangzhou",
    "ap-hongkong",
    "ap-nanjing",
    "ap-shanghai",
    "ap-singapore",
    "ap-tokyo",
    "eu-moscow",
    "na-siliconvalley",
]


def split_credentials(raw, name):
    items = [item.strip().strip('"').strip("'") for item in raw.split(",")]
    items = [item for item in items if item]
    if not items:
        raise ValueError(f"{name} is empty")
    return items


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


def make_client(secret_id, secret_key, region):
    cred = credential.Credential(secret_id, secret_key)
    http_profile = HttpProfile()
    http_profile.endpoint = "lighthouse.tencentcloudapi.com"
    client_profile = ClientProfile()
    client_profile.httpProfile = http_profile
    return lighthouse_client.LighthouseClient(cred, region, client_profile)


def discover_regions(client):
    try:
        request = models.DescribeRegionsRequest()
        response = client.DescribeRegions(request)
        regions = json.loads(response.to_json_string()).get("RegionSet", [])
        discovered = [item["Region"] for item in regions if item.get("Region")]
        if discovered:
            print(f"[OK] discovered {len(discovered)} regions")
            return discovered
    except (TencentCloudSDKException, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f"[WARN] DescribeRegions failed, using fallback regions: {exc}")
    return FALLBACK_REGIONS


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


def describe_instances(client):
    request = models.DescribeInstancesRequest()
    request.from_json_string("{}")
    response = client.DescribeInstances(request)
    return json.loads(response.to_json_string()).get("InstanceSet", [])


def describe_packages(client, instance_ids):
    request = models.DescribeInstancesTrafficPackagesRequest()
    request.from_json_string(json.dumps({"InstanceIds": instance_ids}))
    response = client.DescribeInstancesTrafficPackages(request)
    return json.loads(response.to_json_string()).get("InstanceTrafficPackageSet", [])


def stop_instance(client, instance_id):
    request = models.StopInstancesRequest()
    request.from_json_string(json.dumps({"InstanceIds": [instance_id]}))
    print(client.StopInstances(request).to_json_string())


def start_instance(client, instance_id):
    request = models.StartInstancesRequest()
    request.from_json_string(json.dumps({"InstanceIds": [instance_id]}))
    print(client.StartInstances(request).to_json_string())


def check_region(secret_id, secret_key, region, percent, tg_token, tg_url):
    client = make_client(secret_id, secret_key, region)
    instances = describe_instances(client)
    states = {
        item["InstanceId"]: item.get("InstanceState")
        for item in instances
        if item.get("InstanceId")
    }
    instance_ids = list(states)
    if not instance_ids:
        print(f"[{region}] no instances")
        return

    for package in describe_packages(client, instance_ids):
        instance_id = package.get("InstanceId")
        packages = package.get("TrafficPackageSet") or []
        if not instance_id or not packages:
            print(f"[{region}] {instance_id or 'unknown'} has no traffic package, skipped")
            continue

        traffic = packages[0]
        total = round(traffic.get("TrafficPackageTotal", 0) / GB, 2)
        used = round(traffic.get("TrafficUsed", 0) / GB, 2)
        remaining = round(traffic.get("TrafficPackageRemaining", 0) / GB, 2)
        state = states.get(instance_id, "UNKNOWN")
        print(
            f"[{region}] {instance_id} state={state} "
            f"used={used}GB total={total}GB remaining={remaining}GB"
        )

        if total <= 0:
            print("[WARN] invalid traffic quota, skipped")
            continue

        ratio = used / total
        if state == "RUNNING":
            if ratio < percent:
                print("remaining traffic is sufficient")
                continue
            print(f"{instance_id}: quota exceeded, stopping instance")
            stop_instance(client, instance_id)
            notify(
                f"{instance_id} ：流量超出限制，即将自动关机。剩余流量：{remaining}GB",
                tg_token,
                tg_url,
            )
        elif ratio < percent:
            print(f"{instance_id}: traffic available, starting instance")
            start_instance(client, instance_id)
            notify(
                f"{instance_id} ：流量有剩余，即将自动开机。剩余流量：{remaining}GB",
                tg_token,
                tg_url,
            )
        else:
            print(f"{instance_id}: traffic exhausted, keep stopped")

        print(time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()))
        print("--------------------")


def doCheck():
    ids = split_credentials(os.environ["SecretId"], "SecretId")
    keys = split_credentials(os.environ["SecretKey"], "SecretKey")
    if len(ids) != len(keys):
        raise ValueError("SecretId and SecretKey must contain the same number of entries")

    percent = read_percent()
    tg_token = os.environ.get("tgToken", "").strip().strip('"').strip("'")
    tg_url = os.environ.get("tgBotUrl", "").strip() or DEFAULT_TGBOT_URL

    regions = FALLBACK_REGIONS
    for index, (secret_id, secret_key) in enumerate(zip(ids, keys), 1):
        try:
            probe = make_client(secret_id, secret_key, "ap-guangzhou")
            if index == 1:
                regions = discover_regions(probe)
            for region in regions:
                try:
                    check_region(secret_id, secret_key, region, percent, tg_token, tg_url)
                except TencentCloudSDKException as exc:
                    print(f"[ERROR] {region}: {exc}")
        except TencentCloudSDKException as exc:
            print(f"[ERROR] credential {index}: {exc}")


if __name__ == "__main__":
    try:
        doCheck()
    except (KeyError, ValueError) as exc:
        raise SystemExit(f"[ERROR] invalid configuration: {exc}") from exc
