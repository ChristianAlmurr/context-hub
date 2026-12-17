"""An orchestrator's plan, runs and gates. See docs/design/orchestrator-prs-templates.md, phase 1."""
import hub_base as base


def route(method, parts, query, body):
    """Everything under /api/orch. `parts` is the path after it."""
    raise base.Refused("Not here.")
