import json
import os
from dataclasses import dataclass

from .base import Instance, Provider
from .util import split_csv


@dataclass
class Target:
    user: str
    host: str
    port: int

    @property
    def label(self):
        return f"{self.user}@{self.host}"


def parse_targets(raw, name="SSH_TARGETS"):
    targets = []
    for item in split_csv(raw, name, required=False):
        if "@" in item:
            user, host_port = item.rsplit("@", 1)
        else:
            user, host_port = "root", item
        if ":" in host_port:
            host, port_text = host_port.rsplit(":", 1)
            port = int(port_text)
        else:
            host, port = host_port, 22
        targets.append(Target(user=user, host=host, port=port))
    return targets


def connect_ssh(target, paramiko, key_path, password, timeout, strict=True):
    client = paramiko.SSHClient()
    if strict:
        client.load_system_host_keys()
        client.set_missing_host_key_policy(paramiko.RejectPolicy())
    else:
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    kwargs = {
        "hostname": target.host,
        "port": target.port,
        "username": target.user,
        "timeout": timeout,
    }
    if key_path:
        kwargs["key_filename"] = key_path
    elif password:
        kwargs["password"] = password
    client.connect(**kwargs)
    return client


class SshProvider(Provider):
    name = "ssh"

    def __init__(self):
        try:
            import paramiko
        except ImportError as exc:
            raise RuntimeError("SSH provider requires paramiko") from exc

        self.paramiko = paramiko
        self.targets = parse_targets(os.environ["SSH_TARGETS"], "SSH_TARGETS")
        self.key_path = os.environ.get("SSH_KEY_PATH", "")
        self.password = os.environ.get("SSH_PASSWORD", "")
        self.strict = (os.environ.get("SSH_STRICT_HOST_KEY", "") or "1") == "1"
        self.timeout = float(os.environ.get("SSH_TIMEOUT", "10"))
        self.usage_cmd = os.environ.get(
            "SSH_USAGE_CMD",
            "echo '{\"used_bytes\":0,\"total_bytes\":0,\"state\":\"RUNNING\"}'",
        )
        self.stop_cmd = os.environ.get("SSH_STOP_CMD", "")
        self.start_cmd = os.environ.get("SSH_START_CMD", "")

    def list_instances(self):
        result = []
        for target in self.targets:
            client = connect_ssh(
                target,
                self.paramiko,
                self.key_path,
                self.password,
                self.timeout,
                self.strict,
            )
            _, stdout, stderr = client.exec_command(self.usage_cmd, timeout=self.timeout)
            output = stdout.read().decode("utf-8", "replace").strip()
            error = stderr.read().decode("utf-8", "replace").strip()
            if error:
                print(f"[WARN] {target.label}: {error}")
            payload = json.loads(output.splitlines()[-1]) if output else {}
            result.append(
                Instance(
                    id=target.label,
                    state=str(payload.get("state", "RUNNING")).upper(),
                    used_bytes=float(payload.get("used_bytes", 0)),
                    total_bytes=float(payload.get("total_bytes", 0)),
                    context={
                        "client": client,
                        "stop_cmd": self.stop_cmd,
                        "start_cmd": self.start_cmd,
                    },
                )
            )
        return result

    def stop(self, instance):
        self.run_command(instance, instance.context["stop_cmd"], "stop")

    def start(self, instance):
        self.run_command(instance, instance.context["start_cmd"], "start")

    def run_command(self, instance, command, action):
        if not command:
            print(f"[WARN] {instance.id}: SSH_{action.upper()}_CMD is empty, skipped")
            return
        _, stdout, stderr = instance.context["client"].exec_command(
            command, timeout=self.timeout
        )
        output = stdout.read().decode("utf-8", "replace").strip()
        error = stderr.read().decode("utf-8", "replace").strip()
        print(f"[{instance.id}] {action}: {output}")
        if error:
            print(f"[WARN] {instance.id}: {error}")
