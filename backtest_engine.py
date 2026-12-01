#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""A 股多策略历史回测引擎（严格遵循 T+1、100股整手、真实税费与研报量化因子）。"""

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from chan_engine import analyze_chan_timeframe
from data_fetchers import get_daily_kline
from quant_factors import compute_clv, compute_rsrs_series, count_recent_limit_ups
from technical_indicators import calculate_indicators


LOT_SIZE = 100
BUY_FEE_RATE = 0.00025
SELL_FEE_RATE = 0.00075  # 佣金万2.5 + 印花税万5
MIN_FEE = 5.0

VALID_STRATEGIES = {'chan', 'four_lights', 'overnight', 'strong_stocks'}
VALID_EXIT_TIMINGS = {'auto', 't1_open', 't1_close', 't2_open', 't2_close', 'trailing'}

SIGNAL_MODE_MAP: Dict[str, set] = {
    '2b_3b': {'3B', '3B_FORMING', '2B'},
    '3b': {'3B', '3B_FORMING'},
    '2b': {'2B'},
    'all': {'3B', '3B_FORMING', '2B', '1B'},
}


def _calc_fee(amount: float, is_sell: bool) -> float:
    if amount <= 0:
        return 0.0
    rate = SELL_FEE_RATE if is_sell else BUY_FEE_RATE
    return max(amount * rate, MIN_FEE)


def _resolve_exit_timing(strategy_key: str, exit_timing: str) -> str:
    if exit_timing in VALID_EXIT_TIMINGS and exit_timing != 'auto':
        return exit_timing
    if strategy_key == 'overnight':
        return 't1_open'
    if strategy_key == 'strong_stocks':
        return 't1_close'
    return 'trailing'


def _chan_entry_signal(
    window_df: pd.DataFrame,
    signal_mode: str = '2b_3b',
    rsrs_val: Optional[float] = None,
    use_rsrs_filter: bool = True,
) -> Optional[Dict[str, Any]]:
    if use_rsrs_filter and rsrs_val is not None and not np.isnan(rsrs_val) and float(rsrs_val) < -0.5:
        return None

    allowed = SIGNAL_MODE_MAP.get(signal_mode, SIGNAL_MODE_MAP['2b_3b'])
    res = analyze_chan_timeframe(window_df, timeframe='daily')
    if not res.get('available'):
        return None
    ev = res.get('evaluation') or {}
    sig = ev.get('primary_signal')
    if sig not in allowed:
        return None

    # 量比过滤：当日成交量 >= 20日均量的 65%
    if len(window_df) >= 21:
        avg_vol = float(window_df['volume'].iloc[-21:-1].mean())
        cur_vol = float(window_df['volume'].iloc[-1])
        if avg_vol > 0 and cur_vol < avg_vol * 0.65:
            return None

    pos_vs_zs = ev.get('position_vs_zs', '')
    if sig in {'2B', '3B', '3B_FORMING'} and pos_vs_zs == 'below_zd':
        return None

    rr = ev.get('risk_reward_ratio')
    if rr is not None and float(rr) < 0.9:
        return None

    return {
        'signal': sig,
        'stop_loss': ev.get('stop_loss_ref'),
        'target': ev.get('target_ref'),
    }


def _four_lights_entry_signal(
    window_df: pd.DataFrame,
    rsrs_val: Optional[float] = None,
    use_rsrs_filter: bool = True,
) -> Optional[Dict[str, Any]]:
    if len(window_df) < 25:
        return None
    if use_rsrs_filter and rsrs_val is not None and not np.isnan(rsrs_val) and float(rsrs_val) < -0.5:
        return None

    latest = window_df.iloc[-1]
    close = float(latest['close'])
    ma5 = latest.get('MA5')
    ma10 = latest.get('MA10')
    ma20 = latest.get('MA20')
    dif = latest.get('MACD_DIF')
    dea = latest.get('MACD_DEA')
    rsi = latest.get('RSI14')
    if any(pd.isna(v) for v in (ma5, ma10, ma20, dif, dea, rsi)):
        return None
    prev5 = float(window_df['close'].iloc[-6])
    ret_5d = (close / prev5 - 1.0) * 100.0 if prev5 > 0 else 0.0
    avg_vol = float(window_df['volume'].iloc[-21:-1].mean()) if len(window_df) >= 21 else float(window_df['volume'].mean())
    vol_ratio = float(latest['volume']) / avg_vol if avg_vol > 0 else 0.0

    trend_ok = close > float(ma5) > float(ma10) > float(ma20) and float(dif) >= float(dea)
    momentum_ok = 50.0 <= float(rsi) <= 75.0 and 0.0 < ret_5d <= 18.0
    vol_ok = 1.1 <= vol_ratio <= 3.5
    if trend_ok and momentum_ok and vol_ok:
        return {'signal': 'FOUR_LIGHTS', 'stop_loss': round(float(ma20), 2), 'target': None}
    return None


def _overnight_entry_signal(window_df: pd.DataFrame, code: str) -> Optional[Dict[str, Any]]:
    """尾盘隔夜信号：结合涨跌幅带、MA5支撑不透支、尾盘CLV强承接与近7日涨停基因。"""
    if len(window_df) < 22:
        return None
    latest = window_df.iloc[-1]
    prev_close = float(window_df['close'].iloc[-2])
    close = float(latest['close'])
    high = float(latest['high'])
    low = float(latest['low'])
    ma5 = latest.get('MA5')
    if prev_close <= 0 or pd.isna(ma5):
        return None

    day_ret = (close / prev_close - 1.0) * 100.0
    avg_vol = float(window_df['volume'].iloc[-21:-1].mean())
    vol_ratio = float(latest['volume']) / avg_vol if avg_vol > 0 else 0.0
    clv = compute_clv(high, low, close) or 0.5
    limit_count = count_recent_limit_ups(window_df, code, lookback=7)

    gain_ok = 1.2 <= day_ret <= 6.8
    ma5_ok = float(ma5) <= close <= float(ma5) * 1.08
    tail_ok = clv >= 0.58
    vol_ok = 1.05 <= vol_ratio <= 4.5
    gene_ok = limit_count >= 1 or (vol_ratio >= 1.35 and day_ret >= 2.2)

    if gain_ok and ma5_ok and tail_ok and vol_ok and gene_ok:
        sig = 'OVERNIGHT_GENE' if limit_count >= 1 else 'OVERNIGHT_MOMENTUM'
        return {'signal': sig, 'stop_loss': round(close * 0.96, 2), 'target': None}
    return None


def _strong_stock_entry_signal(
    window_df: pd.DataFrame,
    code: str,
    rsrs_val: Optional[float] = None,
    use_rsrs_filter: bool = True,
) -> Optional[Dict[str, Any]]:
    """强势股接力/首阴反包信号：近5日涨停基因 + 均线承接 + 温和放量未极度超买。"""
    if len(window_df) < 22:
        return None
    if use_rsrs_filter and rsrs_val is not None and not np.isnan(rsrs_val) and float(rsrs_val) < -0.65:
        return None

    latest = window_df.iloc[-1]
    prev_close = float(window_df['close'].iloc[-2])
    close = float(latest['close'])
    ma10 = latest.get('MA10')
    rsi = latest.get('RSI14')
    if prev_close <= 0 or pd.isna(ma10):
        return None

    day_ret = (close / prev_close - 1.0) * 100.0
    limit_count = count_recent_limit_ups(window_df, code, lookback=5)
    if limit_count < 1:
        return None

    avg_vol = float(window_df['volume'].iloc[-21:-1].mean())
    vol_ratio = float(latest['volume']) / avg_vol if avg_vol > 0 else 0.0
    rsi_ok = pd.isna(rsi) or float(rsi) <= 83.0

    # 区分首阴/分歧低吸 (-4.0%~1.0%) 与强势顺势接力 (1.0%~6.5%)
    if -4.0 <= day_ret <= 6.5 and close >= float(ma10) * 0.99 and vol_ratio >= 0.95 and rsi_ok:
        sig = 'STRONG_FIRST_NEG' if day_ret < 0.8 else 'STRONG_RELAY'
        return {'signal': sig, 'stop_loss': round(max(float(ma10) * 0.98, close * 0.94), 2), 'target': None}
    return None


def backtest_single_stock(
    df: pd.DataFrame,
    code: str,
    strategy: str = 'chan',
    initial_capital: float = 100_000.0,
    stop_loss_pct: float = 6.0,
    take_profit_pct: float = 18.0,
    max_hold_days: int = 20,
    warmup: int = 50,
    signal_mode: str = '2b_3b',
    exit_timing: str = 'auto',
    use_rsrs_filter: bool = True,
) -> Dict[str, Any]:
    """对单只股票的日线DataFrame执行无未来函数逐日回测（T+1、整手、税费及多出场模式）。"""
    strategy_key = strategy if strategy in VALID_STRATEGIES else 'chan'
    resolved_exit = _resolve_exit_timing(strategy_key, exit_timing)

    if df is None or len(df) <= warmup + 5:
        return {'code': code, 'trades': [], 'final_equity': initial_capital, 'return_pct': 0.0, 'max_drawdown_pct': 0.0}

    work = calculate_indicators(df.copy().reset_index(drop=True))
    rsrs_info = compute_rsrs_series(work, reg_window=18, z_window=120)
    rsrs_arr = rsrs_info.get('rsrs_right')

    cash = float(initial_capital)
    shares = 0
    entry_price = 0.0
    peak_price = 0.0
    entry_idx = -1
    entry_date = ''
    entry_signal = ''
    struct_stop = None
    next_open_premium_pct: Optional[float] = None
    trades: List[Dict[str, Any]] = []
    equity_curve: List[float] = []

    for i in range(warmup, len(work)):
        row = work.iloc[i]
        close = float(row['close'])
        open_p = float(row['open']) if 'open' in work.columns and not pd.isna(row.get('open')) else close
        high = float(row['high'])
        low = float(row['low'])
        atr14 = float(row['ATR14']) if 'ATR14' in work.columns and not pd.isna(row.get('ATR14')) else close * 0.025
        date_str = str(row.get('day') or row.get('date') or i)[:10]

        # T+1：持仓至少持有到次日（i > entry_idx）方可卖出
        if shares > 0 and i > entry_idx:
            hold_days = i - entry_idx
            if hold_days == 1 and entry_price > 0:
                next_open_premium_pct = round((open_p / entry_price - 1.0) * 100.0, 2)

            peak_price = max(peak_price, high)
            exit_reason = None
            exit_price = close

            # 1) 固定次日开盘/收盘或第三天开盘/收盘出场模式（隔夜/强势短线专用）
            if resolved_exit == 't1_open' and hold_days >= 1:
                exit_reason = '次日开盘卖出(T+1)'
                exit_price = open_p
            elif resolved_exit == 't1_close' and hold_days >= 1:
                fixed_stop = entry_price * (1.0 - stop_loss_pct / 100.0)
                if open_p <= fixed_stop:
                    exit_reason = '次日低开止损'
                    exit_price = open_p
                elif low <= fixed_stop:
                    exit_reason = '次日盘中止损'
                    exit_price = fixed_stop
                else:
                    exit_reason = '次日收盘卖出(T+1)'
                    exit_price = close
            elif resolved_exit == 't2_open' and hold_days >= 2:
                exit_reason = '第三天开盘卖出(T+2)'
                exit_price = open_p
            elif resolved_exit == 't2_close' and hold_days >= 2:
                fixed_stop = entry_price * (1.0 - stop_loss_pct / 100.0)
                if low <= fixed_stop:
                    exit_reason = '止损平仓'
                    exit_price = min(open_p, fixed_stop) if open_p <= fixed_stop else fixed_stop
                else:
                    exit_reason = '第三天收盘卖出(T+2)'
                    exit_price = close
            elif resolved_exit in {'t2_open', 't2_close'} and hold_days == 1:
                # 持有到T+2途中仅触发硬止损保护
                fixed_stop = entry_price * (1.0 - stop_loss_pct / 100.0)
                if open_p <= fixed_stop:
                    exit_reason = '次日跳空止损'
                    exit_price = open_p
                elif low <= fixed_stop:
                    exit_reason = '次日硬止损'
                    exit_price = fixed_stop
            else:
                # 2) 波段移动止盈（修复+6%即回撤保本导致盈亏比低的问题：+10%才保本，+12%启动ATR追踪）
                fixed_stop = entry_price * (1.0 - stop_loss_pct / 100.0)
                stop_price = max(fixed_stop, struct_stop) if struct_stop and 0 < struct_stop < entry_price else fixed_stop
                if peak_price >= entry_price * 1.10 or (hold_days >= 5 and peak_price >= entry_price * 1.08):
                    stop_price = max(stop_price, entry_price * 1.005)
                ma10 = row.get('MA10')
                if peak_price >= entry_price * 1.12:
                    if ma10 is not None and not pd.isna(ma10) and float(ma10) > entry_price:
                        stop_price = max(stop_price, float(ma10) * 0.99)
                    stop_price = max(stop_price, peak_price - 2.2 * atr14, peak_price * 0.91)

                target_price = entry_price * (1.0 + take_profit_pct / 100.0)

                if open_p <= stop_price:
                    exit_reason = '移动止盈/保本' if stop_price >= entry_price else '跳空止损'
                    exit_price = open_p
                elif low <= stop_price:
                    exit_reason = '移动止盈/保本' if stop_price >= entry_price else '止损'
                    exit_price = stop_price
                elif high >= target_price:
                    exit_reason = '止盈'
                    exit_price = max(open_p, target_price) if open_p >= target_price else target_price
                elif strategy_key == 'chan' and hold_days >= 3:
                    chan_cur = analyze_chan_timeframe(work.iloc[:i + 1], timeframe='daily')
                    ev_cur = chan_cur.get('evaluation') or {}
                    if ev_cur.get('primary_signal') in {'1S', '3S'} and (close / entry_price - 1.0) >= 0.03:
                        exit_reason = f"缠论{ev_cur.get('primary_signal')}兑现"
                        exit_price = close
                if not exit_reason and hold_days >= max_hold_days:
                    exit_reason = '到期平仓'
                    exit_price = close

            if exit_reason:
                gross = exit_price * shares
                fee = _calc_fee(gross, is_sell=True)
                net = gross - fee
                cost = entry_price * shares + _calc_fee(entry_price * shares, is_sell=False)
                pnl_pct = (net / cost - 1.0) * 100.0 if cost > 0 else 0.0
                cash += net
                trades.append({
                    'code': code,
                    'signal': entry_signal,
                    'entry_date': entry_date,
                    'entry_price': round(entry_price, 2),
                    'exit_date': date_str,
                    'exit_price': round(exit_price, 2),
                    'hold_days': hold_days,
                    'shares': shares,
                    'return_pct': round(pnl_pct, 2),
                    'next_open_premium_pct': next_open_premium_pct,
                    'reason': exit_reason,
                })
                shares = 0
                struct_stop = None
                peak_price = 0.0
                next_open_premium_pct = None

        # 空仓且当日非最后一根Bar时，以今日收盘切片决策入场
        if shares == 0 and i < len(work) - 1:
            window = work.iloc[:i + 1]
            rsrs_val = float(rsrs_arr[i]) if (rsrs_arr is not None and i < len(rsrs_arr) and not np.isnan(rsrs_arr[i])) else None
            if strategy_key == 'chan':
                sig_info = _chan_entry_signal(
                    window, signal_mode=signal_mode, rsrs_val=rsrs_val, use_rsrs_filter=use_rsrs_filter
                )
            elif strategy_key == 'four_lights':
                sig_info = _four_lights_entry_signal(
                    window, rsrs_val=rsrs_val, use_rsrs_filter=use_rsrs_filter
                )
            elif strategy_key == 'overnight':
                sig_info = _overnight_entry_signal(window, code)
            else:
                sig_info = _strong_stock_entry_signal(
                    window, code, rsrs_val=rsrs_val, use_rsrs_filter=use_rsrs_filter
                )

            if sig_info:
                max_shares = int((cash * 0.995) // (close * LOT_SIZE)) * LOT_SIZE
                if max_shares >= LOT_SIZE:
                    gross = close * max_shares
                    fee = _calc_fee(gross, is_sell=False)
                    if cash >= gross + fee:
                        cash -= (gross + fee)
                        shares = max_shares
                        entry_price = close
                        peak_price = high
                        entry_idx = i
                        entry_date = date_str
                        entry_signal = sig_info['signal']
                        struct_stop = sig_info.get('stop_loss')
                        next_open_premium_pct = None

        equity_curve.append(cash + shares * close)

    final_equity = cash + shares * float(work['close'].iloc[-1])
    max_dd = 0.0
    if equity_curve:
        arr = np.array(equity_curve, dtype=float)
        peaks = np.maximum.accumulate(arr)
        dds = (arr - peaks) / peaks * 100.0
        max_dd = round(float(np.min(dds)), 2)

    return {
        'code': code,
        'trades': trades,
        'final_equity': round(final_equity, 2),
        'return_pct': round((final_equity / initial_capital - 1.0) * 100.0, 2),
        'max_drawdown_pct': abs(max_dd),
    }


def _summarize_trades(trade_list: List[Dict[str, Any]]) -> Dict[str, Any]:
    total = len(trade_list)
    if not total:
        return {'count': 0, 'win_rate_pct': 0.0, 'avg_return_pct': 0.0, 'profit_factor': 0.0, 'avg_next_open_pct': 0.0}
    wins = [t for t in trade_list if t['return_pct'] > 0]
    losses = [t for t in trade_list if t['return_pct'] <= 0]
    win_rate = round(len(wins) / total * 100.0, 1)
    avg_ret = round(sum(t['return_pct'] for t in trade_list) / total, 2)
    avg_win = sum(t['return_pct'] for t in wins) / len(wins) if wins else 0.0
    avg_loss = abs(sum(t['return_pct'] for t in losses) / len(losses)) if losses else 0.0
    pf = round(avg_win / avg_loss, 2) if avg_loss > 0 else (round(avg_win, 2) if avg_win > 0 else 0.0)
    open_prems = [t['next_open_premium_pct'] for t in trade_list if t.get('next_open_premium_pct') is not None]
    avg_open = round(sum(open_prems) / len(open_prems), 2) if open_prems else 0.0
    return {
        'count': total,
        'win_rate_pct': win_rate,
        'avg_return_pct': avg_ret,
        'profit_factor': pf,
        'avg_next_open_pct': avg_open,
    }


def run_strategy_backtest(
    codes: List[str],
    strategy: str = 'chan',
    days: int = 180,
    stop_loss_pct: float = 6.0,
    take_profit_pct: float = 18.0,
    max_hold_days: int = 20,
    signal_mode: str = '2b_3b',
    exit_timing: str = 'auto',
    use_rsrs_filter: bool = True,
) -> Dict[str, Any]:
    """对一组股票执行历史回测并汇总胜率、次日开盘溢价、盈亏比、信号拆解与最大回撤。"""
    strategy_key = strategy if strategy in VALID_STRATEGIES else 'chan'
    resolved_mode = signal_mode if signal_mode in SIGNAL_MODE_MAP else '2b_3b'
    resolved_exit = _resolve_exit_timing(strategy_key, exit_timing)
    clean_codes = [str(c).strip() for c in codes if str(c).strip().isdigit() and len(str(c).strip()) == 6][:10]
    if not clean_codes:
        raise ValueError('请提供至少1只6位A股代码用于回测')

    per_stock: List[Dict[str, Any]] = []
    all_trades: List[Dict[str, Any]] = []

    for code in clean_codes:
        df = get_daily_kline(code, count=max(100, min(days, 360)))
        res = backtest_single_stock(
            df,
            code=code,
            strategy=strategy_key,
            stop_loss_pct=stop_loss_pct,
            take_profit_pct=take_profit_pct,
            max_hold_days=max_hold_days,
            signal_mode=resolved_mode,
            exit_timing=resolved_exit,
            use_rsrs_filter=use_rsrs_filter,
        )
        per_stock.append({
            'code': code,
            'trade_count': len(res['trades']),
            'return_pct': res['return_pct'],
            'max_drawdown_pct': res.get('max_drawdown_pct', 0.0),
        })
        all_trades.extend(res['trades'])

    total_stats = _summarize_trades(all_trades)
    basket_return = round(sum(s['return_pct'] for s in per_stock) / len(per_stock), 2) if per_stock else 0.0
    max_dd = max((s['max_drawdown_pct'] for s in per_stock), default=0.0)

    signal_breakdown: Dict[str, Any] = {}
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for trade in all_trades:
        grouped.setdefault(trade.get('signal') or 'UNKNOWN', []).append(trade)
    for sig_key, sig_trades in grouped.items():
        signal_breakdown[sig_key] = _summarize_trades(sig_trades)

    if strategy_key == 'overnight':
        recommendation = (
            f"尾盘隔夜策略（按 {resolved_exit} 出场）：次日平均开盘溢价 {total_stats['avg_next_open_pct']:+.2f}%，"
            "实盘重在14:40后确认尾盘承接（CLV≥0.58）与不追透支股，次日开盘高开乏力即兑现以防日内回落。"
        )
    elif strategy_key == 'strong_stocks':
        recommendation = (
            f"强势股接力/首阴回测（出场方式 {resolved_exit}）：次日开盘溢价 {total_stats['avg_next_open_pct']:+.2f}%；"
            "可对比第二天(T+1)与第三天(T+2)卖出差异，大盘高标晋级受阻或炸板率高时应缩容至T+1早盘兑现。"
        )
    elif strategy_key == 'chan':
        s_3b = signal_breakdown.get('3B') or {'count': 0, 'win_rate_pct': 0.0, 'avg_return_pct': 0.0}
        s_2b = signal_breakdown.get('2B') or {'count': 0, 'win_rate_pct': 0.0, 'avg_return_pct': 0.0}
        if s_3b['count'] > 0 and s_2b['count'] > 0:
            if s_3b['avg_return_pct'] > s_2b['avg_return_pct']:
                recommendation = (
                    f"本组标的中 3B 均益({s_3b['avg_return_pct']:+.2f}%) 优于 2B({s_2b['avg_return_pct']:+.2f}%)；"
                    "顺势阶段优先三买，叠加 RSRS 右偏过滤可显著降低弱势假突破。"
                )
            else:
                recommendation = (
                    f"本组标的中 2B 胜率({s_2b['win_rate_pct']}%) / 均益({s_2b['avg_return_pct']:+.2f}%) 更稳健；"
                    "适合低吸二买并保留移动止盈空间。"
                )
        else:
            recommendation = "已启用 RSRS 阻力支撑择时与 +10% 移动止盈（避免过早保本洗出），推荐仅跑 2B+3B 避免 1B 接飞刀。"
    else:
        recommendation = "四灯共振结合 RSRS 右偏择时过滤，适合趋势多头放量突破波段。"

    return {
        'strategy': strategy_key,
        'days': days,
        'params': {
            'stop_loss_pct': stop_loss_pct,
            'take_profit_pct': take_profit_pct,
            'max_hold_days': max_hold_days,
            'signal_mode': resolved_mode if strategy_key == 'chan' else 'all',
            'exit_timing': resolved_exit,
            'use_rsrs_filter': bool(use_rsrs_filter),
            't_plus_1': True,
            'lot_size': LOT_SIZE,
        },
        'summary': {
            'stock_count': len(per_stock),
            'total_trades': total_stats['count'],
            'win_rate_pct': total_stats['win_rate_pct'],
            'avg_trade_return_pct': total_stats['avg_return_pct'],
            'profit_factor': total_stats['profit_factor'],
            'avg_next_open_pct': total_stats['avg_next_open_pct'],
            'avg_portfolio_return_pct': basket_return,
            'worst_stock_drawdown_pct': max_dd,
        },
        'signal_breakdown': signal_breakdown,
        'recommendation': recommendation,
        'per_stock': per_stock,
        'recent_trades': all_trades[-20:][::-1],
    }
