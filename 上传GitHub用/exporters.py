# -*- coding: utf-8 -*-
"""
跨区多级库存对账与差异归因系统 —— 报表导出模块
V2.0：Excel 报告扩展到五个工作表（对账指标、库存重算、差异清单、成因汇总、归因规则）
"""
import io
import datetime
import pandas as pd


def _writer(buf, engine):
    return pd.ExcelWriter(buf, engine=engine)


def _style_workbook(wb):
    """给工作簿统一套用格式：表头样式、列宽、冻结首行、数字格式"""
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    head_font = Font(bold=True, color="1F3A5F")
    head_fill = PatternFill("solid", fgColor="DCE6F1")
    head_align = Alignment(vertical="center", horizontal="center")

    for ws in wb.worksheets:
        # 表头
        for cell in ws[1]:
            cell.font = head_font
            cell.fill = head_fill
            cell.alignment = head_align
        # 冻结首行
        ws.freeze_panes = "A2"
        # 列宽（中文按两个字符宽度估算）
        max_row = min(ws.max_row, 300)
        for col_idx in range(1, ws.max_column + 1):
            width = 8
            for row_idx in range(1, max_row + 1):
                v = ws.cell(row=row_idx, column=col_idx).value
                if v is None:
                    continue
                text = str(v)
                length = sum(2 if ord(ch) > 127 else 1 for ch in text)
                width = max(width, length)
            ws.column_dimensions[get_column_letter(col_idx)].width = min(width + 4, 55)
        # 数字格式
        for row in ws.iter_rows(min_row=2, max_row=min(ws.max_row, 2000)):
            for cell in row:
                if isinstance(cell.value, bool):
                    continue
                if isinstance(cell.value, float):
                    cell.number_format = "#,##0.00"
                elif isinstance(cell.value, int):
                    cell.number_format = "#,##0"


def build_excel(stock, diff, summary, meta=None):
    """
    生成对账报告 Excel
    stock   库存重算明细
    diff    差异清单
    summary 成因汇总
    meta    指标字典（批次号、数据来源、在库金额、差异率等）
    """
    meta = meta or {}
    rules_df = pd.DataFrame([
        ["R1", "账面数量为 0、实盘数量大于 0", "漏记入库"],
        ["R2", "实盘数量为 0、账面数量大于 0", "错发出库"],
        ["R3", "差异数量 ≥ 1000，或 ≥ 10 且为 10 的整数倍", "单位换算错误"],
        ["R4", "差异数量 ≥ 100", "时点错配"],
        ["R5", "差异数量 ≥ 5", "系统未同步"],
        ["R6", "账面数量为小数", "计量精度误差"],
        ["R7", "实盘数量为负数", "数据采集错误"],
        ["R8", "差异为账面数量的整数倍（2—20 倍）", "计量单位倍数错误"],
        ["R9", "物料名称含样品、试用、赠品字样", "样品未入账"],
        ["R10", "金额为 0 但账面数量大于 0", "单价缺失"],
        ["R11", "差异数量绝对值 ≤ 2", "允许误差"],
        ["R12", "同一物料一仓盘盈另一仓盘亏且数量相等", "跨仓调拨未同步"],
        ["R13", "同一物料在三个及以上仓库同时有差异", "系统性录入问题"],
        ["R14", "差异数量绝对值 ≥ 500 且无其他特征", "大额差异待核查"],
        ["R15", "以上均不满足", "待人工复核"],
    ], columns=["编号", "判断条件", "归因结论"])

    indicators = pd.DataFrame([
        ["系统名称", "账实通库存对账与智能归因系统 V3.0"],
        ["报告生成时间", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")],
        ["数据来源", meta.get("数据来源", "")],
        ["批次号", meta.get("批次号", "")],
        ["仓库数量", meta.get("仓库数", "")],
        ["在库金额（元）", round(float(meta.get("在库金额", 0)), 2)],
        ["账面总量（个）", round(float(meta.get("账面总量", 0)), 2)],
        ["差异条目", meta.get("差异条目", "")],
        ["差异率（%）", round(float(meta.get("差异率", 0)), 2)],
    ], columns=["指标", "数值"])

    # 优先用 openpyxl，便于加格式
    try:
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as w:
            indicators.to_excel(w, sheet_name="对账指标", index=False)
            stock.to_excel(w, sheet_name="库存重算", index=False)
            diff.to_excel(w, sheet_name="差异清单", index=False)
            summary.to_excel(w, sheet_name="成因汇总", index=False)
            rules_df.to_excel(w, sheet_name="归因规则", index=False)
            try:
                _style_workbook(w.book)
            except Exception:
                pass
        return buf.getvalue()
    except Exception:
        pass

    # 兜底：xlsxwriter 纯数据导出
    for engine in ("xlsxwriter", "openpyxl"):
        try:
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine=engine) as w:
                indicators.to_excel(w, sheet_name="对账指标", index=False)
                stock.to_excel(w, sheet_name="库存重算", index=False)
                diff.to_excel(w, sheet_name="差异清单", index=False)
                summary.to_excel(w, sheet_name="成因汇总", index=False)
                rules_df.to_excel(w, sheet_name="归因规则", index=False)
            return buf.getvalue()
        except Exception:
            continue
    raise RuntimeError("导出失败：缺少 xlsxwriter 与 openpyxl 依赖")


def build_csv(df):
    """导出单个表为 CSV（带 BOM，Excel 打开不乱码）"""
    return df.to_csv(index=False).encode("utf-8-sig")


def build_text_report(stock, diff, summary, meta=None):
    """生成纯文本对账报告，便于粘贴到邮件或聊天工具"""
    meta = meta or {}
    lines = []
    lines.append("账实通库存对账报告")
    lines.append("账实通库存对账与智能归因系统 V3.0")
    lines.append("=" * 30)
    lines.append("生成时间：%s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    lines.append("数据来源：%s" % meta.get("数据来源", ""))
    lines.append("仓库数量：%s" % meta.get("仓库数", ""))
    lines.append("在库金额：%s 元" % format(float(meta.get("在库金额", 0)), ",.0f"))
    lines.append("账面总量：%s 个" % format(float(meta.get("账面总量", 0)), ",.0f"))
    lines.append("差异条目：%s 条" % meta.get("差异条目", 0))
    lines.append("账实差异率：%.2f%%" % float(meta.get("差异率", 0)))
    lines.append("")
    lines.append("一、差异成因汇总")
    if summary is not None and len(summary):
        for _, r in summary.iterrows():
            lines.append("  %s：%d 条，差异量合计 %d" % (r["差异成因"], r["差异条目"], r["差异数量"]))
    else:
        lines.append("  无差异")
    lines.append("")
    lines.append("二、差异量较大的前 5 条")
    if diff is not None and len(diff):
        top = diff.copy()
        top["绝对差"] = top["差异数量"].abs()
        for _, r in top.sort_values("绝对差", ascending=False).head(5).iterrows():
            lines.append("  %s %s（%s）：账面 %d，实盘 %d，差异 %+d，原因 %s" % (
                r["仓别"], r["物料名称"], r["物料编码"],
                int(r["账面数量"]), int(r["实盘数量"]), int(r["差异数量"]), r["差异成因"]))
    else:
        lines.append("  无")
    return "\n".join(lines)
