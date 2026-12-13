# -*- coding: utf-8 -*-
"""
跨区多级库存对账与差异归因系统 —— 界面主题模块
V2.0：统一页面样式、页脚、异常提示与使用提示
"""
import streamlit as st

CSS = """
<style>
/* 页面整体留白 */
.block-container { padding-top: 2rem; padding-bottom: 2rem; }

/* 指标卡 */
[data-testid="stMetric"] {
    background: #f7f9fc;
    border: 1px solid #e3e8ef;
    border-radius: 10px;
    padding: 12px 16px;
}
[data-testid="stMetricLabel"] { font-size: 0.85rem; color: #5a6b85; }
[data-testid="stMetricValue"] { font-size: 1.6rem; color: #1f3a5f; }

/* 主标题 */
h1 { color: #1f3a5f; letter-spacing: 1px; }

/* 侧边栏 */
section[data-testid="stSidebar"] {
    background: #fbfcfe;
    border-right: 1px solid #e6eaf1;
}

/* 表格 */
[data-testid="stDataFrame"] { border: 1px solid #e6eaf1; border-radius: 8px; }

/* 页脚 */
.footer-note {
    margin-top: 28px;
    padding-top: 12px;
    border-top: 1px dashed #d8dee9;
    color: #7a8699;
    font-size: 0.82rem;
    text-align: center;
}
</style>
"""


def apply_theme():
    """注入自定义样式"""
    st.markdown(CSS, unsafe_allow_html=True)


def page_header(app_name, ver, user, role):
    """统一页头"""
    st.title("%s %s" % (app_name, ver))
    st.caption("大连理工大学 · “攀登杯”创新创业竞赛项目　｜　操作人：%s（%s）" % (user, role))


def footer(app_name, ver):
    """统一页脚"""
    st.markdown(
        '<div class="footer-note">%s %s　｜　大连理工大学　｜　'
        '本系统为课程与竞赛演示软件，数据仅保存在本机 kcdz.db 文件中</div>'
        % (app_name, ver),
        unsafe_allow_html=True)


def tip(text):
    """统一的浅色提示条"""
    st.info(text)


def warn(text):
    """统一的警告提示条"""
    st.warning(text)


def ok(text):
    """统一的成功提示条"""
    st.success(text)


def error(text):
    """统一的错误提示条"""
    st.error(text)
