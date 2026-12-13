# -*- coding: utf-8 -*-
"""
账实通库存对账与智能归因系统 V3.0
大连理工大学“攀登杯”创新创业竞赛项目

版本记录
V1.0：数据导入、口径归一、库存重算、差异比对、归因、图表、导出
V1.1：新增字段映射、标准模板下载、单位换算可配置
V1.2：新增 SQLite 本地数据库，支持保存对账批次、查看历史、差异趋势
V1.3：归因规则扩充至 15 条（含跨行规则），差异标红，输入数据校验
V2.0：模块化拆分（校验、规则、图表、导出、主题、账号），新增登录、
      日期区间筛选、TOP 差异图、两次批次对比、文本报告、帮助页与单元测试
"""
import io
import json
import math
import random
import datetime
import pandas as pd
import streamlit as st

import auth
import charts
import analytics
import db
import exporters
import rules
import storage
import theme
import validators

APP_NAME = "账实通库存对账与智能归因系统"
APP_VER = "V3.0"

WAREHOUSES = ["中心库", "A厂区仓", "B厂区仓", "总装线边仓", "外协库房"]
MATERIALS = ["螺栓M8", "螺母M8", "垫片", "轴承6204", "齿轮箱", "电机", "线束", "端子"]

STD_COLS = ["仓别", "物料编码", "物料名称", "数量", "单位", "单价", "金额", "日期"]
COL_ALIAS = {
    "仓别": ["仓别", "仓库", "库房", "仓库名称", "库别"],
    "物料编码": ["物料编码", "物料号", "物料代码", "料号", "编码"],
    "物料名称": ["物料名称", "品名", "物料描述", "名称"],
    "数量": ["数量", "库存数量", "结存数量", "实盘数量", "现存量"],
    "单位": ["单位", "计量单位"],
    "单价": ["单价", "价格"],
    "金额": ["金额", "金额(元)", "库存金额"],
    "日期": ["日期", "业务日期", "入库日期", "盘点日期"],
}
UNIT_FACTOR = {"个": 1, "只": 1, "件": 1, "盒": 10, "包": 10, "箱": 100}


# ============================ 演示数据 ============================
def make_demo_data(n=200, seed=2026):
    """生成演示数据：账面库存表 + 盘点实盘表，制造 24 处差异"""
    random.seed(seed)
    rows = []
    today = datetime.date(2026, 11, 30)
    for i in range(n):
        qty = random.randint(5, 3000)
        price = round(random.uniform(0.5, 300), 2)
        day = today - datetime.timedelta(days=random.randint(0, 60))
        rows.append({
            "仓别": random.choice(WAREHOUSES),
            "物料编码": "WL%04d" % (i + 1),
            "物料名称": random.choice(MATERIALS),
            "数量": qty,
            "单位": "个",
            "单价": price,
            "金额": round(qty * price, 2),
            "日期": day.strftime("%Y-%m-%d"),
        })
    book = pd.DataFrame(rows)
    real = book.copy()
    idx = random.sample(range(len(real)), 24)
    for k, i in enumerate(idx):
        base = book.loc[i, "数量"]
        if k % 6 == 0:
            real.loc[i, "数量"] = base * 10 if base <= 50 else base + 20
        elif k % 6 == 1:
            real.loc[i, "数量"] = 0
        elif k % 6 == 2:
            real.loc[i, "数量"] = base + random.randint(1, 20)
        elif k % 6 == 3:
            real.loc[i, "数量"] = max(0, base - random.randint(1, 20))
    real = real.drop(index=idx[:6]).reset_index(drop=True)
    return book, real


# ============================ 标准模板 ============================
def make_template():
    """生成标准数据模板（含填写说明与两行示例）"""
    demo = pd.DataFrame([
        ["中心库", "WL0001", "螺栓M8", 1000, "个", 2.50, 2500.00, "2026-11-30"],
        ["A厂区仓", "WL0002", "齿轮箱", 20, "箱", 300.00, 6000.00, "2026-11-30"],
    ], columns=STD_COLS)
    tips = pd.DataFrame([
        ["仓别", "必填", "仓库名称，如 中心库、A厂区仓、总装线边仓、外协库房"],
        ["物料编码", "必填", "物料唯一编码"],
        ["物料名称", "选填", "物料名称"],
        ["数量", "必填", "库存数量；实盘表填实际盘点数量"],
        ["单位", "选填", "个 / 只 / 件 / 盒 / 包 / 箱，系统按设置自动换算为个"],
        ["单价", "选填", "单价"],
        ["金额", "选填", "金额，用于统计在库金额"],
        ["日期", "选填", "业务日期，用于日期区间筛选与库龄分析"],
    ], columns=["字段", "是否必填", "填写说明"])

    buf = io.BytesIO()
    for engine in ("xlsxwriter", "openpyxl"):
        try:
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine=engine) as w:
                demo.to_excel(w, sheet_name="库存数据模板", index=False)
                tips.to_excel(w, sheet_name="填写说明", index=False)
            return buf.getvalue()
        except Exception:
            continue
    raise RuntimeError("模板生成失败：缺少 xlsxwriter 或 openpyxl")


# ============================ 字段映射 ============================
def load_alias():
    """从数据库读取别名表，失败时退回内置别名"""
    try:
        amap = storage.alias_map("字段")
        return amap if amap else {}
    except Exception:
        return {}


def guess_column(std_name, cols, amap=None):
    """在用户表头里自动猜测对应的标准列（先查别名库，再查内置别名）"""
    amap = amap or {}
    for c in cols:
        if str(c).strip() == str(std_name):
            return str(c)
    for alias, std in amap.items():
        if std == std_name:
            for c in cols:
                if str(c).strip() == alias or alias in str(c):
                    return str(c)
    for alias in COL_ALIAS.get(std_name, [std_name]):
        for c in cols:
            if str(c).strip() == alias:
                return str(c)
    for alias in COL_ALIAS.get(std_name, [std_name]):
        for c in cols:
            if alias in str(c):
                return str(c)
    return None


def mapping_ui(df, tag):
    """侧边栏字段映射控件，返回重命名后的表"""
    cols = ["（不使用）"] + [str(c) for c in df.columns]
    mapping = {}
    amap = load_alias()
    for std in STD_COLS:
        g = guess_column(std, df.columns, amap)
        idx = cols.index(g) if g in cols else 0
        sel = st.selectbox("%s · %s" % (tag, std), cols, index=idx, key="map_%s_%s" % (tag, std))
        if sel != "（不使用）":
            mapping[sel] = std
    out = df.rename(columns=mapping)
    keep = [c for c in STD_COLS if c in out.columns]
    if not keep:
        theme.error("%s：没有映射到任何标准字段" % tag)
        return None
    return out[keep].copy()


def parse_unit_map(text):
    """解析“箱=100,盒=10”形式的单位换算配置"""
    result = dict(UNIT_FACTOR)
    if not text:
        return result
    for piece in str(text).replace("，", ",").split(","):
        if "=" not in piece:
            continue
        k, v = piece.split("=", 1)
        try:
            result[k.strip()] = float(v.strip())
        except Exception:
            continue
    return result


# ============================ 口径归一 ============================
def normalize(df, unit_map=None):
    """统一字段与计量单位，得到可加总的库存数据"""
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    factor_map = unit_map if unit_map else UNIT_FACTOR

    if "单位" in df.columns and "数量" in df.columns:
        factor = df["单位"].map(factor_map).fillna(1)
        df["数量"] = (pd.to_numeric(df["数量"], errors="coerce").fillna(0) * factor).round(0)
        df["单位"] = "个"

    for c in ["数量", "单价", "金额"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)

    if "物料名称" not in df.columns:
        df["物料名称"] = "—"
    if "金额" not in df.columns:
        df["金额"] = 0.0
    return df


# ============================ 重算与比对 ============================
def recompute(book):
    """按仓别 + 物料汇总，得到可核算的账面库存视图"""
    return book.groupby(["仓别", "物料编码", "物料名称"], as_index=False).agg(
        账面数量=("数量", "sum"), 金额=("金额", "sum"))


def diff_check(stock, real):
    """账面 vs 实盘，生成差异清单"""
    if "数量" in real.columns and "实盘数量" not in real.columns:
        real = real.rename(columns={"数量": "实盘数量"})
    r = real.groupby(["仓别", "物料编码"], as_index=False).agg(实盘数量=("实盘数量", "sum"))
    df = stock.merge(r, on=["仓别", "物料编码"], how="outer")
    df["账面数量"] = df["账面数量"].fillna(0)
    df["实盘数量"] = df["实盘数量"].fillna(0)
    df["金额"] = df["金额"].fillna(0)
    df["物料名称"] = df["物料名称"].fillna("—")
    df["差异数量"] = df["实盘数量"] - df["账面数量"]
    return df[df["差异数量"] != 0].reset_index(drop=True)


def metrics(stock, diff):
    """核心对账指标"""
    total_amount = float(stock["金额"].sum()) if len(stock) else 0.0
    total_qty = float(stock["账面数量"].sum()) if len(stock) else 0.0
    diff_qty = float(diff["差异数量"].abs().sum()) if len(diff) else 0.0
    return {
        "在库金额": total_amount,
        "账面总量": total_qty,
        "差异条目": len(diff),
        "差异率": (diff_qty / total_qty * 100) if total_qty else 0.0,
        "仓库数": stock["仓别"].nunique() if len(stock) else 0,
    }


# ============================ 日期筛选 ============================
def parse_dates(book, real):
    """把日期列转成 datetime，无法解析的置空"""
    for df in (book, real):
        if "日期" in df.columns:
            df["日期"] = pd.to_datetime(df["日期"], errors="coerce")
    return book, real


def date_range_filter(book, real):
    """侧边栏日期区间筛选，返回筛选后的两张表与区间文字"""
    if "日期" not in book.columns or book["日期"].isna().all():
        return book, real, ""
    dmin = book["日期"].min().date()
    dmax = book["日期"].max().date()
    st.sidebar.markdown("**日期区间**")
    d1 = st.sidebar.date_input("开始日期", dmin, min_value=dmin, max_value=dmax)
    d2 = st.sidebar.date_input("结束日期", dmax, min_value=dmin, max_value=dmax)
    if d1 > d2:
        theme.warn("开始日期晚于结束日期，已自动交换")
        d1, d2 = d2, d1
    s1, s2 = pd.Timestamp(d1), pd.Timestamp(d2)
    b = book[(book["日期"].isna()) | ((book["日期"] >= s1) & (book["日期"] <= s2))]
    r = real[(real["日期"].isna()) | ((real["日期"] >= s1) & (real["日期"] <= s2))] \
        if "日期" in real.columns else real
    return b, r, "%s 至 %s" % (d1, d2)


# ============================ 历史对比 ============================
def compare_two_batches(batches):
    """选择两个批次做对比"""
    if len(batches) < 2:
        theme.tip("至少需要两个批次才能对比，请再次保存对账结果")
        return
    names = [b["batch_no"] for b in batches]
    c1, c2 = st.columns(2)
    b1no = c1.selectbox("批次一", names, index=1, key="cmp1")
    b2no = c2.selectbox("批次二", names, index=0, key="cmp2")
    b1 = next(b for b in batches if b["batch_no"] == b1no)
    b2 = next(b for b in batches if b["batch_no"] == b2no)
    cmp_df = pd.DataFrame([
        ["批次号", b1["batch_no"], b2["batch_no"]],
        ["保存时间", b1["created_at"], b2["created_at"]],
        ["仓库数量", b1["warehouse_cnt"], b2["warehouse_cnt"]],
        ["在库金额（元）", round(b1["amount"], 2), round(b2["amount"], 2)],
        ["账面总量", b1["qty"], b2["qty"]],
        ["差异条目", b1["diff_cnt"], b2["diff_cnt"]],
        ["差异率（%）", round(b1["diff_rate"], 2), round(b2["diff_rate"], 2)],
    ], columns=["对比项", "批次一", "批次二"])
    st.dataframe(cmp_df, use_container_width=True, hide_index=True)
    charts.compare_bar(b1, b2)


# ============================ 数据准备 ============================
def load_uploaded(f):
    """读取上传的 Excel 或 CSV"""
    if f.name.lower().endswith(".csv"):
        return pd.read_csv(f)
    return pd.read_excel(f)


def build_data():
    """根据是否上传文件，返回 (账面, 实盘, 数据来源)；失败返回 (None, None, '')"""
    st.sidebar.header("数据导入")
    f_book = st.sidebar.file_uploader("账面库存表（xlsx / csv）", type=["xlsx", "csv"])
    f_real = st.sidebar.file_uploader("盘点实盘表（xlsx / csv）", type=["xlsx", "csv"])
    st.sidebar.download_button(
        "下载标准数据模板（Excel）",
        make_template(),
        file_name="库存对账标准模板.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    if not (f_book and f_real):
        book, real = make_demo_data()
        st.sidebar.info("未上传文件，当前使用内置演示数据")
        return normalize(book), normalize(real), "演示数据"

    try:
        book_raw, real_raw = load_uploaded(f_book), load_uploaded(f_real)
    except Exception as e:
        theme.error("文件读取失败：%s" % e)
        return None, None, ""

    st.sidebar.success("文件已载入，请确认下方字段映射")
    with st.sidebar.expander("字段映射（列名对应）", expanded=True):
        book_map = mapping_ui(book_raw, "账面")
        real_map = mapping_ui(real_raw, "实盘")
    if book_map is None or real_map is None:
        theme.warn("请先完成字段映射：至少需要「仓别」「物料编码」「数量」三列")
        return None, None, ""

    fatal, warn = [], []
    for tag, df in (("账面", book_map), ("实盘", real_map)):
        f1, w1 = validators.validate(df, tag)
        fatal += f1
        warn += w1
    for msg in warn:
        theme.warn(msg)
    for msg in fatal:
        theme.error(msg)
    if fatal:
        return None, None, ""

    with st.sidebar.expander("单位换算设置", expanded=False):
        unit_text = st.text_input("自定义换算（格式：箱=100,盒=10）", "箱=100,盒=10,包=10")
    unit_map = parse_unit_map(unit_text)
    return normalize(book_map, unit_map), normalize(real_map, unit_map), "上传数据"


def fmt_dates(df):
    """展示用：把日期列格式化为 YYYY-MM-DD，去掉时间部分"""
    if df is None or len(df) == 0:
        return df
    out = df.copy()
    if "日期" in out.columns:
        try:
            s_ = pd.to_datetime(out["日期"], errors="coerce")
            out["日期"] = s_.dt.strftime("%Y-%m-%d").fillna("")
        except Exception:
            pass
    return out


def fmt_numbers(df, decimals=2):
    """展示用：金额保留两位小数、数量取整并加千分位，避免出现六位小数"""
    if df is None or len(df) == 0:
        return df
    out = df.copy()
    for col in out.columns:
        if col in ("金额", "差异金额", "账面金额", "单价"):
            try:
                out[col] = pd.to_numeric(out[col], errors="coerce").map(
                    lambda v: ("{:,.%df}" % decimals).format(v) if pd.notna(v) else "")
            except Exception:
                pass
        elif col in ("账面数量", "实盘数量", "差异数量", "数量"):
            try:
                out[col] = pd.to_numeric(out[col], errors="coerce").map(
                    lambda v: "{:,.0f}".format(v) if pd.notna(v) else "")
            except Exception:
                pass
    return out


# ============================ 页面区块 ============================
def render_metrics(m, source, date_text):
    """四个核心指标卡"""
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("在库金额（元）", "{:,.0f}".format(m["在库金额"]))
    c2.metric("账面总量（个）", "{:,.0f}".format(m["账面总量"]))
    c3.metric("差异条目", m["差异条目"])
    c4.metric("数量差异率", "%.2f%%" % m["差异率"])
    extra = " ｜ 日期区间：%s" % date_text if date_text else ""
    st.caption("数据来源：%s ｜ 仓库数：%d ｜ 差异率口径：差异数量绝对值合计 ÷ 账面总量%s"
               % (source, m["仓库数"], extra))


def tab_preview(book, real):
    """数据预览页"""
    st.subheader("账面库存表（前 20 行）")
    st.dataframe(fmt_dates(book).head(20), use_container_width=True, hide_index=True)
    st.subheader("盘点实盘表（前 20 行）")
    st.dataframe(fmt_dates(real).head(20), use_container_width=True, hide_index=True)
    score_b, why_b = validators.quality_score(book, "账面")
    score_r, why_r = validators.quality_score(real, "实盘")
    c1, c2 = st.columns(2)
    c1.metric("账面数据质量分", "%d 分" % score_b)
    c2.metric("实盘数据质量分", "%d 分" % score_r)
    if why_b:
        c1.caption("问题：" + "；".join(why_b))
    if why_r:
        c2.caption("问题：" + "；".join(why_r))
    st.caption("上传企业数据后，可在左侧「字段映射」把企业列名对应到标准字段")


def tab_stock(stock_v):
    """库存重算页"""
    st.subheader("多仓库存重算结果")
    view = stock_v
    if len(stock_v) > 1000:
        c1, c2 = st.columns([1, 3])
        top_n = c1.selectbox("显示条数", [200, 500, 1000, 5000], index=1, key="stock_topn")
        c2.caption("共 %d 条库存记录，页面按条数截取展示；导出报告不受影响" % len(stock_v))
        view = stock_v.head(top_n)
    st.dataframe(fmt_numbers(view), use_container_width=True, hide_index=True)
    st.caption("重算规则：先按单位换算设置统一为“个”，再按“仓别 + 物料编码”汇总账面数量与金额")
    if len(stock_v):
        charts.warehouse_bar(stock_v)


def tab_diff(diff_v, summary, enabled=None):
    """差异清单页"""
    st.subheader("账实差异清单")
    if len(diff_v) == 0:
        theme.tip("当前筛选条件下没有差异记录")
        return
    view = diff_v.reset_index(drop=True)

    def _paint(row):
        try:
            v = abs(float(row.get("差异数量", 0)))
        except Exception:
            v = 0
        if v >= 100:
            return ["background-color:#fde0e0"] * len(row)
        if v >= 10:
            return ["background-color:#fff6e0"] * len(row)
        return [""] * len(row)

    # 大数据量分页：一次只渲染一页，避免十万行整表卡住浏览器
    c1, c2, c3 = st.columns([1, 1, 2])
    page_size = c1.selectbox("每页行数", [50, 100, 200, 500], index=1, key="diff_page_size")
    pages = max(1, math.ceil(len(view) / page_size))
    if pages > 1:
        page = c2.number_input("页码", min_value=1, max_value=pages, value=1, step=1,
                               key="diff_page")
        c3.caption("共 %d 条差异，第 %d / %d 页" % (len(view), int(page), pages))
        start = (int(page) - 1) * page_size
        page_df = view.iloc[start:start + page_size].reset_index(drop=True)
    else:
        start = 0
        page_df = view
        c3.caption("共 %d 条差异" % len(view))

    try:
        sty = page_df.style.apply(_paint, axis=1)
        fmt = {}
        for col in page_df.columns:
            if col in ("金额", "差异金额", "账面金额"):
                fmt[col] = "{:,.2f}"
            elif col in ("账面数量", "实盘数量", "差异数量", "数量"):
                fmt[col] = "{:,.0f}"
        if fmt:
            sty = sty.format(fmt)
        st.dataframe(sty, use_container_width=True)
    except Exception:
        st.dataframe(page_df, use_container_width=True, hide_index=True)
    st.caption("颜色说明：差异数量 10 以上标黄，100 以上标红；「命中规则」列为判定该条差异所依据的规则编号")

    st.subheader("按成因汇总")
    st.dataframe(summary, use_container_width=True, hide_index=True)

    hit = rules.rule_summary(view)
    if len(hit):
        with st.expander("规则命中统计（哪条规则最常触发）"):
            st.dataframe(hit, use_container_width=True, hide_index=True)

    with st.expander("归因规则说明（内置 15 条 + 自定义规则）"):
        st.dataframe(pd.DataFrame(rules.rules_table(load_thresholds(), enabled),
                                  columns=["编号", "判断条件", "归因结论", "状态"]),
                     use_container_width=True, hide_index=True)
        try:
            customs = storage.custom_rules()
        except Exception:
            customs = []
        if customs:
            st.caption("当前生效的自定义规则：")
            st.dataframe(pd.DataFrame([
                {"编号": c["code"], "字段": c["field"], "运算符": c["op"],
                 "取值": c["value"], "归因结论": c["reason"]} for c in customs]),
                use_container_width=True, hide_index=True)
        else:
            st.caption("当前没有自定义规则，可在「系统管理 → 归因规则配置」中新增")


def tab_charts(stock_v, diff_v):
    """分析图表页"""
    if len(stock_v) == 0 or len(diff_v) == 0:
        theme.tip("数据不足，无法生成图表")
        return
    c1, c2 = st.columns(2)
    with c1:
        charts.warehouse_pie(stock_v)
    with c2:
        charts.reason_bar(diff_v)
    charts.top_material_bar(diff_v)
    st.caption("数据来源：系统自动统计")


def tab_export(stock_v, diff_v, summary, m, source):
    """报告导出页"""
    st.subheader("报告导出")
    meta = {"数据来源": source, "批次号": "未保存", **m}
    st.write("Excel 报告包含五个工作表：对账指标、库存重算、差异清单、成因汇总、归因规则")
    try:
        st.download_button(
            "下载对账报告（Excel）",
            exporters.build_excel(stock_v, diff_v, summary, meta),
            file_name="库存对账报告_%s.xlsx" % datetime.date.today().strftime("%Y%m%d"),
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except Exception as e:
        theme.error("导出 Excel 失败：%s" % e)

    st.markdown("---")
    st.write("纯文本报告适合粘贴到邮件或聊天工具：")
    txt = exporters.build_text_report(stock_v, diff_v, summary, meta)
    st.text_area("报告预览", txt, height=260)
    st.download_button("下载文本报告（txt）", txt.encode("utf-8"),
                       file_name="库存对账报告_%s.txt" % datetime.date.today().strftime("%Y%m%d"),
                       mime="text/plain")
    st.download_button("下载差异清单（CSV）", exporters.build_csv(diff_v),
                       file_name="差异清单.csv", mime="text/csv")


def tab_history(batches, cfg=None):
    """历史对账页"""
    st.subheader("历史对账记录")
    if not batches:
        theme.tip("暂无历史批次。完成一次对账后，点击左侧「保存与历史」中的按钮即可留存。")
        return
    hist = pd.DataFrame([
        {"批次号": b["batch_no"], "保存时间": b["created_at"], "数据来源": b["source"],
         "仓库数": b["warehouse_cnt"], "在库金额": b["amount"], "账面总量": b["qty"],
         "差异条目": b["diff_cnt"], "差异率(%)": round(b["diff_rate"], 2)}
        for b in batches])
    st.dataframe(hist, use_container_width=True, hide_index=True)
    charts.trend_line(hist)

    st.markdown("---")
    st.subheader("两次对账对比")
    compare_two_batches(batches)

    st.markdown("---")
    st.subheader("批次差异明细")
    pick = st.selectbox("选择批次", [b["batch_no"] for b in batches])
    if pick:
        try:
            rows = db.load_diff(pick)
            if rows:
                show = rows[:200]
                st.dataframe(pd.DataFrame(show), use_container_width=True, hide_index=True)
                if len(rows) > len(show):
                    st.caption("该批次共 %d 条差异明细，此处显示前 200 条" % len(rows))
            else:
                theme.tip("该批次没有差异记录")
        except Exception as e:
            theme.error("读取明细失败：%s" % e)

    with st.expander("数据库维护"):
        b_cnt, s_cnt, d_cnt = db.count_records()
        st.caption("数据库：共 %d 个批次、%d 条库存明细、%d 条差异明细" % (b_cnt, s_cnt, d_cnt))
        st.caption("数据库文件 kcdz.db 与程序同目录，单文件，可直接备份或删除")
        if st.button("清空全部历史批次"):
            if not auth.can_write():
                theme.error("当前角色无清空权限")
            else:
                try:
                    db.clear_all()
                    theme.ok("已清空，请刷新页面查看")
                except Exception as e:
                    theme.error("清空失败：%s" % e)


def tab_help():
    """帮助页"""
    st.subheader("使用帮助")
    st.markdown("""
**一、三步完成一次对账**

1. 在左侧上传「账面库存表」和「盘点实盘表」，两份都要上传
2. 若列名与标准不一致，在「② 字段映射」里逐个下拉选择对应关系
3. 查看指标卡与九个功能页签，需要留档时点击「保存本次对账为批次」

**二、标准字段**

| 字段 | 是否必填 | 说明 |
|---|---|---|
| 仓别 | 必填 | 仓库名称，如中心库、A厂区仓、总装线边仓 |
| 物料编码 | 必填 | 物料唯一编码 |
| 数量 | 必填 | 库存数量或盘点实盘数量 |
| 物料名称 | 选填 | 物料名称 |
| 单位 | 选填 | 个、箱、盒、包，系统按设置自动换算 |
| 单价 / 金额 | 选填 | 用于统计在库金额 |
| 日期 | 选填 | 用于日期区间筛选 |

**三、常见问题**

- 上传后没有差异：可能两张表完全一致，或数量列没有映射成功
- 差异率特别高：数据量很小时差异率会被放大，属正常现象
- 保存按钮无效：查看者角色无保存权限，请用 admin 或 account 登录
- 导出失败：缺少 xlsxwriter 或 openpyxl，重新运行启动脚本安装依赖
""")
    st.markdown("---")
    st.caption("软件名称：%s　版本：%s" % (APP_NAME, APP_VER))


# ============================ 阈值 ============================
def load_thresholds():
    """从数据库读取归因阈值，失败时用默认值"""
    cfg = dict(rules.DEFAULT_CFG)
    try:
        for key in list(cfg.keys()):
            v = storage.get_config_float("阈值_" + key, cfg[key])
            cfg[key] = v
    except Exception:
        pass
    return cfg


def load_rule_cfg():
    """读取规则启停状态与自定义规则，失败时退回全启用、无自定义"""
    try:
        return storage.enabled_map(), storage.custom_rules()
    except Exception:
        return None, []


@st.cache_data(show_spinner="正在计算对账结果…", max_entries=4)
def compute_pipeline(book, real):
    """库存重算 + 差异比对 + 归因；结果按输入数据缓存，避免每次交互重复计算"""
    cfg = load_thresholds()
    enabled, custom = load_rule_cfg()
    stock = recompute(book)
    diff = rules.attribute(diff_check(stock, real), cfg, custom=custom, enabled=enabled)
    return stock, diff


# ============================ 分析看板 ============================
def tab_analytics(book, stock_v, diff_v, cfg):
    """库存分析看板：健康度、库龄、ABC、安全库存、结构分析"""
    st.subheader("库存健康度")
    hm = analytics.health_metrics(stock_v, diff_v)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("在库金额（元）", "{:,.0f}".format(hm["在库金额"]))
    c2.metric("数量差异率", "%.2f%%" % hm["数量差异率(%)"])
    c3.metric("差异条目金额占比", "%.2f%%" % hm["金额差异率(%)"])
    c4.metric("差异条目", hm["差异条目"])
    st.caption("口径说明：数量差异率 = 差异数量绝对值合计 ÷ 账面总量；差异条目金额占比 = 差异条目涉及的账面金额合计 ÷ 在库金额")

    st.markdown("---")
    st.subheader("库龄分析")
    try:
        lt = storage.get_config_float("库存_提前期天数", 7)
        sf = storage.get_config_float("库存_安全系数", 1.65)
    except Exception:
        lt, sf = 7, 1.65
    aging_agg, aging_detail = analytics.aging_analysis(book)
    if len(aging_agg):
        st.caption("共 5 个库龄档位（30 天内、31—60、61—90、91—180、180 天以上），无数据的档位不显示")
        c1, c2 = st.columns(2)
        with c1:
            st.dataframe(aging_agg, use_container_width=True, hide_index=True)
        with c2:
            charts.aging_bar(aging_agg)
        with st.expander("查看库龄明细（按库龄倒序，前 100 条）"):
            st.dataframe(aging_detail.head(100), use_container_width=True, hide_index=True)
    else:
        theme.tip("数据中没有日期列，无法做库龄分析")

    st.markdown("---")
    st.subheader("ABC 分类")
    a_ratio = storage.get_config_float("库存_ABC_A类占比", 80)
    ab_ratio = storage.get_config_float("库存_ABC_B类占比", 95)
    abc_df = analytics.abc_classify(stock_v, a_ratio, ab_ratio)
    abc_sum = analytics.abc_summary(abc_df)
    if len(abc_df):
        c1, c2 = st.columns(2)
        with c1:
            st.dataframe(abc_sum, use_container_width=True, hide_index=True)
        with c2:
            charts.abc_pie(abc_sum)
        with st.expander("查看 ABC 明细（按金额倒序）"):
            st.dataframe(abc_df, use_container_width=True, hide_index=True)
        st.caption("分类规则：A 类为累计金额占比 ≤ %.0f%% 的物料，B 类为 ≤ %.0f%%，其余为 C 类"
                   % (a_ratio, ab_ratio))

    st.markdown("---")
    st.subheader("安全库存测算")
    ss = analytics.safety_stock(book, lt, sf)
    if len(ss):
        st.dataframe(ss.head(30), use_container_width=True, hide_index=True)
        st.caption("测算说明：安全库存 ≈ 安全系数 × 日消耗估算 × √提前期；再订货点 = 日消耗估算 × 提前期 + 安全库存。"
                   "当前安全系数 %.2f、提前期 %.0f 天，可在「系统管理」中调整。" % (sf, lt))
    else:
        theme.tip("数据不足，无法测算安全库存")

    st.markdown("---")
    st.subheader("库存结构分析")
    by_wh, by_mat = analytics.structure_analysis(stock_v)
    if len(by_wh):
        c1, c2 = st.columns(2)
        with c1:
            st.caption("按仓别")
            st.dataframe(by_wh, use_container_width=True, hide_index=True)
        with c2:
            st.caption("金额前 10 的物料")
            st.dataframe(by_mat, use_container_width=True, hide_index=True)


# ============================ 系统管理 ============================
def tab_admin():
    """系统管理：阈值配置、别名库、用户库、操作日志"""
    if auth.current_role() != "系统管理员":
        theme.warn("当前角色为「%s」，仅系统管理员可进入系统管理。"
                   "如需调整阈值、别名库或用户，请使用 admin 账号登录。"
                   % auth.current_role())
        st.info("系统管理包含阈值配置、字段别名库、用户管理与操作日志，属于管理员功能，"
                "对账员与查看者不开放，避免误改影响对账结果。")
        return

    st.subheader("一、归因阈值配置")
    cfg_all = storage.get_all_config()
    LABEL_MAP = {
        "阈值_单位换算差异": "单位换算差异阈值（R3，≥）",
        "阈值_时点错配差异": "时点错配差异阈值（R4，≥）",
        "阈值_系统未同步差异": "系统未同步差异阈值（R5，≥）",
        "阈值_允许误差": "允许误差阈值（R11，≤）",
        "阈值_大额差异": "大额差异阈值（R14，≥）",
    }
    st.caption("修改后点击保存，刷新页面即生效。括号内为该阈值对应的规则编号。")
    with st.form("cfg_form"):
        new_vals = {}
        cols = st.columns(3)
        i = 0
        for item in cfg_all:
            if not item["cfg_key"].startswith("阈值_"):
                continue
            with cols[i % 3]:
                label = LABEL_MAP.get(item["cfg_key"], item["cfg_key"].replace("阈值_", ""))
                new_vals[item["cfg_key"]] = st.text_input(label, item["cfg_value"])
            i += 1
        saved = st.form_submit_button("保存阈值")
    if saved:
        try:
            for k, v in new_vals.items():
                storage.set_config(k, v)
            st.cache_data.clear()
            theme.ok("已保存，刷新页面后生效")
        except Exception as e:
            theme.error("保存失败：%s" % e)

    st.markdown("---")
    st.subheader("二、归因规则配置")
    st.caption("内置 15 条规则可逐条启用或停用；自定义规则按「字段 + 运算符 + 取值」新增，"
               "归因时优先于内置规则命中，适合企业按自有流程扩充判定口径。")
    try:
        all_rules = storage.list_rules()
    except Exception as e:
        all_rules = []
        theme.error("读取规则失败：%s" % e)
    builtin = [r for r in all_rules if not r["is_custom"]]
    customs = [r for r in all_rules if r["is_custom"]]

    if builtin:
        rule_df = pd.DataFrame([{
            "启用": bool(r["enabled"]), "编号": r["code"],
            "判断条件": r["name"], "归因结论": r["reason"]} for r in builtin])
        edited = st.data_editor(
            rule_df, use_container_width=True, hide_index=True, key="rule_editor",
            disabled=["编号", "判断条件", "归因结论"],
            column_config={"启用": st.column_config.CheckboxColumn("启用", width="small")})
        c1, c2 = st.columns([1, 3])
        if c1.button("保存规则开关"):
            try:
                storage.set_rules_enabled(
                    {row["编号"]: bool(row["启用"]) for _, row in edited.iterrows()})
                st.cache_data.clear()
                theme.ok("规则开关已保存，刷新页面后生效")
            except Exception as e:
                theme.error("保存失败：%s" % e)
        c2.caption("停用某条规则后，原本由它判定的差异会落到后续规则或「待人工复核」")

    st.markdown("**自定义规则**")
    if customs:
        st.dataframe(pd.DataFrame([{
            "编号": r["code"], "规则名称": r["name"], "字段": r["field"],
            "运算符": r["op"], "取值": r["value"], "归因结论": r["reason"],
            "启用": "是" if r["enabled"] else "否"} for r in customs]),
            use_container_width=True, hide_index=True)
    else:
        theme.tip("暂无自定义规则。下面的表单可新增，例如「物料编码以 9 开头 → 外协物料待确认」")
    with st.form("custom_rule_form"):
        c1, c2, c3 = st.columns(3)
        c_field = c1.selectbox("判断字段", rules.CUSTOM_FIELDS)
        c_op = c2.selectbox("运算符", rules.CUSTOM_OPS)
        c_val = c3.text_input("取值（数字或文字）")
        c_reason = st.text_input("归因结论（显示在差异清单的成因列）")
        c_name = st.text_input("规则名称（选填，便于识别）")
        c_ok = st.form_submit_button("新增自定义规则")
    if c_ok:
        if not c_reason.strip():
            theme.warn("请填写归因结论")
        else:
            try:
                code = storage.add_custom_rule(c_field, c_op, c_val.strip(),
                                               c_reason.strip(), c_name.strip())
                st.cache_data.clear()
                theme.ok("已新增自定义规则 %s：%s %s %s → %s"
                         % (code, c_field, c_op, c_val.strip(), c_reason.strip()))
            except Exception as e:
                theme.error("新增失败：%s" % e)
    if customs:
        with st.form("custom_rule_del_form"):
            d_code = st.selectbox("选择要删除的自定义规则",
                                  ["%s（%s）" % (r["code"], r["reason"]) for r in customs])
            d_ok = st.form_submit_button("删除该规则")
        if d_ok:
            try:
                storage.delete_custom_rule(d_code.split("（")[0])
                st.cache_data.clear()
                theme.ok("已删除 %s" % d_code.split("（")[0])
            except Exception as e:
                theme.error("删除失败：%s" % e)

    with st.expander("规则配置的导出与导入"):
        st.caption("导出的 JSON 含规则启停状态与全部自定义规则，可在其他电脑一键恢复配置")
        st.download_button("导出规则配置（JSON）", storage.export_rules(),
                           file_name="归因规则配置.json", mime="application/json")
        up = st.file_uploader("选择规则配置文件", type=["json"], key="rule_import_file")
        if up is not None and st.button("确认导入该配置"):
            try:
                n, msg = storage.import_rules(up.read().decode("utf-8"))
                st.cache_data.clear()
                theme.ok(msg)
            except Exception as e:
                theme.error("导入失败：%s" % e)

    st.markdown("---")
    st.subheader("三、库存测算参数")
    with st.form("param_form"):
        lt = st.text_input("提前期天数", storage.get_config("库存_提前期天数", "7"))
        sf = st.text_input("安全系数（1.28 约 90% 服务水平，1.65 约 95%）",
                           storage.get_config("库存_安全系数", "1.65"))
        a1 = st.text_input("ABC 分析 A 类累计占比上限（%）", storage.get_config("库存_ABC_A类占比", "80"))
        a2 = st.text_input("ABC 分析 B 类累计占比上限（%）", storage.get_config("库存_ABC_B类占比", "95"))
        ok2 = st.form_submit_button("保存参数")
    if ok2:
        try:
            storage.set_config("库存_提前期天数", lt)
            storage.set_config("库存_安全系数", sf)
            storage.set_config("库存_ABC_A类占比", a1)
            storage.set_config("库存_ABC_B类占比", a2)
            theme.ok("参数已保存")
        except Exception as e:
            theme.error("保存失败：%s" % e)

    st.markdown("---")
    st.subheader("四、字段别名库")
    st.caption("别名库用于上传企业数据时自动识别列名，例如把「料号」自动识别为「物料编码」")
    alias_rows = storage.list_alias("字段")
    if alias_rows:
        st.dataframe(pd.DataFrame(alias_rows)[["标准字段", "别名", "id"]]
                     if False else pd.DataFrame(
                         [{"别名": r["alias"], "标准字段": r["standard"], "编号": r["id"]}
                          for r in alias_rows]),
                     use_container_width=True, hide_index=True)
    with st.form("alias_form"):
        c1, c2 = st.columns(2)
        new_alias = c1.text_input("新增别名（企业里的写法）")
        new_std = c2.selectbox("对应标准字段", STD_COLS)
        add_ok = st.form_submit_button("添加别名")
    if add_ok and new_alias.strip():
        try:
            storage.add_alias("字段", new_alias.strip(), new_std)
            theme.ok("已添加：%s → %s" % (new_alias.strip(), new_std))
        except Exception as e:
            theme.error("添加失败：%s" % e)
    if alias_rows:
        with st.form("alias_del_form"):
            del_id = st.selectbox("选择要删除的别名编号",
                                  [r["id"] for r in alias_rows])
            del_ok = st.form_submit_button("删除该别名")
        if del_ok:
            try:
                storage.delete_alias(del_id)
                theme.ok("已删除编号 %s" % del_id)
            except Exception as e:
                theme.error("删除失败：%s" % e)

    st.markdown("---")
    st.subheader("五、用户管理")
    users = storage.list_users()
    if users:
        st.dataframe(pd.DataFrame(users), use_container_width=True, hide_index=True)
    with st.form("user_form"):
        c1, c2, c3 = st.columns(3)
        nu = c1.text_input("用户名")
        np = c2.text_input("密码", type="password")
        nr = c3.selectbox("角色", ["对账员", "查看者", "系统管理员"])
        u_ok = st.form_submit_button("新增/重置用户")
    if u_ok and nu.strip() and np.strip():
        try:
            storage.add_user(nu.strip(), auth.hash_pwd(np.strip()), nr)
            theme.ok("已保存用户：%s（%s）" % (nu.strip(), nr))
        except Exception as e:
            theme.error("保存失败：%s" % e)
    if users:
        with st.form("user_del_form"):
            du = st.selectbox("选择要删除的用户", [u["username"] for u in users])
            d_ok = st.form_submit_button("删除该用户")
        if d_ok:
            if du == auth.current_user():
                theme.error("不能删除当前登录用户")
            else:
                try:
                    storage.delete_user(du)
                    theme.ok("已删除用户：%s" % du)
                except Exception as e:
                    theme.error("删除失败：%s" % e)

    st.markdown("---")
    st.subheader("六、操作日志")
    try:
        logs = db.list_logs(limit=100) if hasattr(db, "list_logs") else []
    except Exception as e:
        logs = []
        theme.error("读取日志失败：%s" % e)
    if logs:
        log_df = pd.DataFrame(logs).rename(columns={
            "id": "编号", "ts": "时间", "action": "操作", "detail": "详情"})
        st.dataframe(log_df, use_container_width=True, hide_index=True)
    else:
        theme.tip("暂无操作日志（保存批次、清空历史等操作会自动记录）")


# ============================ 主入口 ============================
def main():
    st.set_page_config(page_title="%s %s" % (APP_NAME, APP_VER), layout="wide")
    theme.apply_theme()
    auth.require_login(APP_NAME, APP_VER)
    theme.page_header(APP_NAME, APP_VER, auth.current_user(), auth.current_role())

    book, real, source = build_data()
    if book is None:
        auth.logout_button()
        theme.footer(APP_NAME, APP_VER)
        return

    abook, areal = book.copy(), real.copy()
    if "日期" in abook.columns:
        abook, areal = parse_dates(abook, areal)
        abook, areal, date_text = date_range_filter(abook, areal)
    else:
        date_text = ""

    stock, diff = compute_pipeline(abook, areal)
    cfg = load_thresholds()
    rule_enabled, _custom_rules = load_rule_cfg()

    st.sidebar.markdown("---")
    st.sidebar.header("筛选条件")
    wh_options = sorted(stock["仓别"].dropna().unique().tolist())
    wh_pick = st.sidebar.multiselect("按仓别筛选", wh_options, default=wh_options)
    keyword = st.sidebar.text_input("物料关键字搜索", "")

    stock_v = stock[stock["仓别"].isin(wh_pick)] if wh_pick else stock
    diff_v = diff[diff["仓别"].isin(wh_pick)] if wh_pick else diff
    if keyword.strip():
        kw = keyword.strip()
        mask_s = (stock_v["物料名称"].astype(str).str.contains(kw, na=False) |
                  stock_v["物料编码"].astype(str).str.contains(kw, na=False))
        mask_d = (diff_v["物料名称"].astype(str).str.contains(kw, na=False) |
                  diff_v["物料编码"].astype(str).str.contains(kw, na=False))
        stock_v, diff_v = stock_v[mask_s], diff_v[mask_d]

    summary = rules.reason_summary(diff_v)
    m = metrics(stock_v, diff_v)

    st.sidebar.markdown("---")
    st.sidebar.header("保存与历史")
    if st.sidebar.button("保存本次对账为批次"):
        if not auth.can_write():
            theme.error("当前角色无保存权限")
        else:
            try:
                bn = db.save_batch(source, stock_v, diff_v, m)
                theme.ok("已保存批次：%s" % bn)
            except Exception as e:
                theme.error("保存失败：%s" % e)
    try:
        b_cnt, s_cnt, d_cnt = db.count_records()
        st.sidebar.caption("数据库：共 %d 个批次、%d 条库存、%d 条差异" % (b_cnt, s_cnt, d_cnt))
    except Exception:
        pass
    auth.logout_button()

    render_metrics(m, source, date_text)

    tabs = st.tabs(["数据预览", "库存重算", "差异清单", "差异图表", "报告导出",
                    "分析看板", "历史对账", "系统管理", "帮助"])
    with tabs[0]:
        tab_preview(abook, areal)
    with tabs[1]:
        tab_stock(stock_v)
    with tabs[2]:
        tab_diff(diff_v, summary, rule_enabled)
    with tabs[3]:
        tab_charts(stock_v, diff_v)
    with tabs[4]:
        tab_export(stock_v, diff_v, summary, m, source)
    with tabs[5]:
        tab_analytics(abook, stock_v, diff_v, cfg)
    with tabs[6]:
        try:
            batches = db.list_batches()
        except Exception as e:
            batches = []
            theme.error("读取数据库失败：%s" % e)
        tab_history(batches, cfg)
    with tabs[7]:
        tab_admin()
    with tabs[8]:
        tab_help()

    theme.footer(APP_NAME, APP_VER)


if __name__ == "__main__":
    main()
