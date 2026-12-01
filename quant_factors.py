#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""券商金工研报量化因子库：光大 RSRS 阻力支撑相对强度、日内尾盘 CLV 承接因子与涨停基因识别。"""

from __future__ import annotations

from typing import Any, Dict, Optional

import numpy as np
import pandas as pd


def compute_rsrs_series(
    df: Optional[pd.DataFrame],
    reg_window: int = 18,
    z_window: int = 180,
) -> Dict[str, Any]:
    """计算光大证券 RSRS 斜率、R²、标准分 Z-Score 与右偏修正指标 (Z * R²)。

    严格使用截止当日的滚动历史序列，无未来函数。
    """
    empty = {
        'beta': np.array([]),
        'r2': np.array([]),
        'zscore': np.array([]),
        'rsrs_right': np.array([]),
        'latest': {
            'available': False,
            'beta': None,
            'r2': None,
            'zscore': None,
            'rsrs_right': None,
            'signal': 'neutral',
            'label': '数据不足',
        },
    }
    if df is None or len(df) < reg_window + 5:
        return empty
    if 'high' not in df.columns or 'low' not in df.columns:
        return empty

    high = pd.to_numeric(df['high'], errors='coerce').to_numpy(dtype=float)
    low = pd.to_numeric(df['low'], errors='coerce').to_numpy(dtype=float)
    n = len(high)

    betas = np.full(n, np.nan, dtype=float)
    r2s = np.full(n, np.nan, dtype=float)

    for i in range(reg_window - 1, n):
        x = low[i - reg_window + 1 : i + 1]
        y = high[i - reg_window + 1 : i + 1]
        if np.isnan(x).any() or np.isnan(y).any():
            continue
        x_mean = np.mean(x)
        y_mean = np.mean(y)
        dx = x - x_mean
        dy = y - y_mean
        var_x = float(np.dot(dx, dx))
        var_y = float(np.dot(dy, dy))
        if var_x <= 1e-12:
            continue
        cov_xy = float(np.dot(dx, dy))
        beta = cov_xy / var_x
        r2 = (cov_xy * cov_xy) / (var_x * var_y) if var_y > 1e-12 else 0.0
        betas[i] = beta
        r2s[i] = min(1.0, max(0.0, r2))

    beta_series = pd.Series(betas)
    min_periods = max(25, min(60, z_window // 3))
    rolling_mean = beta_series.rolling(window=z_window, min_periods=min_periods).mean()
    rolling_std = beta_series.rolling(window=z_window, min_periods=min_periods).std()
    zscore_series = (beta_series - rolling_mean) / rolling_std.replace(0.0, np.nan)
    zscores = zscore_series.to_numpy(dtype=float)
    rsrs_right = zscores * r2s

    last_beta = betas[-1]
    last_r2 = r2s[-1]
    last_z = zscores[-1]
    last_right = rsrs_right[-1]

    if np.isnan(last_right):
        # 历史长度偏短时退化为纯斜率相对水平提示，但不捏造 Z-Score
        if not np.isnan(last_beta) and not np.isnan(last_r2):
            sig = 'bullish' if (last_beta >= 1.05 and last_r2 >= 0.65) else ('bearish' if last_beta <= 0.75 else 'neutral')
            lbl = '强支撑上行(短样本)' if sig == 'bullish' else ('偏弱承压(短样本)' if sig == 'bearish' else '震荡平衡(短样本)')
            latest = {
                'available': True,
                'beta': round(float(last_beta), 3),
                'r2': round(float(last_r2), 3),
                'zscore': None,
                'rsrs_right': round(float((last_beta - 0.95) * 2.0 * last_r2), 3),
                'signal': sig,
                'label': lbl,
            }
        else:
            latest = empty['latest']
    else:
        val = float(last_right)
        if val >= 0.45:
            sig, lbl = 'bullish', 'RSRS右偏看多（支撑强于阻力）'
        elif val <= -0.45:
            sig, lbl = 'bearish', 'RSRS右偏警示（阻力压制明显）'
        else:
            sig, lbl = 'neutral', 'RSRS中性震荡'
        latest = {
            'available': True,
            'beta': round(float(last_beta), 3),
            'r2': round(float(last_r2), 3),
            'zscore': round(float(last_z), 3),
            'rsrs_right': round(val, 3),
            'signal': sig,
            'label': lbl,
        }

    return {
        'beta': betas,
        'r2': r2s,
        'zscore': zscores,
        'rsrs_right': rsrs_right,
        'latest': latest,
    }


def compute_clv(high: Optional[float], low: Optional[float], close: Optional[float]) -> Optional[float]:
    """收盘位置因子 CLV=(Close-Low)/(High-Low)，衡量尾盘承接力度（0~1）。"""
    if high is None or low is None or close is None:
        return None
    try:
        h, l, c = float(high), float(low), float(close)
        if h <= l:
            return 1.0 if c >= h else 0.5
        return round(max(0.0, min(1.0, (c - l) / (h - l))), 3)
    except (TypeError, ValueError):
        return None


def limit_up_threshold(code: str) -> float:
    return 0.195 if str(code).startswith(('300', '688')) else 0.095


def count_recent_limit_ups(window_df: pd.DataFrame, code: str, lookback: int = 5) -> int:
    """统计最近 lookback 个交易日内（含昨日/不含更早）触及或收于涨停的天数。"""
    if window_df is None or len(window_df) < 3:
        return 0
    sub = window_df.tail(lookback + 1)
    closes = pd.to_numeric(sub['close'], errors='coerce')
    prev = closes.shift(1)
    thresh = limit_up_threshold(code)
    flags = ((closes / prev) - 1.0) >= thresh
    # 不要求当日涨停，仅检查过去 lookback 日的涨停基因记忆
    hist = flags.iloc[:-1] if len(flags) > 1 else flags
    return int(hist.fillna(False).sum())
