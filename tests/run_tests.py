#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
财务战略诊断官 · tests/run_tests.py
按 tests/fixtures.json 运行四象限判定与计算用例（10.2 验收测试的一部分）。
用法： python tests/run_tests.py
注意：尚未运行的用例不得在验收记录中标记通过（11.2 节）。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import calculate  # noqa: E402


def close(a, b, tol=1e-9):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * max(1.0, abs(b))


def main():
    with open(os.path.join(HERE, "fixtures.json"), encoding="utf-8") as f:
        fx = json.load(f)
    passed = failed = 0

    def report(ok, name, detail=""):
        nonlocal passed, failed
        if ok:
            passed += 1
        else:
            failed += 1
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")

    for case in fx["quadrant_cases"]:
        got = calculate.classify_quadrant(case.get("x"), case.get("y"))
        exp = case["expect"]
        ok = True
        for k, v in exp.items():
            if k == "note":
                continue
            g = got.get(k)
            if isinstance(v, list):
                ok = ok and (sorted(g) == sorted(v))
            else:
                ok = ok and (g == v)
        report(ok, case["name"], "" if ok else f"got={got}")

    for case in fx["calculation_cases"]:
        res = calculate.compute_report(case["input"])
        hist = res["target"]["history"]
        c = hist[-1]["c"] if hist else {}
        exp = case["expect"]
        ok = True
        detail = []
        for k, v in exp.items():
            if k in ("note",):
                continue
            if k == "quadrant":
                g = res["quadrant"]["quadrant"] if res["quadrant"] else None
                ok = ok and (g == v)
                if g != v:
                    detail.append(f"quadrant got={g} want={v}")
                continue
            g = c.get(k)
            if isinstance(v, dict):
                ok = ok and isinstance(g, dict) and all(g.get(kk) == vv for kk, vv in v.items())
                if not (isinstance(g, dict) and all(g.get(kk) == vv for kk, vv in v.items())):
                    detail.append(f"{k} got={g} want={v}")
                continue
            if not close(g, v):
                ok = ok and False
                detail.append(f"{k} got={g} want={v}")
        report(ok, case["name"], ("; ".join(detail) if detail else ""))

    print(f"\n总计：通过 {passed}，失败 {failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
