# -*- coding: utf-8 -*-
"""逐块拼接试点结果回归测试（2026-12-16 GPT 复审四 P1 修正后语义）。"""
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
r = json.loads((ROOT / "qa/tilewise_pilot_20261216/tilewise_pilot_result_20261216.json")
               .read_text(encoding="utf-8"))
assert r["orders_consistent"] is True
expect = {"A-B": 11, "A-C": 2, "B-D": 25, "C-D": 19}
for k, n in expect.items():
    m = r["boundaries"][k]
    assert len(m["connections"]) == n, (k, len(m["connections"]))
    assert not m["missing"] and not m["unexpected"] and not m["contention"], k
    for c in m["connections"]:
        assert c["checks"]["4_line_number"]["verdict"] == "unknown", k
        assert "ink_px_from" in c["checks"]["3_ink_continuity"], k
        assert "contention_n" in c["checks"]["5_uniqueness"], k
        assert "missing_n" in c["checks"]["6_completeness"], k
        if c["checks"]["7_table_symbol"]["is_wire_connection"]:
            assert c["geometry_overall"] == "pass", (k, c)
assert r["wire_connections"] == {"A-B": 5, "A-C": 0, "B-D": 3, "C-D": 10}
assert sum(r["classification_counts"][k]["axis_aligned_straight"] for k in expect) == 33
assert sum(r["classification_counts"][k]["text_stroke"] for k in expect) == 3
for k in expect:
    assert r["negative_controls"][k]["shift_5units"]["detected"] is True, k
    assert r["negative_controls"][k]["delete_one"]["detected"] is True, k
assert r["overlap_identity"]["A-B"]["diff_px"] == 0
assert [l["tile"] for l in r["order1"]["locked"]] == ["A", "B", "C", "D"]
assert [l["tile"] for l in r["order2"]["locked"]] == ["A", "C", "B", "D"]
print("PASS tilewise pilot regression (4 P1 fixed semantics)")
