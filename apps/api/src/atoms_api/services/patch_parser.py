import json
import logging
import re

from pydantic import ValidationError

from atoms_api.domain.models import PatchRequest

logger = logging.getLogger("atoms.patch")

PATCH_PATTERN = re.compile(r"```atoms-patch\s*(\{.*?\})\s*```", re.DOTALL)
# Models sometimes label the block `json` or omit the label; recognising that separately
# keeps "wrote no patch at all" distinguishable from "wrote one we could not read".
LOOSE_PATTERN = re.compile(r"```(?:json)?\s*(\{[\s\S]*\"operations\"[\s\S]*\})\s*```")


def analyze_patch_proposal(text: str) -> tuple[PatchRequest | None, str | None]:
    """Parse the patch block and, when that fails, say why.

    A silent `None` merged three very different situations — no block, unreadable JSON and
    a valid JSON body that breaks the schema — which made it impossible to tell whether the
    model ignored the protocol or the protocol is too hard for the task at hand.
    """
    matches = PATCH_PATTERN.findall(text)
    if not matches:
        loose = LOOSE_PATTERN.search(text)
        reason = (
            "补丁块的围栏标签不是 atoms-patch" if loose else "回复里没有 atoms-patch 补丁块"
        )
        logger.warning(
            "patch block missing",
            extra={
                "reason": "mislabeled_fence" if loose else "no_block",
                "response_chars": len(text),
            },
        )
        return None, reason

    candidate = matches[-1]
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError as error:
        logger.warning(
            "patch block is not valid json",
            extra={
                "reason": "invalid_json",
                "json_error": error.msg,
                "line": error.lineno,
                "column": error.colno,
                "block_chars": len(candidate),
                # A window around the offending position, never the whole file content.
                "near": candidate[max(0, error.pos - 60) : error.pos + 60],
            },
        )
        return None, f"补丁块 JSON 解析失败（第 {error.lineno} 行第 {error.colno} 列：{error.msg}）"

    try:
        return PatchRequest.model_validate(payload), None
    except ValidationError as error:
        fields = ", ".join(".".join(str(part) for part in item["loc"]) for item in error.errors()[:3])
        logger.warning(
            "patch block does not match the schema",
            extra={"reason": "invalid_schema", "fields": fields, "errors": error.error_count()},
        )
        return None, f"补丁块不符合协议（字段：{fields}）"


def parse_patch_proposal(text: str) -> PatchRequest | None:
    """Extract the final typed patch block; prose outside the block is ignored."""
    patch, _ = analyze_patch_proposal(text)
    return patch
