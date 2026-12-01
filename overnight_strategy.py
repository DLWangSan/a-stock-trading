#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""尾盘隔夜超短策略：尾盘买入，默认次日竞价/开盘卖出。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Dict, List, Optional

from data_fetchers import get_daily_kline
from four_lights_strategy import (
    _number,
    _session_progress,
    fetch_liquid_a_share_snapshot,
)
from market_regime import get_market_regime
from quant_factors import compute_clv, compute_rsrs_series
from technical_indicators import (
    align_daily_with_realtime,
    calculate_indicators,
    compute_historical_avg_volume,
)


def _is_main_board(code: str) -> bool:
    return code.startswith(('00', '60')) and not code.startswith(('688', '8', '4'))


def _limit_threshold(code: str) -> float:
    if code.startswith(('300', '688')):
        return 0.195
    return 0.095


def _has_limit_memory(daily, code: str, lookback: int = 5) -> Dict[str, Any]:
    if daily is None or len(daily) < lookback + 1:
        return {'has_memory': False, 'recent_limit_days': 0, 'last_limit_ago': None}
    threshold = _limit_threshold(code)
    recent = daily.tail(lookback + 1).copy()
    closes = recent['close'].astype(float)
    prev = closes.shift(1)
    limit_flags = (closes / prev - 1) >= threshold
    # 只看过去 lookback 日，不含当日未收盘确认
    historical = limit_flags.iloc[:-1]
    recent_limit_days = int(historical.sum())
    last_limit_ago = None
    if recent_limit_days:
        reversed_flags = list(reversed(historical.tolist()))
        last_limit_ago = reversed_flags.index(True) + 1
    return {
        'has_memory': recent_limit_days > 0,
        'recent_limit_days': recent_limit_days,
        'last_limit_ago': last_limit_ago,
    }


def _preselect_overnight(rows: List[Dict[str, Any]], limit: int = 40) -> List[Dict[str, Any]]:
    """初选强流动性、处于急跌洗盘区间(-5.8%~-1.2%)的主板/活跃反转候选。"""
    candidates = []
    for row in rows:
        code = str(row.get('code') or '').zfill(6)
        name = str(row.get('name') or '')
        price = _number(row.get('trade'))
        change = _number(row.get('changepercent'))
        amount = _number(row.get('amount'))
        turnover = _number(row.get('turnoverratio'))
        circulating_market_cap = _number(row.get('nmc'))  # 万元
        if (
            not code.isdigit()
            or len(code) != 6
            or not _is_main_board(code)
            or not price
            or 'ST' in name.upper()
            or '退' in name
            or amount is None
            or amount < 250_000_000
            or change is None
            or not (-5.8 <= change <= -1.2)
            or turnover is None
            or not (1.5 <= turnover <= 12.0)
            or circulating_market_cap is None
            or not (500_000 <= circulating_market_cap <= 5_000_000)
        ):
            continue
        pre_score = (
            max(0, 12 - abs(change + 2.8) * 2.0)
            + max(0, 8 - abs(turnover - 5.0) * 0.7)
            + min(amount / 200_000_000, 8)
            + max(0, 5 - abs(circulating_market_cap / 10000 - 150) / 50)
        )
        candidates.append({
            'code': code,
            'name': name,
            'current_price': price,
            'change_percent': change,
            'amount': amount,
            'volume': _number(row.get('volume')),
            'turnover_rate': turnover,
            'circulating_market_cap_wan': circulating_market_cap,
            '_pre_score': pre_score,
        })
    candidates.sort(key=lambda item: item['_pre_score'], reverse=True)
    return candidates[:limit]


def _analyze_overnight(candidate: Dict[str, Any], now: datetime) -> Dict[str, Any]:
    """强趋势尾盘急跌低吸（反转隔夜/T+2）：MA20>MA60多头保护 + 急跌洗盘(-5.5%~-1.5%) + 站上MA60。"""
    reasons: List[str] = []
    risks: List[str] = []
    details: Dict[str, Any] = {}
    checks = {
        'gain_band': False,
        'liquidity': False,
        'limit_memory': False,
        'above_ma5': False,
        'volume_active': False,
    }

    try:
        daily = get_daily_kline(candidate['code'], count=120)
        if daily is None or len(daily) < 62:
            raise ValueError('日K数据不足')
        rt_mock = {
            'current_price': candidate['current_price'],
            'volume': candidate.get('volume'),
            'date': now.strftime('%Y-%m-%d'),
        }
        daily, historical_daily = align_daily_with_realtime(daily, rt_mock, trade_date_str=now.strftime('%Y-%m-%d'))
        daily = calculate_indicators(daily)
        daily['MA60'] = daily['close'].rolling(60).mean()
        latest = daily.iloc[-1]
        ma5 = _number(latest.get('MA5'))
        ma20 = _number(latest.get('MA20'))
        ma60 = _number(latest.get('MA60'))
        close = candidate['current_price']
        day_high = _number(latest.get('high')) or close
        day_low = _number(latest.get('low')) or close
        clv = compute_clv(day_high, day_low, close)
        rsrs_latest = compute_rsrs_series(daily, reg_window=18, z_window=120).get('latest') or {}
        avg_volume = compute_historical_avg_volume(historical_daily, window=20)
        projected_volume = (candidate.get('volume') or 0) / _session_progress(now)
        projected_volume_ratio = projected_volume / avg_volume if avg_volume else None
        memory = _has_limit_memory(daily, candidate['code'], lookback=10)

        checks['gain_band'] = -5.5 <= candidate['change_percent'] <= -1.5
        checks['liquidity'] = (
            candidate['amount'] >= 250_000_000
            and 1.5 <= candidate['turnover_rate'] <= 12.0
        )
        checks['limit_memory'] = bool(memory['has_memory'] or (ma20 and ma60 and ma20 > ma60))
        checks['above_ma5'] = bool(ma60 and close >= ma60)
        checks['volume_active'] = bool(
            (clv is None or clv >= 0.35)
            and (projected_volume_ratio is None or projected_volume_ratio <= 1.30)
        )

        details.update({
            'ma5': round(ma5, 3) if ma5 is not None else None,
            'ma20': round(ma20, 3) if ma20 is not None else None,
            'ma60': round(ma60, 3) if ma60 is not None else None,
            'clv': clv,
            'rsrs_right': rsrs_latest.get('rsrs_right'),
            'projected_volume_ratio': (
                round(projected_volume_ratio, 2) if projected_volume_ratio is not None else None
            ),
            'recent_limit_days': memory['recent_limit_days'],
            'last_limit_ago': memory['last_limit_ago'],
            'circulating_market_cap_yi': round(candidate['circulating_market_cap_wan'] / 10000, 1),
        })

        if checks['gain_band']:
            reasons.append('当日急跌洗盘落在尾盘超跌低吸区间(-5.5%~-1.5%)')
        else:
            risks.append('跌幅不在-5.5%~-1.5%超跌洗盘带')
        if checks['liquidity']:
            reasons.append('成交额与换手具备良好反抽承接')
        else:
            risks.append('流动性偏弱或换手异常')
        if memory['has_memory']:
            reasons.append('近10日具备涨停股性记忆')
        elif ma20 and ma60 and ma20 > ma60:
            reasons.append('MA20>MA60中期上升趋势护航')
        else:
            risks.append('非多头上升趋势且无涨停记忆')
        if checks['above_ma5']:
            reasons.append('守住60日生命线(MA60)未破位')
        else:
            risks.append('已跌破60日生命线')
        if checks['volume_active']:
            reasons.append('尾盘承接稳健未恐慌放量杀跌')
        else:
            risks.append('放量光脚杀跌，谨防继续惯性下探')
    except Exception as exc:
        risks.append(f'技术数据不足: {str(exc)[:60]}')

    pass_count = sum(1 for enabled in checks.values() if enabled)
    score = pass_count * 16
    score += max(0, 8 - abs(candidate['change_percent'] + 2.8) * 1.8)
    score += max(0, 6 - abs(candidate['turnover_rate'] - 5.0) * 0.6)
    score += min(candidate['amount'] / 400_000_000, 1) * 6
    score = round(min(100, score), 1)

    actionable = pass_count >= 4 and checks.get('above_ma5') and checks.get('gain_band')
    return {
        **{key: value for key, value in candidate.items() if not key.startswith('_')},
        'checks': checks,
        'pass_count': pass_count,
        'score': score,
        'details': details,
        'score_reasons': reasons,
        'risk_flags': risks[:4],
        'actionable': actionable,
        'recommended': actionable,
        'sell_plan': '尾盘14:35后低吸，次日反抽或持有至T+2收盘高抛兑现，跌破MA60严格止损',
        'holding_horizon': '尾盘低吸 · 持有1至2个交易日',
    }


def scan_overnight(top_n: int = 5) -> dict:
    """扫描适合尾盘超跌低吸、T+1/T+2反抽高抛的高胜率候选。"""
    now = datetime.now()
    snapshot = fetch_liquid_a_share_snapshot(pages=4)
    preselected = _preselect_overnight(snapshot, limit=40)
    with ThreadPoolExecutor(max_workers=min(6, len(preselected) or 1)) as executor:
        analyzed = list(executor.map(lambda item: _analyze_overnight(item, now), preselected))

    analyzed.sort(key=lambda item: (item['pass_count'], item['score']), reverse=True)
    candidates = [item for item in analyzed if item['pass_count'] >= 3][:top_n]
    if not candidates:
        candidates = analyzed[:top_n]
    for index, item in enumerate(candidates, start=1):
        item['rank'] = index

    afternoon_ready = now.hour > 14 or (now.hour == 14 and now.minute >= 20)
    regime = {}
    try:
        regime = get_market_regime()
    except Exception:
        regime = {}
    if regime.get('regime_code') == 'ebb_tide':
        for item in candidates:
            item['actionable'] = False
            item['recommended'] = False
            item['risk_flags'] = (['市场处于退潮防御期，仅可极轻仓挂深跌支撑试错'] + item.get('risk_flags', []))[:4]

    return {
        'strategy': 'overnight',
        'description': '强趋势尾盘急跌低吸（反转策略）：MA20>MA60护航下捕捉-5.5%~-1.5%洗盘，持有1至2天反抽兑现',
        'strategy_style': 'overnight_ultra',
        'holding_horizon': '尾盘低吸 · 1至2个交易日',
        'session': 'afternoon',
        'scan_time': now.isoformat(),
        'afternoon_ready': afternoon_ready,
        'timing_note': (
            '当前已进入尾盘确认窗口，可执行低吸计划'
            if afternoon_ready
            else '盘中观察中，尾盘14:25后确认收稳再低吸更优'
        ),
        'universe_count': len(snapshot),
        'preselected_count': len(preselected),
        'count': len(candidates),
        'actionable_count': sum(1 for item in candidates if item['actionable']),
        'market_regime': regime,
        'stocks': candidates,
        'rules': {
            'gain_band': '当日急跌洗盘 -5.5% 至 -1.5%（绝不追高）',
            'liquidity': '成交额≥2.5亿，换手 1.5%–12%，流动性充沛',
            'limit_memory': 'MA20>MA60多头格局或近10日涨停基因',
            'structure': '守住MA60生命线，未恐慌放量砸盘',
            'exit': '次日早盘反抽减半或持有至T+2收盘兑现',
        },
    }
