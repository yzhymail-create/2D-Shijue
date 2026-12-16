# -*- coding: utf-8 -*-
"""逐块拼接试点结果回归测试：读结果 JSON 断言关键结论。"""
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
    assert all(c["geometry_overall"] == "pass" for c in m["connections"]), k
    assert all(c["checks"]["4_line_number"]["verdict"] == "unknown"
               for c in m["connections"]), k
assert r["overlap_identity"]["A-B"]["diff_px"] == 0
assert [l["tile"] for l in r["order1"]["locked"]] == ["A", "B", "C", "D"]
assert [l["tile"] for l in r["order2"]["locked"]] == ["A", "C", "B", "D"]
print("PASS tilewise pilot regression")
