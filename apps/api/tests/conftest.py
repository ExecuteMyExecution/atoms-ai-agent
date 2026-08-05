import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest

from atoms_api.domain.models import PatchRequest

# A new project is empty, so tests that exercise editing, building or publishing have to
# put the files there first — exactly like an Engineer patch would.
SEED_FILES = {
    "index.html": (
        '<!doctype html><html><head><link rel="stylesheet" href="src/styles.css" /></head>'
        '<body><main id="app"></main><script src="src/main.js"></script></body></html>'
    ),
    "src/main.js": (
        "document.querySelector('#app').innerHTML = "
        "'<h1>Build at the speed of thought.</h1>';"
    ),
    "src/styles.css": "body { margin: 0; }",
}


def seed_patch(base_version: int, files: dict[str, str] | None = None) -> PatchRequest:
    return PatchRequest.model_validate(
        {
            "base_version": base_version,
            "message": "Seed workspace",
            "operations": [
                {"type": "create", "path": path, "content": content}
                for path, content in (files or SEED_FILES).items()
            ],
        }
    )


@pytest.fixture
def seed_workspace():
    """Return a helper that fills a fresh project with editable files."""

    async def _seed(vfs, project, files: dict[str, str] | None = None, *, tenant_id=None):
        patch = seed_patch(project.version, files)
        if tenant_id is None:
            return await vfs.apply_patch(project.id, patch)
        return await vfs.apply_patch(project.id, patch, tenant_id=tenant_id)

    return _seed

