import json, re, io, sys
proto = r"C:\Users\gzh\Documents\deepseek-harness\default-workspace\财务战略诊断官\assets\report_template_v4.3_prototype.html"
t = io.open(proto, encoding="utf-8").read()
m = re.search(r'<script id="report-data" type="application/json">(.*?)</script>', t, re.S)
d = json.loads(m.group(1))
def maprec(r, name=None):
    raw = {
        "revenue": r["rev"], "revenue_prev": r["prev"],
        "operating_profit": r["op"], "interest_expensed": r["interest"],
        "interest_capitalized": r.get("interest_capitalized", 0),
        "nonop_net_income": r.get("nonop_net_income", 0),
        "tax_op": r["tax"], "tax_shield": r["tax"],
        "equity_total_0": r["eq0"], "equity_total_1": r["eq1"],
        "debt_0": r.get("debt0", r["debt"]), "debt_1": r["debt"],
        "nonop_assets_0": r.get("noncash0", 0), "nonop_assets_1": r.get("noncash", 0),
        "equity_parent_0": r["eq0"], "net_profit_parent": r["np"], "dividends_fy": r["div"],
        "market_equity": r["market"], "beta": r["beta"], "rf": r["rf"], "erp": r["erp"],
        "assets_0": r.get("assets0"), "assets_1": r["assets"],
        "liabilities_0": r.get("liabilities0"), "liabilities_1": r["liabilities"],
        "cfo": r["cfo"], "capex": r["capex"],
        "current_assets": r["ca"], "current_liabilities": r["cl"],
        "cash": r["cash"], "short_debt": r["short"],
    }
    rec = {"year": r["year"], "raw": raw}
    if name: rec["name"] = name
    return rec
inp = {
  "status": "synthetic",
  "meta": {"company": "华衡智造（虚构演示）", "code": "N/A", "industry": "工业设备制造",
           "fiscal_year": 2025, "amount_unit": "亿元", "scope": "合并报表"},
  "years": [maprec(r) for r in d["history"]],
  "peers": [maprec(r, r["name"]) for r in d["peers"]],
  "assumptions": [d.get("assumptions","")],
  "sources": [],
  "image": None,
  "analysis": None
}
io.open(r"C:\Users\gzh\Documents\deepseek-harness\default-workspace\财务战略诊断官\examples\input_demo_rich.json", "w", encoding="utf-8").write(json.dumps(inp, ensure_ascii=False, indent=1))
print("years:", len(inp["years"]), "peers:", len(inp["peers"]))
