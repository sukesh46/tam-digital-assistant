"""Phase 6 — prove build_helpers against 1-row and 40-row fixtures; write decks."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPERS = ROOT / "skills" / "qbr-deck-builder" / "scripts" / "build_helpers.py"
TEMPLATE = ROOT / "skills" / "qbr-deck-builder" / "assets" / "template.pptx"
OUT = ROOT / "out" / "phase6"


def _load():
    spec = importlib.util.spec_from_file_location("build_helpers_prove", HELPERS)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    bh = _load()

    # --- 1-row fixture ---
    bh.start_deck(str(TEMPLATE))
    rows1 = [["373949235677", "ap-south-1", "i-abc", "t3.micro", "running"]]
    headers = ["Account", "Region", "Instance", "Type", "State"]
    slides1 = bh.slide_table_paged("Compute inventory", headers, rows1, source="EC2")
    path1 = OUT / "fixture_1row.pptx"
    bh.save_deck(str(path1))
    report1 = json.loads(bh.check_deck())
    (OUT / "fixture_1row_check.json").write_text(
        json.dumps(report1, indent=2), encoding="utf-8"
    )

    # --- 40-row fixture ---
    bh.start_deck(str(TEMPLATE))
    rows40 = [
        [f"acct-{i:02d}", "ap-south-1", f"i-{i:04d}", "t3.micro", "running"]
        for i in range(40)
    ]
    slides40 = bh.slide_table_paged(
        "Compute inventory", headers, rows40, source="EC2", max_pages=10
    )
    form = bh.choose_form(
        {"has_data": True, "row_count": 40, "categories_count": 40}, "lookup"
    )
    path40 = OUT / "fixture_40row.pptx"
    bh.save_deck(str(path40))
    report40 = json.loads(bh.check_deck())
    (OUT / "fixture_40row_check.json").write_text(
        json.dumps(
            {
                "choose_form": form,
                "pages": len(slides40),
                "check_deck": report40,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # Count body rows in the 40-row deck
    body = 0
    for s in slides40:
        for sh in s.shapes:
            if sh.has_table:
                body += len(sh.table.rows) - 1
                break

    print("=== Phase 6 helper proof ===")
    print(f"1-row:  pages={len(slides1)}  wrote={path1}")
    print(f"40-row: pages={len(slides40)} body_rows={body} choose_form={form}")
    print(f"        wrote={path40}")
    print(f"40-row check_deck issues={report40['issues']}")
    if body != 40 or form != "table" or report40["issues"]:
        print("PROOF FAILED")
        return 1
    print("PROOF OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
