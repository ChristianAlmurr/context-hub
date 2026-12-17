"""Roles: what an orchestrator's helpers run by. See docs/design/orchestrator-prs-templates.md, phase 1."""
import hub_base as base


def route(method, parts, query, body):
    """Everything under /api/roles. `parts` is the path after it."""
    raise base.Refused("Not here.")
