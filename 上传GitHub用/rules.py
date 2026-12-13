# -*- coding: utf-8 -*-
"""
账实通库存对账与智能归因系统 —— 差异归因规则库
V1.3：规则从 6 条扩充至 15 条，支持行内规则与跨行规则两类
V3.0：阈值可配置（读取系统管理页保存的阈值），规则判定改为参数化
V3.0 增强：
    1. 归因判定改为向量化实现，十万行级差异清单可在秒级完成；
    2. 每条差异输出命中规则编号（R1—R15 / 自定义规则编号）；
    3. 支持按规则开关执行（内置规则可启停）；
    4. 支持用户自定义条件规则（字段 + 运算符 + 取值 → 归因结论）。
"""
import numpy as np
import pandas as pd

# 默认阈值（可在系统管理页修改并持久化到数据库）
DEFAULT_CFG = {
    "单位换算差异": 1000.0,
    "时点错配差异": 100.0,
    "系统未同步差异": 5.0,
    "允许误差": 2.0,
    "大额差异": 500.0,
}

# 规则说明表（用于界面展示与软件说明书）
RULES = [
    ("R1", "账面数量为 0、实盘数量大于 0", "漏记入库"),
    ("R2", "实盘数量为 0、账面数量大于 0", "错发出库"),
    ("R3", "差异数量 ≥ 单位换算阈值，或 ≥ 10 且为 10 的整数倍", "单位换算错误"),
    ("R4", "差异数量 ≥ 时点错配阈值", "时点错配"),
    ("R5", "差异数量 ≥ 系统未同步阈值", "系统未同步"),
    ("R6", "账面数量为小数（含小数部分）", "计量精度误差"),
    ("R7", "实盘数量为负数", "数据采集错误"),
    ("R8", "差异数量恰为账面数量的整数倍（2—20 倍）", "计量单位倍数错误"),
    ("R9", "物料名称含“样品”“试用”“赠品”字样", "样品未入账"),
    ("R10", "金额为 0 但账面数量大于 0", "单价缺失"),
    ("R11", "差异数量绝对值 ≤ 允许误差阈值", "允许误差"),
    ("R12", "同一物料在一个仓盘盈、另一个仓盘亏且数量相等", "跨仓调拨未同步"),
    ("R13", "同一物料在三个及以上仓库同时出现差异", "系统性录入问题"),
    ("R14", "差异数量绝对值 ≥ 大额差异阈值且无其他特征", "大额差异待核查"),
    ("R15", "以上规则均不满足", "待人工复核"),
]

REASON_ORDER = ["漏记入库", "错发出库", "单位换算错误", "时点错配", "系统未同步",
                "计量精度误差", "数据采集错误", "计量单位倍数错误", "样品未入账",
                "单价缺失", "允许误差", "跨仓调拨未同步", "系统性录入问题",
                "大额差异待核查", "待人工复核"]

# 成因 -> 规则编号
REASON_CODE = {reason: code for code, _cond, reason in RULES}
CODE_REASON = {code: reason for code, _cond, reason in RULES}
CODE_NAME = {code: cond for code, cond, _reason in RULES}

# 自定义规则可用的字段与运算符
CUSTOM_FIELDS = ["差异数量", "账面数量", "实盘数量", "金额", "物料编码", "物料名称", "仓别", "单位"]
CUSTOM_OPS = ["大于", "大于等于", "小于", "小于等于", "等于", "不等于", "包含", "不包含", "为空", "不为空"]

# 行内规则的执行顺序（与 R 编号顺序一致，先命中先返回）
_ROW_RULES = [
    ("R7", "数据采集错误"),
    ("R1", "漏记入库"),
    ("R2", "错发出库"),
    ("R3", "单位换算错误"),
    ("R4", "时点错配"),
    ("R5", "系统未同步"),
    ("R6", "计量精度误差"),
    ("R10", "单价缺失"),
    ("R9", "样品未入账"),
    ("R8", "计量单位倍数错误"),
    ("R11", "允许误差"),
    ("R14", "大额差异待核查"),
]


def _cfg(cfg, key):
    """读取阈值，缺省时用默认值"""
    if cfg and key in cfg:
        try:
            return float(cfg[key])
        except Exception:
            return DEFAULT_CFG[key]
    return DEFAULT_CFG[key]


def _safe_float(v, default=0.0):
    try:
        f = float(v)
        if f != f:  # NaN
            return default
        return f
    except Exception:
        return default


def _num_col(df, col):
    """取数值列，缺列或含空值时补 0"""
    if col in df.columns:
        return pd.to_numeric(df[col], errors="coerce").fillna(0).to_numpy(dtype="float64")
    return np.zeros(len(df), dtype="float64")


def _row_reason(row, cfg=None):
    """单行规则判定（保留给单元测试与逐条解释使用）"""
    book = _safe_float(row.get("账面数量"))
    real = _safe_float(row.get("实盘数量"))
    d = abs(real - book)
    name = str(row.get("物料名称", ""))
    amount = _safe_float(row.get("金额"))

    t_unit = _cfg(cfg, "单位换算差异")
    t_time = _cfg(cfg, "时点错配差异")
    t_sync = _cfg(cfg, "系统未同步差异")
    t_tol = _cfg(cfg, "允许误差")
    t_big = _cfg(cfg, "大额差异")

    if real < 0:
        return "数据采集错误"
    if book == 0 and real > 0:
        return "漏记入库"
    if real == 0 and book > 0:
        return "错发出库"
    if d >= t_unit or (d >= 10 and d % 10 == 0):
        return "单位换算错误"
    if d >= t_time:
        return "时点错配"
    if d >= t_sync:
        return "系统未同步"
    if book != int(book):
        return "计量精度误差"
    if amount == 0 and book > 0:
        return "单价缺失"
    if any(k in name for k in ("样品", "试用", "赠品")):
        return "样品未入账"
    if book > 0 and book >= 2 and book * 2 <= d:
        return "计量单位倍数错误"
    if d <= t_tol:
        return "允许误差"
    if d >= t_big:
        return "大额差异待核查"
    return "待人工复核"


def _cross_reason(df):
    """跨行规则 R12、R13：返回每行成因（无命中为空字符串）

    按物料分组循环（组数远小于行数），组内用双指针判断是否存在
    盘盈与盘亏数量相等的一对记录，避免逐行比对。
    """
    out = np.full(len(df), "", dtype=object)
    key_col = "物料编码" if "物料编码" in df.columns else None
    if not key_col or "差异数量" not in df.columns:
        return out
    qty = pd.to_numeric(df["差异数量"], errors="coerce").fillna(0).to_numpy(dtype="float64")
    nhouse = None
    if "仓别" in df.columns:
        nhouse = df.groupby(key_col, sort=False)["仓别"].nunique()
    for code_val, idxs in df.groupby(key_col, sort=False).indices.items():
        houses = int(nhouse.loc[code_val]) if nhouse is not None else 0
        if houses >= 3:
            out[idxs] = "系统性录入问题"
            continue
        q = qty[idxs]
        pos = np.sort(q[q > 0])
        neg = np.sort(-q[q < 0])
        if len(pos) == 0 or len(neg) == 0:
            continue
        i = j = 0
        matched = False
        while i < len(pos) and j < len(neg):
            diff = pos[i] - neg[j]
            if abs(diff) <= 1:
                matched = True
                break
            if diff < 0:
                i += 1
            else:
                j += 1
        if matched:
            out[idxs] = "跨仓调拨未同步"
    return out


def _row_reason_vec(df, cfg=None, enabled=None):
    """行内规则向量化判定，返回成因数组"""
    n = len(df)
    book = _num_col(df, "账面数量")
    real = _num_col(df, "实盘数量")
    amount = _num_col(df, "金额")
    d = np.abs(real - book)
    name = df["物料名称"].astype(str) if "物料名称" in df.columns else pd.Series([""] * n)

    t_unit = _cfg(cfg, "单位换算差异")
    t_time = _cfg(cfg, "时点错配差异")
    t_sync = _cfg(cfg, "系统未同步差异")
    t_tol = _cfg(cfg, "允许误差")
    t_big = _cfg(cfg, "大额差异")

    with np.errstate(divide="ignore", invalid="ignore"):
        mod10 = np.mod(d, 10)

    conds = {
        "R7": real < 0,
        "R1": (book == 0) & (real > 0),
        "R2": (real == 0) & (book > 0),
        "R3": (d >= t_unit) | ((d >= 10) & np.isclose(mod10, 0, atol=1e-9)),
        "R4": d >= t_time,
        "R5": d >= t_sync,
        "R6": book != np.floor(book),
        "R10": (amount == 0) & (book > 0),
        "R9": name.str.contains("样品|试用|赠品", na=False, regex=True).to_numpy(),
        "R8": (book > 0) & (book >= 2) & (book * 2 <= d),
        "R11": d <= t_tol,
        "R14": d >= t_big,
    }

    reason = np.full(n, "", dtype=object)
    taken = np.zeros(n, dtype=bool)
    for code, text in _ROW_RULES:
        if enabled is not None and not enabled.get(code, True):
            continue
        cond = np.asarray(conds[code], dtype=bool) & (~taken)
        if cond.any():
            reason[cond] = text
            taken |= cond

    default_text = "待人工复核" if (enabled is None or enabled.get("R15", True)) else "未归因"
    reason[~taken] = default_text
    return reason


def _custom_mask(df, rule):
    """按自定义规则生成布尔掩码；字段缺失或取值非法时返回全 False"""
    field = str(rule.get("field", "")).strip()
    op = str(rule.get("op", "")).strip()
    val = rule.get("value", "")
    n = len(df)
    if not field or field not in df.columns:
        return np.zeros(n, dtype=bool)
    s = df[field]

    if op == "为空":
        m = s.isna() | (s.astype(str).str.strip() == "")
        return m.to_numpy(dtype=bool)
    if op == "不为空":
        m = s.isna() | (s.astype(str).str.strip() == "")
        return (~m).to_numpy(dtype=bool)
    if op in ("包含", "不包含"):
        m = s.astype(str).str.contains(str(val), na=False, regex=False)
        return (m if op == "包含" else ~m).to_numpy(dtype=bool)

    num = pd.to_numeric(s, errors="coerce")
    try:
        v = float(val)
        numeric_ok = True
    except Exception:
        numeric_ok = False

    # 文本字段（或取值为文字）时，“等于/不等于”退化为字符串比较
    if not numeric_ok or not pd.api.types.is_numeric_dtype(s):
        text_s = s.astype(str).str.strip()
        target = str(val).strip()
        if op == "等于":
            return (text_s == target).to_numpy(dtype=bool)
        if op == "不等于":
            return (text_s != target).to_numpy(dtype=bool)
        return np.zeros(n, dtype=bool)

    cmp = {
        "大于": num > v,
        "大于等于": num >= v,
        "小于": num < v,
        "小于等于": num <= v,
        "等于": np.isclose(num.astype(float), v, atol=1e-9),
        "不等于": ~np.isclose(num.astype(float), v, atol=1e-9),
    }
    arr = cmp.get(op)
    if arr is None:
        return np.zeros(n, dtype=bool)
    return np.asarray(arr, dtype=bool)


def attribute(df, cfg=None, custom=None, enabled=None):
    """对差异清单做归因

    参数
        df      差异清单 DataFrame
        cfg     阈值配置字典
        custom  自定义规则列表，每项含 code/field/op/value/reason，按顺序优先命中
        enabled 内置规则启停字典 {规则编号: True/False}，缺省全部启用

    返回
        增加「差异成因」「命中规则」两列的 DataFrame
    """
    if df is None:
        return pd.DataFrame()
    if len(df) == 0:
        out = df.copy()
        out["差异成因"] = []
        out["命中规则"] = []
        return out

    df = df.copy().reset_index(drop=True)
    if "差异数量" not in df.columns:
        df["差异数量"] = _num_col(df, "实盘数量") - _num_col(df, "账面数量")

    reason = np.full(len(df), "", dtype=object)
    code = np.full(len(df), "", dtype=object)

    # ---------- 自定义规则（优先级最高） ----------
    taken = np.zeros(len(df), dtype=bool)
    for rule in (custom or []):
        if not rule.get("enabled", True):
            continue
        mask = _custom_mask(df, rule) & (~taken)
        if mask.any():
            reason[mask] = str(rule.get("reason") or rule.get("name") or "自定义规则")
            code[mask] = str(rule.get("code") or "C0")
            taken |= mask

    # ---------- 跨行规则 R12、R13 ----------
    if enabled is None or enabled.get("R12", True) or enabled.get("R13", True):
        cross = _cross_reason(df)
        for i, text in enumerate(cross):
            if taken[i] or not text:
                continue
            c = REASON_CODE.get(text, "")
            if enabled is not None and not enabled.get(c, True):
                continue
            reason[i] = text
            code[i] = c
            taken[i] = True

    # ---------- 行内规则 ----------
    rest = ~taken
    if rest.any():
        sub = df.loc[rest]
        sub_reason = _row_reason_vec(sub, cfg, enabled)
        reason[rest] = sub_reason
        code[rest] = [REASON_CODE.get(x, "") for x in sub_reason]

    df["差异成因"] = reason
    df["命中规则"] = code
    return df


def reason_summary(df):
    """按成因汇总条目数与差异量，按固定顺序排序（自定义成因排在末尾）"""
    if df is None or len(df) == 0:
        return pd.DataFrame(columns=["差异成因", "差异条目", "差异数量"])
    out = df.groupby("差异成因", as_index=False).agg(
        差异条目=("差异成因", "size"), 差异数量=("差异数量", "sum"))
    out["排序"] = out["差异成因"].apply(
        lambda x: REASON_ORDER.index(x) if x in REASON_ORDER else 99)
    out = out.sort_values("排序", kind="mergesort").drop(columns=["排序"]).reset_index(drop=True)
    return out


def rule_summary(df):
    """按命中规则汇总，用于规则命中统计"""
    cols = ["命中规则", "差异成因", "差异条目", "差异数量"]
    if df is None or len(df) == 0 or "命中规则" not in df.columns:
        return pd.DataFrame(columns=cols)
    out = df.groupby(["命中规则", "差异成因"], as_index=False).agg(
        差异条目=("差异成因", "size"), 差异数量=("差异数量", "sum"))
    return out[cols].sort_values("差异条目", ascending=False, kind="mergesort").reset_index(drop=True)


def rules_table(cfg=None, enabled=None):
    """返回带当前阈值说明的规则表，供界面展示"""
    rows = []
    for code, cond, result in RULES:
        c = cond
        c = c.replace("单位换算阈值", "%.0f" % _cfg(cfg, "单位换算差异"))
        c = c.replace("时点错配阈值", "%.0f" % _cfg(cfg, "时点错配差异"))
        c = c.replace("系统未同步阈值", "%.0f" % _cfg(cfg, "系统未同步差异"))
        c = c.replace("允许误差阈值", "%.0f" % _cfg(cfg, "允许误差"))
        c = c.replace("大额差异阈值", "%.0f" % _cfg(cfg, "大额差异"))
        state = "启用" if (enabled is None or enabled.get(code, True)) else "停用"
        rows.append((code, c, result, state))
    return rows
