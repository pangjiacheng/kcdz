# -*- coding: utf-8 -*-
"""
跨区多级库存对账与差异归因系统 —— 输入数据校验模块
V2.0：把校验逻辑从主程序抽出，统一处理缺列、空表、非数字、空仓别等问题
"""
import pandas as pd

REQUIRED_COLS = ["仓别", "物料编码", "数量"]
OPTIONAL_COLS = ["物料名称", "单位", "单价", "金额", "日期"]


def check_empty(df, tag):
    """检查文件是否为空表"""
    if df is None:
        return ["%s：文件未读取成功" % tag]
    if len(df) == 0:
        return ["%s：文件没有数据行" % tag]
    return []


def check_required(df, tag):
    """检查必填列是否齐全"""
    problems = []
    for c in REQUIRED_COLS:
        if c not in df.columns:
            problems.append("%s：缺少必填列「%s」" % (tag, c))
    return problems


def check_numeric(df, tag):
    """检查数量列是否为可转换的数值"""
    problems = []
    if "数量" not in df.columns or len(df) == 0:
        return problems
    num = pd.to_numeric(df["数量"], errors="coerce")
    bad = int(num.isna().sum())
    if bad > 0:
        problems.append("%s：数量列有 %d 行为空或非数字，系统已按 0 处理" % (tag, bad))
    zero_rows = int((num.fillna(0) == 0).sum())
    if zero_rows > 0:
        problems.append("%s：数量列有 %d 行为 0" % (tag, zero_rows))
    return problems


def _blank_mask(series):
    """返回空值掩码：同时覆盖 NaN/None 与空白字符串"""
    try:
        na = series.isna()
    except Exception:
        na = series.astype(str).str.strip().isin(["", "nan", "None"])
    text = series.astype(str).str.strip()
    blank_text = text.isin(["", "nan", "None"])
    return na | blank_text


def check_blank_key(df, tag):
    """检查仓别、物料编码是否为空（NaN 与空白字符串都算空）"""
    problems = []
    for c in ["仓别", "物料编码"]:
        if c in df.columns and len(df) > 0:
            blank = int(_blank_mask(df[c]).sum())
            if blank > 0:
                problems.append("%s：「%s」有 %d 行为空" % (tag, c, blank))
    return problems


def check_duplicate(df, tag):
    """检查仓别 + 物料编码是否重复（重复会合并计算，需提示）"""
    problems = []
    if len(df) == 0:
        return problems
    if "仓别" in df.columns and "物料编码" in df.columns:
        dup = int(df.duplicated(subset=["仓别", "物料编码"]).sum())
        if dup > 0:
            problems.append("%s：有 %d 行「仓别+物料编码」重复，系统会按同一条目合并汇总" % (tag, dup))
    return problems


def check_category(df, tag):
    """检查数量列是否混入文字描述"""
    problems = []
    if "数量" not in df.columns or len(df) == 0:
        return problems
    sample = df["数量"].astype(str).head(50)
    has_text = sample.str.contains(r"[^\d\.\-\+\s]", na=False).sum()
    if has_text > 0:
        problems.append("%s：数量列疑似含文字内容，请确认列是否映射正确" % tag)
    return problems


def validate(df, tag):
    """执行全套校验，返回 (致命问题, 提示信息)"""
    fatal = []
    warn = []
    fatal += check_empty(df, tag)
    if fatal:
        return fatal, warn
    fatal += check_required(df, tag)
    warn += check_numeric(df, tag)
    warn += check_blank_key(df, tag)
    warn += check_duplicate(df, tag)
    warn += check_category(df, tag)
    return fatal, warn


def quality_score(df, tag):
    """计算一个简单的数据质量分（0—100），用于界面展示"""
    if df is None or len(df) == 0:
        return 0, ["空表"]
    score = 100
    reasons = []
    for c in REQUIRED_COLS:
        if c not in df.columns:
            score -= 40
            reasons.append("缺列：%s" % c)
    if "数量" in df.columns:
        num = pd.to_numeric(df["数量"], errors="coerce")
        bad = int(num.isna().sum())
        if bad:
            score -= min(20, bad * 2)
            reasons.append("数量非数字 %d 行" % bad)
    if "仓别" in df.columns:
        blank = int(_blank_mask(df["仓别"]).sum())
        if blank:
            score -= min(15, blank * 2)
            reasons.append("仓别为空 %d 行" % blank)
    if "日期" in df.columns:
        blank_date = int((df["日期"].astype(str).str.strip() == "").sum())
        if blank_date:
            score -= min(10, blank_date)
            reasons.append("日期为空 %d 行" % blank_date)
    score = max(0, min(100, score))
    return score, reasons
