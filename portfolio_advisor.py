#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""基于持仓成本、T+1约束、多周期缠论与日内VWAP的确定性回本/止盈顾问。"""

from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Dict, List, Optional

import pandas as pd

from chan_engine import analyze_multi_timeframe_chan
from data_fetchers import (
    get_daily_kline,
    get_minute_kline,
    get_money_flow,
    get_realtime_data,
    get_timeline_data,
)
from market_regime import get_market_regime
from portfolio_service import (
    LOT_SIZE,
    build_portfolio_snapshot,
    calc_buy_fee,
    calc_sell_fee,
    serialize_profile,
)
from technical_indicators import align_daily_with_realtime, calculate_indicators


def _num(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        v = float(value)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def _compute_vwap(timeline_df: Optional[pd.DataFrame], fallback_price: Optional[float]) -> Optional[float]:
    if timeline_df is None or len(timeline_df) == 0:
        return round(fallback_price, 2) if fallback_price else None
    price_col = 'price' if 'price' in timeline_df.columns else ('close' if 'close' in timeline_df.columns else None)
    if not price_col:
        return round(fallback_price, 2) if fallback_price else None
    prices = pd.to_numeric(timeline_df[price_col], errors='coerce').dropna()
    if prices.empty:
        return round(fallback_price, 2) if fallback_price else None
    if 'volume' in timeline_df.columns:
        vols = pd.to_numeric(timeline_df.loc[prices.index, 'volume'], errors='coerce').fillna(0.0).clip(lower=0.0)
        vol_sum = float(vols.sum())
        if vol_sum > 0:
            return round(float((prices * vols).sum() / vol_sum), 2)
    return round(float(prices.mean()), 2)


def _fetch_position_market_bundle(code: str) -> Dict[str, Any]:
    realtime = None
    daily = None
    min30 = None
    timeline = None
    money_flow = None
    try:
        realtime = get_realtime_data(code)
    except Exception:
        realtime = None
    try:
        daily = get_daily_kline(code, count=150)
    except Exception:
        daily = None
    try:
        min30 = get_minute_kline(code, scale=30, datalen=160)
    except Exception:
        min30 = None
    try:
        timeline = get_timeline_data(code)
    except Exception:
        timeline = None
    try:
        money_flow = get_money_flow(code)
    except Exception:
        money_flow = None
    return {
        'realtime': realtime,
        'daily': daily,
        'min30': min30,
        'timeline': timeline,
        'money_flow': money_flow,
    }


def analyze_position_action(
    position: Dict[str, Any],
    profile: Dict[str, Any],
    summary: Dict[str, Any],
    regime: Optional[Dict[str, Any]] = None,
    daily_df: Optional[pd.DataFrame] = None,
    min30_df: Optional[pd.DataFrame] = None,
    timeline_df: Optional[pd.DataFrame] = None,
    realtime: Optional[Dict[str, Any]] = None,
    money_flow: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """为单只持仓生成确定性的回本测算、做T区间与移动止盈指令。"""
    code = position['code']
    name = (realtime or {}).get('name') or position.get('name') or code
    qty = int(position.get('quantity') or 0)
    avail_qty = int(position.get('available_quantity') or 0)
    avg_cost = float(position.get('avg_cost') or 0.0)
    current_price = _num((realtime or {}).get('current_price')) or _num(position.get('current_price'))

    regime = regime or {}
    regime_code = regime.get('regime_code', 'divergence')
    total_assets = float(summary.get('total_assets') or 0.0)
    avail_cash = float(summary.get('available_cash') or 0.0)
    avail_for_new = float(summary.get('available_for_new_position') or 0.0)
    max_single_pct = float(profile.get('max_single_position_pct') or 30.0)
    default_sl_pct = float(profile.get('default_stop_loss_pct') or 5.0)
    default_tp_pct = float(profile.get('default_take_profit_pct') or 15.0)
    allow_intraday_t = bool(profile.get('allow_intraday_t', True))

    if current_price is None or current_price <= 0 or avg_cost <= 0 or qty <= 0:
        return {
            'code': code,
            'name': name,
            'status': 'unavailable',
            'action_badge': '数据不足',
            'action_tone': 'neutral',
            'headline_instruction': '暂未获取到实时价格或成本数据，暂按预设止损纪律执行。',
            'action_steps': ['请检查行情连接或补充持仓成本后再测算。'],
        }

    market_value = current_price * qty
    cost_value = avg_cost * qty
    profit_yuan = round(market_value - cost_value, 2)
    pnl_pct = round((current_price - avg_cost) / avg_cost * 100.0, 2)
    is_loss = pnl_pct < 0
    required_gain_pct = round((avg_cost / current_price - 1.0) * 100.0, 2) if is_loss else 0.0
    breakeven_gap_yuan = round(max(0.0, (avg_cost - current_price) * qty), 2)
    position_pct = round(market_value / total_assets * 100.0, 1) if total_assets > 0 else 0.0

    # 技术指标与缠论结构
    aligned_daily = daily_df
    if aligned_daily is not None and len(aligned_daily) > 0:
        try:
            aligned_daily, _ = align_daily_with_realtime(
                aligned_daily,
                {'current_price': current_price, **(realtime or {})},
                trade_date_str=datetime.now().strftime('%Y-%m-%d'),
            )
            aligned_daily = calculate_indicators(aligned_daily)
        except Exception:
            aligned_daily = calculate_indicators(daily_df.copy())

    ma5 = ma10 = ma20 = atr14 = atr14_pct = None
    if aligned_daily is not None and len(aligned_daily) > 0:
        last_row = aligned_daily.iloc[-1]
        ma5 = _num(last_row.get('MA5'))
        ma10 = _num(last_row.get('MA10'))
        ma20 = _num(last_row.get('MA20'))
        atr14 = _num(last_row.get('ATR14'))
        atr14_pct = _num(last_row.get('ATR14_PCT'))

    chan = analyze_multi_timeframe_chan(aligned_daily, min30_df=min30_df)
    d_eval = (chan.get('daily') or {}).get('evaluation') or {}
    m30_eval = (chan.get('min30') or {}).get('evaluation') or {}
    d_zs = (chan.get('daily') or {}).get('latest_zhongshu')
    m30_zs = (chan.get('min30') or {}).get('latest_zhongshu')
    d_sig = d_eval.get('primary_signal') or 'NONE'
    m30_sig = m30_eval.get('primary_signal') or 'NONE'

    support_ref = _num(d_eval.get('support_level')) or _num(m30_eval.get('support_level')) or (round(ma20, 2) if ma20 else round(current_price * 0.95, 2))
    resistance_ref = _num(d_eval.get('resistance_level')) or _num(m30_eval.get('resistance_level')) or round(current_price * 1.06, 2)
    target_ref = _num(d_eval.get('target_ref')) or _num(m30_eval.get('target_ref')) or resistance_ref
    vwap = _compute_vwap(timeline_df, current_price)
    atr_step = atr14 if atr14 and atr14 > 0 else current_price * 0.025

    # 日内做T规划（受可用股份与100股整手约束）
    t_max_lots = max(0, avail_qty // LOT_SIZE)
    t_anchor = vwap or current_price
    if m30_zs and m30_zs.get('zg', 0) > m30_zs.get('zd', 0):
        t_buy_price = round(max(m30_zs['zd'], min(current_price * 0.985, t_anchor - 0.45 * atr_step)), 2)
        t_sell_price = round(min(m30_zs['zg'], max(current_price * 1.015, t_anchor + 0.45 * atr_step)), 2)
    else:
        t_buy_price = round(t_anchor - max(0.012 * current_price, 0.45 * atr_step), 2)
        t_sell_price = round(t_anchor + max(0.015 * current_price, 0.55 * atr_step), 2)

    if t_sell_price <= t_buy_price * 1.01:
        t_buy_price = round(current_price * 0.985, 2)
        t_sell_price = round(current_price * 1.018, 2)

    t_lots = min(t_max_lots, max(1, t_max_lots // 2)) if t_max_lots >= 1 else 0
    t_shares = t_lots * LOT_SIZE
    t_gross_spread = (t_sell_price - t_buy_price) * t_shares if t_shares > 0 else 0.0
    t_round_fees = (calc_buy_fee(t_buy_price, t_shares) + calc_sell_fee(t_sell_price, t_shares)) if t_shares > 0 else 0.0
    t_net_profit_yuan = round(max(0.0, t_gross_spread - t_round_fees), 2)
    cost_drop_per_t = round(t_net_profit_yuan / qty, 3) if qty > 0 else 0.0
    est_t_cycles = (
        min(99, math.ceil((avg_cost - current_price) / cost_drop_per_t))
        if is_loss and cost_drop_per_t >= 0.005
        else None
    )
    allow_t_action = bool(allow_intraday_t and t_lots >= 1 and (d_sig not in {'1S', '3S'} or is_loss))

    # 补仓降本模拟（按单票仓位上限 + 账户可用余额约束）
    max_single_value = total_assets * (max_single_pct / 100.0) if total_assets > 0 else market_value
    single_room = max(0.0, max_single_value - market_value)
    usable_add_cash = min(avail_cash, avail_for_new, single_room) if total_assets > 0 else avail_cash
    max_add_lots = max(0, int(usable_add_cash // (current_price * LOT_SIZE * 1.001)))

    add_block_reason = None
    if not is_loss:
        add_block_reason = '当前处于盈利状态，无需摊薄补仓'
    elif d_sig in {'3S', '1S'} or m30_sig == '3S':
        add_block_reason = f'存在{d_sig if d_sig in {"3S", "1S"} else "30m_3S"}卖出结构，严禁逆势补仓'
    elif regime_code == 'ebb_tide':
        add_block_reason = '市场处于退潮期，禁止逆势补仓摊薄'
    elif pnl_pct < -18.0 and d_sig not in {'1B', '2B', '3B', '3B_FORMING', 'ZS_SUPPORT'}:
        add_block_reason = '深套且日线未出现明确底背驰/买点结构，先等止跌再补'
    elif ma20 and current_price < ma20 * 0.975 and d_sig not in {'1B', '2B', 'ZS_SUPPORT'}:
        add_block_reason = '收盘远离MA20且无缠论买点，谨防补在半山腰'
    elif max_add_lots < 1:
        add_block_reason = '可用买力或单票仓位空间不足1手'

    can_add = add_block_reason is None
    sim_lot_candidates: List[int] = []
    if is_loss:
        for cand in (1, 2, max(1, max_add_lots)):
            if cand not in sim_lot_candidates and cand <= 20:
                sim_lot_candidates.append(cand)
    simulations: List[Dict[str, Any]] = []
    for add_lots in sim_lot_candidates:
        add_shares = add_lots * LOT_SIZE
        add_amt = round(current_price * add_shares + calc_buy_fee(current_price, add_shares), 2)
        new_qty = qty + add_shares
        new_avg = round((avg_cost * qty + add_amt) / new_qty, 3)
        new_req_gain = round(max(0.0, (new_avg / current_price - 1.0) * 100.0), 2)
        new_pos_pct = round((market_value + current_price * add_shares) / total_assets * 100.0, 1) if total_assets > 0 else None
        simulations.append({
            'add_lots': add_lots,
            'add_shares': add_shares,
            'estimated_cash': add_amt,
            'new_avg_cost': new_avg,
            'new_required_gain_pct': new_req_gain,
            'new_position_pct': new_pos_pct,
            'within_budget': add_lots <= max_add_lots,
        })

    # 移动止盈 / 防守止损线
    user_stop = _num(position.get('stop_loss_price'))
    user_target = _num(position.get('target_price'))
    default_stop = round(avg_cost * (1.0 - default_sl_pct / 100.0), 2)
    if not is_loss:
        candidates = []
        if pnl_pct >= 5.0:
            candidates.append(round(avg_cost * 1.01, 2))
        if ma10 and pnl_pct >= 6.0 and ma10 < current_price:
            candidates.append(round(ma10 * 0.992, 2))
        if m30_zs and pnl_pct >= 5.0 and m30_zs['zg'] < current_price:
            candidates.append(round(m30_zs['zg'], 2))
        if user_stop and user_stop < current_price:
            candidates.append(round(user_stop, 2))
        trailing_stop = max(candidates) if candidates else round(max(avg_cost * 0.985, current_price * (1.0 - default_sl_pct / 100.0)), 2)
        take_profit_target = round(max(user_target or 0.0, target_ref or 0.0, current_price * 1.05), 2)
    else:
        trailing_stop = round(max(user_stop or 0.0, min(support_ref or current_price * 0.94, current_price * 0.97), default_stop * 0.92), 2)
        if trailing_stop >= current_price:
            trailing_stop = round(current_price * (1.0 - default_sl_pct / 100.0), 2)
        take_profit_target = round(avg_cost, 2)

    # 决策分类与明确指令
    main_flow = _num((money_flow or {}).get('main_net_inflow'))
    action_steps: List[str] = []

    if is_loss:
        if (d_sig in {'3S', '1S'} and pnl_pct <= -8.0) or (regime_code == 'ebb_tide' and ma20 and current_price < ma20 * 0.95):
            action_badge = '破位止损换股'
            action_tone = 'danger'
            cut_lots = max(1, t_max_lots // 2) if t_max_lots >= 2 else t_max_lots
            if cut_lots >= 1:
                headline_instruction = (
                    f"先减仓 {cut_lots} 手防深套：若反抽 {round(min(current_price * 1.02, resistance_ref), 2)} 无法站稳，或跌破 {trailing_stop}，果断砍仓换至强结构标的。"
                )
            else:
                headline_instruction = (
                    f"今日新增无可卖仓位，次日若跌破 {trailing_stop} 止损线或反抽无力，优先减仓降险。"
                )
            action_steps = [
                f"当前浮亏 {pnl_pct:.2f}%，回本需上涨 +{required_gain_pct:.2f}%（约差 {breakeven_gap_yuan:.0f} 元），严禁继续补仓。",
                f"防守止损线设在 {trailing_stop}，有效跌破则执行换股纪律。",
            ]
        elif d_sig in {'3S', '1S'} or m30_sig in {'3S', '1S'} or (ma20 and current_price < ma20 * 0.97 and d_sig not in {'1B', '2B', '3B', '3B_FORMING'}):
            action_badge = '反抽减仓降险'
            action_tone = 'warning'
            trim_lots = max(1, t_max_lots // 2) if t_max_lots >= 1 else 0
            bounce_sell = round(min(resistance_ref, avg_cost, current_price * 1.03), 2)
            headline_instruction = (
                f"反抽至 {bounce_sell} 附近减仓 {trim_lots} 手（留底仓等右侧），跌破 {trailing_stop} 止损。"
                if trim_lots >= 1
                else f"今日T+1受限，关注反抽阻力 {bounce_sell} 表现，次日择机减仓降风险。"
            )
            action_steps = [
                f"当前结构偏弱（日线 {d_sig} / 30m {m30_sig}），禁止补仓摊薄。",
                f"若放量重回MA20（{round(ma20, 2) if ma20 else '均线'}）上方并出现二买，再重启做T回本。",
            ]
        elif can_add and (d_sig in {'1B', '2B', '3B', '3B_FORMING', 'ZS_SUPPORT'} or m30_sig in {'1B', '2B', '3B'}):
            action_badge = '低吸补仓摊薄'
            action_tone = 'opportunity'
            best_sim = next((s for s in simulations if s['within_budget']), simulations[0])
            entry_zone = d_eval.get('entry_zone') or m30_eval.get('entry_zone')
            buy_px_str = f"{entry_zone[0]}~{entry_zone[1]}" if entry_zone and len(entry_zone) == 2 else f"{t_buy_price}~{round(current_price, 2)}"
            headline_instruction = (
                f"可在 {buy_px_str} 低吸补仓 {best_sim['add_lots']} 手，成本由 {avg_cost:.2f} 降至 {best_sim['new_avg_cost']:.2f}（回本门槛降至 +{best_sim['new_required_gain_pct']:.2f}%）。"
            )
            action_steps = [
                f"触发缠论支撑买点（日线 {d_sig} / 30m {m30_sig}），且单票仓位补后 {best_sim['new_position_pct']}% <= {max_single_pct:.0f}%。",
                f"补后若次日走强，冲高 {t_sell_price} 可将底仓踢出 {best_sim['add_lots']} 手锁定降本。",
                f"结构止损线 {trailing_stop}：补仓后若跌破则先减回原仓位防止放大亏损。",
            ]
        elif allow_t_action:
            action_badge = '底仓做T降本'
            action_tone = 'info'
            headline_instruction = (
                f"正T方案：回踩 {t_buy_price} 附近低吸 {t_lots} 手，反抽 {t_sell_price} 卖出 {t_lots} 手；每次约降本 {cost_drop_per_t:.3f} 元/股"
                + (f"（约 {est_t_cycles} 次回本）。" if est_t_cycles else "。")
            )
            action_steps = [
                f"日内均价(VWAP)约 {vwap}，30m中枢提供波段差价（净盈利约 {t_net_profit_yuan:.0f} 元/次）。",
                f"做T铁律：若冲高破位后不回踩，严禁追高加仓；可用{avail_qty}股中最多切出 {t_lots} 手滚动。",
                f"若放量突破 {resistance_ref}，可保留底仓直接上看回本位 {avg_cost:.2f}。",
            ]
        else:
            action_badge = '持仓观察等结构'
            action_tone = 'neutral'
            headline_instruction = (
                f"当前{('今日无可卖股(T+1锁定)' if t_max_lots == 0 else (add_block_reason or '结构待确认'))}，以 {trailing_stop} 为防守线，等待突破 {support_ref} 上方买点。"
            )
            action_steps = [
                f"现价 {current_price:.2f} 距成本 {avg_cost:.2f} 差 +{required_gain_pct:.2f}%。",
                f"若站稳 {round(ma10, 2) if ma10 else support_ref} 且出现30m二买，再启动做T。",
            ]
    else:
        if d_sig in {'1S', '3S'} or (m30_sig in {'1S', '3S'} and pnl_pct >= 6.0):
            action_badge = '顶背驰分批落袋'
            action_tone = 'warning'
            sell_lots = max(1, t_max_lots // 2) if t_max_lots >= 2 else t_max_lots
            headline_instruction = (
                f"出现{d_sig if d_sig in {'1S', '3S'} else '30m顶结构'}，建议在 {current_price:.2f}~{round(max(current_price, resistance_ref), 2)} 分批止盈 {sell_lots} 手，剩余仓位守移动止盈 {trailing_stop}。"
                if sell_lots >= 1
                else f"今日T+1受限无法卖出，次日开盘重点守 {trailing_stop} 止盈线并择机兑现。"
            )
            action_steps = [
                f"当前已浮盈 +{pnl_pct:.2f}%（{profit_yuan:+.0f}元），防利润大幅回吐为第一要务。",
                f"剩余仓位只要不破 {trailing_stop} 可继续观察是否出现三买延续。",
            ]
        elif pnl_pct >= default_tp_pct * 0.85 and t_max_lots >= 1:
            action_badge = '冲高分批止盈'
            action_tone = 'profit'
            sell_lots = max(1, t_max_lots // 2)
            headline_instruction = (
                f"已接近/达到目标收益（+{pnl_pct:.2f}%）：冲高 {take_profit_target} 附近兑现 {sell_lots} 手，余仓移动止盈线升至 {trailing_stop}。"
            )
            action_steps = [
                f"移动止盈线 {trailing_stop} 已高于成本 {avg_cost:.2f}，实现零风险利润奔跑。",
                f"若日内放巨量滞涨或跌破MA10（{round(ma10, 2) if ma10 else trailing_stop}），清仓落袋。",
            ]
        elif allow_t_action and pnl_pct >= 3.0 and m30_sig in {'1S', 'NONE'}:
            action_badge = '顺势持股+做T增厚'
            action_tone = 'profit'
            headline_instruction = (
                f"趋势持股为主（移动止盈 {trailing_stop}），盘中若冲高 {t_sell_price} 滞涨可先高抛 {t_lots} 手，回踩 {t_buy_price} 接回。"
            )
            action_steps = [
                f"成本优势明显（+{pnl_pct:.2f}%），第一移动防守位设为 {trailing_stop}。",
                f"上方参考阻力/目标位 {take_profit_target}。",
            ]
        else:
            action_badge = '锁仓持股吃主升'
            action_tone = 'profit'
            headline_instruction = (
                f"结构健康（日线 {d_sig} / 30m {m30_sig}），锁仓让利润奔跑！移动止盈线 {trailing_stop}，上方目标 {take_profit_target}。"
            )
            action_steps = [
                f"现价 {current_price:.2f}（+{pnl_pct:.2f}%），跌破移动止盈 {trailing_stop} 前不轻易丢掉筹码。",
                f"若后续走弱出现顶背驰（1S/3S）再分批兑现。",
            ]

    return {
        'code': code,
        'name': name,
        'status': 'loss' if is_loss else 'profit',
        'current_price': round(current_price, 2),
        'avg_cost': round(avg_cost, 3),
        'quantity': qty,
        'available_quantity': avail_qty,
        'position_pct': position_pct,
        'profit_yuan': profit_yuan,
        'pnl_pct': pnl_pct,
        'required_gain_pct': required_gain_pct,
        'breakeven_gap_yuan': breakeven_gap_yuan,
        'action_badge': action_badge,
        'action_tone': action_tone,
        'headline_instruction': headline_instruction,
        'action_steps': action_steps,
        'levels': {
            'vwap': vwap,
            'ma5': round(ma5, 2) if ma5 else None,
            'ma10': round(ma10, 2) if ma10 else None,
            'ma20': round(ma20, 2) if ma20 else None,
            'atr14_pct': round(atr14_pct, 2) if atr14_pct else None,
            'support': support_ref,
            'resistance': resistance_ref,
            'trailing_stop': trailing_stop,
            'take_profit_target': take_profit_target,
            'min30_zs_zd': m30_zs['zd'] if m30_zs else None,
            'min30_zs_zg': m30_zs['zg'] if m30_zs else None,
        },
        'chan': {
            'daily_signal': d_sig,
            'min30_signal': m30_sig,
            'resonance_type': (chan.get('resonance') or {}).get('type') or 'NONE',
        },
        'capital_flow': {
            'today_main_net_wan': round(main_flow, 2) if main_flow is not None else None,
        },
        't_trade_plan': {
            'enabled': allow_t_action,
            'max_t_lots': t_max_lots,
            'suggested_t_lots': t_lots,
            'buy_zone_price': t_buy_price,
            'sell_zone_price': t_sell_price,
            'net_profit_per_cycle_yuan': t_net_profit_yuan,
            'cost_drop_per_cycle': cost_drop_per_t,
            'estimated_cycles_to_breakeven': est_t_cycles,
        },
        'add_position_plan': {
            'allowed': can_add,
            'block_reason': add_block_reason,
            'max_add_lots': max_add_lots,
            'usable_cash_for_stock': round(usable_add_cash, 2),
            'simulations': simulations,
        },
    }


def build_portfolio_advice(
    db,
    preloaded_bundles: Optional[Dict[str, Dict[str, Any]]] = None,
    regime: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """构建完整持仓组合的回本路线图与利润最大化诊断报告。"""
    snapshot = build_portfolio_snapshot(db)
    profile_data = serialize_profile(snapshot['profile'])
    summary = snapshot['summary']
    positions = snapshot['positions']

    if regime is None:
        try:
            regime = get_market_regime()
        except Exception:
            regime = {'regime_code': 'divergence', 'regime_label': '震荡分化期'}

    bundles: Dict[str, Dict[str, Any]] = dict(preloaded_bundles or {})
    missing_codes = [p['code'] for p in positions if p['code'] not in bundles]
    if missing_codes:
        with ThreadPoolExecutor(max_workers=min(4, len(missing_codes))) as executor:
            fetched = list(executor.map(_fetch_position_market_bundle, missing_codes))
        for code, bundle in zip(missing_codes, fetched):
            bundles[code] = bundle

    items: List[Dict[str, Any]] = []
    for pos in positions:
        bundle = bundles.get(pos['code']) or {}
        items.append(
            analyze_position_action(
                position=pos,
                profile=profile_data,
                summary=summary,
                regime=regime,
                daily_df=bundle.get('daily'),
                min30_df=bundle.get('min30'),
                timeline_df=bundle.get('timeline'),
                realtime=bundle.get('realtime'),
                money_flow=bundle.get('money_flow'),
            )
        )

    loss_count = sum(1 for x in items if x.get('status') == 'loss')
    profit_count = sum(1 for x in items if x.get('status') == 'profit')
    return {
        'generated_at': datetime.now().isoformat(),
        'market_regime': regime,
        'summary': summary,
        'profile': profile_data,
        'stats': {
            'total_holdings': len(items),
            'loss_count': loss_count,
            'profit_count': profit_count,
        },
        'items': items,
    }


def format_portfolio_advice_for_ai(advice: Dict[str, Any]) -> str:
    """将确定性回本测算与移动止盈线格式化为 LLM 强约束上下文。"""
    items = advice.get('items') or []
    if not items:
        return '【持仓确定性回本与止盈测算】当前空仓，无持仓待测算。'

    lines = ['【持仓确定性回本与利润最大化测算（已含T+1与100股整手约束，禁止违背以下边界）】']
    for item in items:
        t = item.get('t_trade_plan') or {}
        add = item.get('add_position_plan') or {}
        lv = item.get('levels') or {}
        ch = item.get('chan') or {}
        if item.get('status') == 'loss':
            sim_text = ', '.join(
                f"+{s['add_lots']}手->成本{s['new_avg_cost']}(需涨+{s['new_required_gain_pct']}%, 仓位{s['new_position_pct']}%)"
                for s in (add.get('simulations') or [])
            ) or '无'
            lines.append(
                f"- [亏损] {item['name']}({item['code']}): 浮亏{item['pnl_pct']}%, 现价={item['current_price']}, 成本={item['avg_cost']}, "
                f"回本需涨=+{item['required_gain_pct']}%(差{item['breakeven_gap_yuan']}元), "
                f"结构=日线{ch.get('daily_signal')}/30m{ch.get('min30_signal')}, 建议分类=【{item['action_badge']}】\n"
                f"  补仓安全门={'允许(最多'+str(add.get('max_add_lots'))+'手)' if add.get('allowed') else '禁止('+str(add.get('block_reason'))+')'}; 补仓模拟: {sim_text}\n"
                f"  做T方案(可卖{item['available_quantity']}股/T上限{t.get('max_t_lots')}手): {t.get('buy_zone_price')}买/{t.get('sell_zone_price')}卖 {t.get('suggested_t_lots')}手(净赚约{t.get('net_profit_per_cycle_yuan')}元, 预计{t.get('estimated_cycles_to_breakeven')}次回本)\n"
                f"  关键防守止损={lv.get('trailing_stop')}, 分时VWAP={lv.get('vwap')}, 结论: {item['headline_instruction']}"
            )
        else:
            lines.append(
                f"- [盈利] {item['name']}({item['code']}): 浮盈+{item['pnl_pct']}%(+{item.get('profit_yuan')}元), 现价={item['current_price']}, 成本={item['avg_cost']}, "
                f"结构=日线{ch.get('daily_signal')}/30m{ch.get('min30_signal')}, 建议分类=【{item['action_badge']}】\n"
                f"  移动止盈保护线={lv.get('trailing_stop')}, 阶段目标价={lv.get('take_profit_target')}, "
                f"做T参考={t.get('buy_zone_price')}~{t.get('sell_zone_price')}({t.get('suggested_t_lots')}手), 结论: {item['headline_instruction']}"
            )
    return '\n'.join(lines)
