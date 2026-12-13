# -*- coding: utf-8 -*-
"""单元测试：输入数据校验与质量评分模块"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd          # noqa: E402
import validators            # noqa: E402


def good_df():
    """两行完全合规的数据"""
    return pd.DataFrame([
        {"仓别": "中心库", "物料编码": "M01", "物料名称": "螺栓", "数量": 100, "金额": 500},
        {"仓别": "A厂区仓", "物料编码": "M02", "物料名称": "齿轮", "数量": 50, "金额": 300},
    ])


def bad_qty_df(value):
    """数量列含异常值的数据"""
    return pd.DataFrame([
        {"仓别": "中心库", "物料编码": "M01", "物料名称": "螺栓", "数量": value, "金额": 500},
        {"仓别": "A厂区仓", "物料编码": "M02", "物料名称": "齿轮", "数量": 50, "金额": 300},
    ])


class TestEmpty(unittest.TestCase):
    def test_none(self):
        f, w = validators.validate(None, "账面")
        self.assertTrue(f)

    def test_zero_rows(self):
        f, w = validators.validate(pd.DataFrame(columns=["仓别", "物料编码", "数量"]), "账面")
        self.assertTrue(f)


class TestRequired(unittest.TestCase):
    def test_missing_column(self):
        df = pd.DataFrame([{"仓别": "A", "数量": 1}])
        f, w = validators.validate(df, "账面")
        self.assertTrue(any("物料编码" in m for m in f))

    def test_all_present(self):
        f, w = validators.validate(good_df(), "账面")
        self.assertEqual(f, [])


class TestNumeric(unittest.TestCase):
    def test_text_in_qty(self):
        f, w = validators.validate(bad_qty_df("若干"), "账面")
        self.assertTrue(any("非数字" in m for m in w))

    def test_zero_qty_warn(self):
        f, w = validators.validate(bad_qty_df(0), "账面")
        self.assertTrue(any("为 0" in m for m in w))


class TestBlankKey(unittest.TestCase):
    def test_blank_warehouse(self):
        df = good_df()
        df["仓别"] = df["仓别"].astype(object)
        df.loc[1, "仓别"] = "  "
        f, w = validators.validate(df, "账面")
        self.assertTrue(any("仓别" in m for m in w))


class TestDuplicate(unittest.TestCase):
    def test_duplicate_rows(self):
        df = pd.concat([good_df(), good_df().head(1)], ignore_index=True)
        f, w = validators.validate(df, "账面")
        self.assertTrue(any("重复" in m for m in w))


class TestQualityScore(unittest.TestCase):
    def test_full_score(self):
        score, why = validators.quality_score(good_df(), "账面")
        self.assertEqual(score, 100)
        self.assertEqual(why, [])

    def test_deduction(self):
        score, why = validators.quality_score(bad_qty_df("错误"), "账面")
        self.assertLess(score, 100)
        self.assertTrue(why)

    def test_empty_scores_zero(self):
        score, why = validators.quality_score(None, "账面")
        self.assertEqual(score, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
