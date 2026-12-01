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
    get_money_flow_history,
    get_realtime_data,
    get_timeline_data,
)
from four_lights_strategy import _session_progress
from market_regime import get_market_regime
from portfolio_service import (
    LOT_SIZE,
    build_portfolio_snapshot,
    calc_buy_fee,
    calc_sell_fee,
    serialize_profile,
)
from technical_indicators import (
    align_daily_with_realtime,
    calculate_indicators,
    compute_historical_avg_volume,
)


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
    money_flow_history: List[Dict[str, Any]] = []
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
    try:
        money_flow_history = get_money_flow_history(code, days=5) or []
    except Exception:
        money_flow_history = []
    return {
        'realtime': realtime,
        'daily': daily,
        'min30': min30,
        'timeline': timeline,
        'money_flow': money_flow,
        'money_flow_history': money_flow_history,
    }


def _pick_nearest_level(candidates: List[tuple], current_price: float, direction: str, fallback: float, fallback_label: str) -> tuple:
    """从候选位中选出严格位于现价下方(support)或上方(resistance)的最近有效关键位。"""
    valid: List[tuple] = []
    for price, label in candidates:
        p = _num(price)
        if p is None or p <= 0:
            continue
        if direction == 'support' and p < current_price * 0.996:
            valid.append((round(p, 2), label))
        elif direction == 'resistance' and p > current_price * 1.004:
            valid.append((round(p, 2), label))
    if not valid:
        return round(fallback, 2), fallback_label
    if direction == 'support':
        return max(valid, key=lambda x: x[0])
    return min(valid, key=lambda x: x[0])


def _zs_position_text(pos: Optional[str]) -> str:
    return {
        'below_zd': '中枢下方',
        'in_zs_lower': '中枢下箱体',
        'in_zs_upper': '中枢上箱体',
        'above_zg': '中枢上方突破态',
    }.get(pos or '', '结构演化中')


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
    money_flow_history: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """为单只持仓生成基于个股真实走势、均线、主力资金、缠论中枢与成本约束的回本/止盈指令。"""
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
    historical_daily = daily_df
    if aligned_daily is not None and len(aligned_daily) > 0:
        try:
            aligned_daily, historical_daily = align_daily_with_realtime(
                aligned_daily,
                {'current_price': current_price, **(realtime or {})},
                trade_date_str=datetime.now().strftime('%Y-%m-%d'),
            )
            aligned_daily = calculate_indicators(aligned_daily)
        except Exception:
            aligned_daily = calculate_indicators(daily_df.copy())
            historical_daily = daily_df

    ma5 = ma10 = ma20 = ma60 = atr14 = atr14_pct = None
    macd_dif = macd_dea = macd_hist = prev_macd_hist = rsi14 = kdj_j = vol_ratio = None
    low10 = high20 = None
    if aligned_daily is not None and len(aligned_daily) > 0:
        last_row = aligned_daily.iloc[-1]
        ma5 = _num(last_row.get('MA5'))
        ma10 = _num(last_row.get('MA10'))
        ma20 = _num(last_row.get('MA20'))
        ma60 = _num(last_row.get('MA60'))
        atr14 = _num(last_row.get('ATR14'))
        atr14_pct = _num(last_row.get('ATR14_PCT'))
        macd_dif = _num(last_row.get('MACD_DIF'))
        macd_dea = _num(last_row.get('MACD_DEA'))
        macd_hist = _num(last_row.get('MACD'))
        if len(aligned_daily) >= 2:
            prev_macd_hist = _num(aligned_daily.iloc[-2].get('MACD'))
        rsi14 = _num(last_row.get('RSI14'))
        kdj_j = _num(last_row.get('KDJ_J'))
        if 'low' in aligned_daily.columns:
            low10 = _num(aligned_daily['low'].tail(10).min())
        if 'high' in aligned_daily.columns:
            high20 = _num(aligned_daily['high'].tail(20).max())
        try:
            avg_vol_20 = compute_historical_avg_volume(historical_daily, window=20)
            today_vol = _num((realtime or {}).get('volume')) or _num(last_row.get('volume'))
            if avg_vol_20 and avg_vol_20 > 0 and today_vol is not None and today_vol > 0:
                progress = _session_progress(datetime.now())
                projected_vol = today_vol / max(progress, 0.12)
                vol_ratio = round(projected_vol / avg_vol_20, 2)
        except Exception:
            vol_ratio = None

    chan = analyze_multi_timeframe_chan(aligned_daily, min30_df=min30_df)
    d_chan = chan.get('daily') or {}
    m30_chan = chan.get('min30') or {}
    d_eval = d_chan.get('evaluation') or {}
    m30_eval = m30_chan.get('evaluation') or {}
    d_zs = d_chan.get('latest_zhongshu')
    m30_zs = m30_chan.get('latest_zhongshu')
    d_sig = d_eval.get('primary_signal') or 'NONE'
    m30_sig = m30_eval.get('primary_signal') or 'NONE'
    d_all_sigs = d_eval.get('signals') or []
    d_pos = d_eval.get('position_vs_zs')
    m30_pos = m30_eval.get('position_vs_zs')

    # 主力资金汇总（当日 + 近5日累计）
    main_flow = _num((money_flow or {}).get('main_net_inflow'))
    flow_5d_list = [
        _num(item.get('main_net_inflow'))
        for item in (money_flow_history or [])[-5:]
        if _num(item.get('main_net_inflow')) is not None
    ]
    flow_5d_sum = round(sum(flow_5d_list), 2) if flow_5d_list else None
    flow_5d_pos_days = sum(1 for v in flow_5d_list if v > 0) if flow_5d_list else None
    if flow_5d_sum is not None:
        if flow_5d_sum >= 1000:
            capital_label = f"5日主力净流入+{flow_5d_sum:.0f}万({flow_5d_pos_days}/{len(flow_5d_list)}日正)"
        elif flow_5d_sum <= -1000:
            capital_label = f"5日主力净流出{flow_5d_sum:.0f}万({flow_5d_pos_days}/{len(flow_5d_list)}日正)"
        else:
            capital_label = f"5日资金平衡({flow_5d_sum:+.0f}万)"
        if main_flow is not None:
            capital_label = f"今日{main_flow:+.0f}万 · {capital_label}"
    elif main_flow is not None:
        capital_label = f"今日主力{'净流入' if main_flow >= 0 else '净流出'}{abs(main_flow):.0f}万"
    else:
        capital_label = "主力资金待更新"

    # 个股均线与趋势诊断
    above_ma5 = bool(ma5 and current_price >= ma5 * 0.998)
    above_ma10 = bool(ma10 and current_price >= ma10 * 0.998)
    above_ma20 = bool(ma20 and current_price >= ma20 * 0.998)
    if ma5 and ma10 and ma20 and above_ma5 and ma5 > ma10 and above_ma20:
        trend_stage = 'bull_trend'
        trend_label = '多头趋势排列（站稳MA5/10/20）'
    elif above_ma5 and above_ma10 and not above_ma20:
        trend_stage = 'rebound_repair'
        trend_label = f"短线反弹修复（站上MA5/10，上方测MA20 {round(ma20, 2) if ma20 else ''}压力）"
    elif above_ma20:
        trend_stage = 'above_ma20_osc'
        trend_label = 'MA20上方强势整理'
    elif above_ma5 and not above_ma10:
        trend_stage = 'weak_stabilize'
        trend_label = f"企稳试探（站回MA5，仍受MA10 {round(ma10, 2) if ma10 else ''}压制）"
    else:
        trend_stage = 'bear_pressure'
        trend_label = '空头均线压制（运行在MA5/10/20下方）'

    macd_golden = bool(macd_dif is not None and macd_dea is not None and macd_dif >= macd_dea)
    macd_improving = bool(
        macd_hist is not None and prev_macd_hist is not None and macd_hist > prev_macd_hist
    )
    if macd_golden and (macd_hist or 0) > 0:
        macd_state = 'MACD金叉红柱' + ('扩大' if macd_improving else '收敛')
    elif macd_golden:
        macd_state = 'MACD零下转金叉'
    elif macd_improving:
        macd_state = 'MACD绿柱收敛修复'
    elif macd_dif is not None:
        macd_state = 'MACD死叉走弱'
    else:
        macd_state = 'MACD中性'

    vol_note = (
        f"量比{vol_ratio:.2f}({'放量' if vol_ratio >= 1.25 else '缩量' if vol_ratio <= 0.75 else '温和'})"
        if vol_ratio is not None
        else '量能平稳'
    )
    rsi_note = (
        f"RSI {rsi14:.1f}({'偏热' if rsi14 >= 70 else '偏弱' if rsi14 <= 35 else '中性'})"
        if rsi14 is not None
        else ''
    )
    momentum_label = ' · '.join(p for p in (macd_state, rsi_note, vol_note) if p)

    # 严格确保 支撑 < 现价 < 阻力，并附带位置来源标签
    support_candidates = [
        (d_eval.get('support_level'), '日线结构支撑'),
        (m30_eval.get('support_level'), '30m结构支撑'),
        (m30_zs['zd'] if m30_zs else None, '30m中枢下沿'),
        (d_zs['zd'] if d_zs else None, '日线中枢下沿'),
        (m30_zs['dd'] if m30_zs else None, '30m前低DD'),
        (d_zs['dd'] if d_zs else None, '日线前低DD'),
        (ma5, 'MA5均线'),
        (ma10, 'MA10均线'),
        (ma20, 'MA20均线'),
        (low10, '10日低点'),
    ]
    resistance_candidates = [
        (d_eval.get('resistance_level'), '日线结构阻力'),
        (m30_eval.get('resistance_level'), '30m结构阻力'),
        (m30_zs['zd'] if m30_zs else None, '30m中枢下沿ZD'),
        (m30_zs['zg'] if m30_zs else None, '30m中枢上沿ZG'),
        (d_zs['zd'] if d_zs else None, '日线中枢下沿ZD'),
        (d_zs['zg'] if d_zs else None, '日线中枢上沿ZG'),
        (ma10, 'MA10压力'),
        (ma20, 'MA20压力'),
        (ma60, 'MA60压力'),
        (high20, '20日高点'),
    ]
    support_ref, support_source = _pick_nearest_level(
        support_candidates, current_price, 'support', current_price * 0.95, '参考低点'
    )
    resistance_ref, resistance_source = _pick_nearest_level(
        resistance_candidates, current_price, 'resistance', current_price * 1.06, '参考高点'
    )
    target_cand = _num(d_eval.get('target_ref')) or _num(m30_eval.get('target_ref'))
    target_ref = target_cand if (target_cand and target_cand > current_price) else resistance_ref
    vwap = _compute_vwap(timeline_df, current_price)
    atr_step = atr14 if atr14 and atr14 > 0 else current_price * 0.025

    # 结构可读描述
    struct_parts = []
    if d_zs:
        struct_parts.append(f"日线{_zs_position_text(d_pos)}[{d_zs['zd']:.2f}~{d_zs['zg']:.2f}]")
    if m30_zs:
        struct_parts.append(f"30m{_zs_position_text(m30_pos)}[{m30_zs['zd']:.2f}~{m30_zs['zg']:.2f}]")
    if '1B' in d_all_sigs and d_sig == 'NONE':
        struct_parts.append('存在日线1B底背驰痕迹(待量能确认)')
    elif d_sig != 'NONE' or m30_sig != 'NONE':
        struct_parts.append(f"信号 日线{d_sig}/30m{m30_sig}")
    structure_summary = ' · '.join(struct_parts) or '暂未成完整三笔中枢，参考均线震荡区间'

    # 日内做T规划（结合真实支撑、阻力、VWAP与100股整手约束）
    t_max_lots = max(0, avail_qty // LOT_SIZE)
    t_anchor = vwap or current_price
    t_buy_floor = support_ref if support_ref < current_price * 0.995 else current_price * 0.96
    t_sell_ceil = resistance_ref if resistance_ref > current_price * 1.005 else current_price * 1.05
    t_buy_price = round(max(t_buy_floor, min(current_price * 0.988, t_anchor - 0.45 * atr_step)), 2)
    t_sell_price = round(min(t_sell_ceil, max(current_price * 1.014, t_anchor + 0.45 * atr_step)), 2)

    if t_sell_price <= t_buy_price * 1.012:
        t_buy_price = round(max(t_buy_floor * 0.995, current_price * 0.984), 2)
        t_sell_price = round(max(t_buy_price * 1.022, current_price * 1.018), 2)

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
        trailing_stop = round(max(user_stop or 0.0, min(support_ref or current_price * 0.94, current_price * 0.975), default_stop * 0.92), 2)
        if trailing_stop >= current_price:
            trailing_stop = round(current_price * (1.0 - default_sl_pct / 100.0), 2)
        take_profit_target = round(avg_cost, 2)

    # 决策分类与差异化个股定制指令
    action_steps: List[str] = []
    near_resistance = resistance_ref <= current_price * 1.035
    strong_5d_inflow = flow_5d_sum is not None and flow_5d_sum >= 800
    heavy_outflow = (flow_5d_sum is not None and flow_5d_sum <= -1500) or (main_flow is not None and main_flow <= -1000)

    if is_loss:
        if (d_sig in {'3S', '1S'} and pnl_pct <= -8.0) or (regime_code == 'ebb_tide' and ma20 and current_price < ma20 * 0.95):
            action_badge = '破位止损换股'
            action_tone = 'danger'
            cut_lots = max(1, t_max_lots // 2) if t_max_lots >= 2 else t_max_lots
            if cut_lots >= 1:
                headline_instruction = (
                    f"先减仓 {cut_lots} 手防深套：若反抽 {resistance_ref}（{resistance_source}）无法站稳，或跌破 {trailing_stop}，果断砍仓换至强结构标的。"
                )
            else:
                headline_instruction = (
                    f"今日新增无可卖仓位，次日若跌破 {trailing_stop} 止损线或反抽无力，优先减仓降险。"
                )
            action_steps = [
                f"{trend_label}；{capital_label}，当前结构暂不支撑盲目摊薄。",
                f"当前浮亏 {pnl_pct:.2f}%，回本需上涨 +{required_gain_pct:.2f}%（约差 {breakeven_gap_yuan:.0f} 元），严守防守线 {trailing_stop}。",
            ]
        elif d_sig in {'3S', '1S'} or m30_sig in {'3S', '1S'} or (
            ma20 and current_price < ma20 * 0.965 and not above_ma5 and d_sig not in {'1B', '2B', '3B', '3B_FORMING'}
        ):
            action_badge = '反抽减仓降险'
            action_tone = 'warning'
            trim_lots = max(1, t_max_lots // 2) if t_max_lots >= 1 else 0
            bounce_sell = round(min(resistance_ref, avg_cost, current_price * 1.035), 2)
            headline_instruction = (
                f"反抽至 {bounce_sell}（{resistance_source}）附近减仓 {trim_lots} 手留底仓等右侧，跌破 {trailing_stop} 止损。"
                if trim_lots >= 1
                else f"今日T+1受限，关注反抽阻力 {bounce_sell}（{resistance_source}）表现，次日择机减仓降险。"
            )
            action_steps = [
                f"个股现状：{trend_label}；{capital_label}，禁止在弱势下滑阶段补仓。",
                f"唯有放量重回MA20（{round(ma20, 2) if ma20 else resistance_ref}）并站稳中枢下沿，再重启低吸回本。",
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
                f"触发缠论支撑买点（日线 {d_sig} / 30m {m30_sig}），且{capital_label}，补后单票仓位 {best_sim['new_position_pct']}% <= {max_single_pct:.0f}%。",
                f"补后若冲高阻力 {resistance_ref}（{resistance_source}）滞涨，可踢出 {best_sim['add_lots']} 手锁定降本。",
                f"结构防守线 {trailing_stop}：补仓后若有效跌破则先减回原仓位。",
            ]
        elif trend_stage in {'rebound_repair', 'bull_trend', 'above_ma20_osc'} and (macd_golden or macd_improving or strong_5d_inflow):
            # 典型：002920类 —— 已站上MA5/10修复或5日资金大举回流，正逼近上方阻力位
            sell_zone = round(min(max(resistance_ref, current_price * 1.012), avg_cost), 2)
            reentry_px = round(max(support_ref, ma10 or support_ref, ma5 or support_ref), 2)
            if reentry_px >= current_price:
                reentry_px = t_buy_price
            action_badge = '反弹修复·压力高抛'
            action_tone = 'opportunity' if strong_5d_inflow else 'info'
            if t_lots >= 1 and near_resistance:
                headline_instruction = (
                    f"短线已站上短均线修复（{capital_label}）：若冲高 {sell_zone}（{resistance_source}）受阻可先高抛 {t_lots} 手降仓，回踩 {reentry_px}（{support_source}）不破再接回。"
                )
            elif t_lots >= 1:
                headline_instruction = (
                    f"持股等反弹修复为主（上方压力 {resistance_ref} / {resistance_source}）：急拉冲高至 {t_sell_price} 滞涨再高抛 {t_lots} 手，勿在支撑位 {reentry_px} 下方杀跌。"
                )
            else:
                headline_instruction = (
                    f"反弹修复中但今日无可卖仓位：持股观察对 {resistance_ref}（{resistance_source}）突破力度，防守线 {trailing_stop}。"
                )
            action_steps = [
                f"趋势与资金：{trend_label}；{momentum_label}；{capital_label}。",
                f"多空分水岭：下方看 {support_ref}（{support_source}）承接；若放量有效突破 {resistance_ref}（{resistance_source}），锁仓上看成本区 {avg_cost:.2f}。",
                f"仓位纪律：当前单票占 {position_pct}%（上限 {max_single_pct:.0f}%），{add_block_reason or '回踩确认二买再考虑增量'}。",
            ]
        elif allow_t_action and (d_pos in {'in_zs_lower', 'in_zs_upper'} or m30_pos in {'in_zs_lower', 'in_zs_upper'} or above_ma5):
            # 典型：000661类 —— 中枢箱体震荡，需根据资金流向与均线压制提示防守
            action_badge = '中枢震荡·谨慎做T' if heavy_outflow else '中枢箱体·做T降本'
            action_tone = 'warning' if heavy_outflow else 'info'
            headline_instruction = (
                f"{'主力仍在净流出、受均线压制，仅' if heavy_outflow else ''}围绕{support_source}做波段差价：回踩 {t_buy_price} 企稳低吸 {t_lots} 手，反抽 {t_sell_price}（近{resistance_source}）卖出 {t_lots} 手；每次约降本 {cost_drop_per_t:.3f} 元/股"
                + (f"（约 {est_t_cycles} 次回本）。" if est_t_cycles else "。")
            )
            action_steps = [
                f"个股实况：{trend_label}；{momentum_label}；{capital_label}。",
                f"结构依据：{structure_summary}；日内VWAP约 {vwap}，单次做T预计净利约 {t_net_profit_yuan:.0f} 元。",
                f"防守纪律：若放量跌破 {trailing_stop}（{support_source}失守）禁止加仓补T，先减仓防破位；放量突破 {resistance_ref} 则上看 {avg_cost:.2f}。",
            ]
        else:
            action_badge = '弱势承压·防守观察'
            action_tone = 'neutral'
            headline_instruction = (
                f"当前{('今日无可卖股(T+1锁定)' if t_max_lots == 0 else (add_block_reason or '均线与资金偏弱'))}，以 {trailing_stop} 为防守线，等待站稳 {round(ma10, 2) if ma10 else support_ref} 后再操作。"
            )
            action_steps = [
                f"个股实况：{trend_label}；{momentum_label}；{capital_label}。",
                f"当前浮亏 {pnl_pct:.2f}%（差 +{required_gain_pct:.2f}% 回本），上方最近压力 {resistance_ref}（{resistance_source}）。",
            ]
    else:
        if d_sig in {'1S', '3S'} or (m30_sig in {'1S', '3S'} and pnl_pct >= 6.0):
            action_badge = '顶背驰分批落袋'
            action_tone = 'warning'
            sell_lots = max(1, t_max_lots // 2) if t_max_lots >= 2 else t_max_lots
            headline_instruction = (
                f"出现{d_sig if d_sig in {'1S', '3S'} else '30m顶结构'}，建议在 {current_price:.2f}~{round(max(current_price, resistance_ref), 2)} 分批止盈 {sell_lots} 手，余仓守移动止盈 {trailing_stop}。"
                if sell_lots >= 1
                else f"今日T+1受限无法卖出，次日开盘重点守 {trailing_stop} 止盈线并择机兑现。"
            )
            action_steps = [
                f"个股实况：{trend_label}；{momentum_label}；{capital_label}。",
                f"当前浮盈 +{pnl_pct:.2f}%（{profit_yuan:+.0f}元），不破 {trailing_stop} 可留底仓看延续。",
            ]
        elif pnl_pct >= default_tp_pct * 0.85 and t_max_lots >= 1:
            action_badge = '冲高分批止盈'
            action_tone = 'profit'
            sell_lots = max(1, t_max_lots // 2)
            headline_instruction = (
                f"已接近/达到目标收益（+{pnl_pct:.2f}%）：冲高 {take_profit_target}（近{resistance_source}）兑现 {sell_lots} 手，余仓移动止盈升至 {trailing_stop}。"
            )
            action_steps = [
                f"个股实况：{trend_label}；{capital_label}；移动止盈线 {trailing_stop} 已高于成本 {avg_cost:.2f}。",
                f"若放巨量滞涨或跌破MA10（{round(ma10, 2) if ma10 else trailing_stop}），果断落袋。",
            ]
        elif allow_t_action and pnl_pct >= 3.0 and (m30_sig in {'1S', 'NONE'} and (heavy_outflow or near_resistance)):
            action_badge = '顺势持股+压力做T'
            action_tone = 'profit'
            headline_instruction = (
                f"顺势持股为主（移动止盈 {trailing_stop}），冲高 {t_sell_price}（近{resistance_source}）滞涨可先高抛 {t_lots} 手，回踩 {t_buy_price} 接回。"
            )
            action_steps = [
                f"个股实况：{trend_label}；{momentum_label}；{capital_label}。",
                f"成本优势明显（+{pnl_pct:.2f}%），第一防守位 {trailing_stop}，上方目标 {take_profit_target}。",
            ]
        else:
            action_badge = '多头锁仓吃主升' if trend_stage == 'bull_trend' else '锁仓持股观察'
            action_tone = 'profit'
            headline_instruction = (
                f"{trend_label}（{capital_label}），移动止盈线设于 {trailing_stop}，上方目标先看 {take_profit_target}（{resistance_source}）。"
            )
            action_steps = [
                f"现价 {current_price:.2f}（+{pnl_pct:.2f}%），{momentum_label}；未跌破 {trailing_stop} 前让利润奔跑。",
                f"结构状态：{structure_summary}。",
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
            'support_source': support_source,
            'resistance': resistance_ref,
            'resistance_source': resistance_source,
            'trailing_stop': trailing_stop,
            'take_profit_target': take_profit_target,
            'min30_zs_zd': m30_zs['zd'] if m30_zs else None,
            'min30_zs_zg': m30_zs['zg'] if m30_zs else None,
        },
        'chan': {
            'daily_signal': d_sig,
            'min30_signal': m30_sig,
            'daily_position': _zs_position_text(d_pos),
            'min30_position': _zs_position_text(m30_pos),
            'structure_summary': structure_summary,
            'resonance_type': (chan.get('resonance') or {}).get('type') or 'NONE',
        },
        'capital_flow': {
            'today_main_net_wan': round(main_flow, 2) if main_flow is not None else None,
            'flow_5d_sum_wan': flow_5d_sum,
            'flow_5d_pos_days': flow_5d_pos_days,
            'capital_label': capital_label,
        },
        'stock_diagnosis': {
            'trend_stage': trend_stage,
            'trend_label': trend_label,
            'momentum_label': momentum_label,
            'capital_label': capital_label,
            'structure_summary': structure_summary,
            'vol_ratio': vol_ratio,
            'rsi14': round(rsi14, 1) if rsi14 is not None else None,
            'macd_state': macd_state,
            'support_detail': f"¥{support_ref} ({support_source})",
            'resistance_detail': f"¥{resistance_ref} ({resistance_source})",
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
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """构建完整持仓组合的回本路线图与利润最大化诊断报告。"""
    snapshot = build_portfolio_snapshot(db, user_id=user_id)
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
                money_flow_history=bundle.get('money_flow_history'),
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
        diag = item.get('stock_diagnosis') or {}
        diag_line = (
            f"  个股诊断={diag.get('trend_label', 'N/A')} | {diag.get('momentum_label', 'N/A')} | "
            f"{diag.get('capital_label', 'N/A')} | 支撑={diag.get('support_detail', lv.get('support'))}, 阻力={diag.get('resistance_detail', lv.get('resistance'))}\n"
        )
        if item.get('status') == 'loss':
            sim_text = ', '.join(
                f"+{s['add_lots']}手->成本{s['new_avg_cost']}(需涨+{s['new_required_gain_pct']}%, 仓位{s['new_position_pct']}%)"
                for s in (add.get('simulations') or [])
            ) or '无'
            lines.append(
                f"- [亏损] {item['name']}({item['code']}): 浮亏{item['pnl_pct']}%, 现价={item['current_price']}, 成本={item['avg_cost']}, "
                f"回本需涨=+{item['required_gain_pct']}%(差{item['breakeven_gap_yuan']}元), "
                f"结构={ch.get('structure_summary', 'N/A')}, 建议分类=【{item['action_badge']}】\n"
                + diag_line
                + f"  补仓安全门={'允许(最多'+str(add.get('max_add_lots'))+'手)' if add.get('allowed') else '禁止('+str(add.get('block_reason'))+')'}; 补仓模拟: {sim_text}\n"
                f"  做T方案(可卖{item['available_quantity']}股/T上限{t.get('max_t_lots')}手): {t.get('buy_zone_price')}买/{t.get('sell_zone_price')}卖 {t.get('suggested_t_lots')}手(净赚约{t.get('net_profit_per_cycle_yuan')}元, 预计{t.get('estimated_cycles_to_breakeven')}次回本)\n"
                f"  关键防守止损={lv.get('trailing_stop')}, 分时VWAP={lv.get('vwap')}, 结论: {item['headline_instruction']}"
            )
        else:
            lines.append(
                f"- [盈利] {item['name']}({item['code']}): 浮盈+{item['pnl_pct']}%(+{item.get('profit_yuan')}元), 现价={item['current_price']}, 成本={item['avg_cost']}, "
                f"结构={ch.get('structure_summary', 'N/A')}, 建议分类=【{item['action_badge']}】\n"
                + diag_line
                + f"  移动止盈保护线={lv.get('trailing_stop')}, 阶段目标价={lv.get('take_profit_target')}, "
                f"做T参考={t.get('buy_zone_price')}~{t.get('sell_zone_price')}({t.get('suggested_t_lots')}手), 结论: {item['headline_instruction']}"
            )
    return '\n'.join(lines)
