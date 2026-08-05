import pytest

from atoms_api.core.errors import PatchConflictError, VersionConflictError
from atoms_api.domain.models import PatchRequest
from atoms_api.services.vfs import InMemoryVFS


@pytest.mark.asyncio
async def test_incremental_patch_creates_snapshot_and_updates_version(seed_workspace) -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Test")
    seeded = await seed_workspace(vfs, project)

    updated = await vfs.apply_patch(
        project.id,
        PatchRequest.model_validate(
            {
                "base_version": seeded.version,
                "message": "Change heading",
                "operations": [
                    {
                        "type": "replace",
                        "path": "src/main.js",
                        "old_text": "Build at the speed of thought.",
                        "new_text": "Ship an idea today.",
                    }
                ],
            }
        ),
    )

    assert updated.version == 3
    assert "Ship an idea today." in next(
        file.content for file in updated.files if file.path == "src/main.js"
    )
    snapshots = await vfs.list_snapshots(project.id)
    assert [snapshot.version for snapshot in snapshots] == [3, 2, 1]


@pytest.mark.asyncio
async def test_patch_is_atomic_on_conflict(seed_workspace) -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Test")
    seeded = await seed_workspace(vfs, project)
    patch = PatchRequest.model_validate(
        {
            "base_version": seeded.version,
            "operations": [
                {"type": "create", "path": "new.txt", "content": "new"},
                {
                    "type": "replace",
                    "path": "src/main.js",
                    "old_text": "not present",
                    "new_text": "x",
                },
            ],
        }
    )

    with pytest.raises(PatchConflictError):
        await vfs.apply_patch(project.id, patch)

    current = await vfs.get_project(project.id)
    assert current.version == seeded.version
    assert all(file.path != "new.txt" for file in current.files)


@pytest.mark.asyncio
async def test_stale_patch_is_rejected() -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Test")
    patch = PatchRequest.model_validate(
        {
            "base_version": 999,
            "operations": [{"type": "create", "path": "a.txt", "content": "a"}],
        }
    )
    with pytest.raises(VersionConflictError):
        await vfs.apply_patch(project.id, patch)


@pytest.mark.asyncio
async def test_rollback_restores_files_as_a_new_version() -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Test")
    initial_snapshot = (await vfs.list_snapshots(project.id))[0]
    changed = await vfs.apply_patch(
        project.id,
        PatchRequest.model_validate(
            {
                "base_version": 1,
                "operations": [{"type": "create", "path": "temporary.txt", "content": "x"}],
            }
        ),
    )
    restored = await vfs.rollback(project.id, initial_snapshot.id)

    assert restored.version == changed.version + 1
    assert all(file.path != "temporary.txt" for file in restored.files)

