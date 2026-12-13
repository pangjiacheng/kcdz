# -*- coding: utf-8 -*-
"""
跨区多级库存对账与智能归因系统 —— 库存分析模块
V3.0：库龄分析、ABC 分类、安全库存测算、库存结构分析
说明：所有测算均基于现有账面与盘点数据做近似估算，界面上需标注口径
"""
import pandas as pd

AGING_BUCKETS = [(0, 30, "30 天以内"), (31, 60, "31—60 天"), (61, 90, "61—90 天"),
                 (91, 180, "91—180 天"), (181, 3650, "180 天以上")]


def aging_analysis(book, as_of=None):
    """
    库龄分析：按物料最早入库日期与统计基准日之差分档
    返回 (分档汇总表, 明细表)
    """
    empty = pd.DataFrame(columns=["库龄档位", "物料条目", "数量", "金额", "金额占比(%)"])
    if book is None or len(book) == 0 or "日期" not in book.columns:
        return empty, pd.DataFrame()
    df = book.copy()
    df["日期"] = pd.to_datetime(df["日期"], errors="coerce")
    as_of = pd.Timestamp(as_of) if as_of is not None else pd.Timestamp.today().normalize()
    df["库龄天数"] = (as_of - df["日期"]).dt.days
    df["库龄天数"] = df["库龄天数"].fillna(0).clip(lower=0)

    def bucket(d):
        for lo, hi, name in AGING_BUCKETS:
            if lo <= d <= hi:
                return name
        return "180 天以上"

    df["库龄档位"] = df["库龄天数"].apply(bucket)
    agg = df.groupby("库龄档位", as_index=False).agg(
        物料条目=("物料编码", "count"), 数量=("数量", "sum"), 金额=("金额", "sum"))
    total = float(agg["金额"].sum())
    agg["金额占比(%)"] = (agg["金额"] / total * 100).round(2) if total else 0.0
    order = [b[2] for b in AGING_BUCKETS]
    agg["排序"] = agg["库龄档位"].apply(lambda x: order.index(x) if x in order else 99)
    agg = agg.sort_values("排序").drop(columns=["排序"]).reset_index(drop=True)
    detail = df.sort_values("库龄天数", ascending=False)[
        ["仓别", "物料编码", "物料名称", "数量", "金额", "日期", "库龄天数", "库龄档位"]]
    return agg, detail


def abc_classify(stock, a_ratio=80.0, ab_ratio=95.0):
    """
    ABC 分类：按金额从大到小累计占比
    A 类：累计占比 ≤ a_ratio；B 类：≤ ab_ratio；其余为 C 类
    """
    empty = pd.DataFrame(columns=["物料编码", "物料名称", "金额", "金额占比(%)", "累计占比(%)", "分类"])
    if stock is None or len(stock) == 0:
        return empty
    df = stock.groupby(["物料编码", "物料名称"], as_index=False).agg(金额=("金额", "sum"))
    total = float(df["金额"].sum())
    if total <= 0:
        df["金额占比(%)"] = 0.0
        df["累计占比(%)"] = 0.0
        df["分类"] = "C"
        return df
    df = df.sort_values("金额", ascending=False).reset_index(drop=True)
    df["金额占比(%)"] = (df["金额"] / total * 100).round(2)
    df["累计占比(%)"] = df["金额占比(%)"].cumsum().round(2)

    def cls(cum):
        if cum <= a_ratio:
            return "A"
        if cum <= ab_ratio:
            return "B"
        return "C"

    df["分类"] = df["累计占比(%)"].apply(cls)
    return df


def abc_summary(abc_df):
    """ABC 分类汇总"""
    empty = pd.DataFrame(columns=["分类", "物料数", "金额", "金额占比(%)"])
    if abc_df is None or len(abc_df) == 0:
        return empty
    agg = abc_df.groupby("分类", as_index=False).agg(
        物料数=("物料编码", "count"), 金额=("金额", "sum"))
    total = float(agg["金额"].sum())
    agg["金额占比(%)"] = (agg["金额"] / total * 100).round(2) if total else 0.0
    return agg.sort_values("分类").reset_index(drop=True)


def safety_stock(book, lead_time_days=7.0, service_factor=1.65, as_of=None):
    """
    安全库存测算（近似）
    安全库存 ≈ 安全系数 × 日消耗标准差 × √提前期 + 日消耗 × 提前期 × 0
    此处以物料日消耗的近似估算（账面数量 / 在库天数）为基础
    """
    columns = ["物料编码", "物料名称", "日均库存", "日消耗估算", "提前期(天)", "安全库存建议", "再订货点"]
    if book is None or len(book) == 0:
        return pd.DataFrame(columns=columns)
    df = book.copy()
    if "日期" in df.columns:
        df["日期"] = pd.to_datetime(df["日期"], errors="coerce")
        span = (df["日期"].max() - df["日期"].min()).days if df["日期"].notna().any() else 0
    else:
        span = 0
    days = max(int(span), 1)
    agg = df.groupby(["物料编码", "物料名称"], as_index=False).agg(数量=("数量", "sum"))
    agg["日均库存"] = (agg["数量"] / days).round(2)
    agg["日消耗估算"] = (agg["数量"] / days * 0.6).round(2)
    agg["提前期(天)"] = round(float(lead_time_days), 1)
    agg["安全库存建议"] = (float(service_factor) * agg["日消耗估算"] *
                          (float(lead_time_days) ** 0.5)).round(0)
    agg["再订货点"] = (agg["日消耗估算"] * float(lead_time_days) + agg["安全库存建议"]).round(0)
    return agg[columns].sort_values("安全库存建议", ascending=False).reset_index(drop=True)


def structure_analysis(stock):
    """库存结构分析：按仓别与按物料两个维度"""
    if stock is None or len(stock) == 0:
        return pd.DataFrame(), pd.DataFrame()
    by_wh = stock.groupby("仓别", as_index=False).agg(
        物料条目=("物料编码", "count"), 数量=("账面数量", "sum"), 金额=("金额", "sum"))
    total = float(by_wh["金额"].sum())
    by_wh["金额占比(%)"] = (by_wh["金额"] / total * 100).round(2) if total else 0.0
    by_mat = stock.groupby("物料名称", as_index=False).agg(
        数量=("账面数量", "sum"), 金额=("金额", "sum")).sort_values("金额", ascending=False).head(10)
    return by_wh.sort_values("金额", ascending=False).reset_index(drop=True), by_mat.reset_index(drop=True)


def health_metrics(stock, diff):
    """库存健康度综合指标"""
    total_amount = float(stock["金额"].sum()) if len(stock) else 0.0
    total_qty = float(stock["账面数量"].sum()) if len(stock) else 0.0
    diff_qty = float(diff["差异数量"].abs().sum()) if len(diff) else 0.0
    diff_amount = float(diff["金额"].abs().sum()) if len(diff) and "金额" in diff.columns else 0.0
    return {
        "在库金额": round(total_amount, 2),
        "账面总量": round(total_qty, 2),
        "差异条目": len(diff) if diff is not None else 0,
        "差异数量合计": round(diff_qty, 2),
        "差异金额合计": round(diff_amount, 2),
        "数量差异率(%)": round(diff_qty / total_qty * 100, 2) if total_qty else 0.0,
        "金额差异率(%)": round(diff_amount / total_amount * 100, 2) if total_amount else 0.0,
    }
