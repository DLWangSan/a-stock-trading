#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
工具函数模块
"""


def get_stock_code_format(code):
    """转换股票代码格式（用于新浪API）。

    说明：
    - 6位纯数字 `000001` 为深市平安银行（sz000001），不再误判为上证指数；
    - 上证指数请使用 `sh000001` 或 `1A0001`。
    """
    code_str = str(code).strip()
    lower = code_str.lower()

    if lower.startswith(('sh', 'sz', 'bj')):
        return lower

    if code_str == '1A0001':
        return 'sh000001'
    if code_str.startswith('1A'):
        return f"sh{code_str[2:]}"
    if code_str.startswith(('5', '6', '9')) and not code_str.startswith('92'):
        return f"sh{code_str}"
    if code_str.startswith(('0', '3')):
        return f"sz{code_str}"
    if code_str.startswith(('4', '8', '92')):
        return f"bj{code_str}"
    return code_str


def get_secid(code):
    """获取东方财富API的secid格式（1=沪市，0=深/北交所）。"""
    code_str = str(code).strip()
    lower = code_str.lower()

    if lower.startswith('sh'):
        return f"1.{lower[2:]}"
    if lower.startswith(('sz', 'bj')):
        return f"0.{lower[2:]}"

    if code_str == '1A0001':
        return '1.000001'
    if code_str.startswith('1A'):
        return f"1.{code_str[2:]}"
    if code_str.startswith(('5', '6', '9')) and not code_str.startswith('92'):
        return f"1.{code_str}"
    return f"0.{code_str}"

