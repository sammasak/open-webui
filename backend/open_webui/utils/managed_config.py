import json
import os
from pathlib import Path

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder

MANAGED: frozenset[str] = frozenset(
    json.loads(Path(os.environ['OPEN_WEBUI_MANAGED_CONFIG']).read_text())
    if os.environ.get('OPEN_WEBUI_MANAGED_CONFIG')
    else []
)


class ManagedConfigError(HTTPException):
    def __init__(self, keys: list[str]):
        self.keys = keys
        super().__init__(
            403, f'Managed by the deployment configuration and read-only here: {", ".join(keys)}. Nothing was changed.'
        )


def refuse(updates: dict) -> None:
    """Raise before any write when `updates` changes a managed key; an unchanged value passes."""
    from open_webui.models.config import Config

    changed = sorted(
        key
        for key, value in updates.items()
        if key in MANAGED and jsonable_encoder(value) != jsonable_encoder(Config.DEFAULTS.get(key))
    )
    if changed:
        raise ManagedConfigError(changed)
