import json
from pathlib import Path


def build_coverage_badge(
    coverage_report_path: Path,
    badge_output_path: Path,
) -> None:
    report_data = json.loads(coverage_report_path.read_text(encoding="utf-8"))
    percent_covered = round(report_data["totals"]["percent_covered"])

    if percent_covered >= 85:
        badge_color = "brightgreen"
    elif percent_covered >= 75:
        badge_color = "yellow"
    else:
        badge_color = "red"

    badge_payload = {
        "schemaVersion": 1,
        "label": "coverage",
        "message": f"{percent_covered}%",
        "color": badge_color,
    }
    badge_output_path.write_text(
        json.dumps(badge_payload, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    build_coverage_badge(
        coverage_report_path=Path("coverage.json"),
        badge_output_path=Path("coverage-badge.json"),
    )
