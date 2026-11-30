#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""缠论核心几何与动力学算子引擎。

实现：
1. K线包含关系处理（严格按趋势方向合并）
2. 顶底分型识别
3. 严格笔划分（顶底交替、独立K线间距约束、极值延伸）
4. 中枢识别（三笔重叠区间 ZD/ZG 与波动极值 DD/GG）
5. MACD面积背驰与一买/二买/三买/一卖/二卖/三卖结构判定
6. 多周期（日线 + 30分钟 + 5分钟）区间套共振评估
"""

from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from technical_indicators import calculate_macd


def _time_label(row: pd.Series, fallback_idx: int) -> str:
    for col in ('day', 'datetime', 'date'):
        val = row.get(col)
        if val is not None and pd.notna(val):
            if isinstance(val, pd.Timestamp):
                return val.strftime('%Y-%m-%d %H:%M:%S') if (val.hour or val.minute) else val.strftime('%Y-%m-%d')
            return str(val)
    return str(fallback_idx)


def _prepare_kline_df(df: Optional[pd.DataFrame]) -> Optional[pd.DataFrame]:
    if df is None or len(df) < 10:
        return None
    work = df.copy().reset_index(drop=True)
    for col in ('open', 'high', 'low', 'close'):
        if col not in work.columns:
            return None
        work[col] = pd.to_numeric(work[col], errors='coerce')
    if 'volume' in work.columns:
        work['volume'] = pd.to_numeric(work['volume'], errors='coerce').fillna(0.0)
    else:
        work['volume'] = 0.0
    work = work.dropna(subset=['open', 'high', 'low', 'close']).reset_index(drop=True)
    if len(work) < 10:
        return None
    if 'MACD_DIF' not in work.columns or 'MACD' not in work.columns:
        work = calculate_macd(work)
    return work


def merge_klines(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """按缠论包含关系处理相邻K线，返回无包含的标准K线序列。"""
    merged: List[Dict[str, Any]] = []
    for idx, row in df.iterrows():
        high = float(row['high'])
        low = float(row['low'])
        close = float(row['close'])
        vol = float(row.get('volume') or 0.0)
        t_label = _time_label(row, idx)

        if not merged:
            merged.append({
                'merged_idx': 0,
                'raw_start_idx': idx,
                'raw_end_idx': idx,
                'extreme_raw_idx': idx,
                'time': t_label,
                'high': high,
                'low': low,
                'close': close,
                'volume': vol,
            })
            continue

        prev = merged[-1]
        is_included = (prev['high'] >= high and prev['low'] <= low) or (
            high >= prev['high'] and low <= prev['low']
        )
        if not is_included:
            merged.append({
                'merged_idx': len(merged),
                'raw_start_idx': idx,
                'raw_end_idx': idx,
                'extreme_raw_idx': idx,
                'time': t_label,
                'high': high,
                'low': low,
                'close': close,
                'volume': vol,
            })
            continue

        # 确定包含方向：对比前两根非包含K线
        upward = True
        if len(merged) >= 2:
            prev2 = merged[-2]
            upward = prev['high'] >= prev2['high']
        else:
            upward = high >= prev['high']

        if upward:
            new_high = max(prev['high'], high)
            new_low = max(prev['low'], low)
            extreme_idx = idx if high >= prev['high'] else prev['extreme_raw_idx']
            extreme_time = t_label if high >= prev['high'] else prev['time']
        else:
            new_high = min(prev['high'], high)
            new_low = min(prev['low'], low)
            extreme_idx = idx if low <= prev['low'] else prev['extreme_raw_idx']
            extreme_time = t_label if low <= prev['low'] else prev['time']

        prev['high'] = new_high
        prev['low'] = new_low
        prev['close'] = close
        prev['raw_end_idx'] = idx
        prev['extreme_raw_idx'] = extreme_idx
        prev['time'] = extreme_time
        prev['volume'] += vol

    return merged


def detect_fractals(merged: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """识别无包含K线序列中的顶分型和底分型。"""
    fractals: List[Dict[str, Any]] = []
    if len(merged) < 3:
        return fractals
    for i in range(1, len(merged) - 1):
        left, mid, right = merged[i - 1], merged[i], merged[i + 1]
        if mid['high'] > left['high'] and mid['high'] > right['high'] and mid['low'] > left['low'] and mid['low'] > right['low']:
            fractals.append({
                'type': 'top',
                'merged_idx': i,
                'raw_idx': mid['extreme_raw_idx'],
                'time': mid['time'],
                'price': mid['high'],
                'high': mid['high'],
                'low': mid['low'],
            })
        elif mid['low'] < left['low'] and mid['low'] < right['low'] and mid['high'] < left['high'] and mid['high'] < right['high']:
            fractals.append({
                'type': 'bottom',
                'merged_idx': i,
                'raw_idx': mid['extreme_raw_idx'],
                'time': mid['time'],
                'price': mid['low'],
                'high': mid['high'],
                'low': mid['low'],
            })
    return fractals


def build_bi(
    df: pd.DataFrame,
    merged: List[Dict[str, Any]],
    fractals: List[Dict[str, Any]],
    min_merged_span: int = 4,
) -> List[Dict[str, Any]]:
    """基于顶底分型构建严格交替的缠论笔列表。"""
    if len(fractals) < 2:
        return []

    pivots: List[Dict[str, Any]] = [fractals[0]]
    for frac in fractals[1:]:
        last = pivots[-1]
        if frac['type'] == last['type']:
            # 同向分型出现更极端点，刷新当前端点
            if frac['type'] == 'top' and frac['price'] >= last['price']:
                pivots[-1] = frac
            elif frac['type'] == 'bottom' and frac['price'] <= last['price']:
                pivots[-1] = frac
            continue

        # 异向分型：检查独立K线跨度与价格高低合法性
        if frac['merged_idx'] - last['merged_idx'] < min_merged_span:
            continue
        if last['type'] == 'bottom' and frac['type'] == 'top':
            if frac['price'] <= last['price']:
                continue
            seg_high = max(m['high'] for m in merged[last['merged_idx']:frac['merged_idx'] + 1])
            if frac['price'] < seg_high:
                continue
        elif last['type'] == 'top' and frac['type'] == 'bottom':
            if frac['price'] >= last['price']:
                continue
            seg_low = min(m['low'] for m in merged[last['merged_idx']:frac['merged_idx'] + 1])
            if frac['price'] > seg_low:
                continue

        pivots.append(frac)

    if len(pivots) < 2:
        return []

    bis: List[Dict[str, Any]] = []
    if 'MACD' not in df.columns:
        df = calculate_macd(df)
    macd_hist = pd.to_numeric(df['MACD'], errors='coerce').fillna(0.0).to_numpy()
    volumes = pd.to_numeric(df['volume'], errors='coerce').fillna(0.0).to_numpy() if 'volume' in df.columns else np.zeros(len(df))

    for idx in range(len(pivots) - 1):
        p1, p2 = pivots[idx], pivots[idx + 1]
        direction = 'up' if p1['type'] == 'bottom' else 'down'
        s_idx = min(p1['raw_idx'], p2['raw_idx'])
        e_idx = max(p1['raw_idx'], p2['raw_idx'])
        hist_slice = macd_hist[s_idx:e_idx + 1]
        if direction == 'up':
            macd_area = float(np.sum(np.maximum(hist_slice, 0.0)))
        else:
            macd_area = float(np.sum(np.maximum(-hist_slice, 0.0)))
        vol_slice = volumes[s_idx:e_idx + 1]
        vol_avg = float(np.mean(vol_slice)) if len(vol_slice) > 0 else 0.0
        low_val = min(p1['price'], p2['price'])
        high_val = max(p1['price'], p2['price'])
        amp_pct = ((high_val - low_val) / low_val * 100.0) if low_val > 0 else 0.0

        bis.append({
            'bi_index': idx,
            'direction': direction,
            'start_time': p1['time'],
            'end_time': p2['time'],
            'start_idx': int(p1['raw_idx']),
            'end_idx': int(p2['raw_idx']),
            'start_price': round(float(p1['price']), 4),
            'end_price': round(float(p2['price']), 4),
            'low': round(float(low_val), 4),
            'high': round(float(high_val), 4),
            'amplitude_pct': round(float(amp_pct), 2),
            'macd_area': round(macd_area, 4),
            'volume_avg': round(vol_avg, 2),
            'bars': int(abs(e_idx - s_idx) + 1),
        })
    return bis


def detect_zhongshu(bis: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """从笔序列中识别中枢区间 [ZD, ZG] 与波动极值 [DD, GG]。"""
    if len(bis) < 3:
        return []

    zhongshus: List[Dict[str, Any]] = []
    i = 0
    while i <= len(bis) - 3:
        b1, b2, b3 = bis[i], bis[i + 1], bis[i + 2]
        zd = max(b1['low'], b2['low'], b3['low'])
        zg = min(b1['high'], b2['high'], b3['high'])
        if zg <= zd:
            i += 1
            continue

        gg = max(b1['high'], b2['high'], b3['high'])
        dd = min(b1['low'], b2['low'], b3['low'])
        start_time = b1['start_time']
        end_time = b3['end_time']
        start_idx = b1['start_idx']
        end_idx = b3['end_idx']
        bi_count = 3
        j = i + 3
        while j < len(bis):
            nxt = bis[j]
            # 只要仍与核心 [ZD, ZG] 重叠则属于中枢延伸（最多跟踪到9笔以内）
            if nxt['low'] <= zg and nxt['high'] >= zd and bi_count < 9:
                gg = max(gg, nxt['high'])
                dd = min(dd, nxt['low'])
                end_time = nxt['end_time']
                end_idx = nxt['end_idx']
                bi_count += 1
                j += 1
            else:
                break

        zhongshus.append({
            'zs_index': len(zhongshus),
            'zd': round(float(zd), 4),
            'zg': round(float(zg), 4),
            'dd': round(float(dd), 4),
            'gg': round(float(gg), 4),
            'start_time': start_time,
            'end_time': end_time,
            'start_idx': int(start_idx),
            'end_idx': int(end_idx),
            'bi_count': bi_count,
            'width_pct': round((zg - zd) / zd * 100.0, 2) if zd > 0 else 0.0,
            'enter_bi_idx': i - 1 if i >= 1 else None,
            'last_bi_idx': j - 1,
        })
        i = j

    return zhongshus


def _check_divergence(bis: List[Dict[str, Any]], zhongshus: List[Dict[str, Any]]) -> Dict[str, Any]:
    """使用MACD面积与幅度的同向比较判断底背驰/顶背驰。"""
    result = {
        'bullish_divergence': False,
        'bearish_divergence': False,
        'divergence_ratio': None,
        'note': '未触发明显背驰',
    }
    if len(bis) < 3:
        return result

    last_bi = bis[-1]
    same_dir_prev = [b for b in bis[:-1] if b['direction'] == last_bi['direction']]
    if not same_dir_prev:
        return result
    ref_bi = same_dir_prev[-1]

    # 若存在最近中枢，优先取进入段作为参照
    if zhongshus:
        last_zs = zhongshus[-1]
        enter_idx = last_zs.get('enter_bi_idx')
        if enter_idx is not None and 0 <= enter_idx < len(bis):
            candidate = bis[enter_idx]
            if candidate['direction'] == last_bi['direction']:
                ref_bi = candidate

    if ref_bi['macd_area'] <= 0:
        return result

    ratio = last_bi['macd_area'] / ref_bi['macd_area']
    if last_bi['direction'] == 'down' and last_bi['low'] < ref_bi['low']:
        if ratio <= 0.82:
            result.update({
                'bullish_divergence': True,
                'divergence_ratio': round(ratio, 3),
                'note': f"底背驰：新低{last_bi['low']:.2f}<前低{ref_bi['low']:.2f}，MACD绿柱面积缩至{ratio:.2f}倍",
            })
    elif last_bi['direction'] == 'up' and last_bi['high'] > ref_bi['high']:
        if ratio <= 0.82:
            result.update({
                'bearish_divergence': True,
                'divergence_ratio': round(ratio, 3),
                'note': f"顶背驰：新高{last_bi['high']:.2f}>前高{ref_bi['high']:.2f}，MACD红柱面积缩至{ratio:.2f}倍",
            })
    return result


def evaluate_chan_signals(
    df: pd.DataFrame,
    bis: List[Dict[str, Any]],
    zhongshus: List[Dict[str, Any]],
    divergence: Dict[str, Any],
) -> Dict[str, Any]:
    """综合中枢位置、笔结构与背驰判定当前所处买卖点信号及关键支撑阻力位。"""
    current_price = float(df['close'].iloc[-1])
    last_bar_low = float(df['low'].iloc[-1])
    last_bar_high = float(df['high'].iloc[-1])

    latest_zs = zhongshus[-1] if zhongshus else None
    last_bi = bis[-1] if bis else None
    prev_bi = bis[-2] if len(bis) >= 2 else None

    position_vs_zs = 'no_zhongshu'
    if latest_zs:
        if current_price > latest_zs['zg']:
            position_vs_zs = 'above_zg'
        elif current_price < latest_zs['zd']:
            position_vs_zs = 'below_zd'
        else:
            mid = (latest_zs['zg'] + latest_zs['zd']) / 2.0
            position_vs_zs = 'in_zs_upper' if current_price >= mid else 'in_zs_lower'

    signals: List[str] = []
    primary_signal = 'NONE'
    signal_strength = 0.0
    stop_loss_ref = None
    target_ref = None

    # 1) 三买 (3B)：突破中枢上沿后回踩不进中枢
    if latest_zs and last_bi and prev_bi:
        zg = latest_zs['zg']
        zd = latest_zs['zd']
        if (
            prev_bi['direction'] == 'up'
            and prev_bi['high'] > zg
            and last_bi['direction'] == 'down'
            and last_bi['end_idx'] >= latest_zs['end_idx']
        ):
            # 回踩笔低点不跌破 ZG（允许极轻微0.5%毛刺且收盘站回ZG上方）
            strict_hold = last_bi['low'] >= zg
            near_hold = last_bi['low'] >= zg * 0.995 and current_price > zg
            vol_shrink = (
                last_bi['volume_avg'] <= prev_bi['volume_avg'] * 0.9
                if prev_bi['volume_avg'] > 0
                else True
            )
            if (strict_hold or near_hold) and current_price >= last_bi['low']:
                signals.append('3B')
                primary_signal = '3B'
                signal_strength = 88.0 if (strict_hold and vol_shrink) else 76.0
                stop_loss_ref = round(zg * 0.985, 2)
                target_ref = round(max(prev_bi['high'], current_price * 1.08), 2)
        # 2) 二买 (2B)：下行后首笔反弹，再次回踩不破前低
        if not signals and len(bis) >= 3:
            b_down1, b_up, b_down2 = bis[-3], bis[-2], bis[-1]
            if (
                b_down1['direction'] == 'down'
                and b_up['direction'] == 'up'
                and b_down2['direction'] == 'down'
                and b_down2['low'] > b_down1['low']
                and current_price >= b_down2['low']
            ):
                signals.append('2B')
                primary_signal = '2B'
                signal_strength = 80.0 if (b_down2['macd_area'] < b_down1['macd_area'] * 0.85) else 70.0
                stop_loss_ref = round(b_down1['low'] * 0.985, 2)
                target_ref = round(latest_zs['zg'] if latest_zs and latest_zs['zg'] > current_price else b_up['high'] * 1.05, 2)

        # 未成笔的盘中回踩三买检查：若最近完成的一笔是离开中枢的向上笔，而当前K线缩量回踩在ZG上方企稳
        if not signals and last_bi['direction'] == 'up' and last_bi['high'] > zg:
            recent_tail = df.iloc[last_bi['end_idx']:]
            if len(recent_tail) >= 2:
                pullback_low = float(recent_tail['low'].min())
                if pullback_low >= zg * 0.995 and current_price >= zg and current_price < last_bi['high']:
                    signals.append('3B_FORMING')
                    primary_signal = '3B_FORMING'
                    signal_strength = 74.0
                    stop_loss_ref = round(zg * 0.985, 2)
                    target_ref = round(max(last_bi['high'] * 1.05, current_price * 1.06), 2)

        # 3) 三卖 (3S)：跌破中枢下沿后反抽不过ZD
        if (
            prev_bi['direction'] == 'down'
            and prev_bi['low'] < zd
            and last_bi['direction'] == 'up'
            and last_bi['end_idx'] >= latest_zs['end_idx']
            and last_bi['high'] < zd
        ):
            signals.append('3S')
            if primary_signal == 'NONE':
                primary_signal = '3S'
                signal_strength = 20.0

    # 4) 一买 / 一卖（背驰驱动）
    if divergence.get('bullish_divergence'):
        signals.append('1B')
        if primary_signal == 'NONE':
            primary_signal = '1B'
            signal_strength = 72.0
            if last_bi:
                stop_loss_ref = round(min(last_bi['low'], last_bar_low) * 0.98, 2)
                target_ref = round(latest_zs['zd'] if latest_zs and latest_zs['zd'] > current_price else current_price * 1.06, 2)

    if divergence.get('bearish_divergence'):
        signals.append('1S')
        if primary_signal == 'NONE':
            primary_signal = '1S'
            signal_strength = 25.0

    # 5) 活跃中枢震荡低吸（中枢下沿ZD附近止跌）
    if primary_signal == 'NONE' and latest_zs:
        zd, zg = latest_zs['zd'], latest_zs['zg']
        if zd * 0.99 <= current_price <= zd * 1.025 and last_bar_low <= zd * 1.015:
            signals.append('ZS_SUPPORT')
            primary_signal = 'ZS_SUPPORT'
            signal_strength = 62.0
            stop_loss_ref = round(latest_zs['dd'] * 0.985, 2)
            target_ref = round(zg, 2)

    return {
        'primary_signal': primary_signal,
        'signals': signals,
        'signal_strength': round(signal_strength, 1),
        'position_vs_zs': position_vs_zs,
        'support_level': round(latest_zs['zd'], 2) if latest_zs else (round(last_bi['low'], 2) if last_bi else round(last_bar_low, 2)),
        'resistance_level': round(latest_zs['zg'], 2) if latest_zs else (round(last_bi['high'], 2) if last_bi else round(last_bar_high, 2)),
        'stop_loss_ref': stop_loss_ref,
        'target_ref': target_ref,
    }


def analyze_chan_timeframe(df: Optional[pd.DataFrame], timeframe: str = 'daily') -> Dict[str, Any]:
    """对单周期K线运行完整缠论解析，返回结构化JSON与图表覆盖层数据。"""
    prepared = _prepare_kline_df(df)
    if prepared is None:
        return {
            'timeframe': timeframe,
            'available': False,
            'bar_count': 0,
            'bi_count': 0,
            'zhongshu_count': 0,
            'latest_zhongshu': None,
            'zhongshus': [],
            'bis': [],
            'fractals': [],
            'divergence': {'bullish_divergence': False, 'bearish_divergence': False, 'note': '数据不足'},
            'evaluation': {'primary_signal': 'NONE', 'signals': [], 'signal_strength': 0.0, 'position_vs_zs': 'no_zhongshu'},
        }

    merged = merge_klines(prepared)
    fractals = detect_fractals(merged)
    bis = build_bi(prepared, merged, fractals)
    zhongshus = detect_zhongshu(bis)
    divergence = _check_divergence(bis, zhongshus)
    evaluation = evaluate_chan_signals(prepared, bis, zhongshus, divergence)

    return {
        'timeframe': timeframe,
        'available': True,
        'bar_count': len(prepared),
        'merged_count': len(merged),
        'bi_count': len(bis),
        'zhongshu_count': len(zhongshus),
        'latest_zhongshu': zhongshus[-1] if zhongshus else None,
        'zhongshus': zhongshus[-5:],
        'bis': bis[-12:],
        'fractals': fractals[-16:],
        'divergence': divergence,
        'evaluation': evaluation,
    }


def analyze_multi_timeframe_chan(
    daily_df: Optional[pd.DataFrame],
    min30_df: Optional[pd.DataFrame] = None,
    min5_df: Optional[pd.DataFrame] = None,
) -> Dict[str, Any]:
    """多周期缠论联立分析（日线定方向与中枢 + 30m定结构买卖点 + 5m辅助区间套/做T）。"""
    daily_res = analyze_chan_timeframe(daily_df, timeframe='daily')
    min30_res = analyze_chan_timeframe(min30_df, timeframe='30m')
    min5_res = analyze_chan_timeframe(min5_df, timeframe='5m') if min5_df is not None else None

    d_eval = daily_res.get('evaluation') or {}
    m30_eval = min30_res.get('evaluation') or {}
    d_sig = d_eval.get('primary_signal', 'NONE')
    m30_sig = m30_eval.get('primary_signal', 'NONE')

    resonance_type = 'NONE'
    resonance_score = 0.0
    notes: List[str] = []

    buy_signals = {'3B', '3B_FORMING', '2B', '1B', 'ZS_SUPPORT'}
    sell_signals = {'3S', '1S'}

    if d_sig in {'3B', '3B_FORMING'} and m30_sig in buy_signals:
        resonance_type = '日线三买+次级别共振'
        resonance_score = 92.0
    elif d_sig == '2B' and m30_sig in buy_signals:
        resonance_type = '日线二买+次级别买点共振'
        resonance_score = 86.0
    elif d_sig in buy_signals:
        resonance_type = f'日线{d_sig}主导'
        resonance_score = float(d_eval.get('signal_strength') or 70.0)
    elif m30_sig in {'3B', '2B', '1B'} and d_eval.get('position_vs_zs') not in {'below_zd'} and d_sig not in sell_signals:
        resonance_type = f'30分钟{m30_sig}结构买点'
        resonance_score = float(m30_eval.get('signal_strength') or 68.0) * 0.9
    elif d_sig in sell_signals or m30_sig in sell_signals:
        resonance_type = '风险结构（顶背驰/三卖警示）'
        resonance_score = 20.0

    if daily_res.get('latest_zhongshu'):
        zs = daily_res['latest_zhongshu']
        notes.append(f"日线中枢[{zs['zd']:.2f}, {zs['zg']:.2f}] (宽{zs['width_pct']:.1f}%)")
    if min30_res.get('latest_zhongshu'):
        zs30 = min30_res['latest_zhongshu']
        notes.append(f"30m中枢[{zs30['zd']:.2f}, {zs30['zg']:.2f}]")
    if daily_res['divergence'].get('bullish_divergence') or min30_res['divergence'].get('bullish_divergence'):
        notes.append('存在底背驰减速信号')
    if daily_res['divergence'].get('bearish_divergence') or min30_res['divergence'].get('bearish_divergence'):
        notes.append('存在顶背驰衰竭警示')

    return {
        'daily': daily_res,
        'min30': min30_res,
        'min5': min5_res,
        'resonance': {
            'type': resonance_type,
            'score': round(resonance_score, 1),
            'daily_signal': d_sig,
            'min30_signal': m30_sig,
            'min5_signal': (min5_res or {}).get('evaluation', {}).get('primary_signal', 'NONE'),
            'notes': notes,
        },
    }


def format_chan_for_ai(chan_result: Optional[Dict[str, Any]]) -> str:
    """将缠论多周期几何与动力学结果格式化为简洁清晰的AI可读摘要。"""
    if not chan_result:
        return '【缠论多周期结构】\n数据不足，无法完成缠论划分。'

    lines = ['【缠论多周期结构与动力学】']
    res = chan_result.get('resonance') or {}
    lines.append(
        f"区间套共振判定: {res.get('type', 'NONE')} "
        f"(共振分={res.get('score', 0)}, 日线信号={res.get('daily_signal', 'NONE')}, "
        f"30m信号={res.get('min30_signal', 'NONE')})"
    )

    for label, key in (('日线级别', 'daily'), ('30分钟级别', 'min30'), ('5分钟级别', 'min5')):
        tf = chan_result.get(key)
        if not tf or not tf.get('available'):
            continue
        ev = tf.get('evaluation') or {}
        zs = tf.get('latest_zhongshu')
        div = tf.get('divergence') or {}
        bis = tf.get('bis') or []
        zs_text = (
            f"最新中枢[ZD={zs['zd']:.2f}, ZG={zs['zg']:.2f}, DD={zs['dd']:.2f}, GG={zs['gg']:.2f}, 笔数={zs['bi_count']}]"
            if zs else '暂未形成有效三笔中枢'
        )
        recent_bis = ' -> '.join(
            f"{'↑' if b['direction'] == 'up' else '↓'}({b['start_price']:.2f}→{b['end_price']:.2f}, 面积{b['macd_area']:.2f})"
            for b in bis[-4:]
        )
        lines.append(
            f"- {label}: 主信号={ev.get('primary_signal', 'NONE')}, "
            f"相对中枢位置={ev.get('position_vs_zs', 'N/A')}, {zs_text}"
        )
        if recent_bis:
            lines.append(f"  最近笔序列: {recent_bis}")
        lines.append(
            f"  背驰状态: {div.get('note', '无')}; "
            f"参考支撑={ev.get('support_level', 'N/A')}, 参考阻力={ev.get('resistance_level', 'N/A')}, "
            f"结构止损参考={ev.get('stop_loss_ref', 'N/A')}"
        )

    return '\n'.join(lines)
