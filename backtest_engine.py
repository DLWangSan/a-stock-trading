#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""轻量级 A 股策略历史回测引擎（严格遵循 T+1、100股整手及交易税费规则）。"""

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from chan_engine import analyze_chan_timeframe
from data_fetchers import get_daily_kline
from technical_indicators import calculate_indicators


LOT_SIZE = 100
BUY_FEE_RATE = 0.00025
SELL_FEE_RATE = 0.00075  # 佣金万2.5 + 印花税万5
MIN_FEE = 5.0


def _calc_fee(amount: float, is_sell: bool) -> float:
    if amount <= 0:
        return 0.0
    rate = SELL_FEE_RATE if is_sell else BUY_FEE_RATE
    return max(amount * rate, MIN_FEE)


def _chan_entry_signal(window_df: pd.DataFrame) -> Optional[Dict[str, Any]]:
    res = analyze_chan_timeframe(window_df, timeframe='daily')
    if not res.get('available'):
        return None
    ev = res.get('evaluation') or {}
    sig = ev.get('primary_signal')
    if sig not in {'3B', '3B_FORMING', '2B', '1B'}:
        return None
    return {
        'signal': sig,
        'stop_loss': ev.get('stop_loss_ref'),
        'target': ev.get('target_ref'),
    }


def _four_lights_entry_signal(window_df: pd.DataFrame) -> Optional[Dict[str, Any]]:
    if len(window_df) < 25:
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


def backtest_single_stock(
    df: pd.DataFrame,
    code: str,
    strategy: str = 'chan',
    initial_capital: float = 100_000.0,
    stop_loss_pct: float = 6.0,
    take_profit_pct: float = 12.0,
    max_hold_days: int = 8,
    warmup: int = 50,
) -> Dict[str, Any]:
    """对单只股票的日线DataFrame执行无未来函数逐日回测（T+1约束）。"""
    if df is None or len(df) <= warmup + 5:
        return {'code': code, 'trades': [], 'final_equity': initial_capital, 'return_pct': 0.0}

    work = calculate_indicators(df.copy().reset_index(drop=True))
    cash = float(initial_capital)
    shares = 0
    entry_price = 0.0
    entry_idx = -1
    entry_date = ''
    entry_signal = ''
    struct_stop = None
    trades: List[Dict[str, Any]] = []
    equity_curve: List[float] = []

    for i in range(warmup, len(work)):
        row = work.iloc[i]
        close = float(row['close'])
        high = float(row['high'])
        low = float(row['low'])
        date_str = str(row.get('day') or row.get('date') or i)[:10]

        # T+1：持仓至少持有到次日（i > entry_idx）方可卖出
        if shares > 0 and i > entry_idx:
            hold_days = i - entry_idx
            fixed_stop = entry_price * (1.0 - stop_loss_pct / 100.0)
            stop_price = max(fixed_stop, struct_stop) if struct_stop and struct_stop < entry_price else fixed_stop
            target_price = entry_price * (1.0 + take_profit_pct / 100.0)

            exit_reason = None
            exit_price = close
            if low <= stop_price:
                exit_reason = '止损'
                exit_price = min(close, stop_price)
            elif high >= target_price:
                exit_reason = '止盈'
                exit_price = max(close, target_price)
            elif hold_days >= max_hold_days:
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
                    'reason': exit_reason,
                })
                shares = 0
                struct_stop = None

        # 空仓且当日无仓位时，用截止昨日/今日收盘切片判断入场（以收盘价模拟尾盘执行）
        if shares == 0 and i < len(work) - 1:
            window = work.iloc[:i + 1]
            sig_info = (
                _chan_entry_signal(window)
                if strategy == 'chan'
                else _four_lights_entry_signal(window)
            )
            if sig_info:
                # 预留买入手续费，按100股整手买入
                max_shares = int((cash * 0.995) // (close * LOT_SIZE)) * LOT_SIZE
                if max_shares >= LOT_SIZE:
                    gross = close * max_shares
                    fee = _calc_fee(gross, is_sell=False)
                    if cash >= gross + fee:
                        cash -= (gross + fee)
                        shares = max_shares
                        entry_price = close
                        entry_idx = i
                        entry_date = date_str
                        entry_signal = sig_info['signal']
                        struct_stop = sig_info.get('stop_loss')

        equity_curve.append(cash + shares * close)

    # 期末按最后收盘估值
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


def run_strategy_backtest(
    codes: List[str],
    strategy: str = 'chan',
    days: int = 180,
    stop_loss_pct: float = 6.0,
    take_profit_pct: float = 12.0,
    max_hold_days: int = 8,
) -> Dict[str, Any]:
    """对一组股票执行历史回测并汇总胜率、平均收益、盈亏比与最大回撤。"""
    strategy_key = 'chan' if strategy == 'chan' else 'four_lights'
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
        )
        per_stock.append({
            'code': code,
            'trade_count': len(res['trades']),
            'return_pct': res['return_pct'],
            'max_drawdown_pct': res.get('max_drawdown_pct', 0.0),
        })
        all_trades.extend(res['trades'])

    total_trades = len(all_trades)
    wins = [t for t in all_trades if t['return_pct'] > 0]
    losses = [t for t in all_trades if t['return_pct'] <= 0]
    win_rate = round(len(wins) / total_trades * 100.0, 1) if total_trades else 0.0
    avg_return = round(sum(t['return_pct'] for t in all_trades) / total_trades, 2) if total_trades else 0.0
    avg_win = sum(t['return_pct'] for t in wins) / len(wins) if wins else 0.0
    avg_loss = abs(sum(t['return_pct'] for t in losses) / len(losses)) if losses else 0.0
    profit_factor = round(avg_win / avg_loss, 2) if avg_loss > 0 else (round(avg_win, 2) if avg_win > 0 else 0.0)
    basket_return = round(sum(s['return_pct'] for s in per_stock) / len(per_stock), 2) if per_stock else 0.0
    max_dd = max((s['max_drawdown_pct'] for s in per_stock), default=0.0)

    return {
        'strategy': strategy_key,
        'days': days,
        'params': {
            'stop_loss_pct': stop_loss_pct,
            'take_profit_pct': take_profit_pct,
            'max_hold_days': max_hold_days,
            't_plus_1': True,
            'lot_size': LOT_SIZE,
        },
        'summary': {
            'stock_count': len(clean_codes),
            'total_trades': total_trades,
            'win_rate_pct': win_rate,
            'avg_trade_return_pct': avg_return,
            'profit_factor': profit_factor,
            'avg_portfolio_return_pct': basket_return,
            'worst_stock_drawdown_pct': round(max_dd, 2),
        },
        'per_stock': per_stock,
        'recent_trades': sorted(all_trades, key=lambda x: x['exit_date'], reverse=True)[:20],
    }
