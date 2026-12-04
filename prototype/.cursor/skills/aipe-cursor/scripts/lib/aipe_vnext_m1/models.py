from dataclasses import asdict, dataclass
from typing import Any, Dict


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    source: str
    field: str
    legacy_value: Any
    interpretation: str
    blocking: bool
    remediation: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def error(cls, code: str, source: str, field: str, value: Any, blocking: bool, interpretation: str) -> "Finding":
        return cls(code, "ERROR", source, field, value, interpretation, blocking, "Resolve explicitly; no value is inferred.")
