#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""缠论多周期共振策略（日线+30m二买/三买/底背驰 + A股股性/资金/情绪周期过滤）。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import time
from typing import Any, Dict, List, Optional

from chan_engine import analyze_multi_timeframe_chan
from data_fetchers import get_daily_kline, get_minute_kline
from four_lights_strategy import (
    _get_capital_flow,
    _number,
    _session_progress,
    fetch_liquid_a_share_snapshot,
)
from market_regime import get_market_regime
from overnight_strategy import _has_limit_memory
from quant_factors import compute_rsrs_series
from technical_indicators import (
    align_daily_with_realtime,
    calculate_indicators,
    compute_historical_avg_volume,
)


def _preselect_chan(rows: List[Dict[str, Any]], limit: int = 35) -> List[Dict[str, Any]]:
    """初筛流动性充足、未极端透支且非ST退市的候选。"""
    candidates: List[Dict[str, Any]] = []
    for row in rows:
        code = str(row.get('code') or '').zfill(6)
        name = str(row.get('name') or '')
        price = _number(row.get('trade'))
        change = _number(row.get('changepercent'))
        amount = _number(row.get('amount'))
        turnover = _number(row.get('turnoverratio'))
        nmc = _number(row.get('nmc'))
        if (
            not code.isdigit()
            or len(code) != 6
            or not price
            or 'ST' in name.upper()
            or '退' in name
            or amount is None
            or amount < 200_000_000
            or change is None
            or not (-4.5 <= change <= 8.0)
            or turnover is None
            or not (1.2 <= turnover <= 18.0)
            or (nmc is not None and nmc < 250_000)
        ):
            continue
        # 优先考虑多头震荡中不追高的低吸/起稳位置（-4.5% ~ +2.5% 最优）
        pre_score = (
            min(amount / 150_000_000, 12.0)
            + max(0.0, 9.0 - abs(change + 0.5) * 1.4)
            + max(0.0, 8.0 - abs(turnover - 5.0) * 0.7)
        )
        candidates.append({
            'code': code,
            'name': name,
            'current_price': price,
            'change_percent': change,
            'amount': amount,
            'volume': _number(row.get('volume')),
            'turnover_rate': turnover,
            'circulating_market_cap_wan': nmc,
            '_pre_score': pre_score,
        })
    candidates.sort(key=lambda item: item['_pre_score'], reverse=True)
    return candidates[:limit]


def _analyze_chan_structure(candidate: Dict[str, Any], now: datetime) -> Dict[str, Any]:
    """阶段1：仅计算日线+30m缠论结构与量价评分（不阻塞东财资金接口）。"""
    reasons: List[str] = []
    risks: List[str] = []
    details: Dict[str, Any] = {}
    checks = {
        'chan_structure': False,
        'no_top_risk': True,
        'volume_price': False,
        'capital_support': False,
    }

    score = 0.0
    chan_signal = 'NONE'
    resonance_type = 'NONE'
    stop_loss_ref = None
    target_ref = None
    risk_reward_ratio = None

    try:
        daily = get_daily_kline(candidate['code'], count=150)
        if daily is None or len(daily) < 35:
            raise ValueError('日K数据不足')

        rt_mock = {
            'current_price': candidate['current_price'],
            'volume': candidate.get('volume'),
            'date': now.strftime('%Y-%m-%d'),
        }
        daily, historical_daily = align_daily_with_realtime(daily, rt_mock, trade_date_str=now.strftime('%Y-%m-%d'))
        daily = calculate_indicators(daily)
        min30 = get_minute_kline(candidate['code'], scale=30, datalen=160)

        chan = analyze_multi_timeframe_chan(daily, min30_df=min30)
        res = chan['resonance']
        d_eval = chan['daily']['evaluation']
        m30_eval = chan['min30']['evaluation']
        d_zs = chan['daily'].get('latest_zhongshu')
        m30_zs = chan['min30'].get('latest_zhongshu')

        chan_signal = d_eval.get('primary_signal') or 'NONE'
        active_eval = d_eval
        if chan_signal == 'NONE' and m30_eval.get('primary_signal') in {'3B', '3B_FORMING', '2B', '1B', 'ZS_SUPPORT'}:
            chan_signal = f"30m_{m30_eval['primary_signal']}"
            active_eval = m30_eval
        resonance_type = res.get('type') or 'NONE'

        # 1) 缠论结构分（最高 45 分）
        sig_score_map = {
            '3B': 38.0,
            '2B': 35.0,
            '3B_FORMING': 33.0,
            '1B': 16.0,          # 降权：底背驰试错性质，不应与2B/3B同等权重
            'ZS_SUPPORT': 24.0,
            '30m_3B': 30.0,
            '30m_2B': 28.0,
            '30m_3B_FORMING': 26.0,
            '30m_1B': 14.0,      # 次级别1B更不确定，降权
            '30m_ZS_SUPPORT': 20.0,
        }
        struct_score = sig_score_map.get(chan_signal, 10.0)
        if res.get('score', 0) >= 85:
            struct_score += 7.0
            reasons.append(f"{resonance_type}（多周期结构共振）")
        elif chan_signal != 'NONE':
            reasons.append(f"缠论信号: {chan_signal}")

        if d_eval.get('primary_signal') in {'3S', '1S'} or m30_eval.get('primary_signal') in {'3S', '1S'}:
            checks['no_top_risk'] = False
            struct_score = max(0.0, struct_score - 22.0)
            risks.append('存在顶背驰或三卖风险结构')

        checks['chan_structure'] = chan_signal in sig_score_map and checks['no_top_risk']
        score += min(45.0, struct_score)

        # 2) A股股性与多头不追高纪律 + RSRS阻力支撑择时（最高 25 分）
        latest = daily.iloc[-1]
        close = candidate['current_price']
        ma20 = _number(latest.get('MA20'))
        ma60 = _number(daily['close'].rolling(60).mean().iloc[-1]) if len(daily) >= 60 else None
        atr_pct = _number(latest.get('ATR14_PCT'))
        rsrs_latest = compute_rsrs_series(daily, reg_window=18, z_window=120).get('latest') or {}
        rsrs_val = rsrs_latest.get('rsrs_right')
        avg_volume = compute_historical_avg_volume(historical_daily, window=20)
        projected_volume = (candidate.get('volume') or 0) / _session_progress(now)
        projected_vol_ratio = projected_volume / avg_volume if avg_volume else None
        limit_mem = _has_limit_memory(daily, candidate['code'], lookback=20)
        day_chg = candidate.get('change_percent') or 0.0

        vp_score = 0.0
        if ma20 and ma60 and close >= ma20 > ma60:
            vp_score += 9.0
            reasons.append('MA20>MA60多头趋势支撑')
        elif ma20 and close >= ma20:
            vp_score += 6.0
        else:
            risks.append('现价未站上日线MA20')

        if -4.5 <= day_chg <= 2.0:
            vp_score += 6.0
            reasons.append('不追高回踩低吸带')
        elif day_chg > 4.5:
            vp_score -= 3.0
            risks.append('当日涨幅偏大，谨防追高回撤')

        if projected_vol_ratio is not None:
            if 0.8 <= projected_vol_ratio <= 2.6:
                vp_score += 9.0
                reasons.append(f"量比{projected_vol_ratio:.2f}（健康温和）")
            elif projected_vol_ratio > 3.5:
                vp_score += 2.0
                risks.append('日内放量过急，谨防短期分歧')
            else:
                vp_score += 4.0

        if limit_mem['has_memory']:
            vp_score += 8.0
            reasons.append(f"近20日有{limit_mem['recent_limit_days']}次涨停股性记忆")
        else:
            vp_score += 2.0

        checks['volume_price'] = vp_score >= 16.0
        if rsrs_val is not None:
            if rsrs_val >= 0.4:
                vp_score = min(25.0, vp_score + 4.0)
                reasons.append(f"RSRS右偏={rsrs_val:+.2f}(强支撑)")
            elif rsrs_val <= -0.6:
                vp_score = max(0.0, vp_score - 5.0)
                risks.append(f"RSRS右偏={rsrs_val:+.2f}(阻力压制)")
        score += min(25.0, vp_score)

        # 止损与盈亏比（用缠论中枢/分型低点自动定止损）
        stop_loss_ref = active_eval.get('stop_loss_ref') or d_eval.get('stop_loss_ref') or m30_eval.get('stop_loss_ref')
        target_ref = active_eval.get('target_ref') or d_eval.get('target_ref') or m30_eval.get('target_ref')
        entry_zone = active_eval.get('entry_zone') or d_eval.get('entry_zone') or m30_eval.get('entry_zone')
        action_hint = active_eval.get('action_hint') or d_eval.get('action_hint') or m30_eval.get('action_hint') or ''
        if stop_loss_ref and target_ref and close > stop_loss_ref:
            risk_pct = (close - stop_loss_ref) / close
            reward_pct = (target_ref - close) / close
            if risk_pct > 0:
                risk_reward_ratio = round(reward_pct / risk_pct, 2)

        # 盈亏比过低时扣分并提示风险（盈亏比< 1.2 扣 15 分；< 1.0 扣 25 分）
        if risk_reward_ratio is not None:
            if risk_reward_ratio < 1.0:
                struct_score = max(0.0, struct_score - 25.0)
                score = max(0.0, score - 10.0)
                risks.append(f'盈亏比极低({risk_reward_ratio:.2f})，风险报酬严重不对称，不建议操作')
            elif risk_reward_ratio < 1.2:
                struct_score = max(0.0, struct_score - 15.0)
                score = max(0.0, score - 5.0)
                risks.append(f'盈亏比偏低({risk_reward_ratio:.2f})，风险报酬不对称，建议等待更好入场点')

        details.update({
            'chan_signal': chan_signal,
            'resonance_type': resonance_type,
            'resonance_score': res.get('score'),
            'daily_position_vs_zs': d_eval.get('position_vs_zs'),
            'daily_zs_zd': d_zs['zd'] if d_zs else None,
            'daily_zs_zg': d_zs['zg'] if d_zs else None,
            'min30_zs_zd': m30_zs['zd'] if m30_zs else None,
            'min30_zs_zg': m30_zs['zg'] if m30_zs else None,
            'stop_loss_ref': stop_loss_ref,
            'target_ref': target_ref,
            'entry_zone': entry_zone,
            'action_hint': action_hint,
            'risk_reward_ratio': risk_reward_ratio,
            'atr14_pct': round(atr_pct, 2) if atr_pct is not None else None,
            'projected_volume_ratio': round(projected_vol_ratio, 2) if projected_vol_ratio is not None else None,
            'recent_limit_days_20d': limit_mem['recent_limit_days'],
        })
    except Exception as exc:
        risks.append(f'缠论计算受限: {str(exc)[:60]}')

    return {
        **{key: value for key, value in candidate.items() if not key.startswith('_')},
        'chan_signal': chan_signal,
        'resonance_type': resonance_type,
        'risk_reward_ratio': risk_reward_ratio,
        'checks': checks,
        'score': score,
        'details': details,
        'score_reasons': reasons,
        'risk_flags': risks,
    }


def _enrich_chan_capital(
    base_item: Dict[str, Any],
    now: datetime,
    regime: Dict[str, Any],
    local_history: Optional[List[dict]] = None,
    skip_remote_flow: bool = False,
) -> Dict[str, Any]:
    """阶段2：为结构入围候选补充主力资金、市场情绪匹配与最终交易计划。"""
    reasons = list(base_item.get('score_reasons') or [])
    risks = list(base_item.get('risk_flags') or [])
    details = dict(base_item.get('details') or {})
    checks = dict(base_item.get('checks') or {})
    score = float(base_item.get('score') or 0.0)
    chan_signal = base_item.get('chan_signal') or 'NONE'
    risk_reward_ratio = base_item.get('risk_reward_ratio')

    # 3) 主力资金确认（最高 20 分）
    snapshot_records: List[dict] = []
    if skip_remote_flow and not local_history:
        details['capital_data_source'] = 'skipped_low_rank'
    else:
        try:
            flow_data = (
                {'history': local_history[:5], 'today': {}, 'source': 'local_history'}
                if skip_remote_flow and local_history and len(local_history) >= 5
                else _get_capital_flow(base_item['code'], local_history)
            )
            flows = flow_data['history']
            values = [item.get('main_net_inflow') for item in flows if item.get('main_net_inflow') is not None]
            cumulative = sum(values) if values else None
            positive_days = sum(1 for v in values if v > 0)
            today_inflow = _number(flow_data['today'].get('main_net_inflow'))
            today_ratio = _number(flow_data['today'].get('main_net_ratio'))

            if cumulative is not None and cumulative > 0 and positive_days >= 2:
                checks['capital_support'] = True
                score += 20.0 if positive_days >= 3 else 15.0
                reasons.append(f"近5日主力净流入{cumulative:.0f}万({positive_days}日为正)")
            elif today_inflow is not None and today_inflow > 0 and (today_ratio or 0) >= 2.0:
                checks['capital_support'] = True
                score += 14.0
                reasons.append(f"当日主力净流入{today_inflow:.0f}万")
            else:
                risks.append('主力资金暂未形成连续流入')

            details['main_net_inflow_5d_wan'] = round(cumulative, 2) if cumulative is not None else None
            details['main_inflow_positive_days'] = positive_days
            details['capital_data_source'] = flow_data['source']
            snapshot_records = [
                {
                    'code': base_item['code'],
                    'date': item.get('date'),
                    'main_net_inflow': item.get('main_net_inflow'),
                    'main_net_ratio': item.get('main_net_ratio'),
                    'source': flow_data['source'],
                }
                for item in flows
            ]
        except Exception as exc:
            risks.append(f'资金获取异常: {str(exc)[:50]}')

    # 4) 情绪周期匹配（最高 10 分）
    regime_code = regime.get('regime_code', 'divergence')
    if regime_code in {'bull_rush', 'recovery'}:
        score += 10.0
    elif regime_code == 'divergence':
        score += 6.0
    elif regime_code == 'ice_point':
        score += 3.0 if '1B' in chan_signal else 1.0
        risks.append('市场冰点期，仅建议轻仓试错')
    else:
        risks.append('市场退潮期，严格控仓或空仓等待')

    score = round(min(100.0, max(0.0, score)), 1)
    actionable = (
        checks['chan_structure']
        and checks['no_top_risk']
        and score >= 68.0
        and regime_code != 'ebb_tide'
        and (risk_reward_ratio is None or risk_reward_ratio >= 1.0)  # 盈亏比门槛
    )

    entry_zone = details.get('entry_zone')
    action_hint = details.get('action_hint') or ''
    if not checks['no_top_risk'] or regime_code == 'ebb_tide':
        action_stance = '退潮/风险回避'
    elif actionable and chan_signal in {'3B', '2B', '30m_3B', '30m_2B'}:
        if isinstance(entry_zone, (list, tuple)) and len(entry_zone) == 2 and base_item['current_price'] > entry_zone[1] * 1.01:
            action_stance = '等待回踩低吸'
        else:
            action_stance = '立即介入'
    elif actionable:
        action_stance = '回踩低吸'
    else:
        action_stance = '观察等待'

    details['action_stance'] = action_stance
    if not action_hint:
        if entry_zone and len(entry_zone) == 2:
            action_hint = f"{action_stance}：关注 {entry_zone[0]}~{entry_zone[1]} 区间，跌破 {details.get('stop_loss_ref') or '支撑位'} 止损"
        else:
            action_hint = f"{action_stance}：等待均线与中枢回踩确认"
        details['action_hint'] = action_hint

    return {
        **base_item,
        'action_stance': action_stance,
        'entry_zone': entry_zone,
        'action_hint': action_hint,
        'stop_loss_ref': details.get('stop_loss_ref'),
        'target_ref': details.get('target_ref'),
        'risk_reward_ratio': details.get('risk_reward_ratio'),
        'checks': checks,
        'score': score,
        'actionable': actionable,
        'recommended': actionable,
        'details': details,
        'score_reasons': reasons[:4],
        'risk_flags': risks[:4],
        'holding_horizon': '3至10个交易日',
        '_capital_snapshots': snapshot_records,
    }


def _analyze_chan_candidate(
    candidate: Dict[str, Any],
    now: datetime,
    regime: Dict[str, Any],
    local_history: Optional[List[dict]] = None,
) -> Dict[str, Any]:
    """单标的完整缠论评估兼容入口。"""
    base_item = _analyze_chan_structure(candidate, now)
    return _enrich_chan_capital(base_item, now, regime, local_history=local_history)


def scan_chan_strategy(
    session: str = 'auto',
    top_n: int = 5,
    local_capital_flows: Optional[Dict[str, List[dict]]] = None,
) -> dict:
    """扫描全A股高流动性标的，两阶段并行计算缠论共振结构与资金确认，避免网关超时。"""
    now = datetime.now()
    resolved_session = ('morning' if now.hour < 12 else 'afternoon') if session == 'auto' else session
    if resolved_session not in {'morning', 'afternoon'}:
        raise ValueError('session 必须是 auto、morning 或 afternoon')

    regime = {}
    try:
        regime = get_market_regime()
    except Exception:
        regime = {}

    snapshot = fetch_liquid_a_share_snapshot(pages=4)
    preselected = _preselect_chan(snapshot, limit=30)

    # 阶段1：纯日线+30m缠论与量价并发评估（无东财串口锁等待，耗时约2-4秒）
    with ThreadPoolExecutor(max_workers=min(10, len(preselected) or 1)) as executor:
        structured = list(executor.map(
            lambda item: _analyze_chan_structure(item, now),
            preselected,
        ))

    structured.sort(
        key=lambda item: (item['checks']['no_top_risk'], item['checks']['chan_structure'], item['score']),
        reverse=True,
    )

    # 阶段2：仅对结构入围前15只获取东财资金确认，并设置15秒硬性时间预算，杜绝代理/网关超时502
    scan_deadline = time.monotonic() + 15.0
    enrich_limit = min(len(structured), max(top_n * 3, 15))
    analyzed = [
        _enrich_chan_capital(
            item,
            now,
            regime,
            local_history=(local_capital_flows or {}).get(item['code']),
            skip_remote_flow=(idx >= enrich_limit or time.monotonic() > scan_deadline),
        )
        for idx, item in enumerate(structured)
    ]

    capital_snapshots = [
        snap
        for item in analyzed
        for snap in item.pop('_capital_snapshots', [])
    ]
    analyzed.sort(
        key=lambda item: (item['actionable'], item['checks']['chan_structure'], item['score']),
        reverse=True,
    )
    candidates = [item for item in analyzed if item['checks']['no_top_risk']][:top_n]
    if not candidates:
        candidates = analyzed[:top_n]

    for idx, item in enumerate(candidates, start=1):
        item['rank'] = idx

    return {
        'strategy': 'chan',
        'description': '日线+30m缠论多周期共振（三买主升 / 二买确认 / 底背驰）叠加A股股性与情绪周期过滤',
        'strategy_style': 'short',
        'holding_horizon': '3至10个交易日',
        'session': resolved_session,
        'scan_time': now.isoformat(),
        'universe_count': len(snapshot),
        'preselected_count': len(preselected),
        'count': len(candidates),
        'actionable_count': sum(1 for item in candidates if item['actionable']),
        'market_regime': regime,
        'stocks': candidates,
        '_capital_snapshots': capital_snapshots,
    }
