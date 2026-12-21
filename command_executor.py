"""PRIME Core-compatible coordinator; retain voice, audit and explicit workflows."""
from pathlib import Path
from contextlib import nullcontext

from prime_brain import build_default_registry
from prime_brain.normalization import is_cancellation, normalize_command
from prime_workflows import WorkflowEngine
from prime_desktop.engine import DesktopEngine, friendly_command, result
from prime_desktop.tools import ToolError


class PrimeCommandExecutor:
    def __init__(self, registry=None, research_manager=None, *, project_root=None, desktop_engine=None):
        self.registry = registry or build_default_registry()
        root = Path(project_root) if project_root else Path(__file__).resolve().parent
        # Explicitly injected legacy registries retain their existing test contract.
        self.desktop = desktop_engine if desktop_engine is not None else (
            DesktopEngine(root, self.registry) if registry is None else None)
        if research_manager is not None:
            from prime_research import register_research_skills
            register_research_skills(self.registry, research_manager)
        self.workflow_engine = WorkflowEngine(self.registry)
        self.last_result = None
        self.last_workflow = None

    def execute(self, command):
        self.last_workflow = None
        if self.desktop:
            command = friendly_command(command)
        normalized = normalize_command(command)
        # Cancellation is resolved before file parsing or AI submission.
        # "cancel task <id>" is the explicit background-task control command.
        if is_cancellation(normalized) and not normalized.startswith(('cancel task ', 'cancel reminder ', 'stop task ')):
            self.last_result = self.registry.route(command)
        else:
            self.last_result = self.desktop.handle(command) if self.desktop else None
            if self.last_result is None:
                guard = self.desktop.tools.gate.hold([('desktop','write')],wait=False) if self.desktop else nullcontext()
                try:
                    with guard:
                        self.last_result = self.workflow_engine.run_if_workflow(command)
                        if self.last_result is not None:
                            self.last_workflow = self.workflow_engine.last_report
                        else:
                            self.last_result = self.registry.route(command)
                    if not self.last_result.handled and self.desktop:
                        self.last_result = self.desktop.understand(command)
                except ToolError as error:
                    self.last_result = result(command,str(error),success=False,intent='desktop_resource_busy')
        return self.last_result.response

    def close(self):
        if self.desktop:
            self.desktop.close()
