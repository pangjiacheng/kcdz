# -*- coding: utf-8 -*-
"""
跨区多级库存对账与差异归因系统 —— 账号与权限模块
V2.0：内置三个演示账号，基于 session_state 的轻量登录，支持退出与角色区分
"""
import hashlib
import streamlit as st

# 演示账号：用户名 -> (密码摘要, 角色, 说明)
ACCOUNTS = {
    "admin": ("admin123", "系统管理员", "可保存批次、清空历史"),
    "account": ("acc123", "对账员", "可导入数据、执行对账、导出报告"),
    "viewer": ("view123", "查看者", "只读，不可保存与清空"),
}


def hash_pwd(text):
    """简单口令摘要，避免明文比较"""
    return hashlib.md5(str(text).encode("utf-8")).hexdigest()


def check_password(user, pwd):
    """
    校验账号密码，支持两种来源：
    1）数据库 t_user 表中新增或重置过的用户（优先）
    2）内置演示账号 ACCOUNTS
    返回 (是否通过, 角色)
    """
    name = str(user).strip()
    # 先查数据库
    try:
        import storage
        rec = storage.find_user(name)
        if rec:
            if rec.get("pwd_hash") == hash_pwd(pwd):
                return True, rec.get("role", "查看者")
            return False, None
    except Exception:
        pass
    # 再查内置账号
    builtin = ACCOUNTS.get(name)
    if builtin and pwd == builtin[0]:
        return True, builtin[1]
    return False, None


def login_form():
    """渲染登录表单，成功后在 session 中记录用户"""
    st.markdown("### 系统登录")
    st.caption("演示账号：admin / admin123　　account / acc123　　viewer / view123")
    with st.form("login_form"):
        user = st.text_input("用户名", "")
        pwd = st.text_input("密码", type="password")
        submitted = st.form_submit_button("登录")
    if submitted:
        name = str(user).strip()
        if not name:
            st.error("请输入用户名")
            return False
        ok, role = check_password(name, pwd)
        if not ok:
            st.error("用户名或密码不正确")
            return False
        st.session_state["user"] = name
        st.session_state["role"] = role
        st.session_state["login_hash"] = hash_pwd(pwd)
        st.success("登录成功，角色：%s" % role)
        return True
    return False


def current_user():
    """返回当前登录用户名，未登录返回空串"""
    return st.session_state.get("user", "")


def current_role():
    """返回当前角色"""
    return st.session_state.get("role", "")


def is_logged_in():
    """是否已登录"""
    return bool(st.session_state.get("user"))


def can_write():
    """是否具备保存与清空权限"""
    return current_role() in ("系统管理员", "对账员")


def logout_button():
    """在侧边栏渲染登录信息与退出按钮"""
    if is_logged_in():
        st.sidebar.markdown("---")
        st.sidebar.caption("当前用户：**%s**（%s）" % (current_user(), current_role()))
        if st.sidebar.button("退出登录"):
            for k in ("user", "role", "login_hash"):
                st.session_state.pop(k, None)
            st.rerun()


def require_login(title="账实通库存对账与智能归因系统", ver="V3.0"):
    """页面入口：未登录则显示登录页并中断"""
    if not is_logged_in():
        st.title("%s %s" % (title, ver))
        st.caption("大连理工大学 · “攀登杯”创新创业竞赛项目")
        login_form()
        st.stop()
