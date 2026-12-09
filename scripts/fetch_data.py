#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
财务战略诊断官 · scripts/fetch_data.py
数据源适配、缓存、异常重试、来源记录（对应设计方案 V4.3 第 4 章）。

重要边界（4.1 / 4.3 节）：
  - 本脚本不假定任何接口已经可用。联网取数适配器位于 ADAPTERS 说明中，
    需在开发阶段逐一验证接口可用性、权限与频率限制后才能启用；
  - 未验证的适配器只会抛出 NotConfiguredError，绝不返回编造数据；
  - 若运行环境缺少联网权限，应请用户提供报表/数据文件，或仅生成缺项说明，
    不得声称已经完成联网取数。

因此当前可用能力是「本地数据装载与校验」：
    python fetch_data.py input.json --validate     # 校验字段字典、单位、勾稽
    python fetch_data.py --template                # 打印输入 JSON 骨架

输入 JSON 骨架与 calculate.py 一致（见 references/financial_rules.md），
每个字段可写为 {"value":…, "status":…, "source":…, "note":…} 以携带来源。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

# 4.4 节字段字典（开发取数契约）：内部标识 → (含义, 类型, 用途)
FIELD_DICT = {
    "revenue": ("合并营业收入", "amount", "X 必需"),
    "revenue_prev": ("上年合并营业收入", "amount", "X 必需；缺失时可由上一财年 revenue 提供"),
    "operating_profit": ("营业利润", "amount", "Y 必需"),
    "interest_expensed": ("费用化利息", "amount", "Y 必需"),
    "interest_capitalized": ("资本化利息", "amount", "Rd 用途；缺失则费用化代理并标 B"),
    "nonop_net_income": ("非经营净收益（投资收益、利息收入、公允价值变动等）", "amount", "3.1 成对调整"),
    "nonop_assets_0": ("期初非经营资产", "amount", "3.1 成对调整"),
    "nonop_assets_1": ("期末非经营资产", "amount", "3.1 成对调整"),
    "tax_expense": ("所得税费用", "amount", "T_op 代理"),
    "profit_before_tax": ("利润总额", "amount", "T_op 代理"),
    "tax_op": ("经营税率（可核实的正常化税率）", "rate", "NOPAT"),
    "tax_shield": ("税盾适用边际税率", "rate", "WACC"),
    "equity_total_0": ("期初合并所有者权益（含少数股东权益）", "amount", "Y 必需"),
    "equity_total_1": ("期末合并所有者权益", "amount", "Y 必需"),
    "debt_0": ("期初有息负债", "amount", "Y 必需"),
    "debt_1": ("期末有息负债", "amount", "Y 必需"),
    "equity_parent_0": ("期初归母所有者权益", "amount", "X 必需"),
    "equity_parent_1": ("期末归母所有者权益", "amount", "ROE 均值分母 / 课程口径"),
    "net_profit_parent": ("归母净利润", "amount", "X 必需"),
    "dividends_fy": ("归属该财年的普通股现金分红（含中期+年度）", "amount", "X 必需；未知不填零"),
    "market_equity": ("财年末权益总市值", "amount", "WACC 必需"),
    "pb_market": ("财年末市净率（MRQ）", "count", "课程口径：价值实现检验"),
    "close_price": ("财年末未复权收盘价", "amount", "市值核算辅助"),
    "beta": ("月度收益率回归 β", "count", "WACC"),
    "rf": ("财年末10年期国债收益率", "rate", "WACC"),
    "erp": ("市场风险溢价", "rate", "WACC；缺失用课程默认 5.5% 并标注"),
    "rd_market": ("同期边际融资成本", "rate", "WACC 优先"),
    "assets_0": ("期初总资产", "amount", "勾稽/SGR 拆解"),
    "assets_1": ("期末总资产", "amount", "勾稽/SGR 拆解"),
    "liabilities_0": ("期初总负债", "amount", "勾稽"),
    "liabilities_1": ("期末总负债", "amount", "勾稽/资产负债率"),
    "cfo": ("经营活动现金流量净额", "amount", "P1 诊断"),
    "capex": ("购建固定资产、无形资产及其他长期资产支付的现金", "amount", "P1 诊断"),
    "net_profit_total": ("净利润（含少数股东损益）", "amount", "CFO/净利润"),
    "current_assets": ("流动资产", "amount", "P1 偿债"),
    "current_liabilities": ("流动负债", "amount", "P1 偿债"),
    "cash": ("货币资金", "amount", "P1 偿债"),
    "restricted_cash": ("受限资金", "amount", "P1 偿债"),
    "short_debt": ("短期有息债务", "amount", "P1 偿债"),
    "receivables_0": ("应收款（期初）", "amount", "P1 周转"),
    "receivables_1": ("应收款（期末）", "amount", "P1 周转"),
    "inventory_0": ("存货（期初）", "amount", "P1 周转"),
    "inventory_1": ("存货（期末）", "amount", "P1 周转"),
    "cost_of_sales": ("营业成本", "amount", "P1 周转"),
}

# 4.1 节数据来源优先级（拟采用的实现方式，需在开发阶段验证）
ADAPTERS = """
可用性待验证的数据适配器（未验证前不得使用，也不得声称已联网取数）：
  1. 年度财务报表：巨潮资讯网/交易所/公司年报（PDF 或网页），辅以东方财富或 AkShare；
     必须保留财年、报表类型、科目、单位、来源 URL、页码（可得时）。
  2. 现金分红：年报利润分配方案及分红实施公告；区分已实施/已批准/拟议。
  3. 股价与市值：交易所或行情接口；保留日期、复权方式、币种。
  4. 国债收益率与资本成本参数：中国债券信息网等公开来源；保留日期与取数方法。
  5. β：股票与统一市场基准（建议沪深300）月度复权收益率回归，默认 60 个月、最低 24 个有效配对月。
启用步骤：逐一验证接口可用性/权限/频率 → 为每个字段写取数函数 → 记录 source_url 与 retrieved_at
→ 关键指标回溯年报原文 → 复核 4.2 校验规则。
"""


class NotConfiguredError(RuntimeError):
    pass


def fetch_live(source, field):
    """联网取数入口：适配器验证完成前一律拒绝执行（4.3：不得声称已完成联网取数）。"""
    raise NotConfiguredError(
        f"数据适配器未配置/未验证（source={source}, field={field}）。{ADAPTERS}"
    )


def validate_input(inp):
    """4.2 校验规则的取数侧检查：字段字典、状态取值、勾稽、单位一致性。"""
    problems, warns = [], []
    valid_status = {"reported", "derived", "estimated", "missing"}

    def check_rec(rec, where):
        raw = rec.get("raw", rec)
        for key, val in raw.items():
            if key in ("year", "name", "code"):
                continue
            if key not in FIELD_DICT:
                warns.append(f"{where}: 未知字段 {key}（不在 4.4 字段字典中）")
                continue
            if isinstance(val, dict):
                st = val.get("status")
                if st and st not in valid_status:
                    problems.append(f"{where}.{key}: 非法 status={st}")
                if val.get("value") is not None and val.get("source") is None:
                    warns.append(f"{where}.{key}: 缺少 source（4.2 要求保留来源）")
            elif val is not None and not isinstance(val, (int, float)):
                problems.append(f"{where}.{key}: 值应为数值/null/带状态对象")
        # 会计勾稽（4.2）
        def gv(k):
            v = raw.get(k)
            return v.get("value") if isinstance(v, dict) else v
        a, l, e = gv("assets_1"), gv("liabilities_1"), gv("equity_total_1")
        if all(isinstance(x, (int, float)) for x in (a, l, e)):
            if abs(a - (l + e)) > max(0.005 * abs(a), 0.02):
                problems.append(f"{where}: 资产≠负债+权益（差异 {a - (l + e):.4g}）")
        # 分红不得默认为零
        d = raw.get("dividends_fy")
        if isinstance(d, dict) and d.get("value") == 0 and d.get("note") is None:
            warns.append(f"{where}.dividends_fy: 记零需注明“明确公告不分红”（3.3 节）")

    for rec in inp.get("years", []):
        check_rec(rec, f'year {rec.get("year")}')
    for rec in inp.get("peers", []):
        check_rec(rec, f'peer {rec.get("name")}')
    return problems, warns


def template():
    return {
        "status": "real",
        "meta": {"company": "", "code": "", "industry": "", "industry_classification": "",
                 "fiscal_year": None, "currency": "CNY", "amount_unit": "亿元",
                 "scope": "合并报表"},
        "years": [{"year": None, "raw": {
            "revenue": {"value": None, "status": "reported", "source": ""},
            "revenue_prev": {"value": None, "status": "reported", "source": ""},
            "operating_profit": {"value": None, "status": "reported", "source": ""},
            "interest_expensed": {"value": None, "status": "reported", "source": ""},
            "tax_expense": {"value": None, "status": "reported", "source": ""},
            "profit_before_tax": {"value": None, "status": "reported", "source": ""},
            "equity_total_0": {"value": None, "status": "reported", "source": ""},
            "equity_total_1": {"value": None, "status": "reported", "source": ""},
            "debt_0": {"value": None, "status": "reported", "source": ""},
            "debt_1": {"value": None, "status": "reported", "source": ""},
            "equity_parent_0": {"value": None, "status": "reported", "source": ""},
            "net_profit_parent": {"value": None, "status": "reported", "source": ""},
            "dividends_fy": {"value": None, "status": "missing", "source": ""},
            "market_equity": {"value": None, "status": "reported", "source": ""},
            "beta": {"value": None, "status": "estimated", "source": ""},
            "rf": {"value": None, "status": "reported", "source": ""},
            "erp": {"value": None, "status": "estimated", "source": ""},
        }}],
        "peers": [],
        "assumptions": [], "sources": [], "image": None, "analysis": None,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="财务战略诊断官 · 数据装载与校验")
    ap.add_argument("input", nargs="?", help="输入 JSON")
    ap.add_argument("--validate", action="store_true", help="按 4.2 规则校验输入")
    ap.add_argument("--template", action="store_true", help="打印输入 JSON 骨架")
    ap.add_argument("--fetch", metavar="CODE", help="按 A 股代码/简称实时取数（东方财富公开接口）")
    ap.add_argument("--year", type=int, help="分析财年（默认最近已披露完整年度）")
    ap.add_argument("--history", type=int, default=3, help="历史年数（默认 3，可至 5）")
    ap.add_argument("--peers", default="",
                    help="同业代码逗号分隔；填 auto 则按行业板块与营收 0.3—3 倍自动筛选")
    ap.add_argument("--erp", type=float, help="市场风险溢价（默认课程假设 5.5%%，标估算）")
    ap.add_argument("-o", "--output", help="输出 JSON 路径")
    args = ap.parse_args(argv)
    if args.template:
        print(json.dumps(template(), ensure_ascii=False, indent=2))
        return 0
    if args.fetch:
        import eastmoney_api
        year = args.year or _latest_annual_year()
        peers = [p.strip() for p in args.peers.split(",") if p.strip()]
        inp = eastmoney_api.build_input(args.fetch, year, history=args.history,
                                        peers=peers, erp=args.erp)
        problems, warns = validate_input(inp)
        for w in warns:
            print(f"[WARN] {w}")
        for p in problems:
            print(f"[ERROR] {p}")
        text = json.dumps(inp, ensure_ascii=False, indent=2)
        out = args.output or f'input_{inp["meta"]["code"]}_{year}.json'
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"已取数：{out}（{inp['meta']['company']} {year} 财年，{len(inp['years'])} 年历史，"
              f"{len(inp['peers'])} 家同业；错误 {len(problems)}，警告 {len(warns)}）")
        return 1 if problems else 0
    if not args.input:
        ap.error("需要输入 JSON，或使用 --fetch / --template")
    with open(args.input, encoding="utf-8") as f:
        inp = json.load(f)
    problems, warns = validate_input(inp)
    for w in warns:
        print(f"[WARN] {w}")
    for p in problems:
        print(f"[ERROR] {p}")
    print(f"校验完成：错误 {len(problems)}，警告 {len(warns)}")
    return 1 if problems else 0


def _latest_annual_year():
    """默认分析财年：当前年份 - 1（年报在次年 4 月底前披露）。"""
    import datetime as _dt
    today = _dt.date.today()
    return today.year - 1


if __name__ == "__main__":
    sys.exit(main())
