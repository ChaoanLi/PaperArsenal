"""Anti-cognitive-debt PI briefing pack and consolidated Mission Control / Reading Portal HTML builders."""

from paper_arsenal.briefing.builder import build_briefing_pack
from paper_arsenal.briefing.dashboard import (
    CHECKLIST_SPEC,
    render_mission_control_html,
    render_multi_project_portal_html,
    write_marimo_mission_control_app,
)

__all__ = [
    "CHECKLIST_SPEC",
    "build_briefing_pack",
    "render_mission_control_html",
    "render_multi_project_portal_html",
    "write_marimo_mission_control_app",
]
