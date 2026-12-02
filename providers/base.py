from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Instance:
    id: str
    state: str = "UNKNOWN"
    used_bytes: Optional[float] = None
    total_bytes: Optional[float] = None
    context: dict[str, Any] = field(default_factory=dict, repr=False)


class Provider:
    name = "base"

    def list_instances(self) -> list[Instance]:
        raise NotImplementedError

    def stop(self, instance: Instance) -> None:
        raise NotImplementedError

    def start(self, instance: Instance) -> None:
        raise NotImplementedError
