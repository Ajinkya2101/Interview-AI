"""Job roles a candidate can interview for. To add one: write its prompt, then add it to ROLES."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Role:
    title: str
    prompt_file: str            # in prompts/; uses {experience_level}, {work_location} and {cv_text}
    levels: dict[str, str]
    locations: dict[str, str]


# The keys (roles, levels, locations) are stored with each session, so don't rename them.
ROLES = {
    "otm_gtm_descartes": Role(
        title="Oracle OTM/GTM & Descartes OnDemand Consultant",
        prompt_file="OTM_GTM_Descartes_Prompt.txt",
        levels={
            "entry": "Entry-Level (0-2 years)",
            "mid": "Mid-level (3-5 years)",
            "senior": "Senior (6+ years)",
            "lead": "Lead/Principal (8+ years)",
        },
        locations={
            "usa": "USA (Onsite)",
            "latam": "Mexico / South America (Nearshore)",
            "india": "India (Offshore)",
        },
    ),
    # The JD asks for 4+ years, so there is no entry level.
    "oracle_order_management": Role(
        title="Oracle Order Management Consultant",
        prompt_file="Oracle_Order_Management_Prompt.txt",
        levels={
            "mid": "Mid-level (4-5 years)",
            "senior": "Senior (6+ years)",
            "lead": "Lead/Principal (8+ years)",
        },
        locations={"pune": "Pune, India"},
    ),
}
