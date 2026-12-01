#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""单票可执行交易计划引擎：消除AI“一律观望/不操作”倾向，结合多周期缠论与ATR生成确定性条件单锚点。"""

from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from portfolio_service import LOT_SIZE


def _num(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        v = float(val)
        return None if (math.isnan(v) or math.isinf(v) or v <= 0) else v
    except (TypeError, ValueError):
        return None


def _round2(val: Optional[float]) -> Optional[float]:
    return round(float(val), 2) if val is not None else None


def _pick_below(candidates: List[Tuple[Optional[float], str]], price: float, fallback: float, fallback_label: str) -> Tuple[float, str]:
    valid = [(float(v), lbl) for v, lbl in candidates if v is not None and 0 < float(v) < price * 0.997]
    if not valid:
        return round(fallback, 2), fallback_label
    valid.sort(key=lambda item: abs(price - item[0]))
    return round(valid[0][0], 2), valid[0][1]


def _pick_above(candidates: List[Tuple[Optional[float], str]], price: float, fallback: float, fallback_label: str) -> Tuple[float, str]:
    valid = [(float(v), lbl) for v, lbl in candidates if v is not None and float(v) > price * 1.003]
    if not valid:
        return round(fallback, 2), fallback_label
    valid.sort(key=lambda item: abs(item[0] - price))
    return round(valid[0][0], 2), valid[0][1]


def build_quant_trading_plan(
    code: str,
    stock_data: Optional[Dict[str, Any]],
    regime: Optional[Dict[str, Any]] = None,
    portfolio_snapshot: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """根据行情、多周期缠论结构、大盘情绪与用户持仓状态生成确定性可执行交易计划。"""
    stock_data = stock_data or {}
    regime = regime or {}
    portfolio_snapshot = portfolio_snapshot or {}

    realtime = stock_data.get('realtime') or {}
    indicators = stock_data.get('indicators') or {}
    ma_dict = indicators.get('MA') or {}
    boll = indicators.get('BOLL') or {}
    chan = stock_data.get('chan') or {}
    daily_df = stock_data.get('daily')

    current_price = _num(realtime.get('current_price'))
    if current_price is None and isinstance(daily_df, pd.DataFrame) and len(daily_df) > 0:
        current_price = _num(daily_df.iloc[-1].get('close'))
    if current_price is None:
        current_price = 10.0

    atr14 = _num(indicators.get('ATR14'))
    if atr14 is None:
        atr14 = round(max(current_price * 0.025, 0.05), 2)

    ma5 = _num(ma_dict.get('MA5'))
    ma10 = _num(ma_dict.get('MA10'))
    ma20 = _num(ma_dict.get('MA20'))
    boll_upper = _num(boll.get('upper'))
    boll_mid = _num(boll.get('mid'))
    boll_lower = _num(boll.get('lower'))

    recent_high = None
    recent_low = None
    if isinstance(daily_df, pd.DataFrame) and len(daily_df) >= 5:
        tail20 = daily_df.tail(20)
        if 'high' in tail20.columns:
            recent_high = _num(pd.to_numeric(tail20['high'], errors='coerce').max())
        if 'low' in tail20.columns:
            recent_low = _num(pd.to_numeric(tail20['low'], errors='coerce').min())

    d_chan = chan.get('daily') or {}
    m30_chan = chan.get('min30') or {}
    d_zs = d_chan.get('latest_zhongshu') or {}
    m30_zs = m30_chan.get('latest_zhongshu') or {}
    d_eval = d_chan.get('evaluation') or {}
    m30_eval = m30_chan.get('evaluation') or {}
    resonance = chan.get('resonance') or {}

    d_sig = str(d_eval.get('primary_signal') or resonance.get('daily_signal') or 'NONE')
    m30_sig = str(m30_eval.get('primary_signal') or resonance.get('min30_signal') or 'NONE')
    d_zd = _num(d_zs.get('zd'))
    d_zg = _num(d_zs.get('zg'))
    m30_zd = _num(m30_zs.get('zd'))
    m30_zg = _num(m30_zs.get('zg'))

    regime_code = str(regime.get('regime_code') or 'divergence')
    regime_label = str(regime.get('regime_label') or '分歧震荡')
    regime_cap_pct = float(regime.get('suggested_max_position_pct') or 60.0)

    # 识别当前标的持仓状态
    positions = portfolio_snapshot.get('positions') or []
    profile_obj = portfolio_snapshot.get('profile')
    summary = portfolio_snapshot.get('summary') or {}
    holding_pos = next((p for p in positions if str(p.get('code')) == str(code)), None)

    is_holding = bool(holding_pos and int(holding_pos.get('quantity') or 0) > 0)
    holding_qty = int(holding_pos.get('quantity') or 0) if holding_pos else 0
    available_qty = int(holding_pos.get('available_quantity') or 0) if holding_pos else 0
    avg_cost = _num(holding_pos.get('avg_cost')) if holding_pos else None
    pnl_pct = (
        round((current_price - avg_cost) / avg_cost * 100.0, 2)
        if (is_holding and avg_cost and avg_cost > 0)
        else None
    )

    max_single_pct = float(getattr(profile_obj, 'max_single_position_pct', 30.0) or 30.0)
    default_sl_pct = float(getattr(profile_obj, 'default_stop_loss_pct', 5.0) or 5.0)
    default_tp_pct = float(getattr(profile_obj, 'default_take_profit_pct', 15.0) or 15.0)

    avail_for_new = float(summary.get('available_for_new_position') or 0.0)
    avail_cash = float(summary.get('available_cash') or 0.0)
    total_assets = float(summary.get('total_assets') or 0.0)
    is_simulated_capital = False
    if avail_for_new >= current_price * LOT_SIZE:
        base_capital = max(total_assets, avail_for_new, 100000.0)
    elif avail_cash >= current_price * LOT_SIZE:
        base_capital = max(total_assets, avail_cash, 100000.0)
    else:
        base_capital = total_assets if total_assets >= current_price * LOT_SIZE else 100000.0
        is_simulated_capital = True

    # 结构支撑与阻力
    support_candidates = [
        (m30_zg, '30m中枢ZG'),
        (m30_zd, '30m中枢ZD'),
        (ma5, 'MA5均线'),
        (ma10, 'MA10均线'),
        (d_zg, '日线中枢ZG'),
        (d_zd, '日线中枢ZD'),
        (ma20, 'MA20均线'),
        (boll_mid, 'BOLL中轨'),
        (boll_lower, 'BOLL下轨'),
        (_num(d_eval.get('stop_loss_ref')), '日线缠论止损位'),
        (_num(m30_eval.get('stop_loss_ref')), '30m缠论止损位'),
        (recent_low, '近20日低点'),
    ]
    resist_candidates = [
        (m30_zg, '30m中枢ZG'),
        (d_zg, '日线中枢ZG'),
        (_num(m30_eval.get('target_ref')), '30m目标参考'),
        (_num(d_eval.get('target_ref')), '日线目标参考'),
        (boll_upper, 'BOLL上轨'),
        (recent_high, '近20日高点'),
    ]

    near_support, near_support_lbl = _pick_below(
        support_candidates,
        current_price,
        max(current_price - 0.9 * atr14, current_price * 0.96),
        'ATR短线支撑',
    )
    deep_support, deep_support_lbl = _pick_below(
        [(v, l) for v, l in support_candidates if v is None or float(v) < near_support * 0.99],
        near_support,
        max(near_support - 1.1 * atr14, current_price * (1.0 - default_sl_pct / 100.0)),
        '结构防守支撑',
    )
    near_resist, near_resist_lbl = _pick_above(
        resist_candidates,
        current_price,
        current_price + max(1.6 * atr14, current_price * 0.05),
        '波段第一目标',
    )
    far_resist, far_resist_lbl = _pick_above(
        [(v, l) for v, l in resist_candidates if v is None or float(v) > near_resist * 1.01],
        near_resist,
        max(near_resist + 1.5 * atr14, current_price * (1.0 + default_tp_pct / 100.0)),
        '波段第二目标',
    )

    pullback_buy_low = round(max(deep_support * 1.002, near_support - 0.35 * atr14), 2)
    pullback_buy_high = round(min(current_price * 0.995, near_support + 0.35 * atr14), 2)
    if pullback_buy_low > pullback_buy_high:
        pullback_buy_low, pullback_buy_high = round(pullback_buy_high * 0.985, 2), round(pullback_buy_high, 2)

    breakout_trigger = round(min(near_resist * 1.003, current_price + 1.2 * atr14), 2)
    if breakout_trigger <= current_price:
        breakout_trigger = round(current_price * 1.02, 2)

    stop_loss = round(
        max(
            min(deep_support * 0.985, pullback_buy_low - 0.8 * atr14),
            current_price * (1.0 - max(default_sl_pct, 8.0) / 100.0),
        ),
        2,
    )
    if stop_loss >= pullback_buy_low:
        stop_loss = round(pullback_buy_low * 0.96, 2)

    take_profit_1 = round(max(near_resist, current_price * 1.04), 2)
    take_profit_2 = round(max(far_resist, take_profit_1 * 1.05), 2)

    entry_mid = (pullback_buy_low + pullback_buy_high) / 2.0
    risk_per_share = max(entry_mid - stop_loss, 0.01)
    reward_per_share = max(take_profit_1 - entry_mid, 0.01)
    rr_ratio = round(reward_per_share / risk_per_share, 2)

    # 动作定级（避免一刀切“观望不操作”）
    buy_signals = {'3B', '3B_FORMING', '2B', '1B', 'ZS_SUPPORT'}
    sell_signals = {'3S', '1S'}

    if is_holding:
        t_lots = min(max(available_qty // LOT_SIZE // 2, 1), max(available_qty // LOT_SIZE, 0)) if available_qty >= LOT_SIZE else 0
        t_trade_buy = round(max(near_support, current_price - 0.9 * atr14), 2)
        t_trade_sell = round(min(near_resist, current_price + 1.1 * atr14), 2)
        if t_trade_sell <= t_trade_buy * 1.012:
            t_trade_sell = round(t_trade_buy * 1.022, 2)

        if d_sig in sell_signals or (pnl_pct is not None and pnl_pct >= 12.0 and m30_sig in sell_signals):
            action_code = 'HOLD_TRIM_OR_T'
            action_label = '持仓反抽减仓 / 高抛做T'
            suggested_pct = 0.0
            trigger_cond = f"跌破 {stop_loss:.2f} 减仓止损；反抽 {t_trade_sell:.2f} 附近分批兑现，保留底仓做T"
        elif pnl_pct is not None and pnl_pct <= -4.0 and regime_code != 'ebb_tide':
            action_code = 'HOLD_T_RECOVER'
            action_label = '持仓分批低吸做T降本'
            suggested_pct = min(15.0, max_single_pct * 0.5)
            trigger_cond = (
                f"优先在 {t_trade_buy:.2f}（{near_support_lbl}）企稳低吸做T，反抽 {t_trade_sell:.2f} 卖出T出；"
                f"跌破 {stop_loss:.2f} 控制总仓位"
            )
        else:
            action_code = 'HOLD_TREND_T'
            action_label = '持仓沿结构持有 + 滚动做T'
            suggested_pct = min(15.0, max_single_pct * 0.4)
            trigger_cond = (
                f"守住 {stop_loss:.2f} 沿趋势持有；盘中回踩 {t_trade_buy:.2f} 吸、冲高 {t_trade_sell:.2f} 抛做T"
            )
    else:
        t_lots = 0
        t_trade_buy = None
        t_trade_sell = None
        if d_sig in sell_signals and (ma20 is not None and current_price < ma20) and regime_code in {'ebb_tide', 'ice_point'}:
            action_code = 'CAUTIOUS_AVOID'
            action_label = '结构破位暂回避（设企稳回补线）'
            suggested_pct = 0.0
            trigger_cond = (
                f"日线出现 {d_sig} 且处于均线下方，不建议直接抄底；"
                f"须放量重回 {breakout_trigger:.2f} 上方或回踩 {pullback_buy_low:.2f} 形成30m底背驰再试错"
            )
        elif (d_sig in buy_signals or m30_sig in buy_signals) and abs(current_price - near_support) <= 1.2 * atr14 and d_sig not in sell_signals:
            action_code = 'BUY_BATCH_NOW'
            action_label = '现价附近可分批轻仓建仓'
            base_pct = 20.0 if regime_code in {'bull_rush', 'recovery', 'divergence'} else 12.0
            suggested_pct = round(min(base_pct, max_single_pct, regime_cap_pct * 0.4), 1)
            trigger_cond = (
                f"触发多周期买点（日线:{d_sig}/30m:{m30_sig}），可在 {pullback_buy_high:.2f}~{current_price:.2f} 先建首仓，"
                f"回踩 {pullback_buy_low:.2f} 补第二笔；跌破 {stop_loss:.2f} 严格止损"
            )
        else:
            action_code = 'CONDITIONAL_ENTRY'
            action_label = '挂单低吸（待回踩/突破条件触发）'
            base_pct = 15.0 if regime_code != 'ebb_tide' else 10.0
            suggested_pct = round(min(base_pct, max_single_pct, regime_cap_pct * 0.35), 1)
            trigger_cond = (
                f"双条件触发二选一：① 缩量回踩 {pullback_buy_low:.2f}~{pullback_buy_high:.2f}（{near_support_lbl}）企稳低吸；"
                f"② 放量站稳 {breakout_trigger:.2f} 右侧跟随。止损 {stop_loss:.2f}"
            )

    # 折算整手数
    target_amount = base_capital * (suggested_pct / 100.0)
    if not is_holding and avail_for_new > 0 and not is_simulated_capital:
        target_amount = min(target_amount, avail_for_new)
    suggested_lots = int(target_amount // (current_price * LOT_SIZE)) if suggested_pct > 0 else 0
    if suggested_pct > 0 and suggested_lots == 0 and target_amount >= current_price * LOT_SIZE * 0.5:
        suggested_lots = 1
    suggested_amount = round(suggested_lots * LOT_SIZE * current_price, 2)

    return {
        'code': str(code),
        'current_price': round(current_price, 2),
        'atr14': round(atr14, 2),
        'chan_daily_signal': d_sig,
        'chan_30m_signal': m30_sig,
        'regime_code': regime_code,
        'regime_label': regime_label,
        'is_holding': is_holding,
        'holding_quantity': holding_qty,
        'available_quantity': available_qty,
        'avg_cost': _round2(avg_cost),
        'pnl_pct': pnl_pct,
        'action_code': action_code,
        'action_label': action_label,
        'pullback_buy_low': pullback_buy_low,
        'pullback_buy_high': pullback_buy_high,
        'breakout_trigger': breakout_trigger,
        'stop_loss': stop_loss,
        'take_profit_1': take_profit_1,
        'take_profit_2': take_profit_2,
        'risk_reward_ratio': rr_ratio,
        'suggested_position_pct': suggested_pct,
        'suggested_lots': suggested_lots,
        'suggested_amount': suggested_amount,
        'is_simulated_capital': is_simulated_capital,
        'base_capital_ref': round(base_capital, 2),
        't_trade_buy': t_trade_buy,
        't_trade_sell': t_trade_sell,
        't_lots': t_lots,
        'support_anchor': f"{near_support:.2f}({near_support_lbl})",
        'resist_anchor': f"{near_resist:.2f}({near_resist_lbl})",
        'trigger_condition': trigger_cond,
        'invalidation_condition': f"有效跌破 {stop_loss:.2f} 元且次日无法收回，计划失效并无条件止损。",
        'source': 'quant_baseline',
    }


def format_quant_trading_plan_for_ai(plan: Dict[str, Any]) -> str:
    """将确定性量化交易计划格式化为供AI专家参考与校准的基线锚点。"""
    cap_note = (
        f"（按模拟基准资金{plan['base_capital_ref']:.0f}元测算，因当前账户可用开仓现金不足1手）"
        if plan.get('is_simulated_capital')
        else f"（按账户参考资产{plan['base_capital_ref']:.0f}元测算）"
    )
    lines = [
        '【量化结构交易基线（供校准买卖价格与仓位，禁止空洞回复“不操作”）】',
        f"- 现价: {plan['current_price']:.2f}元 | ATR14: {plan['atr14']:.2f} | 缠论信号(日/30m): {plan['chan_daily_signal']} / {plan['chan_30m_signal']}",
        f"- 当前持仓状态: {'已持仓 ' + str(plan['holding_quantity']) + '股(今日可卖' + str(plan['available_quantity']) + '股, 浮盈亏' + str(plan['pnl_pct']) + '%)' if plan['is_holding'] else '空仓未持有'}",
        f"- 基线动作建议: {plan['action_label']} [{plan['action_code']}]",
        f"- 理想低吸买入区间: {plan['pullback_buy_low']:.2f} ~ {plan['pullback_buy_high']:.2f} 元（参考支撑: {plan['support_anchor']}）",
        f"- 右侧放量突破触发价: {plan['breakout_trigger']:.2f} 元",
        f"- 严格结构止损位: {plan['stop_loss']:.2f} 元 | 第一目标: {plan['take_profit_1']:.2f} 元 | 第二目标: {plan['take_profit_2']:.2f} 元 | 低吸盈亏比: {plan['risk_reward_ratio']:.2f}",
        f"- 参考建议仓位: {plan['suggested_position_pct']:.1f}%（约 {plan['suggested_lots']} 手 / {plan['suggested_amount']:.0f}元）{cap_note}",
    ]
    if plan.get('is_holding') and plan.get('t_trade_buy') and plan.get('t_trade_sell'):
        lines.append(
            f"- 持仓做T参考区间: 回踩 {plan['t_trade_buy']:.2f} 吸 / 反抽 {plan['t_trade_sell']:.2f} 抛（可T手数 {plan['t_lots']} 手）"
        )
    lines.append(f"- 触发执行说明: {plan['trigger_condition']}")
    return '\n'.join(lines)


_PLAN_FENCE_RE = re.compile(r'```trading_plan\s*(\{.*?\})\s*```', re.DOTALL | re.IGNORECASE)


def extract_trading_plan_from_report(
    report_md: str,
    fallback_plan: Optional[Dict[str, Any]],
) -> Tuple[str, Optional[Dict[str, Any]]]:
    """从AI报告末尾提取结构化 trading_plan JSON 并与量化基线安全合并，同时清理原始围栏块。"""
    base = dict(fallback_plan) if fallback_plan else None
    if not report_md:
        return '', base

    match = _PLAN_FENCE_RE.search(report_md)
    if not match:
        return report_md, base

    raw_json = match.group(1).strip()
    clean_md = (_PLAN_FENCE_RE.sub('', report_md)).strip()
    try:
        parsed = json.loads(raw_json)
    except Exception:
        return clean_md, base

    if not isinstance(parsed, dict):
        return clean_md, base

    merged = dict(base or {})
    merged['source'] = 'ai_calibrated'
    for str_key in ('action_code', 'action_label', 'trigger_condition', 'invalidation_condition', 'reason'):
        val = parsed.get(str_key)
        if isinstance(val, str) and val.strip():
            merged[str_key] = val.strip()[:280]

    for num_key in (
        'pullback_buy_low',
        'pullback_buy_high',
        'breakout_trigger',
        'stop_loss',
        'take_profit_1',
        'take_profit_2',
        't_trade_buy',
        't_trade_sell',
    ):
        coerced = _num(parsed.get(num_key))
        if coerced is not None:
            merged[num_key] = round(coerced, 2)

    pct = parsed.get('suggested_position_pct')
    if pct is not None:
        try:
            pct_val = float(pct)
            if 0.0 <= pct_val <= 100.0:
                merged['suggested_position_pct'] = round(pct_val, 1)
        except (TypeError, ValueError):
            pass

    lots = parsed.get('suggested_lots')
    if lots is not None:
        try:
            lots_int = int(lots)
            if 0 <= lots_int <= 100000:
                merged['suggested_lots'] = lots_int
        except (TypeError, ValueError):
            pass

    # 重新校对低吸区间高低序
    low = _num(merged.get('pullback_buy_low'))
    high = _num(merged.get('pullback_buy_high'))
    if low and high and low > high:
        merged['pullback_buy_low'], merged['pullback_buy_high'] = high, low

    # 重算低吸盈亏比
    low = _num(merged.get('pullback_buy_low'))
    high = _num(merged.get('pullback_buy_high'))
    sl = _num(merged.get('stop_loss'))
    tp1 = _num(merged.get('take_profit_1'))
    if low and high and sl and tp1:
        mid = (low + high) / 2.0
        if mid > sl:
            merged['risk_reward_ratio'] = round(max(tp1 - mid, 0.01) / (mid - sl), 2)

    return clean_md, merged
