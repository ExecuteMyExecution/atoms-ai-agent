from collections import deque
from dataclasses import dataclass

from atoms_api.domain.models import AgentRole


class DAGValidationError(ValueError):
    pass


@dataclass(frozen=True)
class DAGTask:
    id: str
    title: str
    role: AgentRole
    dependencies: tuple[str, ...] = ()


class TaskDAG:
    """Validated task graph with deterministic topological ordering."""

    def __init__(self, tasks: list[DAGTask]) -> None:
        self.tasks = {task.id: task for task in tasks}
        if len(self.tasks) != len(tasks):
            raise DAGValidationError("Task ids must be unique")
        for task in tasks:
            missing = set(task.dependencies) - self.tasks.keys()
            if missing:
                raise DAGValidationError(
                    f"Task {task.id!r} references missing dependencies: {sorted(missing)}"
                )
            if task.id in task.dependencies:
                raise DAGValidationError(f"Task {task.id!r} cannot depend on itself")
        self.topological_order()

    def topological_order(self) -> list[DAGTask]:
        in_degree = {task_id: 0 for task_id in self.tasks}
        dependents: dict[str, list[str]] = {task_id: [] for task_id in self.tasks}
        for task in self.tasks.values():
            in_degree[task.id] = len(task.dependencies)
            for dependency in task.dependencies:
                dependents[dependency].append(task.id)

        ready = deque(task_id for task_id, degree in in_degree.items() if degree == 0)
        ordered: list[DAGTask] = []
        while ready:
            task_id = ready.popleft()
            ordered.append(self.tasks[task_id])
            for dependent in dependents[task_id]:
                in_degree[dependent] -= 1
                if in_degree[dependent] == 0:
                    ready.append(dependent)

        if len(ordered) != len(self.tasks):
            raise DAGValidationError("Task graph contains a cycle")
        return ordered

    def ready_tasks(self, completed: set[str]) -> list[DAGTask]:
        return [
            task
            for task in self.topological_order()
            if task.id not in completed and set(task.dependencies).issubset(completed)
        ]


def default_team_dag() -> TaskDAG:
    return TaskDAG(
        [
            DAGTask("leader_plan", "Plan delivery", AgentRole.TEAM_LEADER),
            DAGTask(
                "product_spec",
                "Clarify product requirements",
                AgentRole.PRODUCT_MANAGER,
                ("leader_plan",),
            ),
            DAGTask(
                "architecture",
                "Design the solution",
                AgentRole.ARCHITECT,
                ("product_spec",),
            ),
            DAGTask(
                "ui_design",
                "Design the user experience",
                AgentRole.UI_DESIGNER,
                ("product_spec",),
            ),
            DAGTask(
                "implementation",
                "Produce an incremental patch",
                AgentRole.ENGINEER,
                ("architecture", "ui_design"),
            ),
            DAGTask(
                "qa_validation",
                "Validate the proposed change",
                AgentRole.QA_ENGINEER,
                ("implementation",),
            ),
            DAGTask(
                "leader_review",
                "Review the proposed change",
                AgentRole.TEAM_LEADER,
                ("qa_validation",),
            ),
        ]
    )


def routed_team_dag(selected_roles: list[AgentRole]) -> TaskDAG:
    """Build the smallest valid team graph selected by the Team Leader."""

    canonical_roles = [
        AgentRole.PRODUCT_MANAGER,
        AgentRole.ARCHITECT,
        AgentRole.UI_DESIGNER,
        AgentRole.ENGINEER,
        AgentRole.QA_ENGINEER,
    ]
    selected = {role for role in selected_roles if role in canonical_roles}
    tasks = [DAGTask("leader_plan", "Route the request", AgentRole.TEAM_LEADER)]

    if AgentRole.PRODUCT_MANAGER in selected:
        tasks.append(
            DAGTask(
                "product_spec",
                "Clarify product requirements",
                AgentRole.PRODUCT_MANAGER,
                ("leader_plan",),
            )
        )
    if AgentRole.ARCHITECT in selected:
        tasks.append(
            DAGTask(
                "architecture",
                "Design the solution",
                AgentRole.ARCHITECT,
                ("product_spec",)
                if AgentRole.PRODUCT_MANAGER in selected
                else ("leader_plan",),
            )
        )
    if AgentRole.UI_DESIGNER in selected:
        tasks.append(
            DAGTask(
                "ui_design",
                "Design the user experience",
                AgentRole.UI_DESIGNER,
                ("product_spec",)
                if AgentRole.PRODUCT_MANAGER in selected
                else ("leader_plan",),
            )
        )
    if AgentRole.ENGINEER in selected:
        dependencies = tuple(
            task_id
            for role, task_id in (
                (AgentRole.ARCHITECT, "architecture"),
                (AgentRole.UI_DESIGNER, "ui_design"),
                (AgentRole.PRODUCT_MANAGER, "product_spec"),
            )
            if role in selected
        ) or ("leader_plan",)
        tasks.append(
            DAGTask(
                "implementation",
                "Produce an incremental patch",
                AgentRole.ENGINEER,
                dependencies,
            )
        )
    if AgentRole.QA_ENGINEER in selected:
        dependencies = (
            ("implementation",)
            if AgentRole.ENGINEER in selected
            else tuple(
                task_id
                for role, task_id in (
                    (AgentRole.ARCHITECT, "architecture"),
                    (AgentRole.UI_DESIGNER, "ui_design"),
                    (AgentRole.PRODUCT_MANAGER, "product_spec"),
                )
                if role in selected
            )
            or ("leader_plan",)
        )
        tasks.append(
            DAGTask(
                "qa_validation",
                "Validate the proposed change",
                AgentRole.QA_ENGINEER,
                dependencies,
            )
        )
    return TaskDAG(tasks)
