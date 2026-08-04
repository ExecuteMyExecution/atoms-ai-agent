import pytest
from fastapi.testclient import TestClient

from atoms_api.core.config import Settings
from atoms_api.main import create_app


def test_deepseek_provider_requires_api_key() -> None:
    with pytest.raises(RuntimeError, match="DEEPSEEK_API_KEY"):
        create_app(
            Settings(
                llm_provider="deepseek",
                deepseek_api_key=None,
                event_bus_mode="memory",
            )
        )


def test_project_and_agent_http_contract() -> None:
    app = create_app(Settings(llm_provider="demo", event_bus_mode="memory"))
    with TestClient(app) as client:
        projects = client.get("/api/v1/projects")
        assert projects.status_code == 200
        project_id = projects.json()[0]["id"]

        chat = client.post(
            "/api/v1/agent/chat",
            json={"project_id": project_id, "message": "Improve the headline"},
        )
        assert chat.status_code == 200
        assert chat.headers["content-type"].startswith("text/event-stream")
        assert "event: patch.proposed" in chat.text


def test_patch_conflict_has_stable_error_shape() -> None:
    app = create_app(Settings(llm_provider="demo", event_bus_mode="memory"))
    with TestClient(app) as client:
        project = client.get("/api/v1/projects").json()[0]
        response = client.post(
            f"/api/v1/projects/{project['id']}/patches",
            json={
                "base_version": 999,
                "operations": [{"type": "create", "path": "a.txt", "content": "a"}],
            },
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "version_conflict"


def test_team_agent_http_contract() -> None:
    app = create_app(Settings(llm_provider="demo", event_bus_mode="memory"))
    with TestClient(app) as client:
        project_id = client.get("/api/v1/projects").json()[0]["id"]
        roles = client.get("/api/v1/agent/roles")
        assert roles.status_code == 200
        assert {role["id"] for role in roles.json()} == {
            "team_leader",
            "product_manager",
            "architect",
            "ui_designer",
            "engineer",
            "qa_engineer",
        }

        response = client.post(
            "/api/v1/agent/team",
            json={
                "project_id": project_id,
                "message": "继续刚才的对话",
                "history": [
                    {"role": "user", "content": "请用中文给出设计方案"},
                    {"role": "assistant", "content": "好的，我先分析需求。"},
                ],
            },
        )
        assert response.status_code == 200
        assert "event: task.created" in response.text
        assert "event: agent.communication" in response.text
        assert "event: patch.proposed" in response.text
        assert "event: team.done" in response.text
