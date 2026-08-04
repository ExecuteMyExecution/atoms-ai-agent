import json
import re

from pydantic import ValidationError

from atoms_api.domain.models import PatchRequest

PATCH_PATTERN = re.compile(r"```atoms-patch\s*(\{.*?\})\s*```", re.DOTALL)


def parse_patch_proposal(text: str) -> PatchRequest | None:
    """Extract the final typed patch block; prose outside the block is ignored."""
    matches = PATCH_PATTERN.findall(text)
    if not matches:
        return None
    try:
        return PatchRequest.model_validate(json.loads(matches[-1]))
    except (json.JSONDecodeError, ValidationError):
        return None

