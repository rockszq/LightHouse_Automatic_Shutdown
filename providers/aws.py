import os
from datetime import datetime, timezone

from .base import Instance, Provider
from .util import split_csv

GB = 1024 ** 3


class AwsProvider(Provider):
    name = "aws"

    def __init__(self):
        try:
            import boto3
            from botocore.exceptions import ClientError
        except ImportError as exc:
            raise RuntimeError("AWS provider requires boto3") from exc

        self.boto3 = boto3
        self.ClientError = ClientError
        self.regions = split_csv(
            os.environ.get("AWS_REGIONS")
            or os.environ.get("AWS_DEFAULT_REGION")
            or "us-east-1",
            "AWS_REGIONS",
        )
        self.instance_ids = split_csv(os.environ.get("AWS_INSTANCE_IDS", ""), "AWS_INSTANCE_IDS", required=False)
        self.limit_bytes = float(os.environ.get("AWS_TRAFFIC_LIMIT_GB", "") or "100") * GB
        self.include_inbound = os.environ.get("AWS_INCLUDE_INBOUND", "0") == "1"
        self.session = boto3.Session(
            aws_access_key_id=os.environ.get("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.environ.get("AWS_SECRET_ACCESS_KEY"),
            aws_session_token=os.environ.get("AWS_SESSION_TOKEN"),
        )

    def list_instances(self):
        result = []
        for region in self.regions:
            ec2 = self.session.client("ec2", region_name=region)
            cloudwatch = self.session.client("cloudwatch", region_name=region)
            filters = [{"Name": "instance-state-name", "Values": ["running", "stopped"]}]
            if self.instance_ids:
                filters.append({"Name": "instance-id", "Values": self.instance_ids})
            response = ec2.describe_instances(Filters=filters)
            for reservation in response.get("Reservations", []):
                for item in reservation.get("Instances", []):
                    instance_id = item["InstanceId"]
                    result.append(
                        Instance(
                            id=instance_id,
                            state=item["State"]["Name"].upper(),
                            used_bytes=self.used_bytes(cloudwatch, instance_id),
                            total_bytes=self.limit_bytes,
                            context={"ec2": ec2, "region": region},
                        )
                    )
        return result

    def used_bytes(self, cloudwatch, instance_id):
        now = datetime.now(timezone.utc)
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        metrics = ["NetworkOut"]
        if self.include_inbound:
            metrics.append("NetworkIn")
        total = 0.0
        for metric in metrics:
            try:
                response = cloudwatch.get_metric_statistics(
                    Namespace="AWS/EC2",
                    MetricName=metric,
                    Dimensions=[{"Name": "InstanceId", "Value": instance_id}],
                    StartTime=start,
                    EndTime=now,
                    Period=86400,
                    Statistics=["Sum"],
                )
            except self.ClientError as exc:
                print(f"[ERROR] {instance_id} {metric}: {exc}")
                continue
            total += sum(point["Sum"] for point in response.get("Datapoints", []))
        return total

    def stop(self, instance):
        instance.context["ec2"].stop_instances(InstanceIds=[instance.id])

    def start(self, instance):
        instance.context["ec2"].start_instances(InstanceIds=[instance.id])
