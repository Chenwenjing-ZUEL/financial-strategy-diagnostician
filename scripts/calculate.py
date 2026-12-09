#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
财务战略诊断官 · scripts/calculate.py
确定性数值计算、边界判定、历史与同业指标校验（对应《Skill详细设计方案V4.3》第三、四、五、六、十章）。

职责边界（8.2 节）：本脚本只负责公式、数字、校验与判定，不生成业务解释和投资建议；
自然语言分析由上层模型按 references/financial_rules.md 的口径生成后放入结果 JSON 的
analysis 字段，由 build_report.py 渲染。

用法：
    python calculate.py <input.json> [-o result.json]
    python calculate.py --selftest          # 运行 10.1 完整算例
    python calculate.py --demo [-o demo.json]  # 生成示例输入对应的结构化结果

约定：
  - 内部运算一律使用未舍入数值；展示舍入由 build_report.py 负责（10.2 节）。
  - 金额单位由 meta.amount_unit 声明（本实现假定各字段单位一致，单位换算由取数层完成）。
  - 每个原始字段可为纯数值（视为 reported）、null（missing）或
    {"value":…, "status":"reported|derived|estimated|missing", "source":…, "note":…}。
  - 缺失不填零：只有业务上确认为零（如明确公告不分红）才允许填 0（3.3 节）。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import sys

# ---------------------------------------------------------------------------
# 常量与工具
# ---------------------------------------------------------------------------

CRITICAL_PP = 0.5          # 临界提示带（百分点），可调（5.2 节）
ERP_COURSE_DEFAULT = 0.055  # 课程演示默认市场风险溢价（3.2 节：缺失时暂设，不冒充实际市场数据）
SCHEMA = "fsm-report-data/4.3"

STATUS_ORDER = {"reported": 0, "derived": 1, "estimated": 2, "missing": 3}


def norm_field(x):
    """把输入字段规范为 {value, status, source, note}。"""
    if x is None:
        return {"value": None, "status": "missing", "source": None, "note": None}
    if isinstance(x, dict):
        v = x.get("value")
        st = x.get("status") or ("derived" if v is not None else "missing")
        if v is None:
            st = "missing"
        return {"value": v, "status": st, "source": x.get("source"), "note": x.get("note")}
    return {"value": x, "status": "reported", "source": None, "note": None}


def getv(raw, key):
    """返回 (value|None, status, source, note)。"""
    f = norm_field(raw.get(key))
    return f["value"], f["status"], f["source"], f["note"]


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


class YearCalc:
    """单个财年的计算上下文：计算值、估算记录、缺失记录、警告。"""

    def __init__(self, rec, prev_revenue=None, prev=None):
        self.rec = rec
        self.year = rec.get("year")
        raw = rec.get("raw", rec)
        self.raw = {k: norm_field(v) for k, v in raw.items()
                    if isinstance(raw, dict) and k not in ("year", "name", "code")}
        self.prev_revenue = prev_revenue
        self.prev = prev  # 上一财年的 YearCalc（用于期初口径核对）
        self.c = {}
        self.missing = []
        self.estimates = []
        self.notes = []
        self.warnings = []

    # -- 取值辅助 ---------------------------------------------------------
    def v(self, key):
        return self.raw.get(key, {"value": None})["value"]

    def need(self, key):
        val, status, source, note = getv(self.raw, key)
        if val is None:
            self.missing.append(key)
        if status == "estimated" and val is not None:
            self.estimates.append(f"{key} 为估算值" + (f"（{note}）" if note else ""))
        return val

    def flag_estimate(self, why):
        if why not in self.estimates:
            self.estimates.append(why)

    def note(self, text):
        if text not in self.notes:
            self.notes.append(text)

    # -- 主计算 -----------------------------------------------------------
    def compute(self):
        r = self.raw
        c = self.c

        op = self.need("operating_profit")
        interest = self.need("interest_expensed")
        nonop_ni = self.v("nonop_net_income")
        if nonop_ni is None:
            nonop_ni = 0.0
            self.flag_estimate("非经营净收益未取得，按未调整保留（简化口径，3.1 节）")

        # ---- 价值创造（3.1）----
        if num(op) and num(interest):
            ebit = op + interest - nonop_ni
            c["ebit"] = ebit
        else:
            ebit = None
            self.missing.append("ebit")

        # 经营税率
        tax_op_direct = self.v("tax_op")
        tax_exp = self.v("tax_expense")
        pbt = self.v("profit_before_tax")
        t_op = None
        t_op_method = None
        if num(tax_op_direct):
            t_op, t_op_method = tax_op_direct, "normal"
        elif num(tax_exp) and num(pbt) and pbt > 0:
            t_op, t_op_method = tax_exp / pbt, "proxy_actual"
            self.flag_estimate("经营税率采用实际所得税费用/利润总额代理（3.1 节）")
        else:
            self.missing.append("tax_op")
            self.note("无法取得有依据的经营税率，NOPAT 不计算")
        c["tax_op"] = t_op
        c["tax_op_method"] = t_op_method

        nopat = ebit * (1 - t_op) if num(ebit) and num(t_op) else None
        c["nopat"] = nopat

        eq0, eq1 = self.need("equity_total_0"), self.need("equity_total_1")
        d0, d1 = self.need("debt_0"), self.need("debt_1")
        na0 = self.v("nonop_assets_0") or 0.0
        na1 = self.v("nonop_assets_1") or 0.0
        if self.v("nonop_assets_0") is None or self.v("nonop_assets_1") is None:
            self.flag_estimate("非经营资产未完整识别，按未调整保留（简化口径，3.1 节）")

        ic0 = eq0 + d0 - na0 if num(eq0) and num(d0) else None
        ic1 = eq1 + d1 - na1 if num(eq1) and num(d1) else None
        c["ic0"], c["ic1"] = ic0, ic1
        ic_avg = (ic0 + ic1) / 2 if num(ic0) and num(ic1) else None
        c["ic_avg"] = ic_avg

        roic = None
        if num(nopat) and num(ic_avg):
            if ic_avg > 0:
                roic = nopat / ic_avg
            else:
                self.note("平均投入资本非正，不计算 ROIC（3.1 节）")
        c["roic"] = roic

        # ---- WACC（3.2）----
        wacc_info = self.compute_wacc(d0, d1, eq1)
        c.update({k: wacc_info[k] for k in
                  ("re", "rd", "wacc", "wacc_e", "wacc_d", "wacc_t_shield", "wacc_method")})

        y_pp = (roic - wacc_info["wacc"]) * 100 if num(roic) and num(wacc_info["wacc"]) else None
        c["y"] = y_pp
        c["eva"] = (nopat - wacc_info["wacc"] * ic_avg) if (num(nopat) and num(ic_avg)
                                                            and num(wacc_info["wacc"])) else None
        # EVA 双公式一致性校验（4.2）
        if num(c["eva"]) and num(y_pp) and num(ic_avg):
            eva2 = y_pp / 100 * ic_avg
            if abs(eva2 - c["eva"]) > 1e-6 * max(1.0, abs(c["eva"])):
                self.warnings.append("EVA 双公式结果不一致，请复核")

        # ---- 增长资金余缺（3.3）----
        rev = self.need("revenue")
        rev_prev = self.v("revenue_prev")
        if rev_prev is None and num(self.prev_revenue):
            rev_prev = self.prev_revenue
            self.note("上年营业收入取上一财年披露值")
        g = rev / rev_prev - 1 if num(rev) and num(rev_prev) and rev_prev > 0 else None
        if g is None:
            self.missing.append("g")
        c["g"] = g

        np_parent = self.need("net_profit_parent")
        div = self.v("dividends_fy")
        if div is None:
            self.missing.append("dividends_fy")
            self.note("现金分红未知，不默认为零；SGR 不计算（3.3 节）")
        eqp0 = self.need("equity_parent_0")

        rr = None
        sgr = None
        if num(np_parent) and num(div):
            if np_parent > 0:
                rr = (np_parent - div) / np_parent
                if div > np_parent:
                    self.note("分红超过当期利润，留存率非常规（3.3 节）")
            else:
                self.note("归母净利润非正，留存率/SGR 公式失效（3.3 节）")
        if num(np_parent) and num(div) and num(eqp0):
            if eqp0 > 0:
                formula = (np_parent - div) / eqp0
                if np_parent <= 0:
                    self.note(f"亏损情形下留存增长公式结果 {formula:.2%} 不用于判断现金余缺（3.3 节）")
                    c["sgr_formula"] = formula
                    sgr = None
                elif div > np_parent:
                    self.note(f"分红超过当期利润，留存增长公式结果 {formula:.2%} 标注为模型非常规，"
                              "不以其机械判断现金余缺（3.3 节）")
                    c["sgr_formula"] = formula
                    sgr = None
                else:
                    sgr = formula
            else:
                self.note("期初归母权益非正，SGR 不计算（3.3 节）")
        c["rr"], c["sgr"] = rr, sgr
        c["x"] = (sgr - g) * 100 if num(sgr) and num(g) else None
        # 普通 ROE 仅作为 SGR 的组成口径，不单独作价值评价（方案第 3 节）
        eqp1 = self.v("equity_parent_1")
        roe = None
        if num(np_parent) and num(eqp0):
            if num(eqp1) and (eqp0 + eqp1) > 0:
                roe = np_parent / ((eqp0 + eqp1) / 2)
                c["roe_basis"] = "平均归母权益"
            elif eqp0 > 0:
                roe = np_parent / eqp0
                c["roe_basis"] = "期初归母权益（期末缺失）"
                self.note("期末归母权益未取得，ROE 以期初权益为分母")
        c["roe"] = roe
        c["r"] = c.get("re")

        # ---- 驱动拆解（3.4）----
        c["margin"] = nopat / rev if num(nopat) and num(rev) and rev > 0 else None
        c["turn"] = rev / ic_avg if num(rev) and num(ic_avg) and ic_avg > 0 else None
        c["nm"] = np_parent / rev if num(np_parent) and num(rev) and rev > 0 else None
        a0, a1 = self.v("assets_0"), self.v("assets_1")
        avg_assets = (a0 + a1) / 2 if num(a0) and num(a1) else None
        if avg_assets is None and num(a1):
            avg_assets = a1
            self.flag_estimate("期初总资产缺失，平均总资产以期末值代理")
        c["avg_assets"] = avg_assets
        c["at"] = rev / avg_assets if num(rev) and num(avg_assets) and avg_assets > 0 else None
        c["lev"] = avg_assets / eqp0 if num(avg_assets) and num(eqp0) and eqp0 > 0 else None

        # ---- 辅助指标（3.4 P1）----
        cfo = self.need("cfo")
        capex = self.need("capex")
        c["cfo"], c["capex"] = cfo, capex
        c["fcf"] = cfo - capex if num(cfo) and num(capex) else None
        liab1, assets1 = self.v("liabilities_1"), self.v("assets_1")
        c["dr"] = liab1 / assets1 if num(liab1) and num(assets1) and assets1 > 0 else None
        ca, cl = self.v("current_assets"), self.v("current_liabilities")
        c["cr"] = ca / cl if num(ca) and num(cl) and cl > 0 else None
        c["cover"] = (ebit / interest) if num(ebit) and num(interest) and interest > 0 else None
        np_total = self.v("net_profit_total")
        denom = np_total if num(np_total) else np_parent
        c["cfo_np"] = cfo / denom if num(cfo) and num(denom) and denom > 0 else None
        c["cfo_np_base"] = "net_profit_total" if num(np_total) else "net_profit_parent"
        c["cash"] = self.v("cash")
        c["restricted_cash"] = self.v("restricted_cash")
        c["short_debt"] = self.v("short_debt")

        # 净有息债务与周转诊断（3.4 辅助指标）
        d1v = self.v("debt_1")
        c["net_debt"] = (d1v - c["cash"]) if num(d1v) and num(c["cash"]) else None
        r0, r1 = self.v("receivables_0"), self.v("receivables_1")
        i0, i1 = self.v("inventory_0"), self.v("inventory_1")
        cos = self.v("cost_of_sales")
        avg_r = (r0 + r1) / 2 if num(r0) and num(r1) else (r1 if num(r1) else None)
        avg_i = (i0 + i1) / 2 if num(i0) and num(i1) else (i1 if num(i1) else None)
        # 周转天数：平均余额 / 流量 × 365（比“余额/收入”更接近方案 3.4 的周转口径）
        c["ar_days"] = avg_r / rev * 365 if num(avg_r) and num(rev) and rev > 0 else None
        c["inv_days"] = avg_i / cos * 365 if num(avg_i) and num(cos) and cos > 0 else None
        c["ar_turn"] = rev / avg_r if num(avg_r) and num(rev) and avg_r > 0 else None
        c["inv_turn"] = cos / avg_i if num(avg_i) and num(cos) and avg_i > 0 else None
        c["wc_days"] = ((c["ar_days"] or 0) + (c["inv_days"] or 0)) \
            if num(c["ar_days"]) or num(c["inv_days"]) else None

        # ---- 勾稽与一致性校验（4.2）----
        self.validate(rev, rev_prev, eq1, liab1, assets1)
        return self

    def compute_wacc(self, d0, d1, eq1):
        """WACC 估算与逐级降级（3.2 节）。"""
        out = {"re": None, "rd": None, "wacc": None,
               "wacc_e": None, "wacc_d": None, "wacc_t_shield": None, "wacc_method": None}
        rf = self.need("rf")
        beta = self.need("beta")
        erp = self.v("erp")
        if not num(erp):
            erp = ERP_COURSE_DEFAULT
            self.flag_estimate(f"市场风险溢价缺失，课程演示暂设 {ERP_COURSE_DEFAULT:.1%}（3.2 节，不冒充实际市场数据）")

        re = None
        if num(rf) and num(beta) and num(erp):
            re = rf + beta * erp
            out["wacc_method"] = "capm"
        out["re"] = re

        # 债务成本
        rd_market = self.v("rd_market")
        avg_debt = None
        if num(d0) and num(d1):
            avg_debt = (d0 + d1) / 2
        elif num(d1):
            avg_debt = d1
            self.flag_estimate("期初有息债务缺失，平均债务以期末值代理")
        rd = None
        if num(rd_market):
            rd = rd_market
            out["wacc_method"] = (out["wacc_method"] or "") + "+marginal_rd"
        elif num(avg_debt) and avg_debt > 0:
            int_exp = self.v("interest_expensed")
            int_cap = self.v("interest_capitalized")
            if num(int_exp) and int_exp > 0:
                rd = (int_exp + (int_cap or 0.0)) / avg_debt
                out["wacc_method"] = (out["wacc_method"] or "") + "+historical_rd_proxy"
                if not num(int_cap):
                    self.flag_estimate("资本化利息缺失，债务成本以费用化利息代理并标 B（3.2 节）")
            elif num(int_exp) and int_exp == 0:
                # 有息负债存在但利息费用为零：不得据此认定债务成本为 0（3.2 节）
                self.note("有息负债存在但费用化利息为零（可能全部资本化），债务成本不可得，不臆造为零")
                self.missing.append("rd")
            else:
                self.missing.append("rd")
        else:
            # 平均债务为零
            if num(d1) and d1 > 0:
                self.note("平均有息债务为零但期末存在债务，需可核实的同期融资利率（3.2 节）")
                self.missing.append("rd")
            else:
                rd = None  # 期末债务为零 → 债务项权重为零
                out["wacc_method"] = (out["wacc_method"] or "") + "+zero_debt"
        out["rd"] = rd

        # 税盾税率
        t_shield = self.v("tax_shield")
        if not num(t_shield):
            t_shield = self.c.get("tax_op")
            if num(t_shield):
                self.flag_estimate("税盾税率未单独取得，暂用经营税率（3.2 节，需单独记录）")
        out["wacc_t_shield"] = t_shield

        # 权益市值
        e_val = self.v("market_equity")
        if not num(e_val):
            if num(eq1):
                e_val = eq1
                self.flag_estimate("权益市值缺失，以账面权益近似并标 B（3.2 节）")
            else:
                self.missing.append("market_equity")
        out["wacc_e"] = e_val
        if num(d1):
            d_val = d1
        else:
            d_val = 0.0
            if num(e_val):
                self.note("期末有息负债未取得，WACC 债务权重按零处理，仅在缺债时提示，不填补数字")
        out["wacc_d"] = d_val

        if num(re) and (d_val == 0 or num(rd)):
            total = (e_val or 0.0) + d_val
            if total > 0:
                w = 0.0
                if e_val:
                    w += e_val / total * re
                if d_val > 0 and num(rd) and num(t_shield):
                    w += d_val / total * rd * (1 - t_shield)
                elif d_val > 0 and num(rd) and not num(t_shield):
                    self.missing.append("tax_shield")
                    out["wacc"] = None
                    return out
                out["wacc"] = w
            else:
                self.missing.append("wacc")
        else:
            if re is None:
                self.note("β/无风险利率缺失，不臆造资本成本（3.2 节）")
            self.missing.append("wacc")
        return out

    def validate(self, rev, rev_prev, eq1, liab1, assets1):
        """4.2 校验规则。"""
        if num(assets1) and num(liab1) and num(eq1):
            diff = abs(assets1 - (liab1 + eq1))
            if diff > max(0.005 * abs(assets1), 0.02):
                self.warnings.append(f"资产=负债+权益 勾稽差异 {diff:.4g}（单位同输入），须重新核对")
        if num(rev) and num(rev_prev) and self.prev is not None:
            prev_rev = self.prev.v("revenue")
            if num(prev_rev) and abs(rev_prev - prev_rev) > 1e-9 * max(1.0, abs(prev_rev)):
                self.warnings.append("本年“上年营业收入”与上一财年披露收入不一致，请核对重述口径")
        # ROIC 拆解一致性
        m, t = self.c.get("margin"), self.c.get("turn")
        roic = self.c.get("roic")
        if num(m) and num(t) and num(roic) and abs(m * t - roic) > 1e-6 * max(1.0, abs(roic)):
            self.warnings.append("ROIC 拆解（利润率×周转率）与直接计算不一致")
        # SGR 四因子一致性
        nm, at, lev, rr = (self.c.get(k) for k in ("nm", "at", "lev", "rr"))
        sgr = self.c.get("sgr")
        if all(num(x) for x in (nm, at, lev, rr)) and num(sgr):
            if abs(nm * at * lev * rr - sgr) > 1e-6 * max(1.0, abs(sgr)):
                self.warnings.append("SGR 四因子拆解与直接计算不一致")

    def as_dict(self):
        return {"year": self.year, "raw": self.raw, "c": self.c,
                "missing": self.missing, "estimates": self.estimates,
                "notes": self.notes, "warnings": self.warnings}


# ---------------------------------------------------------------------------
# 象限判定（5.1、5.2）
# ---------------------------------------------------------------------------

QUADRANTS = {
    "UL": {"label": "增值型现金短缺", "focus": "要钱",
           "desc": "当期资本回报覆盖资本成本，但实际增长超出可持续增长能力",
           "strategy": "先提高经营效率、释放营运资金和合理留存，再评估债务或权益融资"},
    "UR": {"label": "增值型现金剩余", "focus": "花钱或分钱",
           "desc": "当期经营创造经济利润，增长资金能力相对有余",
           "strategy": "评估具有价值创造潜力的投资机会，否则考虑分红、回购或偿债"},
    "LL": {"label": "减损型现金短缺", "focus": "重组或出售",
           "desc": "当期资本回报不足且增长资金压力较大",
           "strategy": "先保障流动性，改善经营、减少低效投入，必要时评估资产剥离"},
    "LR": {"label": "减损型现金剩余", "focus": "省钱、分钱",
           "desc": "当期资本回报不足，理论增长资金有余",
           "strategy": "提高经营回报与资本效率，谨慎再投资，满足约束后再考虑分配或退出"},
}


def classify_quadrant(x_pp, y_pp, critical=CRITICAL_PP):
    """按未舍入数值判定象限；任一维度缺失时只输出可用维度。"""
    res = {"x_pp": x_pp, "y_pp": y_pp, "quadrant": None, "label": None, "focus": None,
           "desc": None, "strategy": None, "boundary": [], "critical": [],
           "complete": False, "notes": []}
    if not num(y_pp):
        res["notes"].append("价值创造维度不可计算，不判完整象限")
    if not num(x_pp):
        res["notes"].append("增长资金维度不可计算，不判完整象限")

    for key, val in (("y", y_pp), ("x", x_pp)):
        if num(val):
            if val == 0:
                res["boundary"].append(key)
            elif abs(val) <= critical:
                res["critical"].append(key)

    if not (num(x_pp) and num(y_pp)):
        return res

    if y_pp > 0:
        row = "U"
    elif y_pp < 0:
        row = "L"
    else:
        row = None
    if x_pp < 0:
        col = "L"
    elif x_pp > 0:
        col = "R"
    else:
        col = None

    if row is None or col is None:
        res["label"] = "边界"
        res["notes"].append("存在恰好为零的差额，位于矩阵边界，不强制归入象限")
        if row and col:
            pass
        res["quadrant"] = None
        return res

    key = row + col
    q = QUADRANTS[key]
    res.update({"quadrant": key, "label": q["label"], "focus": q["focus"],
                "desc": q["desc"], "strategy": q["strategy"], "complete": True})
    return res


# ---------------------------------------------------------------------------
# 触发规则（第七章标准化触发）
# ---------------------------------------------------------------------------

def build_triggers(years, latest_q):
    """依据最新完整财年、可比历史和同业证据生成触发项；缺证据只留核实事项。"""
    trig = []
    if not years:
        return trig
    last = years[-1]
    c = last.c
    hist = years

    def add(evidence, direction, limit):
        trig.append({"evidence": evidence, "direction": direction, "limit": limit})

    y, x = c.get("y"), c.get("x")
    if num(y) and num(x) and y > 0 and x < 0:
        if num(c.get("fcf")) and c["fcf"] < 0:
            add(f"Y={y:+.2f}pp、X={x:+.2f}pp 且简化自由现金流 {c['fcf']:.2g} 为负",
                "先改善内部资金，再评估融资", "X 不直接等于现金缺口")
        else:
            add(f"Y={y:+.2f}pp、X={x:+.2f}pp，经营资金压力待现金流验证",
                "先改善内部资金，再评估融资", "X 不直接等于现金缺口")

    # 应收/存货周转连续下降
    def ratio(rec, num_key, den_key):
        v0, v1 = rec.v(num_key + "_0"), rec.v(num_key + "_1")
        d = rec.v(den_key)
        if num(v0) and num(v1) and num(d) and d > 0 and (v0 + v1) / 2 > 0:
            return d / ((v0 + v1) / 2)
        return None

    recv_turns = [ratio(rec, "receivables", "revenue") for rec in hist]
    inv_turns = [ratio(rec, "inventory", "cost_of_sales") for rec in hist]

    def declining(series):
        vals = [v for v in series if num(v)]
        return len(vals) >= 2 and all(vals[i] >= vals[i + 1] for i in range(len(vals) - 1)) and vals[-1] < vals[0]

    if declining(recv_turns):
        add("应收周转率连续下降", "核查回款、信用政策", "排除季节性、战略备货及业务结构变化")
    if declining(inv_turns):
        add("存货周转率连续下降", "核查库存与采购安排", "排除季节性、战略备货及业务结构变化")

    if num(c.get("fcf")) and c["fcf"] < 0:
        add(f"CFO−资本开支 = {c['fcf']:.2g} 为负", "审查投资节奏、留存政策及现金预算", "不机械削减优质项目")

    dr, cover, short = c.get("dr"), c.get("cover"), c.get("short_debt")
    if num(dr) and dr > 0.6:
        add(f"资产负债率 {dr:.1%}", "谨慎增加债务，评估替代资金", "不凭单一指标认定融资空间")
    if num(cover) and cover < 5:
        add(f"利息保障倍数 {cover:.2f} 倍", "核查再融资与偿债安排", "不凭单一指标认定融资空间")
    if num(short) and num(c.get("cash")) and short > c["cash"]:
        add(f"短期有息债务 {short:.2g} 高于在手现金 {c['cash']:.2g}",
            "核查债务到期计划与授信", "需核实授信、契约与现金预算")

    # 连续至少两个可比财年 Y<0
    yseries = [(rec.year, rec.c.get("y")) for rec in hist]
    neg = [t for t in yseries if num(t[1]) and t[1] < 0]
    if len(neg) >= 2:
        yrs = "、".join(str(t[0]) for t in neg)
        add(f"{yrs} 年 Y<0（价值减损持续）", "评估经营调整或重组方向",
            "需结合未来经营前景及业务明细，不能直接决定出售")

    if num(y) and y < 0 and num(x) and x > 0:
        add("理论现金剩余且价值减损", "评估投资、偿债或分配前先核查受限现金与可分配利润",
            "核实可分配利润、契约和未来支出")
    return trig


# ---------------------------------------------------------------------------
# EVA 变化归因（6.1 固定替代顺序）
# ---------------------------------------------------------------------------

def eva_attribution(prev_calc, cur_calc):
    p, c = prev_calc.c, cur_calc.c
    need = (p.get("roic"), p.get("wacc"), p.get("ic_avg"),
            c.get("roic"), c.get("wacc"), c.get("ic_avg"), p.get("eva"), c.get("eva"))
    if not all(num(v) for v in need):
        return None
    roic0, wacc0, ic0, roic1, wacc1, ic1, eva0, eva1 = need
    row = {
        "from_year": prev_calc.year, "to_year": cur_calc.year,
        "eva0": eva0, "eva1": eva1,
        "roic_contrib": (roic1 - roic0) * ic0,
        "wacc_contrib": -(wacc1 - wacc0) * ic0,
        "scale_contrib": (ic1 - ic0) * (roic1 - wacc1),
    }
    total = row["roic_contrib"] + row["wacc_contrib"] + row["scale_contrib"]
    if abs(total - (eva1 - eva0)) > 1e-6 * max(1.0, abs(eva1 - eva0)):
        row["check_warning"] = "归因三项之和与 EVA 变化不一致，请复核"
    return row


# ---------------------------------------------------------------------------
# 数据质量分级（4.3）
# ---------------------------------------------------------------------------

def revenue_cagr(years, max_span=3):
    """近 N 年营业收入复合增长率（3.4 节辅助指标，不参与象限判定）。"""
    pts = []
    for yc in years:
        v = yc.v("revenue")
        if num(v) and v > 0:
            pts.append((yc.year, v))
    pts.sort()
    if len(pts) < 2:
        return None
    span = min(max_span, len(pts) - 1)
    (y0, v0), (y1, v1) = pts[-1 - span], pts[-1]
    if not y0 or y1 == y0 or v0 <= 0:
        return None
    return {"value": (v1 / v0) ** (1.0 / (y1 - y0)) - 1,
            "span_years": y1 - y0, "from_year": y0, "to_year": y1}


def grade_report(years, validations_failed):
    reasons = []
    if not years:
        return "D", ["无可用财年数据"]
    last = years[-1]
    y_ok = num(last.c.get("y"))
    x_ok = num(last.c.get("x"))
    estimates = [e for rec in years for e in rec.estimates]
    if validations_failed:
        return "D", ["勾稽校验未通过，核心财报数据不可靠"]
    if not y_ok and not x_ok:
        return "D", ["两轴核心数据均缺失"]
    if not y_ok or not x_ok:
        reasons.append("仅一轴可计算，按 C 级输出可靠维度")
        return "C", reasons + estimates[:3]
    if estimates:
        reasons.append("个别参数使用有依据的代理或估算（标 B）")
        return "B", reasons + estimates[:5]
    return "A", ["两轴核心数据齐全，WACC 参数可追溯（WACC 仍为估算）"]


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def compute_report(inp):
    meta_in = inp.get("meta", {})
    years_in = inp.get("years", [])
    peers_in = inp.get("peers", [])

    years, prev_calc, prev_rev = [], None, None
    for rec in sorted(years_in, key=lambda r: r.get("year", 0)):
        yc = YearCalc(rec, prev_revenue=prev_rev, prev=prev_calc).compute()
        years.append(yc)
        prev_calc = yc
        prev_rev = yc.v("revenue")

    peers = []
    for rec in peers_in:
        yc = YearCalc(rec).compute()
        yc.name = rec.get("name")
        yc.code = rec.get("code")
        peers.append(yc)

    latest = years[-1] if years else None
    quad = classify_quadrant(latest.c.get("x"), latest.c.get("y")) if latest else None
    cagr = revenue_cagr(years)

    # 同业统计（有效样本中位数）
    def median(vals):
        vals = sorted(v for v in vals if num(v))
        n = len(vals)
        if n == 0:
            return None
        return vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2

    peer_stats = {"n": len(peers)}
    for key in ("roic", "wacc", "y", "x", "sgr", "g", "margin", "turn", "nm", "at", "lev", "rr"):
        peer_stats[key] = median([p.c.get(key) for p in peers])

    attribution = []
    for i in range(1, len(years)):
        row = eva_attribution(years[i - 1], years[i])
        if row:
            attribution.append(row)

    validations_failed = any("勾稽差异" in w for yc in years for w in yc.warnings)
    grade, grade_reasons = grade_report(years, validations_failed)
    triggers = build_triggers(years, quad)

    warnings = [f"{yc.year}：{w}" for yc in years for w in yc.warnings]
    warnings += [f"{getattr(p, 'name', '')} {p.year}：{w}" for p in peers for w in p.warnings]

    def year_out(yc):
        d = yc.as_dict()
        if getattr(yc, "name", None):
            d["name"] = yc.name
        if getattr(yc, "code", None):
            d["code"] = yc.code
        return d

    result = {
        "schema": SCHEMA,
        "status": inp.get("status", "real"),
        "meta": {
            "company": meta_in.get("company"),
            "code": meta_in.get("code"),
            "industry": meta_in.get("industry"),
            "industry_classification": meta_in.get("industry_classification"),
            "fiscal_year": meta_in.get("fiscal_year") or (latest.year if latest else None),
            "currency": meta_in.get("currency", "CNY"),
            "amount_unit": meta_in.get("amount_unit", "亿元"),
            "scope": meta_in.get("scope", "合并报表"),
            "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
            "data_grade": grade,
            "grade_reasons": grade_reasons,
            "warnings": warnings,
            "critical_band_pp": CRITICAL_PP,
        },
        "target": {"name": meta_in.get("company"), "cagr": cagr,
                   "history": [year_out(yc) for yc in years]},
        "peers": [year_out(p) for p in peers],
        "peer_stats": peer_stats,
        "quadrant": quad,
        "attribution": attribution,
        "triggers": triggers,
        "assumptions": inp.get("assumptions", []),
        "sources": inp.get("sources", []),
        "image": inp.get("image"),
        "analysis": inp.get("analysis"),
    }
    return result


# ---------------------------------------------------------------------------
# 自测：10.1 完整数值案例（虚构制造企业）
# ---------------------------------------------------------------------------

def demo_input():
    """10.1 算例原始数据（单位：亿元）。"""
    return {
        "status": "synthetic",
        "meta": {"company": "示例制造企业（虚构算例）", "code": "N/A", "industry": "工业设备制造",
                 "fiscal_year": 2025, "amount_unit": "亿元"},
        "years": [
            {"year": 2025,
             "raw": {
                 "revenue": 65.0, "revenue_prev": 50.0,
                 "operating_profit": 8.0, "interest_expensed": 0.5,
                 "nonop_net_income": 0.0, "tax_expense": 1.2, "profit_before_tax": 8.0,
                 "tax_op": 0.15, "tax_shield": 0.15,
                 "equity_total_0": 26.0, "equity_total_1": 30.0,
                 "debt_0": 10.0, "debt_1": 10.0,
                 "nonop_assets_0": 3.0, "nonop_assets_1": 5.0,
                 "equity_parent_0": 26.0, "net_profit_parent": 6.8,
                 "dividends_fy": 2.8,
                 "market_equity": 100.0, "beta": 1.1, "rf": 0.025, "erp": 0.055,
                 "interest_capitalized": 0.0,
                 "assets_0": 51.0, "assets_1": 60.0,
                 "liabilities_1": 30.0,
                 "cfo": 5.4, "capex": 7.1,
             }},
        ],
        "peers": [],
        "assumptions": ["可扣除非经营现金均为已识别的无息闲置资金，对应收益为零",
                        "非经营净收益及资本化利息为零，无少数股东权益、受限资金或其他特殊事项",
                        "经营与税盾税率均为 15%，数值与市场参数均为课程假设"],
    }


def run_selftest():
    """10.1 算例复算校验（10.2 节禁止用舍入值继续计算，断言用容差）。"""
    res = compute_report(demo_input())
    y = res["target"]["history"][-1]["c"]
    checks = [
        ("EBIT", y["ebit"], 8.50),
        ("NOPAT", y["nopat"], 7.225),
        ("IC_avg", y["ic_avg"], 34.0),
        ("ROIC", y["roic"], 0.2125),
        ("Re", y["re"], 0.0855),
        ("Rd", y["rd"], 0.05),
        ("WACC", y["wacc"], 0.081590909090909),
        ("Y(pp)", y["y"], 13.0909090909091),
        ("EVA", y["eva"], 4.450909090909),
        ("g", y["g"], 0.30),
        ("RR", y["rr"], 0.588235294117647),
        ("SGR", y["sgr"], 0.153846153846154),
        ("X(pp)", y["x"], -14.6153846153846),
    ]
    ok = True
    for name, got, want in checks:
        passed = num(got) and abs(got - want) <= 1e-9 * max(1.0, abs(want))
        ok = ok and passed
        print(f"[{'PASS' if passed else 'FAIL'}] {name}: got={got} want={want}")
    q = res["quadrant"]
    q_ok = q["quadrant"] == "UL" and q["focus"] == "要钱"
    ok = ok and q_ok
    print(f"[{'PASS' if q_ok else 'FAIL'}] quadrant: {q['label']} / {q['focus']}")
    print(f"grade = {res['meta']['data_grade']}")
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description="财务战略诊断官 · 确定性计算脚本")
    ap.add_argument("input", nargs="?", help="输入 JSON（结构见 references/financial_rules.md）")
    ap.add_argument("-o", "--output", help="结果 JSON 输出路径（默认打印到标准输出）")
    ap.add_argument("--selftest", action="store_true", help="运行 10.1 算例自测")
    ap.add_argument("--demo", action="store_true", help="输出 10.1 算例的示例输入 JSON")
    args = ap.parse_args(argv)

    if args.selftest:
        return run_selftest()
    if args.demo:
        text = json.dumps(demo_input(), ensure_ascii=False, indent=2)
        if args.output:
            open(args.output, "w", encoding="utf-8").write(text)
        else:
            print(text)
        return 0
    if not args.input:
        ap.error("需要输入 JSON，或使用 --selftest / --demo")
    with open(args.input, encoding="utf-8") as f:
        inp = json.load(f)
    result = compute_report(inp)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        open(args.output, "w", encoding="utf-8").write(text)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
