# -*- coding: utf-8 -*-
"""
跨区多级库存对账与差异归因系统 —— 图表模块
V2.0：统一封装四类图表，无 plotly 时自动降级为内置柱状图
"""
import pandas as pd
import streamlit as st

try:
    import plotly.express as px
    HAS_PLOTLY = True
except Exception:
    HAS_PLOTLY = False


def has_plotly():
    """是否具备 plotly 绘图能力"""
    return HAS_PLOTLY


def warehouse_pie(stock, key="pie_wh"):
    """图：各仓库存金额占比"""
    if stock is None or len(stock) == 0:
        st.info("没有库存数据，无法绘制仓别占比图")
        return
    data = stock.groupby("仓别", as_index=False).agg(金额=("金额", "sum"))
    if HAS_PLOTLY:
        fig = px.pie(data, names="仓别", values="金额",
                     title="各仓库存金额占比", hole=0.3)
        fig.update_traces(textposition="inside", textinfo="percent+label")
        st.plotly_chart(fig, use_container_width=True, key=key)
    else:
        st.bar_chart(data.set_index("仓别")["金额"])


def reason_bar(diff, key="bar_reason"):
    """图：差异成因分布"""
    if diff is None or len(diff) == 0:
        st.info("没有差异数据，无法绘制成因分布图")
        return
    data = diff.groupby("差异成因", as_index=False).agg(差异条目=("差异成因", "size"))
    if HAS_PLOTLY:
        fig = px.bar(data, x="差异成因", y="差异条目",
                     title="差异成因分布（按条目数）", text="差异条目")
        st.plotly_chart(fig, use_container_width=True, key=key)
    else:
        st.bar_chart(data.set_index("差异成因")["差异条目"])


def top_material_bar(diff, topn=10, key="bar_top"):
    """图：差异量最大的前 N 个物料"""
    if diff is None or len(diff) == 0:
        st.info("没有差异数据，无法绘制 TOP 差异图")
        return
    data = diff.copy()
    data["差异绝对值"] = data["差异数量"].abs()
    data = data.sort_values("差异绝对值", ascending=False).head(topn)
    data["标签"] = data["物料编码"].astype(str) + " " + data["物料名称"].astype(str)
    if HAS_PLOTLY:
        fig = px.bar(data, x="差异绝对值", y="标签", orientation="h",
                     title="差异量 TOP%d 物料" % topn, text="差异绝对值")
        fig.update_layout(yaxis=dict(autorange="reversed"))
        st.plotly_chart(fig, use_container_width=True, key=key)
    else:
        st.bar_chart(data.set_index("标签")["差异绝对值"])


def warehouse_bar(stock, key="bar_wh"):
    """图：各仓库存金额对比"""
    if stock is None or len(stock) == 0:
        st.info("没有库存数据")
        return
    data = stock.groupby("仓别", as_index=False).agg(金额=("金额", "sum"))
    if HAS_PLOTLY:
        fig = px.bar(data, x="仓别", y="金额", title="各仓库存金额对比", text="金额")
        st.plotly_chart(fig, use_container_width=True, key=key)
    else:
        st.bar_chart(data.set_index("仓别")["金额"])


def trend_line(hist, key="line_trend"):
    """图：历次对账差异率变化"""
    if hist is None or len(hist) < 2:
        st.caption("累计保存 2 个以上批次后，这里会显示差异率变化趋势图")
        return
    if HAS_PLOTLY:
        fig = px.line(hist.sort_values("批次号"), x="批次号", y="差异率(%)",
                      markers=True, title="历次对账差异率变化")
        st.plotly_chart(fig, use_container_width=True, key=key)
    else:
        st.line_chart(hist.sort_values("批次号").set_index("批次号")["差异率(%)"])


def compare_bar(b1, b2, key="bar_cmp"):
    """图：两个批次差异条目对比"""
    if not b1 or not b2:
        return
    data = pd.DataFrame({
        "批次": [b1["batch_no"], b2["batch_no"]],
        "差异条目": [b1["diff_cnt"], b2["diff_cnt"]],
        "差异率(%)": [round(b1["diff_rate"], 2), round(b2["diff_rate"], 2)],
    })
    if HAS_PLOTLY:
        fig = px.bar(data, x="批次", y="差异条目", text="差异条目",
                     title="两次对账差异条目对比")
        st.plotly_chart(fig, use_container_width=True, key=key)
    else:
        st.bar_chart(data.set_index("批次")["差异条目"])


def aging_bar(aging_df, key="bar_aging"):
    """图：库龄分档金额分布"""
    if aging_df is None or len(aging_df) == 0:
        st.info("没有库龄数据")
        return
    if HAS_PLOTLY:
        fig = px.bar(aging_df, x="库龄档位", y="金额", text="金额占比(%)",
                     title="库龄分档金额分布")
        st.plotly_chart(fig, use_container_width=True, key=key)
    else:
        st.bar_chart(aging_df.set_index("库龄档位")["金额"])


def abc_pie(summary_df, key="pie_abc"):
    """图：ABC 分类金额占比"""
    if summary_df is None or len(summary_df) == 0:
        st.info("没有 ABC 分类数据")
        return
    if HAS_PLOTLY:
        fig = px.pie(summary_df, names="分类", values="金额",
                     title="ABC 分类金额占比", hole=0.35)
        st.plotly_chart(fig, use_container_width=True, key=key)
    else:
        st.bar_chart(summary_df.set_index("分类")["金额"])
