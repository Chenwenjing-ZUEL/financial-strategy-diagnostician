#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
财务战略诊断官 · scripts/build_report.py
将 calculate.py 输出的结构化结果填入 assets/report_template.html，生成单文件离线 HTML 报告。

职责边界（8.2 / 9.4 节）：
  - 只负责展示计算结果与已审核的分析文本，不自行发明数字；
  - 缺失数据一律显示“未取得/不适用”，不填零、不编造内容；
  - 图表为原生 SVG，不依赖外部 CDN；模板样式沿用配套 V4.3 专业投研版；
  - analysis 字段（自然语言结论与建议）由上层模型生成，缺失时仅输出确定性事实性文案。

用法：
    python build_report.py result.json [-o 报告.html] [--template 模板路径]

输出文件命名（1.3 节）：企业名称_财务战略诊断_财年.html
"""
from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_TEMPLATE = os.path.join(HERE, "..", "assets", "report_template.html")

CRITICAL_PP = 0.5
TARGET_COLOR = "#126779"
PEER_COLOR = "#71889e"
# 配色统一到设计方案 9.2：价值=青绿 #176F72，资金=香槟金 #A98B56
X_COLOR = "#A98B56"
Y_COLOR = "#176F72"
TURN_COLOR = "#6b7b85"

# ---------------------------------------------------------------------------
# 格式化（10.2：看板两位小数；附录保留来源精度；缺失不填零）
# ---------------------------------------------------------------------------


def esc(s):
    return html.escape("" if s is None else str(s), quote=True)


def f_amt(v):
    if v is None or not isinstance(v, (int, float)):
        return "未取得"
    return f"{v:,.2f}"


def f_pct(v):
    if v is None or not isinstance(v, (int, float)):
        return "未取得"
    return f"{v * 100:.2f}%"


def f_pp(v):
    if v is None or not isinstance(v, (int, float)):
        return "未取得"
    return f"{v:+.2f} pp"


def f_x(v):
    if v is None or not isinstance(v, (int, float)):
        return "未取得"
    return f"{v:.2f}"


def f_raw(v, kind="amount"):
    """附录原始精度展示：不丢有效位（如 4.335）。"""
    if v is None:
        return "未取得"
    if kind == "rate":
        return f"{v * 100:.2f}%"
    if kind == "count":
        return f"{v:.4f}".rstrip("0").rstrip(".")
    return f"{v:.4f}".rstrip("0").rstrip(".")


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def f_unit(v, suffix):
    """缺失值不拼接单位（显示“未取得”）。"""
    return f"{f_x(v)} {suffix}" if is_num(v) else "未取得"


# ---------------------------------------------------------------------------
# SVG 组件
# ---------------------------------------------------------------------------

def nice_step(span, target=5):
    if span <= 0:
        return 1.0
    raw = span / target
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def matrix_svg(points, mode="single", aria="财务战略矩阵"):
    """points: [{x, y, label, role: target|peer|history, tip}]（x、y 为百分点）。
    横轴 X = SGR − g，纵轴 Y = ROIC − WACC；左上要钱、右上花钱或分钱、
    左下重组或出售、右下省钱、分钱（9.2 节位置固定）。"""
    pts = [p for p in points if is_num(p.get("x")) and is_num(p.get("y"))]
    if not pts:
        return '<div class="note">无可作图的有效点位（缺失维度不补零）。</div>'

    max_x = max([abs(p["x"]) for p in pts] + [2.0])
    max_y = max([abs(p["y"]) for p in pts] + [2.0])
    step_x = nice_step(2 * max_x, 4)
    step_y = nice_step(2 * max_y, 4)
    xr = math.ceil(max_x / step_x) * step_x
    yr = math.ceil(max_y / step_y) * step_y

    X0, X1, Y0, Y1 = 78.0, 638.0, 35.0, 335.0          # 绘图区
    ZPX, ZPY = (X0 + X1) / 2, (Y0 + Y1) / 2            # 零点（对称刻度）

    def px(x):
        return ZPX + x * (X1 - X0) / (2 * xr)

    def py(y):
        return ZPY - y * (Y1 - Y0) / (2 * yr)

    s = []
    s.append(f'<svg aria-label="{esc(aria)}" class="chart" role="img" viewBox="0 0 710 390">')
    s.append('<defs><marker id="arrowTraj" markerheight="8" markerwidth="8" orient="auto" '
             'refx="7" refy="3"><path d="M0,0 L7,3 L0,6" fill="#256e80"></path></marker></defs>')
    # 四象限底色（低饱和）
    s.append(f'<rect fill="#e6f0fa" height="{ZPY - Y0:.0f}" width="{ZPX - X0:.0f}" x="{X0:.0f}" y="{Y0:.0f}"></rect>')
    s.append(f'<rect fill="#e4f3ec" height="{ZPY - Y0:.0f}" width="{X1 - ZPX:.0f}" x="{ZPX:.0f}" y="{Y0:.0f}"></rect>')
    s.append(f'<rect fill="#f7e9e6" height="{Y1 - ZPY:.0f}" width="{ZPX - X0:.0f}" x="{X0:.0f}" y="{ZPY:.0f}"></rect>')
    s.append(f'<rect fill="#fbf0dc" height="{Y1 - ZPY:.0f}" width="{X1 - ZPX:.0f}" x="{ZPX:.0f}" y="{ZPY:.0f}"></rect>')
    # 临界带（±0.5 pp）
    bx = CRITICAL_PP * (X1 - X0) / (2 * xr)
    by = CRITICAL_PP * (Y1 - Y0) / (2 * yr)
    s.append(f'<rect fill="#fff" height="{Y1 - Y0:.1f}" opacity=".55" width="{2 * bx:.1f}" '
             f'x="{ZPX - bx:.1f}" y="{Y0:.0f}"></rect>')
    s.append(f'<rect fill="#fff" height="{2 * by:.1f}" opacity=".55" width="{X1 - X0:.1f}" '
             f'x="{X0:.0f}" y="{ZPY - by:.1f}"></rect>')
    # 网格与刻度
    v = -xr
    while v <= xr + 1e-9:
        xx = px(v)
        s.append(f'<path d="M{xx:.1f} {Y0:.0f}V{Y1:.0f}" stroke="#78909c" stroke-opacity=".2"></path>')
        s.append(f'<text class="tick" text-anchor="middle" x="{xx:.1f}" y="{Y1 + 16:.0f}">'
                 f'{v:+.0f}</text>')
        v += step_x
    v = -yr
    while v <= yr + 1e-9:
        yy = py(v)
        s.append(f'<path d="M{X0:.0f} {yy:.1f}H{X1:.0f}" stroke="#78909c" stroke-opacity=".25"></path>')
        s.append(f'<text class="tick" text-anchor="end" x="{X0 - 11:.0f}" y="{yy + 4:.1f}">'
                 f'{v:+.0f}</text>')
        v += step_y
    s.append(f'<path d="M{ZPX:.0f} {Y0:.0f}V{Y1:.0f} M{X0:.0f} {ZPY:.0f}H{X1:.0f}" '
             'stroke="#657786" stroke-width="1.3"></path>')
    s.append('<text class="axis" x="82" y="20">ROIC − WACC（百分点）</text>')
    s.append(f'<text class="axis" text-anchor="middle" x="{ZPX:.0f}" y="379">'
             'SGR − 实际销售增长率（百分点）</text>')
    # 象限名称与决策重心（位置固定）
    s.append(f'<text class="quad" x="{X0 + 12:.0f}" y="{Y0 + 18:.0f}">增值型现金短缺</text>')
    s.append(f'<text class="tick" x="{X0 + 12:.0f}" y="{Y0 + 35:.0f}">要钱</text>')
    s.append(f'<text class="quad" x="{ZPX + 13:.0f}" y="{Y0 + 18:.0f}">增值型现金剩余</text>')
    s.append(f'<text class="tick" x="{ZPX + 13:.0f}" y="{Y0 + 35:.0f}">花钱或分钱</text>')
    s.append(f'<text class="quad" x="{X0 + 12:.0f}" y="{ZPY + 19:.0f}">减损型现金短缺</text>')
    s.append(f'<text class="tick" x="{X0 + 12:.0f}" y="{ZPY + 36:.0f}">重组或出售</text>')
    s.append(f'<text class="quad" x="{ZPX + 13:.0f}" y="{ZPY + 19:.0f}">减损型现金剩余</text>')
    s.append(f'<text class="tick" x="{ZPX + 13:.0f}" y="{ZPY + 36:.0f}">省钱、分钱</text>')

    # 历史轨迹箭头
    if mode == "history":
        seq = [p for p in pts if p.get("role") == "history"]
        seq.sort(key=lambda p: p.get("year") or 0)
        for a, b in zip(seq, seq[1:]):
            s.append(f'<path d="M{px(a["x"]):.1f} {py(a["y"]):.1f} L{px(b["x"]):.1f} {py(b["y"]):.1f}" '
                     'fill="none" marker-end="url(#arrowTraj)" stroke="#256e80" stroke-width="2.4"></path>')

    for p in pts:
        xx, yy = px(p["x"]), py(p["y"])
        tip = p.get("tip") or f'{p["label"]}｜X {p["x"]:+.2f} pp｜Y {p["y"]:+.2f} pp'
        if p.get("role") == "target":
            s.append(f'<circle cx="{xx:.1f}" cy="{yy:.1f}" fill="{TARGET_COLOR}" opacity=".16" r="14"></circle>')
        color = TARGET_COLOR if p.get("role") == "target" else PEER_COLOR
        r = 7 if p.get("role") == "target" else 5
        s.append(f'<g class="point" data-tip="{esc(tip)}" tabindex="0">'
                 f'<title>{esc(tip)}</title>'
                 f'<circle cx="{xx:.1f}" cy="{yy:.1f}" fill="{color}" r="{r}" stroke="white" stroke-width="2"></circle>'
                 f'<text class="pointlabel" x="{xx + 12:.1f}" y="{yy - 10:.1f}">{esc(p["label"])}</text></g>')
    s.append("</svg>")
    return "".join(s)


def turn_points(data):
    """识别 Y、X 跨零的年份（设计方案 6.1：标记关键转折）。data = [(year, x, y)]"""
    out = []
    for i in range(1, len(data)):
        _, x0, y0 = data[i - 1]
        yr, x1, y1 = data[i]
        tags = []
        if is_num(y0) and is_num(y1) and (y0 > 0) != (y1 > 0):
            tags.append("Y" + ("转正" if y1 > 0 else "转负"))
        if is_num(x0) and is_num(x1) and (x0 > 0) != (x1 > 0):
            tags.append("X" + ("转右" if x1 > 0 else "转左"))
        if tags:
            out.append((i, tags, yr))
    return out


def line_chart_svg(years):
    """X、Y 年度折线（两轴年度变化，单位 pp）。"""
    data = [(y["year"], y["c"].get("x"), y["c"].get("y")) for y in years]
    data = [(yr_, x, y) for yr_, x, y in data if is_num(x) or is_num(y)]
    if len(data) < 2:
        return '<div class="note">有效历史年份不足，不绘制年度折线。</div>'
    vals = [v for _, x, y in data for v in (x, y) if is_num(v)]
    maxabs = max([abs(v) for v in vals] + [2.0])
    step = nice_step(2 * maxabs, 4)
    yr_ = math.ceil(maxabs / step) * step
    X0, X1, Y0, Y1 = 60.0, 600.0, 15.0, 195.0
    ZY = (Y0 + Y1) / 2

    def py(v):
        return ZY - v * (Y1 - Y0) / (2 * yr_)

    xs = [X0 + (i + 1) * (X1 - X0) / (len(data) + 1) for i in range(len(data))]
    s = ['<svg class="chart" viewBox="0 0 640 230">']
    s.append(f'<path d="M{X0:.0f} {Y0:.0f}V{Y1:.0f}H{X1:.0f}" fill="none" stroke="#a8b5bf"></path>')
    v = -yr_
    while v <= yr_ + 1e-9:
        yy = py(v)
        s.append(f'<path d="M{X0:.0f} {yy:.1f}H{X1:.0f}" stroke="#dce3e9"></path>')
        s.append(f'<text class="tick" text-anchor="end" x="50" y="{yy + 4:.1f}">{v:+.0f}</text>')
        v += step
    for key, color in (("y", Y_COLOR), ("x", X_COLOR)):
        pts = " ".join(f"{xx:.1f},{py(val):.1f}"
                       for (xx, (_, x, y)) in zip(xs, data)
                       for val in [x if key == "x" else y] if is_num(val))
        if pts:
            s.append(f'<polyline fill="none" points="{pts}" stroke="{color}" stroke-width="2.4"></polyline>')
    for idx, tags, yr0 in turn_points(data):
        if idx < len(xs):
            xx = xs[idx]
            s.append(f'<path d="M{xx:.1f} {Y0:.0f}V{Y1:.0f}" stroke="{TURN_COLOR}" stroke-width="1"'
                     f' stroke-dasharray="3 3" opacity=".75">'
                     f'<title>{yr0} 年关键转折：{"/".join(tags)}</title></path>')
    for (xx, (yr0, x, y)) in zip(xs, data):
        s.append(f'<text class="tick" text-anchor="middle" x="{xx:.1f}" y="215">{yr0}</text>')
        for val, color in ((y, Y_COLOR), (x, X_COLOR)):
            if is_num(val):
                s.append(f'<g class="point" data-tip="{yr0}｜{"Y" if color == Y_COLOR else "X"} {val:+.2f} pp" tabindex="0">'
                         f'<title>{yr0}：{val:+.2f} pp</title>'
                         f'<circle cx="{xx:.1f}" cy="{py(val):.1f}" fill="{color}" r="5" stroke="white" stroke-width="2"></circle></g>')
    s.append("</svg>")
    return "".join(s)


def bar(label, value_text, frac):
    frac = max(0.0, min(100.0, frac * 100 if frac <= 1.01 else frac))
    return (f'<div class="barrow"><span>{esc(label)}</span>'
            f'<div class="track"><i style="width:{frac:.1f}%"></i></div>'
            f'<b>{esc(value_text)}</b></div>')


def bars_scale(values):
    vals = [v for v in values if is_num(v)]
    if not vals:
        return 1.0
    m = max(abs(v) for v in vals)
    return m if m > 0 else 1.0


# ---------------------------------------------------------------------------
# 表格
# ---------------------------------------------------------------------------

def table(headers, rows):
    h = "".join(f"<th>{esc(x)}</th>" for x in headers)
    b = []
    for r in rows:
        b.append("<tr>" + "".join(f"<td>{c if isinstance(c, str) and c.startswith('<') else esc(c)}</td>"
                                  for c in r) + "</tr>")
    return (f'<div class="tablewrap"><table><thead><tr>{h}</tr></thead>'
            f'<tbody>{"".join(b)}</tbody></table></div>')


# ---------------------------------------------------------------------------
# 附录字段字典（4.4 节字段映射）
# ---------------------------------------------------------------------------

FIELD_ROWS = [
    ("revenue", "营业收入", "amount"), ("revenue_prev", "上年营业收入", "amount"),
    ("operating_profit", "营业利润", "amount"), ("interest_expensed", "利息费用", "amount"),
    ("interest_capitalized", "资本化利息", "amount"), ("nonop_net_income", "非经营净收益", "amount"),
    ("tax_expense", "所得税费用", "amount"), ("profit_before_tax", "利润总额", "amount"),
    ("tax_op", "经营税率", "rate"), ("tax_shield", "税盾税率", "rate"),
    ("equity_total_0", "期初合并权益", "amount"), ("equity_total_1", "期末合并权益", "amount"),
    ("debt_0", "期初有息债务", "amount"), ("debt_1", "期末有息债务", "amount"),
    ("nonop_assets_0", "期初可扣除非经营资产", "amount"), ("nonop_assets_1", "期末可扣除非经营资产", "amount"),
    ("equity_parent_0", "期初归母权益", "amount"), ("net_profit_parent", "归母净利润", "amount"),
    ("dividends_fy", "对应财年现金分红", "amount"),
    ("market_equity", "权益市值", "amount"), ("beta", "β", "count"),
    ("rf", "无风险利率", "rate"), ("erp", "市场风险溢价", "rate"), ("rd_market", "边际融资成本", "rate"),
    ("assets_0", "期初总资产", "amount"), ("assets_1", "期末总资产", "amount"),
    ("liabilities_0", "期初总负债", "amount"), ("liabilities_1", "期末总负债", "amount"),
    ("cfo", "经营活动现金流量净额", "amount"), ("capex", "购建长期资产支付的现金", "amount"),
    ("net_profit_total", "净利润（含少数股东损益）", "amount"),
    ("current_assets", "流动资产", "amount"), ("current_liabilities", "流动负债", "amount"),
    ("cash", "货币资金", "amount"), ("restricted_cash", "受限资金", "amount"),
    ("short_debt", "短期有息债务", "amount"),
    ("receivables_0", "应收款（期初）", "amount"), ("receivables_1", "应收款（期末）", "amount"),
    ("inventory_0", "存货（期初）", "amount"), ("inventory_1", "存货（期末）", "amount"),
    ("cost_of_sales", "营业成本", "amount"),
]

STATUS_CN = {"reported": "披露", "derived": "计算值", "estimated": "估算", "missing": "未取得"}

# WACC 方法的中文说明（避免把内部标识直接打印到报告里）
WACC_METHOD_CN = {
    "capm": "CAPM（Rf + β×ERP）",
    "capm+marginal_rd": "CAPM + 同期边际融资成本",
    "capm+historical_rd_proxy": "CAPM + 历史利息费用/平均有息债务",
    "capm+zero_debt": "CAPM（期末无有息债务，债务权重为零）",
    "+marginal_rd": "同期边际融资成本",
    "+historical_rd_proxy": "历史利息费用/平均有息债务",
    "+zero_debt": "期末无有息债务",
}


def raw_cell(field, kind, rec):
    f = (rec.get("raw") or {}).get(field) or {}
    return f_raw(f.get("value"), kind)


def worst_status(recs, field):
    sts = [((r.get("raw") or {}).get(field) or {}).get("status", "missing") for r in recs]
    sts = [s for s in sts if s]
    if not sts:
        return "missing"
    return sorted(sts, key=lambda s: -STATUS_ORDER_LOCAL.get(s, 0))[0]


STATUS_ORDER_LOCAL = {"reported": 0, "derived": 1, "estimated": 2, "missing": 3}


# ---------------------------------------------------------------------------
# 确定性事实文案（analysis 缺失时的降级文案：只陈述数字，不下确定性结论）
# ---------------------------------------------------------------------------

def default_analysis(result):
    meta = result["meta"]
    hist = result["target"]["history"]
    last = hist[-1] if hist else None
    c = last["c"] if last else {}
    q = result.get("quadrant") or {}
    unit = meta.get("amount_unit", "亿元")
    a = {}

    if q.get("complete"):
        a["hero_summary"] = (
            f'{q["desc"]}。价值创造差额 {f_pp(c.get("y"))}，增长资金余缺差额 {f_pp(c.get("x"))}。'
            f'矩阵提出的方向为“{q["focus"]}”，须结合经营现金流、偿债能力与分配约束验证可行性后执行。'
            f'X 为差额指标，不等于现金缺口金额；Y 针对当期整体经营资本。')
    else:
        a["hero_summary"] = ("核心维度存在缺失或模型前提不成立，不输出确定的四象限结论。"
                             "以下仅展示可复核的可用维度与待核实事项。")
    cards = []
    eva = c.get("eva")
    if is_num(eva):
        cards.append({"title": "价值创造", "text":
                      f'EVA 估算 {f_amt(eva)} {unit}；ROIC {f_pct(c.get("roic"))}，'
                      f'WACC {f_pct(c.get("wacc"))}（估算值）。'})
    else:
        cards.append({"title": "价值创造", "text": "价值创造维度数据不足，ROIC 或 WACC 未取得，不作评价。"})
    g, sgr = c.get("g"), c.get("sgr")
    if is_num(g) and is_num(sgr):
        cards.append({"title": "增长资金", "text":
                      f'实际销售增长率 {f_pct(g)}，SGR {f_pct(sgr)}，差额 {f_pp(c.get("x"))}；'
                      f'利润留存率 {f_pct(c.get("rr"))}。'})
    else:
        cards.append({"title": "增长资金", "text": "增长资金维度数据不足（分红未知或前提失效），仅提示待核实。"})
    fcf = c.get("fcf")
    if is_num(fcf):
        cards.append({"title": "现金约束", "text":
                      f'经营现金流 {f_amt(c.get("cfo"))} {unit}，资本开支 {f_amt(c.get("capex"))} {unit}，'
                      f'简化自由现金流 {f_amt(fcf)} {unit}（非严格 FCFF）。'})
    else:
        cards.append({"title": "现金约束", "text": "现金流数据未取得，不对现金约束作出判断。"})
    a["cards"] = cards

    recs = []
    for t in (result.get("triggers") or [])[:4]:
        recs.append({"title": t["direction"], "priority": "重点关注",
                     "basis": t["evidence"],
                     "precondition_risk": f'限制条件：{t["limit"]}。证据缺失部分列为待核实。',
                     "evidence": [{"label": "可行性诊断", "href": "#s9"},
                                  {"label": "驱动拆解", "href": "#s7"}]})
    if not recs:
        recs = [{"title": "补齐数据后再形成行动建议", "priority": "持续监测",
                 "basis": "当前证据不足以生成标准化触发项。",
                 "precondition_risk": "缺少证据的事项一律列为待核实，不生成虚构的管理层行为。",
                 "evidence": [{"label": "数据附录", "href": "#s10"}]}]
    prio = ["优先执行", "重点关注", "持续监测"]
    for i, r in enumerate(recs):
        r["priority"] = prio[min(i, 2)]
    a["recommendations"] = recs
    return a


# ---------------------------------------------------------------------------
# 区块渲染
# ---------------------------------------------------------------------------

def render_top(result, ana):
    meta = result["meta"]
    q = result.get("quadrant") or {}
    company = meta.get("company") or "未命名企业"
    fy = meta.get("fiscal_year")
    industry = meta.get("industry") or "行业未取得"
    grade = meta.get("data_grade", "—")
    synthetic = result.get("status") == "synthetic"
    flag = "虚构数据 · 非真实企业" if synthetic else f"数据质量：{grade} 级"
    lines = []
    lines.append(f'<div class="topline"><div><div class="eyebrow">FINANCIAL STRATEGY MATRIX · '
                 f'P1 COURSE EDITION · V4.3</div><h1>{esc(company)} · 财务战略诊断报告</h1></div>'
                 f'<span class="flag">{esc(flag)}</span></div>')
    lines.append(f'<p class="muted">{esc(company)}｜{esc(industry)}｜{esc(fy)} 财年｜'
                 f'{len(result["target"]["history"])} 年历史｜{len(result["peers"])} 家同业</p>')
    lines.append(f'<p>口径：{esc(meta.get("scope", "合并报表"))}｜{esc(meta.get("currency", "CNY"))}｜'
                 f'金额单位 {esc(meta.get("amount_unit", "亿元"))}｜数据质量等级：{esc(grade)}（'
                 f'{esc("；".join(meta.get("grade_reasons") or ["—"]))}）</p>')
    if q.get("critical"):
        lines.append('<p>临界提示：' + esc("、".join({"y": "价值维度", "x": "增长维度"}[k]
                     for k in q["critical"])) + '接近 ±0.5 pp 临界带，结论对估算误差敏感。</p>')
    lines.append('<button onclick="window.print()">打印 / 保存 PDF</button>')
    return "".join(lines)


def render_s1(result, ana):
    meta = result["meta"]
    hist = result["target"]["history"]
    last = hist[-1] if hist else None
    c = last["c"] if last else {}
    q = result.get("quadrant") or {}
    img = result.get("image") or {}
    parts = ['<section id="s1"><header><span class="index">01</span><div>'
             '<h2>企业概况与核心结论</h2>'
             f'<p>{esc(meta.get("fiscal_year"))} 财年 · {esc(meta.get("industry") or "行业未取得")} · '
             f'数据质量 {esc(meta.get("data_grade"))} 级</p></div></header>']

    figure = ""
    if img.get("data_uri"):
        figure = (f'<figure class="company-visual"><img alt="{esc(img.get("alt", "企业图片"))}" '
                  f'src="{esc(img["data_uri"])}"/><figcaption>'
                  f'<span>{esc(img.get("kicker", "ENTERPRISE"))}</span>'
                  f'<b>{esc(img.get("caption", ""))}</b>'
                  f'<small>{esc(img.get("source_note", ""))}</small></figcaption></figure>')
    hero_style = "" if figure else ' style="grid-column:1/-1"'
    side = img.get("side_note") or "无图模式 · 未取得可核实的企业图片"
    if figure:
        parts.append(f'<div class="overview-grid">{figure}')
    parts.append(f'<div class="hero"{hero_style}><div>'
                 f'<div class="eyebrow">STRATEGIC POSITION / {esc(q.get("label") or "维度不完整")}</div>'
                 f'<h3>{esc(q.get("label") or "不输出确定象限")}</h3>'
                 f'<p>{esc(ana.get("hero_summary", ""))}</p>'
                 f'<span class="tag">策略重心：{esc(q.get("focus") or "待核实")}</span></div>'
                 f'<div class="herofig"><small>价值创造差额</small><strong>{esc(f_pp(c.get("y")))}</strong>'
                 f'<small>增长资金余缺差额</small><strong>{esc(f_pp(c.get("x")))}</strong>'
                 f'<small>{esc(side)}</small></div></div>')
    if figure:
        parts.append("</div>")
    parts.append('<div class="three">')
    titles = ["优势 · 创造价值", "压力 · 增长资金", "验证 · 现金约束"]
    for i, card in enumerate(ana.get("cards", [])[:3]):
        parts.append(f'<article><h4>{esc(card.get("title") or titles[i])}</h4>'
                     f'<p>{esc(card.get("text"))}</p></article>')
    parts.append("</div></section>")
    return "".join(parts)


def render_s2(result, ana):
    q = result.get("quadrant") or {}
    parts = ['<section id="s2"><header><span class="index">02</span><div>'
             '<h2>综合财务战略建议</h2>'
             f'<p>策略重心：{esc(q.get("focus") or "待核实")} · 按执行顺序排列 · 点击依据查看详细分析</p>'
             '</div></header>']
    for i, rec in enumerate(ana.get("recommendations", [])[:4], 1):
        prio = rec.get("priority", "持续监测")
        cls = {"优先执行": "p0", "重点关注": "p1", "持续监测": "p2"}.get(prio, "p2")
        ev = "".join(f'<a class="evidence" href="{esc(e.get("href", "#s10"))}">{esc(e.get("label", "依据"))} ↗</a>'
                     for e in rec.get("evidence", []) or [])
        parts.append(
            f'<article class="action"><div class="rank">{i:02d}</div><div>'
            f'<h3>{esc(rec.get("title"))}<span class="priority {cls}">{esc(prio)}</span></h3>'
            f'<p>{esc(rec.get("basis"))}</p>'
            f'<p class="muted">{esc(rec.get("precondition_risk"))}</p>'
            f'<div class="evidence-row"><span>查看依据</span>{ev}</div></div></article>')
    parts.append('<div class="note">建议属于执行顺序，不等同于开发优先级；'
                 '每条建议均为条件性行动，缺少公开证据的事项列为待核实。'
                 '本报告不提供证券买卖建议，也不替代现金预算、项目投资评价或管理层决策。</div></section>')
    return "".join(parts)


def render_s3(result, ana):
    hist = result["target"]["history"]
    c = hist[-1]["c"] if hist else {}
    unit = result["meta"].get("amount_unit", "亿元")
    metrics = [
        ("ROIC", f_pct(c.get("roic")), "投入资本回报率"),
        ("WACC", f_pct(c.get("wacc")), "估算资本成本"),
        ("EVA", f'{f_amt(c.get("eva"))} {unit}' if is_num(c.get("eva")) else "未取得", "经济增加值估算"),
        ("实际销售增长率", f_pct(c.get("g")), "同比增长"),
        ("SGR", f_pct(c.get("sgr")), "可持续增长率"),
        ("利润留存率", f_pct(c.get("rr")), "对应财年分红"),
        ("价值创造差额 Y", f_pp(c.get("y")), "ROIC − WACC"),
        ("增长资金余缺 X", f_pp(c.get("x")), "SGR − 实际增长率"),
    ]
    body = "".join(f'<div class="metric"><small>{esc(k)}</small><strong>{esc(v)}</strong>'
                   f'<span>{esc(d)}</span></div>' for k, v, d in metrics)
    return ('<section id="s3"><header><span class="index">03</span><div><h2>核心财务指标</h2>'
            '<p>价值创造、增长资金及经济利润；百分点以 pp 标示，金额单位随报告口径</p></div></header>'
            f'<div class="metrics">{body}</div></section>')


def render_s4(result, ana):
    hist = result["target"]["history"]
    c = hist[-1]["c"] if hist else {}
    q = result.get("quadrant") or {}
    name = result["meta"].get("company") or "目标企业"
    pts = []
    if is_num(c.get("x")) and is_num(c.get("y")):
        pts.append({"x": c["x"], "y": c["y"], "label": name, "role": "target",
                    "tip": f'{name}｜X {c["x"]:+.2f} pp｜Y {c["y"]:+.2f} pp'})
    notes = ["横轴负值表示理论增长资金短缺，不代表账面现金为负；纵轴正值代表当期经营回报超过估计资本成本。"]
    if q.get("boundary"):
        notes.append("存在恰好为零的差额，位于矩阵边界，不强制归入象限（5.2 节）。")
    if q.get("critical"):
        notes.append("灰白带为 ±0.5 pp 临界区间：接近零的差额对估算误差敏感，结论附临界提示。")
    for n in (result.get("meta", {}).get("warnings") or [])[:2]:
        notes.append(n)
    note = '<div class="note">' + esc(" ".join(notes)) + "</div>"
    return ('<section id="s4"><header><span class="index">04</span><div><h2>经典财务战略矩阵</h2>'
            '<p>横轴 X = SGR − 实际销售增长率，纵轴 Y = ROIC − WACC，均为百分点；'
            '灰白带表示 ±0.5 pp 临界区间</p></div></header>'
            '<div class="figure-kicker">FIG. / STRATEGIC POSITION</div>'
            f'{matrix_svg(pts)}{note}</section>')


def render_s5(result, ana):
    hist = result["target"]["history"]
    if len(hist) < 2:
        return ('<section id="s5"><header><span class="index">05</span><div><h2>历史财务战略演变</h2>'
                '<p>同口径计算</p></div></header>'
                '<div class="note">有效历史年份不足 2 年，不绘制迁移轨迹；缺失年份不补零、不编造连线。</div></section>')
    pts = []
    for rec in hist:
        c = rec["c"]
        if is_num(c.get("x")) and is_num(c.get("y")):
            pts.append({"x": c["x"], "y": c["y"], "label": str(rec["year"]), "role": "history",
                        "year": rec["year"],
                        "tip": f'{rec["year"]}｜X {c["x"]:+.2f} pp｜Y {c["y"]:+.2f} pp'})
    years_txt = f'{hist[0]["year"]}—{hist[-1]["year"]} 年'
    attr = result.get("attribution") or []
    extra = ""
    if attr:
        a0 = attr[-1]
        extra = (f'最近一期 EVA 变化归因：回报率贡献 {f_amt(a0["roic_contrib"])}、'
                 f'资本成本贡献 {f_amt(a0["wacc_contrib"])}、规模贡献 {f_amt(a0["scale_contrib"])}'
                 f'（{result["meta"].get("amount_unit", "亿元")}，交互影响归入规模项）。')
    turns = turn_points([(rec["year"], rec["c"].get("x"), rec["c"].get("y")) for rec in hist])
    turn_txt = ("关键转折：" + "；".join(f'{yr} 年 {"/".join(tags)}' for _, tags, yr in turns) + "。"
                if turns else "区间内两轴均未跨零，无象限切换。")
    note = ('<div class="note">' + esc(
        f'{turn_txt}各年使用对应财年的市场条件与财务数据，不用今天的市值或 β 回填历史（3.2 节）。{extra}')
        + '</div>')
    return ('<section id="s5"><header><span class="index">05</span><div><h2>历史财务战略演变</h2>'
            f'<p>{esc(years_txt)} · 同口径计算</p></div></header>'
            '<div class="twocol"><div>'
            f'{matrix_svg(pts, mode="history", aria="历史迁移矩阵")}</div><div>'
            '<h3>两轴年度变化（pp）</h3>'
            f'<p class="legend">● <span style="color:{Y_COLOR}">价值差额 Y</span>　'
            f'● <span style="color:{X_COLOR}">增长差额 X</span></p>'
            f'{line_chart_svg(hist)}</div></div>{note}</section>')


def render_s6(result, ana):
    hist = result["target"]["history"]
    last = hist[-1] if hist else None
    c = last["c"] if last else {}
    peers = result.get("peers") or []
    stats = result.get("peer_stats") or {}
    name = result["meta"].get("company") or "目标企业"
    pts = []
    if is_num(c.get("x")) and is_num(c.get("y")):
        pts.append({"x": c["x"], "y": c["y"], "label": name, "role": "target",
                    "tip": f'{name}｜X {c["x"]:+.2f} pp｜Y {c["y"]:+.2f} pp'})
    for p in peers:
        pc = p["c"]
        if is_num(pc.get("x")) and is_num(pc.get("y")):
            pts.append({"x": pc["x"], "y": pc["y"], "label": p.get("name") or "同业", "role": "peer",
                        "tip": f'{p.get("name")}｜X {pc["x"]:+.2f} pp｜Y {pc["y"]:+.2f} pp'})

    rows = []
    rows.append([name, f_pct(c.get("roic")), f_pct(c.get("wacc")), f_pct(c.get("sgr")),
                 f_pct(c.get("g")), f_pp(c.get("x")), f_pp(c.get("y")),
                 (result.get("quadrant") or {}).get("label") or "维度不完整"])
    for p in peers:
        pc = p["c"]
        rows.append([p.get("name") or "同业", f_pct(pc.get("roic")), f_pct(pc.get("wacc")),
                     f_pct(pc.get("sgr")), f_pct(pc.get("g")), f_pp(pc.get("x")), f_pp(pc.get("y")),
                     classify_label(pc)])
    if peers:
        rows.append(["同业中位数（n=%d）" % len(peers), f_pct(stats.get("roic")), f_pct(stats.get("wacc")),
                     f_pct(stats.get("sgr")), f_pct(stats.get("g")), f_pp(stats.get("x")),
                     f_pp(stats.get("y")), "仅样本统计"])
    tbl = table(["企业", "ROIC", "WACC", "SGR", "实际增长", "X / pp", "Y / pp", "财务战略"], rows)

    # 同业选择依据：优先模型撰写，其次取数时自动筛选的记录（6.2 要求解释纳入/排除原因）
    auto_note = next((a for a in (result.get("assumptions") or []) if "同业" in a and "筛选" in a), None)
    sel = ana.get("peer_selection") or auto_note or (
        "同业按统一行业分类、商业模式、同财年数据完整性和营收规模（优先 0.3—3 倍）筛选；"
        "各公司以自己的 ROIC−WACC、SGR−g 定位，不共用目标企业的参数。")
    warn = ""
    if len(peers) < 3:
        warn = f" 可靠同业不足 3 家（有效样本 {len(peers)} 家），样本不足，中位数不代表全行业统计值。"
    note = f'<div class="note">{esc(sel + warn)}</div>'
    return ('<section id="s6"><header><span class="index">06</span><div><h2>同业财务战略对标</h2>'
            f'<p>{len(peers)} 家可比企业 · 相同财年及计算口径</p></div></header>'
            '<div class="figure-kicker">FIG. / PEER POSITIONING</div>'
            f'{matrix_svg(pts, mode="peers", aria="同业对标矩阵")}{tbl}{note}</section>')


def classify_label(c):
    from calculate import classify_quadrant
    q = classify_quadrant(c.get("x"), c.get("y"))
    return q.get("label") or "维度不完整"


def render_s7(result, ana):
    hist = result["target"]["history"]
    last = hist[-1] if hist else None
    c = last["c"] if last else {}
    peers = result.get("peers") or []
    stats = result.get("peer_stats") or {}
    unit = result["meta"].get("amount_unit", "亿元")
    formula = ('<div class="formula"><div><small>税后经营利润率</small>'
               f'<b>{esc(f_pct(c.get("margin")))}</b></div><span>×</span>'
               f'<div><small>投入资本周转率</small><b>{esc(f_x(c.get("turn")))} 次</b></div><span>=</span>'
               f'<div><small>ROIC</small><b>{esc(f_pct(c.get("roic")))}</b></div></div>')
    m_scale = bars_scale([c.get("margin"), stats.get("margin")])
    t_scale = bars_scale([c.get("turn"), stats.get("turn")])
    left = ('<article><h3>经营回报对标</h3>'
            + bar("目标利润率", f_pct(c.get("margin")), abs(c.get("margin") or 0) / m_scale)
            + bar("同业利润率中位数", f_pct(stats.get("margin")), abs(stats.get("margin") or 0) / m_scale)
            + bar("目标资本周转", f_unit(c.get("turn"), "次"), abs(c.get("turn") or 0) / t_scale)
            + bar("同业资本周转中位数", f_unit(stats.get("turn"), "次"), abs(stats.get("turn") or 0) / t_scale)
            + '<p>ROIC = 税后经营利润率 × 投入资本周转率；与同业中位数对照可区分盈利与效率差异（3.4 节）。</p></article>')
    w_scale = bars_scale([c.get("re"), c.get("rd"), c.get("wacc")])
    ew = c.get("wacc_e")
    dw = c.get("wacc_d")
    tot = (ew or 0) + (dw or 0)
    wtxt = (f'权益市值权重 {ew / tot:.2%}，债务权重 {dw / tot:.2%}。' if tot > 0 else "")
    right = ('<article><h3>资本成本构成</h3>'
             + bar("权益成本 Re", f_pct(c.get("re")), abs(c.get("re") or 0) / w_scale)
             + bar("债务成本 Rd", f_pct(c.get("rd")), abs(c.get("rd") or 0) / w_scale)
             + bar("税后债务成本", f_pct((c.get("rd") or 0) * (1 - (c.get("wacc_t_shield") or 0)))
                   if is_num(c.get("rd")) else "未取得",
                   abs((c.get("rd") or 0) * (1 - (c.get("wacc_t_shield") or 0))) / w_scale)
             + bar("加权资本成本 WACC", f_pct(c.get("wacc")), abs(c.get("wacc") or 0) / w_scale)
             + f'<p>{esc(wtxt)}WACC 为估算值（3.2 节），方法：{esc(WACC_METHOD_CN.get(c.get("wacc_method"), c.get("wacc_method") or "—"))}。</p></article>')

    attr_rows = []
    for a in result.get("attribution") or []:
        attr_rows.append([f'{a["from_year"]} → {a["to_year"]} EVA 变化',
                          f'{f_amt(a["eva0"])} → {f_amt(a["eva1"])}'])
        attr_rows.append(["　回报率变化贡献", f_amt(a["roic_contrib"])])
        attr_rows.append(["　资本成本变化贡献", f_amt(a["wacc_contrib"])])
        attr_rows.append(["　投入资本规模变化贡献", f_amt(a["scale_contrib"])])
    if not attr_rows:
        attr_rows.append(["EVA 归因", "需要连续两个可比财年的完整参数"])
    attr_tbl = table(["EVA 同比算术归因", f"贡献（{unit}）"], attr_rows)


    note = ('<div class="note">按回报率→资本成本→投入资本规模固定替代顺序计算，交互影响归入最后一项；'
            '这是算术归因，不是因果识别。各项独立舍入，展示值合计可能存在舍入尾差，'
            '实际计算以未舍入数值为准（10.2 节）。</div>')
    return ('<section id="s7"><header><span class="index">07</span><div><h2>价值创造能力分析</h2>'
            '<p>经营利润率 × 投入资本周转率；资本成本与 EVA 归因</p></div></header>'
            f'{formula}<div class="twocol">{left}{right}</div>{attr_tbl}{note}</section>')


def render_s8(result, ana):
    hist = result["target"]["history"]
    last = hist[-1] if hist else None
    c = last["c"] if last else {}
    peers = result.get("peers") or []
    stats = result.get("peer_stats") or {}
    unit = result["meta"].get("amount_unit", "亿元")
    formula = ('<div class="formula four">'
               f'<div><small>归母净利率</small><b>{esc(f_pct(c.get("nm")))}</b></div>'
               f'<div><small>总资产周转率</small><b>{esc(f_unit(c.get("at"), "次"))}</b></div>'
               f'<div><small>广义财务杠杆因子</small><b>{esc(f_unit(c.get("lev"), "倍"))}</b></div>'
               f'<div><small>利润留存率</small><b>{esc(f_pct(c.get("rr")))}</b></div></div>')
    scale = bars_scale([c.get("g"), c.get("sgr"), stats.get("sgr")])
    left = ('<article><h3>增长能力与实际增长</h3>'
            + bar("实际销售增长", f_pct(c.get("g")), abs(c.get("g") or 0) / scale)
            + bar("可持续增长率", f_pct(c.get("sgr")), abs(c.get("sgr") or 0) / scale)
            + bar("同业 SGR 中位数", f_pct(stats.get("sgr")), abs(stats.get("sgr") or 0) / scale)
            + f'<p>差额 {esc(f_pp(c.get("x")))}：实际增长相对既定财务政策下的可持续增长能力（事后匹配诊断，非增长预测）。</p></article>')
    np_ = c.get("nm")
    rr = c.get("rr")
    right = ('<article><h3>利润分配与留存</h3>'
             + bar("利润留存率", f_pct(rr), abs(rr or 0))
             + bar("现金股利支付率", f_pct(1 - rr) if is_num(rr) else "未取得",
                   abs(1 - rr) if is_num(rr) else 0)
             + f'<p>归母净利润 {esc(f_amt((last or {}).get("raw", {}).get("net_profit_parent", {}).get("value")))}'
             f' {unit}，现金分红 {esc(f_amt((last or {}).get("raw", {}).get("dividends_fy", {}).get("value")))}'
             f' {unit}（分红未知则不计算留存率，不默认为零）。</p></article>')

    rows = []
    def row4(label, cc):
        return [label, f_pct(cc.get("nm")), f_x(cc.get("at")), f_x(cc.get("lev")),
                f_pct(cc.get("rr")), f_pct(cc.get("sgr"))]
    rows.append(row4(result["meta"].get("company") or "目标企业", c))
    for p in peers:
        rows.append(row4(p.get("name") or "同业", p["c"]))
    if peers:
        rows.append(row4(f'同业中位数（n={len(peers)}）', stats))
    tbl = table(["企业", "归母净利率", "总资产周转率（次）", "广义杠杆（倍）", "利润留存率", "SGR"], rows)
    cagr = (result.get("target") or {}).get("cagr")
    cagr_txt = (f'近 {cagr["span_years"]} 年营业收入 CAGR 为 {f_pct(cagr["value"])}'
                f'（{cagr["from_year"]}—{cagr["to_year"]}，不参与象限判定）；' if cagr else "")
    note = ('<div class="note">' + cagr_txt + 'SGR = 归母净利率 × 总资产周转率 × 广义财务杠杆因子 × 利润留存率；'
            '广义杠杆为平均总资产/期初归母权益，不是传统杜邦权益乘数。各因子为恒等式归因，'
            '并非独立因果效应；各列中位数独立计算，其乘积不等于 SGR 中位数。普通 ROE 不单独作价值评价（3.4 节）。</div>')
    return ('<section id="s8"><header><span class="index">08</span><div><h2>可持续增长能力分析</h2>'
            '<p>四因素恒等式拆解；普通 ROE 不单独进行价值评价</p></div></header>'
            f'{formula}<div class="twocol">{left}{right}</div>'
            f'<h3>同业增长能力四因素对标</h3>{tbl}{note}</section>')


def render_s9(result, ana):
    hist = result["target"]["history"]
    last = hist[-1] if hist else None
    c = last["c"] if last else {}
    raw = (last or {}).get("raw", {})
    unit = result["meta"].get("amount_unit", "亿元")
    metrics = [
        ("经营现金流", f_amt(c.get("cfo")), f'占净利润 {f_pct(c.get("cfo_np"))}'),
        ("资本开支", f_amt(c.get("capex")), "购建长期资产支付"),
        ("简化自由现金流", f_amt(c.get("fcf")), "CFO − 资本开支"),
        ("资产负债率", f_pct(c.get("dr")), "合并口径"),
        ("流动比率", f_unit(c.get("cr"), "倍"), "流动资产/流动负债"),
        ("利息保障倍数", f_unit(c.get("cover"), "倍"), "EBIT/利息费用"),
    ]
    body = "".join(f'<div class="metric"><small>{esc(k)}</small><strong>{esc(v)}{"" if k.endswith("率") or k.endswith("倍数") or k.endswith("现金流") or k.endswith("开支") else ""}</strong>'
                   f'<span>{esc(d)}</span></div>' for k, v, d in metrics)
    cash = c.get("cash")
    short = c.get("short_debt")
    rows = [
        ["内部资金", f'CFO {f_amt(c.get("cfo"))}；资本开支 {f_amt(c.get("capex"))}（{unit}）',
         "资本开支被经营现金流覆盖" if (is_num(c.get("fcf")) and c["fcf"] >= 0)
         else ("资本开支未被经营现金流完全覆盖" if is_num(c.get("fcf")) else "数据不足，待核实")],
        ["短期偿债", f'现金 {f_amt(cash)}；短期有息债务 {f_amt(short)}（{unit}）',
         "需核实到期计划及可用授信"],
        ["债务融资", f'负债率 {f_pct(c.get("dr"))}；利息保障 {f_unit(c.get("cover"), "倍")}',
         "不能仅凭负债率或利息保障倍数判断融资空间；需核实现金预算、授信和契约"],
        ["股利分配", f'分红 {f_amt(raw.get("dividends_fy", {}).get("value"))}；简化自由现金流 {f_amt(c.get("fcf"))}（{unit}）',
         "需审查分红与投资计划的匹配、法定可分配利润及契约约束"],
        ["营运资金", f'应收周转 {f_unit(c.get("ar_days"), "天")}；存货周转 {f_unit(c.get("inv_days"), "天")}；'
                 f'净有息债务 {f_amt(c.get("net_debt"))}（{unit}）',
         "周转天数为平均余额/流量×365；需结合账龄、季节性备货与受限资金核实"],
    ]
    tbl = table(["诊断维度", "财务证据", "判断"], rows)
    note = ('<div class="note">简化自由现金流并非严格 FCFF。授信、债务契约、现金预算及可分配利润'
            '如未公开披露，一律列为待核实，不凭单一指标推断融资空间（3.4 / 第七章）。</div>')
    return ('<section id="s9"><header><span class="index">09</span><div><h2>财务决策可行性诊断</h2>'
            '<p>从理论资金缺口回到实际现金流与偿债能力</p></div></header>'
            f'<div class="metrics">{body}</div>{tbl}{note}</section>')


def render_s10(result, ana):
    meta = result["meta"]
    hist = result["target"]["history"]
    peers = result.get("peers") or []
    unit = meta.get("amount_unit", "亿元")
    years_txt = "｜".join(str(h["year"]) for h in hist)
    rows = []
    for key, label, kind in FIELD_ROWS:
        if not any(key in (h.get("raw") or {}) for h in hist):
            continue
        st = worst_status(hist, key)
        rows.append([label] + [raw_cell(key, kind, h) for h in hist] + [STATUS_CN.get(st, st)])
    t1 = table(["科目"] + [str(h["year"]) for h in hist] + ["数据状态"], rows)

    rows2 = []
    for key, label, kind in FIELD_ROWS:
        if not any(key in (p.get("raw") or {}) for p in peers):
            continue
        rows2.append([label] + [raw_cell(key, kind, p) for p in peers])
    t2 = table(["科目"] + [(p.get("name") or "同业") for p in peers], rows2) if peers else \
        '<div class="note">本次分析未取得有效同业样本。</div>'

    last = hist[-1] if hist else None
    c = (last or {}).get("c", {})
    raw = (last or {}).get("raw", {})

    def rv(key):
        return (raw.get(key) or {}).get("value")

    proc = [
        ["EBIT", f'{f_raw(rv("operating_profit"))} + {f_raw(rv("interest_expensed"))} − 非经营净收益',
         f'{f_amt(c.get("ebit"))} {unit}'],
        ["经营税率", "所得税费用 / 利润总额（或披露的适用税率）", f_pct(c.get("tax_op"))],
        ["NOPAT", f'EBIT × (1 − T_op)', f'{f_amt(c.get("nopat"))} {unit}'],
        ["期初 IC", "期初权益 + 期初有息负债 − 期初非经营资产", f'{f_amt(c.get("ic0"))} {unit}'],
        ["期末 IC", "期末权益 + 期末有息负债 − 期末非经营资产", f'{f_amt(c.get("ic1"))} {unit}'],
        ["平均 IC", "(期初 IC + 期末 IC) / 2", f'{f_amt(c.get("ic_avg"))} {unit}'],
        ["ROIC", "NOPAT / 平均 IC", f_pct(c.get("roic"))],
        ["Re（WACC 参数）", "Rf + β × ERP", f_pct(c.get("re"))],
        ["Rd", "利息总额 / 平均有息负债（或边际融资成本）", f_pct(c.get("rd"))],
        ["WACC", "E/(E+D)×Re + D/(E+D)×Rd×(1−T_shield)", f_pct(c.get("wacc"))],
        ["EVA", "NOPAT − WACC × 平均 IC", f'{f_amt(c.get("eva"))} {unit}'],
        ["实际增长率 g", "本年营业收入 / 上年营业收入 − 1", f_pct(c.get("g"))],
        ["利润留存率 RR", "(归母净利润 − 对应财年现金分红) / 归母净利润", f_pct(c.get("rr"))],
        ["SGR", "(归母净利润 − 现金分红) / 期初归母权益", f_pct(c.get("sgr"))],
        ["X", "SGR − g", f_pp(c.get("x"))],
        ["Y", "ROIC − WACC", f_pp(c.get("y"))],
    ]
    t3 = table(["指标", "计算过程", "结果"], proc)

    sources = result.get("sources") or []
    src_html = ""
    if sources:
        items = "".join(f'<li>{esc(s.get("name", "来源"))}：'
                        f'<a href="{esc(s.get("url", "#"))}">{esc(s.get("url", ""))}</a>'
                        f'（{esc(s.get("date", ""))}）{esc(s.get("note", ""))}</li>' for s in sources)
        src_html = f'<details><summary>数据来源链接</summary><ul>{items}</ul></details>'

    assumptions = "；".join(result.get("assumptions") or []) or "无额外假设"
    warns = meta.get("warnings") or []
    warn_html = ("<p>数据校验提示：" + esc("；".join(warns[:5])) + "</p>") if warns else ""
    grade_reasons = "；".join(meta.get("grade_reasons") or [])
    note = (f'<div class="note">口径：{esc(meta.get("scope", "合并报表"))}、{esc(meta.get("currency", "CNY"))}、'
            f'金额单位 {esc(unit)}；数据质量等级 {esc(meta.get("data_grade"))}（{esc(grade_reasons)}）。'
            f'假设：{esc(assumptions)}。指标看板一般保留两位小数，原始数据保留来源精度；'
            f'计算使用未舍入数值。WACC 存在估算误差，SGR 依赖稳定政策假设，'
            f'历史象限不直接预测未来价值。本报告为课程财务诊断工具，不构成证券买卖建议。'
            f'{esc("")}</div>{warn_html}')
    return ('<section id="s10"><header><span class="index">10</span><div><h2>数据附表与计算复核</h2>'
            f'<p>原始数据、来源、公式与假设；财年：{esc(years_txt)}</p></div></header>'
            '<details><summary>目标企业原始数据</summary>'
            f'{t1}</details>'
            f'<details><summary>同业原始数据</summary>{t2}</details>'
            '<details><summary>核心计算过程</summary>'
            f'{t3}</details>'
            f'{src_html}{note}</section>')


# ---------------------------------------------------------------------------
# 组装
# ---------------------------------------------------------------------------

def build(result, template_path=DEFAULT_TEMPLATE):
    ana = result.get("analysis") or default_analysis(result)
    meta = result["meta"]
    with open(template_path, encoding="utf-8") as f:
        tpl = f.read()

    company = meta.get("company") or "未命名企业"
    title = f'{company} · 财务战略诊断报告（{meta.get("fiscal_year", "")} 财年）'
    sections = {
        "TOP": render_top(result, ana),
        "S1": render_s1(result, ana), "S2": render_s2(result, ana),
        "S3": render_s3(result, ana), "S4": render_s4(result, ana),
        "S5": render_s5(result, ana), "S6": render_s6(result, ana),
        "S7": render_s7(result, ana), "S8": render_s8(result, ana),
        "S9": render_s9(result, ana), "S10": render_s10(result, ana),
    }
    out = tpl.replace("{{TITLE}}", esc(title))
    for key, val in sections.items():
        out = out.replace(f"<!--{key}-->", val)
    out = out.replace("{{FOOT}}", esc(
        "财务战略诊断官 · P1 课程版 V4.3 · 免责声明：本报告为课程财务诊断工具，不构成证券买卖建议"))
    data_json = json.dumps(result, ensure_ascii=False).replace("</", "<\\/")
    out = out.replace("{{REPORT_DATA_JSON}}", data_json)

    leftover = re.findall(r"\{\{[A-Z_0-9]+\}\}|<!--(TOP|S\d+)-->", out)
    if leftover:
        raise RuntimeError(f"模板占位符未绑定：{leftover}")
    return out


def default_filename(result):
    meta = result["meta"]
    company = re.sub(r'[\\/:*?"<>|]', "_", meta.get("company") or "未命名企业")
    return f'{company}_财务战略诊断_{meta.get("fiscal_year", "")}.html'


def main(argv=None):
    ap = argparse.ArgumentParser(description="财务战略诊断官 · HTML 报告生成")
    ap.add_argument("result", help="calculate.py 输出的结果 JSON")
    ap.add_argument("-o", "--output", help="输出 HTML 路径（默认按命名规范生成）")
    ap.add_argument("--template", default=DEFAULT_TEMPLATE, help="模板路径")
    ap.add_argument("--analysis", help="模型分析 JSON（hero_summary/cards/recommendations），并入结果后渲染")
    args = ap.parse_args(argv)

    with open(args.result, encoding="utf-8") as f:
        result = json.load(f)
    if args.analysis:
        with open(args.analysis, encoding="utf-8") as f:
            ana = json.load(f)
        result["analysis"] = ana.get("analysis", ana)
    html_text = build(result, args.template)
    out_path = args.output or default_filename(result)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html_text)
    print(f"已生成：{out_path}（{len(html_text):,} 字符）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
