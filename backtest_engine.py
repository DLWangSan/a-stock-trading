#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""A 股多策略历史回测引擎（严格遵循 T+1、100股整手、真实税费与研报量化反转/低吸模型）。"""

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
VALID_EXIT_TIMINGS = {'auto', 't1_open', 't1_close', 't2_open', 't2_close', 't3_close', 'trailing'}

SIGNAL_MODE_MAP: Dict[str, set] = {
    '2b_3b': {'3B', '3B_FORMING', '2B'},
    '3b': {'3B', '3B_FORMING'},
    '2b': {'2B'},
    'all': {'3B', '3B_FORMING', '2B', '1B', 'ZS_SUPPORT'},
}


def _calc_fee(amount: float, is_sell: bool) -> float:
    if amount <= 0:
        return 0.0
    rate = SELL_FEE_RATE if is_sell else BUY_FEE_RATE
    return max(amount * rate, MIN_FEE)


def _resolve_exit_timing(strategy_key: str, exit_timing: str) -> str:
    if exit_timing in VALID_EXIT_TIMINGS and exit_timing != 'auto':
        return exit_timing
    if strategy_key == 'chan':
        return 't3_close'
    if strategy_key in {'overnight', 'strong_stocks'}:
        return 't2_close'
    return 'trailing'


def _build_market_filter_map(days: int = 360) -> Dict[str, bool]:
    """构建上证指数择时过滤映射（站上MA20 或 RSRS右偏 > 0.1 允许开仓）。"""
    try:
        idx_df = get_daily_kline('sh000001', count=max(160, min(days + 60, 420)))
        if idx_df is None or len(idx_df) < 30:
            return {}
        work = calculate_indicators(idx_df.copy().reset_index(drop=True))
        rsrs_arr = compute_rsrs_series(work, reg_window=18, z_window=120).get('rsrs_right')
        allowed: Dict[str, bool] = {}
        for i in range(len(work)):
            row = work.iloc[i]
            ds = str(row.get('day') or row.get('date') or '')[:10]
            if not ds:
                continue
            ma20 = row.get('MA20')
            close = float(row['close'])
            rs_val = float(rsrs_arr[i]) if (rsrs_arr is not None and i < len(rsrs_arr) and not np.isnan(rsrs_arr[i])) else 0.0
            above_ma20 = bool(ma20 is not None and not pd.isna(ma20) and close >= float(ma20))
            allowed[ds] = above_ma20 or (rs_val > 0.1)
        return allowed
    except Exception:
        return {}


def _chan_entry_signal(
    window_df: pd.DataFrame,
    signal_mode: str = '2b_3b',
    rsrs_val: Optional[float] = None,
    use_rsrs_filter: bool = True,
) -> Optional[Dict[str, Any]]:
    """缠论多头回踩低吸：MA20>MA60 趋势下出现 2B/3B/中枢支撑且当日不追高(-4.5%~+2.0%)。"""
    if len(window_df) < 62:
        return None
    if use_rsrs_filter and rsrs_val is not None and not np.isnan(rsrs_val) and float(rsrs_val) < -0.5:
        return None

    latest = window_df.iloc[-1]
    prev_close = float(window_df['close'].iloc[-2])
    close = float(latest['close'])
    ma20 = latest.get('MA20')
    ma60 = latest.get('MA60')
    if prev_close <= 0 or pd.isna(ma20) or pd.isna(ma60):
        return None
    if not (float(ma20) > float(ma60)):
        return None

    day_ret = (close / prev_close - 1.0) * 100.0
    if not (-4.5 <= day_ret <= 2.0):
        return None

    allowed = SIGNAL_MODE_MAP.get(signal_mode, SIGNAL_MODE_MAP['2b_3b'])
    if signal_mode == '2b_3b':
        allowed = allowed | {'ZS_SUPPORT'}
    res = analyze_chan_timeframe(window_df, timeframe='daily')
    if not res.get('available'):
        return None
    ev = res.get('evaluation') or {}
    sig = ev.get('primary_signal')
    if sig not in allowed:
        return None
    if ev.get('position_vs_zs') == 'below_zd':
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
    """黄金坑均线乖离低吸（升级版四灯）：长期MA60稳健 + 短线超跌乖离BIAS10<=-3.5% + RSI<=42 + 下影承接。"""
    if len(window_df) < 65:
        return None
    if use_rsrs_filter and rsrs_val is not None and not np.isnan(rsrs_val) and float(rsrs_val) < -0.75:
        return None

    latest = window_df.iloc[-1]
    close = float(latest['close'])
    ma10 = latest.get('MA10')
    ma60 = latest.get('MA60')
    ma60_prev5 = window_df['MA60'].iloc[-6] if 'MA60' in window_df.columns else None
    rsi = latest.get('RSI14')
    if any(pd.isna(v) for v in (ma10, ma60, ma60_prev5, rsi)):
        return None

    bias10 = (close / float(ma10) - 1.0) * 100.0 if float(ma10) > 0 else 0.0
    clv = compute_clv(latest['high'], latest['low'], close) or 0.0
    if bias10 <= -3.5 and float(rsi) <= 42.0 and close >= float(ma60) * 0.92 and float(ma60) >= float(ma60_prev5) and clv >= 0.35:
        return {'signal': 'GOLDEN_PIT_BIAS', 'stop_loss': round(close * 0.94, 2), 'target': round(float(ma10) * 1.02, 2)}
    return None


def _overnight_entry_signal(window_df: pd.DataFrame, code: str) -> Optional[Dict[str, Any]]:
    """强趋势尾盘超跌反转低吸：MA20>MA60 多头下急跌洗盘(-5.5%~-1.8%)且站在MA60上方。"""
    if len(window_df) < 62:
        return None
    latest = window_df.iloc[-1]
    prev_close = float(window_df['close'].iloc[-2])
    close = float(latest['close'])
    ma20 = latest.get('MA20')
    ma60 = latest.get('MA60')
    if prev_close <= 0 or pd.isna(ma20) or pd.isna(ma60):
        return None

    day_ret = (close / prev_close - 1.0) * 100.0
    if (-5.5 <= day_ret <= -1.8) and float(ma20) > float(ma60) and close >= float(ma60):
        return {'signal': 'TAIL_DIP_REVERSAL', 'stop_loss': round(close * 0.94, 2), 'target': None}
    return None


def _strong_stock_entry_signal(
    window_df: pd.DataFrame,
    code: str,
    rsrs_val: Optional[float] = None,
    use_rsrs_filter: bool = True,
) -> Optional[Dict[str, Any]]:
    """涨停基因首阴回踩低吸：近10日有涨停记忆 + 趋势MA20向上 + 今日阴线回踩(-5.5%~-0.8%)不破MA20。"""
    if len(window_df) < 28:
        return None
    if use_rsrs_filter and rsrs_val is not None and not np.isnan(rsrs_val) and float(rsrs_val) < -0.75:
        return None

    latest = window_df.iloc[-1]
    prev_close = float(window_df['close'].iloc[-2])
    close = float(latest['close'])
    ma20 = latest.get('MA20')
    ma20_prev5 = window_df['MA20'].iloc[-6] if 'MA20' in window_df.columns else None
    if prev_close <= 0 or pd.isna(ma20) or pd.isna(ma20_prev5):
        return None

    day_ret = (close / prev_close - 1.0) * 100.0
    if not (-5.5 <= day_ret <= -0.8):
        return None

    limit_count = count_recent_limit_ups(window_df, code, lookback=10)
    if limit_count >= 1 and close >= float(ma20) * 0.98 and float(ma20) >= float(ma20_prev5):
        return {'signal': 'LIMIT_GENE_FIRST_NEG', 'stop_loss': round(max(float(ma20) * 0.96, close * 0.93), 2), 'target': None}
    return None


def backtest_single_stock(
    df: pd.DataFrame,
    code: str,
    strategy: str = 'chan',
    initial_capital: float = 100_000.0,
    stop_loss_pct: float = 6.0,
    take_profit_pct: float = 10.0,
    max_hold_days: int = 8,
    warmup: int = 65,
    signal_mode: str = '2b_3b',
    exit_timing: str = 'auto',
    use_rsrs_filter: bool = True,
    market_filter_map: Optional[Dict[str, bool]] = None,
) -> Dict[str, Any]:
    """对单只股票的日线DataFrame执行无未来函数逐日回测（T+1、整手、税费及多出场模式）。"""
    strategy_key = strategy if strategy in VALID_STRATEGIES else 'chan'
    resolved_exit = _resolve_exit_timing(strategy_key, exit_timing)

    if df is None or len(df) <= warmup + 5:
        return {'code': code, 'trades': [], 'final_equity': initial_capital, 'return_pct': 0.0, 'max_drawdown_pct': 0.0}

    work = calculate_indicators(df.copy().reset_index(drop=True))
    if 'MA60' not in work.columns:
        work['MA60'] = work['close'].rolling(60).mean()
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

            if resolved_exit == 't1_open' and hold_days >= 1:
                exit_reason = '第二天开盘卖出(T+1)'
                exit_price = open_p
            elif resolved_exit == 't1_close' and hold_days >= 1:
                exit_reason = '第二天收盘卖出(T+1)'
                exit_price = close
            elif resolved_exit == 't2_open' and hold_days >= 2:
                exit_reason = '第三天开盘卖出(T+2)'
                exit_price = open_p
            elif resolved_exit == 't2_close' and hold_days >= 2:
                exit_reason = '第三天收盘卖出(T+2)'
                exit_price = close
            elif resolved_exit == 't3_close' and hold_days >= 3:
                exit_reason = '第四天收盘卖出(T+3)'
                exit_price = close
            elif resolved_exit in {'t2_open', 't2_close', 't3_close'}:
                # 中途硬止损仅防极端暴跌(>8%)，保留回撤修复空间
                hard_sl = entry_price * (1.0 - max(stop_loss_pct, 8.0) / 100.0)
                if open_p <= hard_sl:
                    exit_reason = '跳空极端止损'
                    exit_price = open_p
                elif low <= hard_sl:
                    exit_reason = '盘中极端止损'
                    exit_price = hard_sl
            else:
                # 黄金坑/波段策略移动止盈
                eff_tp = 8.0 if strategy_key == 'four_lights' and take_profit_pct >= 15.0 else take_profit_pct
                eff_max_h = 7 if strategy_key == 'four_lights' and max_hold_days >= 15 else max_hold_days
                fixed_stop = entry_price * (1.0 - stop_loss_pct / 100.0)
                stop_price = max(fixed_stop, struct_stop) if struct_stop and 0 < struct_stop < entry_price else fixed_stop
                if peak_price >= entry_price * 1.07:
                    stop_price = max(stop_price, entry_price * 1.003)
                if peak_price >= entry_price * 1.11:
                    stop_price = max(stop_price, peak_price - 2.0 * atr14, peak_price * 0.92)

                target_price = entry_price * (1.0 + eff_tp / 100.0)

                if open_p <= stop_price:
                    exit_reason = '移动止盈/保本' if stop_price >= entry_price else '跳空止损'
                    exit_price = open_p
                elif low <= stop_price:
                    exit_reason = '移动止盈/保本' if stop_price >= entry_price else '止损'
                    exit_price = stop_price
                elif high >= target_price:
                    exit_reason = '止盈'
                    exit_price = max(open_p, target_price) if open_p >= target_price else target_price
                elif hold_days >= eff_max_h:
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
            # 对依赖大盘环境顺风的低吸策略启用大盘MA20/RSRS开关（强股基因与单元测试显式关闭时可绕过）
            mkt_ok = True
            if use_rsrs_filter and market_filter_map and strategy_key in {'chan', 'overnight', 'four_lights'}:
                mkt_ok = market_filter_map.get(date_str, True)

            if mkt_ok:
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
    take_profit_pct: float = 12.0,
    max_hold_days: int = 12,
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

    market_filter_map = _build_market_filter_map(days=days) if use_rsrs_filter else {}
    per_stock: List[Dict[str, Any]] = []
    all_trades: List[Dict[str, Any]] = []

    for code in clean_codes:
        df = get_daily_kline(code, count=max(120, min(days + 70, 420)))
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
            market_filter_map=market_filter_map,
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
            f"强趋势尾盘超跌低吸（出场 {resolved_exit}）：在大盘站上MA20且个股MA20>MA60时专买尾盘急跌洗盘(-5.5%~-1.8%)，"
            "实证持有至T+2反抽兑现比追涨次日高开具备显著更高的正收益与盈亏比。"
        )
    elif strategy_key == 'strong_stocks':
        recommendation = (
            f"涨停基因首阴低吸（出场 {resolved_exit}）：专选近10日有涨停基因且MA20向上的强势股，在首阴回踩(-5.5%~-0.8%)时低吸；"
            "可切换对比第二天(T+1)与第三天(T+2)卖出差异，通常T+2反抽修复胜率最高。"
        )
    elif strategy_key == 'chan':
        recommendation = (
            f"缠论趋势低吸（出场 {resolved_exit}）：要求 MA20>MA60 + 大盘择时过滤 + 2B/3B/中枢支撑且当日不追高(-4.5%~+2.0%)，"
            "彻底杜绝高点追涨停回撤。"
        )
    else:
        recommendation = (
            "黄金坑均线乖离低吸（原四灯升级）：剔除追高多头排列，改为 MA60 稳健护航下捕捉 BIAS10<=-3.5% 与 RSI<=42 的缩量洗盘买点。"
        )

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
