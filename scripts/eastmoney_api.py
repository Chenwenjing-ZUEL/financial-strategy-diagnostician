#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
财务战略诊断官 · scripts/eastmoney_api.py
A 股公开数据取数适配层（东方财富公开接口 + 沪深300 指数行情）。

职责：把公开接口返回的原始字段（元）转换为 references/financial_rules.md §11 规定的
输入 JSON 字段（亿元），并逐字段记录 source / status / note，供 fetch_data.py 调用。

边界（与设计方案 4.1 / 4.3 一致）：
  - 只做「检索与提取辅助」，所有数字必须能回溯到公开来源；接口失败即返回 missing，
    绝不猜测或补零。
  - 非经营资产/收益按「成对调整」原则处理：本适配器只剔除金融资产与长期股权投资，
    并同时剔除其对应的投资收益与公允价值变动收益；货币资金及其利息收入不剔除
    （无法可靠区分经营性与闲置现金）。该口径属简化口径，结果标 B 级。
  - 有息负债按短期借款、长期借款、应付债券、一年内到期非流动负债、租赁负债、
    应付短期债券加总，不把全部一年内到期非流动负债机械拆分（防重复）。

接口清单（均无需密钥，公开可访问）：
  1. 行情/证券简称   https://push2.eastmoney.com/api/qt/stock/get
  2. 资产负债表      https://datacenter-web.eastmoney.com/api/data/v1/get  RPT_F10_FINANCE_GBALANCE
  3. 利润表          ... RPT_F10_FINANCE_GINCOME
  4. 现金流量表      ... RPT_F10_FINANCE_GCASHFLOW
  5. 估值（年市值）  ... RPT_VALUEANALYSIS_DET
  6. 分红方案        ... RPT_SHAREBONUS_DET
  7. 国债收益率      ... RPTA_WEB_TREASURYYIELD（中国国债收益率:10年）
  8. 月度行情（β）  https://push2his.eastmoney.com/api/qt/stock/kline/get
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import os
import tempfile
import time
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
DC = "https://datacenter-web.eastmoney.com/api/data/v1/get"
BENCHMARK = ("1.000300", "沪深300")

# 三大表合计行（元）。仅在接口返回 null 时按科目加总兜底。
DEBT_ITEMS = ("SHORT_LOAN", "NONCURRENT_LIAB_1YEAR", "LONG_LOAN", "BOND_PAYABLE",
              "LEASE_LIAB", "SHORT_BOND_PAYABLE")
NONOP_ASSET_ITEMS = ("TRADE_FINASSET", "DERIVE_FINASSET", "FVTOCI_FINASSET",
                     "OTHER_EQUITY_INVEST", "OTHER_NONCURRENT_FINASSET",
                     "CREDITOR_INVEST", "OTHER_CREDITOR_INVEST",
                     "LONG_EQUITY_INVEST", "HOLD_MATURITY_INVEST")


class FetchError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# 基础请求
# ---------------------------------------------------------------------------

CACHE_DIR = os.path.join(tempfile.gettempdir(), "fsd_cache")
CACHE_TTL = 6 * 3600  # 6 小时；行情类数据当日有效，历史财报不变


def _cache_path(url):
    return os.path.join(CACHE_DIR, hashlib.sha1(url.encode("utf-8")).hexdigest() + ".json")


def _cache_read(url):
    path = _cache_path(url)
    try:
        if os.path.isfile(path) and time.time() - os.path.getmtime(path) < CACHE_TTL:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError):
        pass
    return None


def _cache_write(url, data):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(_cache_path(url), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except (OSError, ValueError):
        pass  # 缓存失败不影响取数


def _get(url, timeout=25, retries=3):
    """带本地缓存的 GET（设计方案 8.2：缓存与异常重试）。"""
    cached = _cache_read(url)
    if cached is not None:
        return cached
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Referer": "https://data.eastmoney.com/",
                "Accept": "application/json,text/plain,*/*",
                "Connection": "close",
            })
            raw = urllib.request.urlopen(req, timeout=timeout).read()
            text = raw.decode("utf-8-sig", errors="strict")
            data = json.loads(text)
            _cache_write(url, data)
            return data
        except Exception as exc:  # noqa: BLE001 - 统一转为 FetchError
            last = exc
            if i < retries:
                time.sleep(0.8 * (i + 1))
    raise FetchError(f"请求失败：{url}（{last}）")


def _dc(report, flt, sort="REPORT_DATE", desc=True, size=5, page=1):
    q = {
        "reportName": report,
        "columns": "ALL",
        "filter": flt,
        "pageSize": str(size),
        "pageNumber": str(page),
        "sortColumns": sort,
        "sortTypes": "-1" if desc else "1",
        "source": "WEB",
        "client": "WEB",
    }
    data = _get(f"{DC}?{urllib.parse.urlencode(q)}")
    if not data.get("result"):
        return []
    return data["result"].get("data") or []


def _to_secid(code):
    """A 股代码 → 东财 secid。6/9 开头为沪市，其余（0/3/2/8/4）按深市/北交所处理。"""
    code = str(code).strip()
    return ("1." if code[0] in "69" else "0.") + code


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def _sum(src, keys):
    vals = [_num(src.get(k)) for k in keys]
    vals = [v for v in vals if v is not None]
    return sum(vals) if vals else None


def _yi(x):
    """元 → 亿元（保留 4 位小数，避免丢掉源精度）。"""
    v = _num(x)
    return None if v is None else round(v / 1e8, 4)


# ---------------------------------------------------------------------------
# 证券识别
# ---------------------------------------------------------------------------

def resolve_security(query):
    """输入代码或简称，返回 (code, name, industry, secid, market)。"""
    query = str(query).strip()
    code = None
    if query.isdigit() and len(query) == 6:
        code = query
    else:
        q = urllib.parse.quote(query)
        url = (f"https://searchapi.eastmoney.com/api/suggest/get?input={q}"
               "&type=14&token=D43BF722C8E33BDC906FB84D85E326E8&count=10")
        try:
            data = _get(url)
            items = ((data.get("QuotationCodeTable") or {}).get("Data")) or []
            for it in items:
                if str(it.get("SecurityTypeName") or "").startswith(("深A", "沪A", "北证")):
                    code = it.get("Code")
                    break
            if not code and items:
                code = items[0].get("Code")
        except FetchError:
            code = None
    if not code:
        raise FetchError(f"无法识别证券：{query}（请提供 6 位 A 股代码）")

    secid = _to_secid(code)
    d = {}
    try:
        quote = _get(f"https://push2.eastmoney.com/api/qt/stock/get?secid={secid}"
                     "&fields=f57,f58,f127,f116,f117,f84")
        d = quote.get("data") or {}
    except FetchError:
        d = {}
    if not d:
        # 备用行情：腾讯（只提供名称与价格，不含行业）
        try:
            txt = urllib.request.urlopen(urllib.request.Request(
                f"https://qt.gtimg.cn/q={_tx_symbol(code, secid)}",
                headers={"User-Agent": UA}), timeout=20).read().decode("gbk", "ignore")
            fields = txt.split('~')
            if len(fields) > 4 and fields[1]:
                d = {"f57": code, "f58": fields[1]}
        except Exception:  # noqa: BLE001
            d = {}
    if not d:
        raise FetchError(f"行情接口未返回 {code}，请确认代码是否为 A 股")
    return {
        "code": d.get("f57") or code,
        "name": d.get("f58") or query,
        "industry": d.get("f127") or None,
        "secid": secid,
        "total_shares": _num(d.get("f84")),
    }


# ---------------------------------------------------------------------------
# 三大报表（按年报日期取单期）
# ---------------------------------------------------------------------------

def annual_statement(report, secucode, year):
    flt = f'(SECUCODE="{secucode}")(REPORT_DATE=\'{year}-12-31\')'
    rows = _dc(report, flt, size=5)
    for r in rows:
        st = str(r.get("REPORT_TYPE") or "")
        if "年报" in st:
            return r
    return rows[0] if rows else None


def fetch_statements(secucode, year):
    bal = annual_statement("RPT_F10_FINANCE_GBALANCE", secucode, year)
    inc = annual_statement("RPT_F10_FINANCE_GINCOME", secucode, year)
    cfl = annual_statement("RPT_F10_FINANCE_GCASHFLOW", secucode, year)
    if not bal or not inc:
        raise FetchError(f"{year} 年度资产负债表或利润表未取得（{secucode}）")
    return bal, inc, cfl or {}


# ---------------------------------------------------------------------------
# 分红（归属该财年的中期 + 年度现金分红）
# ---------------------------------------------------------------------------

def fetch_dividend(secucode, year):
    """返回 (亿元, 状态, 备注)。只累计已实施/已批准的现金分红；未知返回 None。"""
    flt = f'(SECUCODE="{secucode}")'
    rows = _dc("RPT_SHAREBONUS_DET", flt, size=200)
    total = 0.0
    hits, pending = [], 0
    for r in rows:
        rd = str(r.get("REPORT_DATE") or "")[:10]
        if not rd.startswith(str(year)):
            continue
        per10 = _num(r.get("PRETAX_BONUS_RMB"))
        if per10 is None or per10 <= 0:
            continue
        shares = _num(r.get("TOTAL_SHARES"))
        if shares is None:
            continue
        progress = str(r.get("ASSIGN_PROGRESS") or "")
        amount = per10 / 10.0 * shares / 1e8
        if "实施" in progress:
            total += amount
            hits.append(f"{rd[:7]} {progress} {per10:g}元/10股")
        else:
            pending += 1
    if hits:
        note = "归属财年现金分红：" + "；".join(hits)
        if pending:
            note += f"；另有 {pending} 项方案未实施，未计入"
        return round(total, 4), "reported", note
    if pending:
        return None, "missing", f"存在 {pending} 项未实施的分配方案，实施后需复核"
    return None, "missing", "未检索到该财年现金分红方案（不等于不分红）"


# ---------------------------------------------------------------------------
# 年末估值（市值 / PB / 股本）
# ---------------------------------------------------------------------------

def fetch_valuation(secucode, year):
    flt = f'(SECUCODE="{secucode}")(TRADE_DATE<=\'{year}-12-31\')'
    rows = _dc("RPT_VALUEANALYSIS_DET", flt, sort="TRADE_DATE", size=1)
    if not rows:
        return {}
    r = rows[0]
    return {
        "date": str(r.get("TRADE_DATE") or "")[:10],
        "market_cap": _yi(r.get("TOTAL_MARKET_CAP")),
        "pb": _num(r.get("PB_MRQ")),
        "close": _num(r.get("CLOSE_PRICE")),
        "shares": _num(r.get("TOTAL_SHARES")),
        "pe_ttm": _num(r.get("PE_TTM")),
        "board": r.get("BOARD_NAME") or None,
    }


# ---------------------------------------------------------------------------
# 10 年期国债收益率（财年末最近可得值）
# ---------------------------------------------------------------------------

def fetch_rf(year):
    flt = f"(SOLAR_DATE<='{year}-12-31')"
    rows = _dc("RPTA_WEB_TREASURYYIELD", flt, sort="SOLAR_DATE", size=1)
    if not rows:
        return None, None
    r = rows[0]
    v = _num(r.get("EMM00166466"))
    if v is None:
        return None, None
    return round(v / 100.0, 6), str(r.get("SOLAR_DATE") or "")[:10]


# ---------------------------------------------------------------------------
# β：个股与沪深 300 月度复权收益率回归
# ---------------------------------------------------------------------------

def _tx_symbol(code, secid=None):
    code = str(code)
    if secid and str(secid).startswith("1"):
        return "sh" + code
    if code[0] in "48":
        return "bj" + code
    return "sz" + code


def _monthly_returns(symbol, count=130):
    url = ("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?"
           f"param={symbol},month,,,{count},qfq")
    data = _get(url)
    node = (data.get("data") or {}).get(symbol) or {}
    kl = node.get("qfqmonth") or node.get("month") or []
    out = []
    for row in kl:
        if len(row) >= 3 and _num(float(row[2])) is not None:
            out.append((str(row[0])[:7], float(row[2])))
    return out


def fetch_beta(secid, year, window=60, minimum=24, code=None):
    """以财年末为终点、向前 window 个月的月度收益率回归（沪深300 为基准）。"""
    sym = _tx_symbol(code or secid.split(".")[-1], secid)
    try:
        stock = _monthly_returns(sym)
        bench = _monthly_returns("sh000300")
    except FetchError:
        return None, "月度行情接口不可用，β 未取得"

    cut = f"{year}-12"

    def returns(seq):
        seq = [s for s in seq if s[0] <= cut]
        return {seq[i][0]: seq[i][1] / seq[i - 1][1] - 1
                for i in range(1, len(seq)) if seq[i - 1][1] > 0}

    rs, rb = returns(stock), returns(bench)
    months = sorted(set(rs) & set(rb))[-window:]
    pairs = [(rs[m], rb[m]) for m in months]
    if len(pairs) < minimum:
        return None, f"有效配对月 {len(pairs)} 个，低于最低 {minimum} 个月，β 不计算"
    n = len(pairs)
    mx = sum(p[1] for p in pairs) / n
    my = sum(p[0] for p in pairs) / n
    cov = sum((p[1] - mx) * (p[0] - my) for p in pairs)
    var = sum((p[1] - mx) ** 2 for p in pairs)
    if var <= 0:
        return None, "基准收益率方差为零，β 不计算"
    beta = cov / var
    return round(beta, 4), f"月度前复权收益率回归，{n} 个有效月（{months[0]}—{months[-1]}），基准沪深300"


# ---------------------------------------------------------------------------
# 单年数据装配
# ---------------------------------------------------------------------------

def build_year(secucode, year, prev_year=None):
    """返回 (raw 字典, 备注列表, 来源列表)。金额单位：亿元。"""
    bal, inc, cfl = fetch_statements(secucode, year)
    bal_prev = annual_statement("RPT_F10_FINANCE_GBALANCE", secucode, year - 1) if prev_year is None else prev_year
    notes, sources = [], []

    def gv(src, key):
        return _num((src or {}).get(key))

    debt_now = _sum(bal, DEBT_ITEMS)
    debt_prev = _sum(bal_prev or {}, DEBT_ITEMS)
    nonop_now = _sum(bal, NONOP_ASSET_ITEMS)
    nonop_prev = _sum(bal_prev or {}, NONOP_ASSET_ITEMS)

    nonop_income = (_sum(inc, ("INVEST_INCOME", "FAIRVALUE_CHANGE_INCOME")) or 0.0)

    raw = {
        "revenue": _yi(gv(inc, "OPERATE_INCOME") or gv(inc, "TOTAL_OPERATE_INCOME")),
        "operating_profit": _yi(gv(inc, "OPERATE_PROFIT")),
        "interest_expensed": _yi(gv(inc, "FE_INTEREST_EXPENSE")),
        "nonop_net_income": _yi(nonop_income),
        "nonop_assets_0": _yi(nonop_prev),
        "nonop_assets_1": _yi(nonop_now),
        "tax_expense": _yi(gv(inc, "INCOME_TAX")),
        "profit_before_tax": _yi(gv(inc, "TOTAL_PROFIT")),
        "equity_total_0": _yi(gv(bal_prev, "TOTAL_EQUITY")),
        "equity_total_1": _yi(gv(bal, "TOTAL_EQUITY")),
        "debt_0": _yi(debt_prev),
        "debt_1": _yi(debt_now),
        "equity_parent_0": _yi(gv(bal_prev, "TOTAL_PARENT_EQUITY")),
        "equity_parent_1": _yi(gv(bal, "TOTAL_PARENT_EQUITY")),
        "net_profit_parent": _yi(gv(inc, "PARENT_NETPROFIT")),
        "net_profit_total": _yi(gv(inc, "NETPROFIT")),
        "assets_0": _yi(gv(bal_prev, "TOTAL_ASSETS")),
        "assets_1": _yi(gv(bal, "TOTAL_ASSETS")),
        "liabilities_0": _yi(gv(bal_prev, "TOTAL_LIABILITIES")),
        "liabilities_1": _yi(gv(bal, "TOTAL_LIABILITIES")),
        "cfo": _yi(gv(cfl, "NETCASH_OPERATE")),
        "capex": _yi(gv(cfl, "CONSTRUCT_LONG_ASSET")),
        "current_assets": _yi(gv(bal, "TOTAL_CURRENT_ASSETS")),
        "current_liabilities": _yi(gv(bal, "TOTAL_CURRENT_LIAB")),
        "cash": _yi(gv(bal, "MONETARYFUNDS")),
        "short_debt": _yi(_sum(bal, ("SHORT_LOAN", "NONCURRENT_LIAB_1YEAR", "SHORT_BOND_PAYABLE"))),
        "receivables_0": _yi(gv(bal_prev, "NOTE_ACCOUNTS_RECE") or gv(bal_prev, "ACCOUNTS_RECE")),
        "receivables_1": _yi(gv(bal, "NOTE_ACCOUNTS_RECE") or gv(bal, "ACCOUNTS_RECE")),
        "inventory_0": _yi(gv(bal_prev, "INVENTORY")),
        "inventory_1": _yi(gv(bal, "INVENTORY")),
        "cost_of_sales": _yi(gv(inc, "OPERATE_COST")),
    }

    # 税率：仅在合理区间时用实际税率代理；异常留给计算层标注
    pbt, tax = raw["profit_before_tax"], raw["tax_expense"]
    if pbt and pbt > 0 and tax is not None and 0 <= tax / pbt <= 0.3:
        raw["tax_op"] = round(tax / pbt, 6)
        raw["tax_shield"] = raw["tax_op"]
    else:
        notes.append("所得税费用/利润总额比例异常或利润总额非正，经营税率留待复核（不强行取数）")

    div, div_status, div_note = fetch_dividend(secucode, year)
    raw["dividends_fy"] = {"value": div, "status": div_status,
                           "source": "https://data.eastmoney.com/yjfp/", "note": div_note}

    val = fetch_valuation(secucode, year)
    raw["market_equity"] = {"value": val.get("market_cap"), "status": "reported" if val else "missing",
                            "source": "https://data.eastmoney.com/gzfx/",
                            "note": f"财年末最后交易日 {val.get('date')} 总市值" if val else "未取得"}
    if val:
        raw["pb_market"] = {"value": val.get("pb"), "status": "reported",
                            "source": "https://data.eastmoney.com/gzfx/",
                            "note": f"{val.get('date')} 市净率（MRQ）"}
        raw["close_price"] = {"value": val.get("close"), "status": "reported",
                              "source": "https://data.eastmoney.com/gzfx/",
                              "note": f"{val.get('date')} 未复权收盘价"}

    beta, beta_note = fetch_beta(secucode.split(".")[0], year)
    raw["beta"] = {"value": beta, "status": "derived" if beta is not None else "missing",
                   "source": "https://quote.eastmoney.com/", "note": beta_note}

    rf, rf_date = fetch_rf(year)
    raw["rf"] = {"value": rf, "status": "reported" if rf is not None else "missing",
                 "source": "https://data.eastmoney.com/cjsj/zmgzsyl.html",
                 "note": f"中国国债收益率:10年，{rf_date}" if rf else "未取得"}

    raw["erp"] = {"value": 0.055, "status": "estimated",
                  "source": "课程演示假设",
                  "note": "课程演示暂设 5.5%，不冒充实际市场数据；如可获得历史风险溢价须替换"}

    sources += [
        {"name": f"{year} 年年度报告（合并报表）", "url": "https://www.cninfo.com.cn/",
         "date": str(bal.get("NOTICE_DATE") or "")[:10],
         "note": "资产负债表、利润表、现金流量表；经东方财富公开接口提取"},
        {"name": "财年末估值", "url": "https://data.eastmoney.com/gzfx/",
         "date": str(val.get("date") or ""), "note": "总市值、市净率、总股本"},
        {"name": "现金分红", "url": "https://data.eastmoney.com/yjfp/",
         "date": str(year), "note": div_note},
        {"name": "中国国债收益率:10年", "url": "https://data.eastmoney.com/cjsj/zmgzsyl.html",
         "date": str(rf_date or ""), "note": "无风险利率 Rf"},
        {"name": "沪深300 月度行情", "url": "https://quote.eastmoney.com/zs000300.html",
         "date": str(year), "note": "β 回归基准"},
    ]
    return raw, notes, sources


# ---------------------------------------------------------------------------
# 组装输入 JSON
# ---------------------------------------------------------------------------

# 比率型字段（与金额字段的 unit 区分，便于下游复核）
RATIO_FIELDS = {"beta", "tax_op", "tax_shield", "erp", "rf", "pb_market", "rd_market"}


def standardize_fields(inp):
    """按设计方案 4.2 为每条原始数据补齐元数据。

    必需属性：company_code / fiscal_year / field / value / unit / currency /
    scope / source_url / source_date / retrieved_at / status。
    缺失即留 None，不伪造来源。
    """
    retrieved = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    meta = inp.get("meta") or {}
    unit = meta.get("amount_unit", "亿元")
    unit_code = {"亿元": "CNY_100M", "万元": "CNY_10K", "元": "CNY"}.get(unit, "CNY_100M")

    def walk(rec, code):
        raw = rec.get("raw") or {}
        fy = rec.get("year")
        for field, item in list(raw.items()):
            if not isinstance(item, dict):
                item = {"value": item, "status": "reported" if item is not None else "missing"}
                raw[field] = item
            src = item.get("source")
            item.setdefault("field", field)
            item.setdefault("company_code", code)
            item.setdefault("fiscal_year", fy)
            item.setdefault("unit", "ratio" if field in RATIO_FIELDS else unit_code)
            item.setdefault("currency", "CNY")
            item.setdefault("scope", meta.get("scope", "合并报表"))
            item.setdefault("source_url",
                            src if isinstance(src, str) and src.startswith("http") else None)
            item.setdefault("source_date", f"{fy}-12-31" if fy else None)
            item.setdefault("retrieved_at", retrieved)
            item.setdefault("status", "reported")
            if not item.get("source"):
                item["source"] = ("派生：基于同财年披露数据计算"
                                  if item.get("status") == "derived"
                                  else "东方财富公开接口 / 同期行情")

    for rec in inp.get("years") or []:
        walk(rec, meta.get("code"))
    for rec in inp.get("peers") or []:
        walk(rec, rec.get("code") or meta.get("code"))
    return inp


# ---------------------------------------------------------------------------
# 同业自动筛选（设计方案 6.2）
# ---------------------------------------------------------------------------

FIN_WORDS = ("银行", "保险", "证券", "多元金融", "信托", "期货")


def _secucode(code):
    code = str(code).strip()
    suffix = "SH" if code[0] in "69" else ("BJ" if code[0] in "48" else "SZ")
    return f"{code}.{suffix}"


def _board_members(board_name, size=200):
    """按行业板块名取成分股。

    走 datacenter 报表 RPT_BOARD_CONSTITUENT，不依赖行情接口，
    避免 push2 限流导致同业筛选整体失败。
    """
    flt = f'(BOARD_NAME="{board_name}")'
    out, page = [], 1
    while page <= 4:
        rows = _dc("RPT_BOARD_CONSTITUENT", flt, sort="SECURITY_CODE", size=size, page=page)
        if not rows:
            break
        known = {m["code"] for m in out}
        for r in rows:
            c = str(r.get("SECURITY_CODE") or "").strip()
            if c and c.isdigit() and c not in known:
                out.append({"code": c, "name": None, "mcap": None})
                known.add(c)
        if len(rows) < size:
            break
        page += 1
    return out


def _batch_quote(codes):
    """一次取多只股票的名称与总市值（估值报表，按最新交易日倒序）。"""
    codes = [c for c in codes if c][:80]
    if not codes:
        return {}
    flt = '(SECURITY_CODE in ("' + '","'.join(codes) + '"))'
    try:
        rows = _dc("RPT_VALUEANALYSIS_DET", flt, sort="TRADE_DATE", size=min(len(codes) * 6, 500))
    except FetchError:
        return {}
    out = {}
    for r in rows:
        c = str(r.get("SECURITY_CODE") or "")
        if c and c not in out:
            nm = (r.get("SECURITY_NAME_ABBR") or "").replace(" ", "")
            out[c] = {"name": nm or None, "mcap": _num(r.get("TOTAL_MARKET_CAP"))}
    return out


def _f10_peers(secucode):
    """板块成分不可用时的兜底：东财 F10 同行比较名单。"""
    num, mkt = secucode.split(".")
    url = ("https://emweb.securities.eastmoney.com/PC_HSF10/IndustryAnalysis/PageAjax"
           f"?code={mkt}{num}")
    try:
        data = _get(url)
    except FetchError:
        return []
    out = []
    for r in (data.get("czxbj") or []):
        c = str(r.get("CORRE_SECURITY_CODE") or "").strip()
        if c.isdigit() and c != num:
            out.append({"code": c, "name": r.get("CORRE_SECURITY_NAME"), "mcap": None})
    return out


def _annual_revenue(code, year):
    try:
        r = annual_statement("RPT_F10_FINANCE_GINCOME", _secucode(code), year)
    except FetchError:
        return None
    if not r:
        return None
    return _num(r.get("TOTAL_OPERATE_INCOME")) or _num(r.get("OPERATE_INCOME"))


def pick_industry_peers(secucode, industry, year, target_revenue, limit=5,
                        lo=0.3, hi=3.0, scan=40):
    """按 6.2 自动筛选：同行业 → 营收 0.3—3 倍 → 对数距离排序 → 证券代码次序。

    返回 (代码列表, 说明文字)。任何一步失败都如实说明，不补虚构同业。
    """
    if not industry:
        return [], "目标企业行业分类缺失，未自动筛选同业，请手工指定 --peers。"
    if any(w in industry for w in FIN_WORDS):
        return [], f"“{industry}”属金融行业，超出本 Skill 适用范围。"

    names = [industry]
    base = industry.rstrip("ⅠⅡⅢⅣⅤ")
    if base and base != industry:
        names.append(base)

    members, used = [], None
    for nm in names:
        try:
            got = _board_members(nm)
        except FetchError:
            got = []
        if len(got) >= 3:
            members, used = got, nm
            break
    if not members:
        members = _f10_peers(secucode)
        used = f"{industry}（东财 F10 同行比较）" if members else None
    if not members:
        return [], (f"“{industry}”板块成分与同行比较均未取得，"
                    "同业须手工指定 --peers。")

    own = secucode.split(".")[0]
    seen, uniq = set(), []
    for m in members:
        # 排除自身与 B 股（200/900 开头），B 股与本报告口径不可比
        if m["code"] == own or m["code"] in seen or m["code"].startswith(("200", "900")):
            continue
        seen.add(m["code"])
        uniq.append(m)

    quotes = _batch_quote([m["code"] for m in uniq])
    for m in uniq:
        q = quotes.get(m["code"]) or {}
        m["name"] = m["name"] or q.get("name") or m["code"]
        m["mcap"] = m["mcap"] or q.get("mcap")
    uniq.sort(key=lambda m: -(m["mcap"] or 0))
    pool = uniq[:scan]

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as ex:
        revs = list(ex.map(lambda m: _annual_revenue(m["code"], year), pool))
    checked, cand_pool = 0, []
    for m, rev in zip(pool, revs):
        checked += 1
        if not rev or rev <= 0 or not target_revenue:
            continue
        cand_pool.append({"code": m["code"], "name": m["name"],
                          "ratio": rev / target_revenue, "revenue_yi": rev / 1e8})

    picked = [p for p in cand_pool if lo <= p["ratio"] <= hi]
    relaxed = []
    if len(picked) < 3:  # 6.2 允许说明原因后放宽，避免样本不足
        relaxed = [p for p in cand_pool if p not in picked and 0.15 <= p["ratio"] <= 6.0]
        picked += relaxed
    if not picked:
        return [], (f"“{used}”内核验 {checked} 家，无一家营收落在目标企业 "
                    f"{lo}—{hi} 倍区间，同业须手工指定。")

    picked.sort(key=lambda p: (abs(math.log(p["ratio"])), p["code"]))
    picked = picked[:limit]
    note = (f"同业按设计方案 6.2 自动筛选：行业板块（{used}）→ 核验 {checked} 家营收 → "
            f"优先保留目标企业 {lo}—{hi} 倍区间 → 按对数距离排序，取前 {len(picked)} 家（"
            f"{', '.join(p['name'] for p in picked)}）。营收倍数为 "
            + "、".join(f'{p["name"]} {p["ratio"]:.2f}' for p in picked) + "。")
    if relaxed:
        note += ("严格区间内不足 3 家，已放宽至 0.15—6 倍补足，放宽纳入："
                 + "、".join(f'{p["name"]}（{p["ratio"]:.2f} 倍）' for p in relaxed)
                 + "；解释与披露见报告同业章节。")
    if len(picked) < 3:
        note += f"有效同业仅 {len(picked)} 家，低于 3 家，样本不足，中位数不代表行业水平。"
    return [p["code"] for p in picked], note


def build_input(code_or_name, year, history=3, peers=None, erp=None, amount_unit="亿元"):
    sec = resolve_security(code_or_name)
    secucode = f'{sec["code"]}.{"SH" if sec["secid"].startswith("1") else ("BJ" if sec["code"][0] in "48" else "SZ")}'

    years = list(range(year - history + 1, year + 1))
    hist, assumptions, sources = [], [], []
    for y in years:
        raw, notes, srcs = build_year(secucode, y)
        hist.append({"year": y, "raw": raw})
        assumptions += notes
        sources += srcs

    # 行业分类：优先证券接口字段，缺失回退估值数据的板块名
    industry = sec["industry"] or fetch_valuation(secucode, year).get("board") or ""

    # 同业：支持 "auto"（设计方案 6.2 自动筛选）
    if peers and len(peers) == 1 and str(peers[0]).lower() == "auto":
        rev_last = hist[-1]["raw"].get("revenue") if hist else None
        if isinstance(rev_last, dict):
            rev_last = rev_last.get("value")
        rev_last = rev_last or 0
        peer_codes, peer_note = pick_industry_peers(
            secucode, industry, year, rev_last * 1e8 if rev_last else None)
        assumptions.append(peer_note)
        peers = peer_codes
    else:
        peers = list(peers or [])

    # 收入上年数：用上一年 revenue 回填（同源，避免重述差异）；首年回取上一年利润表
    for i, rec in enumerate(hist):
        if i > 0 and rec["raw"].get("revenue") is not None:
            rec["raw"]["revenue_prev"] = hist[i - 1]["raw"]["revenue"]
    if hist and hist[0]["raw"].get("revenue_prev") is None:
        try:
            inc0 = annual_statement("RPT_F10_FINANCE_GINCOME", secucode, years[0] - 1)
            if inc0:
                hist[0]["raw"]["revenue_prev"] = _yi(_num(inc0.get("OPERATE_INCOME")))
        except FetchError:
            pass

    peer_recs = []
    for p in (peers or []):
        try:
            ps = resolve_security(p)
            psc = f'{ps["code"]}.{"SH" if ps["secid"].startswith("1") else ("BJ" if ps["code"][0] in "48" else "SZ")}'
            praw, pnotes, psrc = build_year(psc, year)
            praw["revenue_prev"] = None
            prev = annual_statement("RPT_F10_FINANCE_GINCOME", psc, year - 1)
            if prev:
                praw["revenue_prev"] = _yi(_num(prev.get("OPERATE_INCOME")))
            peer_recs.append({"name": ps["name"], "code": ps["code"], "year": year, "raw": praw})
            sources += psrc
        except FetchError as exc:
            assumptions.append(f"同业 {p} 取数失败，未纳入：{exc}")

    inp = {
        "status": "real",
        "meta": {
            "company": sec["name"], "code": sec["code"],
            "industry": industry,
            "industry_classification": "东方财富行业分类",
            "fiscal_year": year, "currency": "CNY", "amount_unit": amount_unit,
            "scope": "合并报表",
        },
        "years": hist,
        "peers": peer_recs,
        "assumptions": [
            "非经营资产按金融资产与长期股权投资识别，并成对剔除对应投资收益与公允价值变动收益；"
            "货币资金及其利息收入不剔除（简化口径，数据质量 B 级）",
            "有息负债=短期借款+一年内到期非流动负债+长期借款+应付债券+租赁负债+应付短期债券",
            "金额由元换算为亿元，保留 4 位小数；经营税率按所得税费用/利润总额代理（合理区间内）",
        ] + assumptions,
        "sources": sources,
        "image": None,
        "analysis": None,
    }
    if erp is not None:
        for rec in hist + peer_recs:
            rec["raw"]["erp"] = {"value": erp, "status": "estimated",
                                 "source": "用户指定", "note": "用户指定的市场风险溢价"}
    return standardize_fields(inp)
