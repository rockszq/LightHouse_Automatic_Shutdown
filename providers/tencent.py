import json
import os

from tencentcloud.common import credential
from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile
from tencentcloud.lighthouse.v20200324 import lighthouse_client, models

from .base import Instance, Provider
from .util import split_csv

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


class TencentProvider(Provider):
    name = "tencent"

    def __init__(self):
        self.ids = split_csv(os.environ["SecretId"], "SecretId")
        self.keys = split_csv(os.environ["SecretKey"], "SecretKey")
        if len(self.ids) != len(self.keys):
            raise ValueError("SecretId and SecretKey must contain the same number of entries")

    @staticmethod
    def make_client(secret_id, secret_key, region):
        cred = credential.Credential(secret_id, secret_key)
        http_profile = HttpProfile()
        http_profile.endpoint = "lighthouse.tencentcloudapi.com"
        client_profile = ClientProfile()
        client_profile.httpProfile = http_profile
        return lighthouse_client.LighthouseClient(cred, region, client_profile)

    def discover_regions(self, client):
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

    def list_instances(self):
        result = []
        regions = FALLBACK_REGIONS
        for index, (secret_id, secret_key) in enumerate(zip(self.ids, self.keys), 1):
            try:
                probe = self.make_client(secret_id, secret_key, "ap-guangzhou")
                if index == 1:
                    regions = self.discover_regions(probe)
                for region in regions:
                    try:
                        result.extend(self.check_region(secret_id, secret_key, region))
                    except TencentCloudSDKException as exc:
                        print(f"[ERROR] {region}: {exc}")
            except TencentCloudSDKException as exc:
                print(f"[ERROR] credential {index}: {exc}")
        return result

    def check_region(self, secret_id, secret_key, region):
        client = self.make_client(secret_id, secret_key, region)
        request = models.DescribeInstancesRequest()
        request.from_json_string("{}")
        response = client.DescribeInstances(request)
        instances = json.loads(response.to_json_string()).get("InstanceSet", [])
        states = {
            item["InstanceId"]: item.get("InstanceState")
            for item in instances
            if item.get("InstanceId")
        }
        instance_ids = list(states)
        if not instance_ids:
            print(f"[{region}] no instances")
            return []

        package_request = models.DescribeInstancesTrafficPackagesRequest()
        package_request.from_json_string(json.dumps({"InstanceIds": instance_ids}))
        package_response = client.DescribeInstancesTrafficPackages(package_request)
        packages = json.loads(package_response.to_json_string()).get(
            "InstanceTrafficPackageSet", []
        )

        result = []
        for package in packages:
            instance_id = package.get("InstanceId")
            traffic = package.get("TrafficPackageSet") or []
            if not instance_id or not traffic:
                print(f"[{region}] {instance_id or 'unknown'} has no traffic package, skipped")
                continue
            item = traffic[0]
            result.append(
                Instance(
                    id=instance_id,
                    state=states.get(instance_id, "UNKNOWN"),
                    used_bytes=item.get("TrafficUsed", 0),
                    total_bytes=item.get("TrafficPackageTotal", 0),
                    context={"client": client, "region": region},
                )
            )
        return result

    def stop(self, instance):
        client = instance.context["client"]
        request = models.StopInstancesRequest()
        request.from_json_string(json.dumps({"InstanceIds": [instance.id]}))
        print(client.StopInstances(request).to_json_string())

    def start(self, instance):
        client = instance.context["client"]
        request = models.StartInstancesRequest()
        request.from_json_string(json.dumps({"InstanceIds": [instance.id]}))
        print(client.StartInstances(request).to_json_string())
