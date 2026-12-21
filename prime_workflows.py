"""Safe, deterministic multi-step orchestration for PRIME.

The workflow layer composes already registered PRIME skills.  It never runs a
step until every step has been matched and permission-checked.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import logging
import re
import threading
from typing import Any
import uuid

from prime_brain.base import PrimeSkill
from prime_brain.contracts import (
    CommandResult,
    PermissionLevel,
    SkillMatch,
)
from prime_brain.normalization import is_cancellation, normalize_command
from prime_brain.registry import SkillRegistry


LOGGER = logging.getLogger(__name__)

MAX_WORKFLOW_STEPS = 8
MAX_STEP_CHARACTERS = 250

_CONNECTOR_PATTERN = re.compile(
    r"\b(?:and\s+then|and\s+after\s+that|after\s+that|"
    r"and\s+finally|then|next|finally)\b"
)

_STEP_PREFIX_PATTERN = re.compile(
    r"^(?:first|firstly|second|secondly|third|thirdly)\s+"
)

_PERMISSION_ORDER = {
    PermissionLevel.INFORMATION: 0,
    PermissionLevel.APPLICATION_LAUNCH: 1,
    PermissionLevel.WEB_NAVIGATION: 2,
    PermissionLevel.SYSTEM_CHANGE: 3,
    PermissionLevel.DESTRUCTIVE: 4,
}


@dataclass(frozen=True)
class PlannedStep:
    """One fully resolved step with no side effects performed yet."""

    index: int
    command: str
    normalized_command: str
    skill_name: str
    permission: PermissionLevel
    skill: PrimeSkill = field(repr=False, compare=False)
    match: SkillMatch = field(repr=False, compare=False)

    def public_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "command": self.command,
            "normalized_command": self.normalized_command,
            "skill_name": self.skill_name,
            "permission": self.permission.value,
        }


@dataclass(frozen=True)
class WorkflowPlan:
    """An immutable, preflighted execution plan."""

    plan_id: str
    original_command: str
    steps: tuple[PlannedStep, ...]
    permission: PermissionLevel

    def public_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "original_command": self.original_command,
            "permission": self.permission.value,
            "steps": [step.public_dict() for step in self.steps],
        }


@dataclass(frozen=True)
class StepOutcome:
    """Execution status for one workflow step."""

    index: int
    command: str
    skill_name: str
    status: str
    success: bool
    response: str


@dataclass(frozen=True)
class WorkflowReport:
    """Serializable details for the most recent workflow attempt."""

    plan_id: str
    original_command: str
    status: str
    completed_steps: int
    total_steps: int
    failed_step: int | None
    outcomes: tuple[StepOutcome, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        document = asdict(self)
        document["outcomes"] = [asdict(item) for item in self.outcomes]
        return document


class WorkflowPlanningError(ValueError):
    """A fail-closed planning result that must perform no actions."""

    def __init__(
        self,
        response: str,
        *,
        intent: str,
        permission: PermissionLevel = PermissionLevel.INFORMATION,
        failed_step: int | None = None,
    ):
        super().__init__(response)
        self.response = response
        self.intent = intent
        self.permission = permission
        self.failed_step = failed_step


class WorkflowEngine:
    """Plan and execute explicit sequential commands through known skills."""

    def __init__(self, registry: SkillRegistry):
        self.registry = registry
        self.last_report: WorkflowReport | None = None
        self._execution_lock = threading.Lock()

    @staticmethod
    def _split_explicit_steps(command: str) -> tuple[str, ...] | None:
        normalized = normalize_command(command)

        if not normalized or is_cancellation(normalized):
            return None

        parts = _CONNECTOR_PATTERN.split(normalized)

        if len(parts) < 2:
            return None

        cleaned = []

        for part in parts:
            step = _STEP_PREFIX_PATTERN.sub("", part.strip())
            cleaned.append(step)

        return tuple(cleaned)

    def _resolve_step(self, command: str, index: int) -> PlannedStep:
        normalized = normalize_command(command)

        if not normalized:
            raise WorkflowPlanningError(
                f"Step {index} is empty, so nothing was run.",
                intent="workflow_invalid_step",
                failed_step=index,
            )

        if len(normalized) > MAX_STEP_CHARACTERS:
            raise WorkflowPlanningError(
                f"Step {index} is too long, so nothing was run.",
                intent="workflow_invalid_step",
                failed_step=index,
            )

        if is_cancellation(normalized):
            raise WorkflowPlanningError(
                "I cancelled the workflow because one step was negated. "
                "Nothing was run.",
                intent="workflow_cancelled",
                failed_step=index,
            )

        candidates = []

        for registration_index, skill in enumerate(self.registry.skills):
            try:
                match = skill.match(normalized)
            except Exception:
                LOGGER.exception("Skill matching failed: %s", skill.name)
                continue

            if match is not None:
                candidates.append(
                    (
                        match.confidence,
                        skill.priority,
                        -registration_index,
                        skill,
                        match,
                    )
                )

        if not candidates:
            raise WorkflowPlanningError(
                f"I could not safely plan step {index}. Nothing was run.",
                intent="workflow_unknown_step",
                failed_step=index,
            )

        _, _, _, skill, match = max(
            candidates,
            key=lambda candidate: candidate[:3],
        )

        if skill.permission not in self.registry.allowed_permissions:
            raise WorkflowPlanningError(
                f"Step {index} needs permission before it can run. "
                "Nothing was run.",
                intent="workflow_permission_blocked",
                permission=skill.permission,
                failed_step=index,
            )

        return PlannedStep(
            index=index,
            command=command,
            normalized_command=normalized,
            skill_name=skill.name,
            permission=skill.permission,
            skill=skill,
            match=match,
        )

    def build_plan(
        self,
        command: str,
        *,
        explicit_steps: tuple[str, ...] | None = None,
    ) -> WorkflowPlan:
        """Resolve every step before allowing any execution."""

        steps = explicit_steps or self._split_explicit_steps(command)

        if steps is None:
            raise ValueError("The command is not an explicit workflow.")

        if len(steps) > MAX_WORKFLOW_STEPS:
            raise WorkflowPlanningError(
                f"A workflow can contain at most {MAX_WORKFLOW_STEPS} steps. "
                "Nothing was run.",
                intent="workflow_too_many_steps",
            )

        resolved = tuple(
            self._resolve_step(step, index)
            for index, step in enumerate(steps, start=1)
        )
        permission = max(
            (step.permission for step in resolved),
            key=lambda value: _PERMISSION_ORDER[value],
        )

        return WorkflowPlan(
            plan_id=str(uuid.uuid4()),
            original_command=command,
            steps=resolved,
            permission=permission,
        )

    def _planning_failure(
        self,
        command: str,
        error: WorkflowPlanningError,
    ) -> CommandResult:
        plan_id = str(uuid.uuid4())
        self.last_report = WorkflowReport(
            plan_id=plan_id,
            original_command=command,
            status="planning_failed",
            completed_steps=0,
            total_steps=0,
            failed_step=error.failed_step,
        )
        return CommandResult(
            handled=True,
            success=False,
            response=error.response,
            intent=error.intent,
            permission=error.permission,
            normalized_command=normalize_command(command),
        )

    def execute_plan(self, plan: WorkflowPlan) -> CommandResult:
        """Execute a validated plan sequentially and stop on first failure."""

        outcomes: list[StepOutcome] = []

        with self._execution_lock:
            for step in plan.steps:
                try:
                    execution = step.skill.execute(step.match)
                except Exception:
                    LOGGER.exception(
                        "Workflow step failed: %s",
                        step.skill_name,
                    )
                    execution = None

                if execution is None:
                    outcome = StepOutcome(
                        index=step.index,
                        command=step.command,
                        skill_name=step.skill_name,
                        status="failed",
                        success=False,
                        response="I could not complete this step.",
                    )
                else:
                    outcome = StepOutcome(
                        index=step.index,
                        command=step.command,
                        skill_name=step.skill_name,
                        status=(
                            "completed" if execution.success else "failed"
                        ),
                        success=execution.success,
                        response=execution.response,
                    )

                outcomes.append(outcome)

                if not outcome.success:
                    self.last_report = WorkflowReport(
                        plan_id=plan.plan_id,
                        original_command=plan.original_command,
                        status="execution_failed",
                        completed_steps=sum(
                            item.success for item in outcomes
                        ),
                        total_steps=len(plan.steps),
                        failed_step=step.index,
                        outcomes=tuple(outcomes),
                    )
                    return CommandResult(
                        handled=True,
                        success=False,
                        response=(
                            f"The workflow stopped at step {step.index}. "
                            "Remaining steps were not run."
                        ),
                        intent="multi_step_workflow",
                        permission=plan.permission,
                        normalized_command=normalize_command(
                            plan.original_command
                        ),
                    )

        self.last_report = WorkflowReport(
            plan_id=plan.plan_id,
            original_command=plan.original_command,
            status="completed",
            completed_steps=len(plan.steps),
            total_steps=len(plan.steps),
            failed_step=None,
            outcomes=tuple(outcomes),
        )
        response_text = " ".join(item.response for item in outcomes)
        return CommandResult(
            handled=True,
            success=True,
            response=(
                f"Completed {len(plan.steps)} steps. {response_text}"
            ),
            intent="multi_step_workflow",
            permission=plan.permission,
            normalized_command=normalize_command(plan.original_command),
        )

    def run_if_workflow(self, command: str) -> CommandResult | None:
        """Run explicit multi-step input or return ``None`` for one command."""

        explicit_steps = self._split_explicit_steps(command)

        if explicit_steps is None:
            self.last_report = None
            return None

        try:
            plan = self.build_plan(
                command,
                explicit_steps=explicit_steps,
            )
        except WorkflowPlanningError as error:
            return self._planning_failure(command, error)

        return self.execute_plan(plan)
