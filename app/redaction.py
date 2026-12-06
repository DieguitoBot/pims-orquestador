"""Nunca conservar secretos conocidos en resultados, snapshots ni excepciones."""
import os
import re
from .config import secret

SENSITIVE = re.compile(r"password|passwd|token|secret|authorization|api[_-]?key|clave|cookie|database_url", re.I)


def redact(value):
    if isinstance(value, dict):
        return {k: "[REDACTED]" if SENSITIVE.search(str(k)) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        for name in os.environ:
            if SENSITIVE.search(name) and not name.endswith("_FILE"):
                item = os.getenv(name, "")
                if len(item) >= 4:
                    value = value.replace(item, "[REDACTED]")
            elif name.endswith("_FILE") and SENSITIVE.search(name):
                try:
                    item = secret(name[:-5])
                    if item and len(item) >= 4:
                        value = value.replace(item, "[REDACTED]")
                except OSError:
                    pass
        value = re.sub(r"(?i)(bearer\s+)[^\s\"']+", r"\1[REDACTED]", value)
        return value
    return value
