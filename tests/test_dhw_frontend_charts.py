"""Run the browser-free hot water tab checks (form stability and charts)."""

import shutil
import subprocess
from pathlib import Path

import pytest

CHECK = Path(__file__).resolve().parent / "dhw_panel_check.mjs"

SCENARIOS = [
    "form_stays_mounted",
    "save_and_reset",
    "loading_and_non_admin",
    "plan_learning",
    "plan_ready",
    "plan_quarter_prices_with_gap",
    "plan_short_coverage",
    "plan_dst",
    "history",
    "history_missing_and_source_change",
    "production_kw_threshold",
    "plan_fallback",
    "history_auto_refresh",
    "history_no_overlap_and_late_response",
    "history_entry_change",
    "debug_hot_water_section",
    "debug_hot_water_optimisation_kinds",
    "debug_hot_water_production_is_not_claimed",
    "debug_hot_water_expired_request_is_history",
    "debug_sections_keep_user_state",
    "debug_hot_water_missing_stale_and_disabled",
    "debug_export_hot_water",
]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required")
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_hot_water_tab(scenario):
    result = subprocess.run(
        ["node", str(CHECK), scenario],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout
