import os

from .base import Instance, Provider

__all__ = ["Instance", "Provider", "get_provider"]


def get_provider(name=None) -> Provider:
    provider_name = (name or os.environ.get("PROVIDER", "") or "tencent").strip().lower()
    if provider_name in ("tencent", "lighthouse"):
        from .tencent import TencentProvider

        return TencentProvider()
    if provider_name == "aws":
        from .aws import AwsProvider

        return AwsProvider()
    if provider_name in ("ssh", "generic"):
        from .ssh import SshProvider

        return SshProvider()
    raise ValueError(f"unknown provider: {provider_name}")
