#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""为组合级 AI 分析构建市场情绪快照。"""

from market_regime import format_market_regime_for_ai, get_market_regime


def build_market_sentiment_context() -> str:
    return format_market_regime_for_ai(get_market_regime())
