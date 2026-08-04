import pytest

from atoms_api.domain.models import AgentRole
from atoms_api.services.dag import (
    DAGTask,
    DAGValidationError,
    TaskDAG,
    default_team_dag,
    routed_team_dag,
)


def test_default_team_dag_has_deterministic_dependency_order() -> None:
    dag = default_team_dag()
    assert [task.id for task in dag.topological_order()] == [
        "leader_plan",
        "product_spec",
        "architecture",
        "ui_design",
        "implementation",
        "qa_validation",
        "leader_review",
    ]
    assert [task.id for task in dag.ready_tasks({"leader_plan", "product_spec"})] == [
        "architecture",
        "ui_design",
    ]
    assert dag.tasks["implementation"].dependencies == ("architecture", "ui_design")


def test_dag_rejects_cycles() -> None:
    with pytest.raises(DAGValidationError, match="cycle"):
        TaskDAG(
            [
                DAGTask("a", "A", AgentRole.ARCHITECT, ("b",)),
                DAGTask("b", "B", AgentRole.ENGINEER, ("a",)),
            ]
        )


def test_dag_rejects_missing_dependencies() -> None:
    with pytest.raises(DAGValidationError, match="missing"):
        TaskDAG([DAGTask("a", "A", AgentRole.ENGINEER, ("unknown",))])


def test_routed_team_dag_uses_only_selected_specialists() -> None:
    dag = routed_team_dag(
        [AgentRole.UI_DESIGNER, AgentRole.ENGINEER, AgentRole.QA_ENGINEER]
    )
    assert [task.id for task in dag.topological_order()] == [
        "leader_plan",
        "ui_design",
        "implementation",
        "qa_validation",
    ]
    assert dag.tasks["implementation"].dependencies == ("ui_design",)
