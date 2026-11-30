#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""技术指标计算模块"""

import pandas as pd
import numpy as np
import warnings
import time
from datetime import datetime
from data_fetchers import get_daily_kline, get_timeline_data, get_minute_kline, get_realtime_data, get_sector_info, get_money_flow, get_fundamental_data, get_industry_comparison
warnings.filterwarnings("ignore")

def calculate_ma(df, periods=[5, 10, 20, 30, 60]):
    """计算移动平均线（MA）"""
    if df is None or len(df) == 0 or 'close' not in df.columns:
        return df
    df = df.copy()
    for period in periods:
        df[f'MA{period}'] = df['close'].rolling(window=period, min_periods=1).mean()
    return df


def calculate_ema(df, periods=[12, 26, 50]):
    """计算指数移动平均线（EMA）"""
    if df is None or len(df) == 0 or 'close' not in df.columns:
        return df
    df = df.copy()
    for period in periods:
        df[f'EMA{period}'] = df['close'].ewm(span=period, adjust=False).mean()
    return df


def calculate_macd(df, fast=12, slow=26, signal=9):
    """计算MACD指标"""
    if df is None or len(df) == 0 or 'close' not in df.columns:
        return df
    df = df.copy()
    ema_fast = df['close'].ewm(span=fast, adjust=False).mean()
    ema_slow = df['close'].ewm(span=slow, adjust=False).mean()
    df['MACD_DIF'] = ema_fast - ema_slow
    df['MACD_DEA'] = df['MACD_DIF'].ewm(span=signal, adjust=False).mean()
    df['MACD'] = (df['MACD_DIF'] - df['MACD_DEA']) * 2
    return df


def calculate_rsi(df, period=14):
    """计算RSI相对强弱指标（采用国内行情软件通用的Wilder平滑，并处理除零）。"""
    if df is None or len(df) == 0 or 'close' not in df.columns:
        return df
    df = df.copy()
    delta = df['close'].diff()
    gain = delta.where(delta > 0, 0.0).ewm(alpha=1.0 / period, min_periods=1, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0.0)).ewm(alpha=1.0 / period, min_periods=1, adjust=False).mean()
    rs = gain / loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    rsi = np.where(loss == 0.0, np.where(gain > 0.0, 100.0, 50.0), rsi)
    df[f'RSI{period}'] = pd.Series(rsi, index=df.index).fillna(50.0)
    return df


def calculate_atr(df, period=14):
    """计算真实波幅均值（ATR）及波动率百分比（ATR_PCT）。"""
    if df is None or len(df) == 0:
        return df
    if not {'high', 'low', 'close'}.issubset(df.columns):
        return df
    df = df.copy()
    prev_close = df['close'].shift(1)
    tr = pd.concat([
        df['high'] - df['low'],
        (df['high'] - prev_close).abs(),
        (df['low'] - prev_close).abs(),
    ], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1.0 / period, min_periods=1, adjust=False).mean()
    df[f'ATR{period}'] = atr
    df[f'ATR{period}_PCT'] = np.where(df['close'] > 0, atr / df['close'] * 100.0, np.nan)
    return df


def calculate_kdj(df, n=9, m1=3, m2=3):
    """计算KDJ指标"""
    if df is None or len(df) == 0:
        return df
    if 'high' not in df.columns or 'low' not in df.columns or 'close' not in df.columns:
        return df
    df = df.copy()
    low_list = df['low'].rolling(window=n, min_periods=1).min()
    high_list = df['high'].rolling(window=n, min_periods=1).max()
    rsv = (df['close'] - low_list) / (high_list - low_list) * 100
    df['KDJ_K'] = rsv.ewm(com=m1-1, adjust=False).mean()
    df['KDJ_D'] = df['KDJ_K'].ewm(com=m2-1, adjust=False).mean()
    df['KDJ_J'] = 3 * df['KDJ_K'] - 2 * df['KDJ_D']
    return df


def calculate_boll(df, period=20, std_dev=2):
    """计算布林带（BOLL）"""
    if df is None or len(df) == 0 or 'close' not in df.columns:
        return df
    df = df.copy()
    df['BOLL_MID'] = df['close'].rolling(window=period, min_periods=1).mean()
    std = df['close'].rolling(window=period, min_periods=1).std()
    df['BOLL_UPPER'] = df['BOLL_MID'] + (std * std_dev)
    df['BOLL_LOWER'] = df['BOLL_MID'] - (std * std_dev)
    return df


def calculate_obv(df):
    """计算OBV能量潮指标"""
    if df is None or len(df) == 0:
        return df
    if 'close' not in df.columns or 'volume' not in df.columns:
        return df
    df = df.copy()
    price_change = df['close'].diff()
    obv = (np.sign(price_change) * df['volume']).fillna(0)
    df['OBV'] = obv.cumsum()
    return df


def calculate_indicators(df, indicators=['MA', 'EMA', 'MACD', 'RSI', 'KDJ', 'BOLL', 'OBV', 'ATR']):
    """批量计算技术指标"""
    if df is None or len(df) == 0:
        return df
    result_df = df.copy()
    if 'MA' in indicators:
        result_df = calculate_ma(result_df, periods=[5, 10, 20, 30, 60])
    if 'EMA' in indicators:
        result_df = calculate_ema(result_df, periods=[12, 26, 50])
    if 'MACD' in indicators:
        result_df = calculate_macd(result_df)
    if 'RSI' in indicators:
        result_df = calculate_rsi(result_df, period=14)
    if 'KDJ' in indicators:
        result_df = calculate_kdj(result_df)
    if 'BOLL' in indicators:
        result_df = calculate_boll(result_df)
    if 'OBV' in indicators:
        result_df = calculate_obv(result_df)
    if 'ATR' in indicators:
        result_df = calculate_atr(result_df, period=14)
    return result_df


def align_daily_with_realtime(daily_df, realtime=None, trade_date_str=None):
    """将实时行情对齐到日线序列末尾，避免盘中K线是否含当日Bar造成指标/均量错位。

    返回 (aligned_df, historical_completed_df)
    """
    if daily_df is None or len(daily_df) == 0:
        return daily_df, daily_df
    df = daily_df.copy()
    if 'date' in df.columns:
        df['_date_str'] = pd.to_datetime(df['date'], errors='coerce').dt.strftime('%Y-%m-%d')
    elif 'day' in df.columns:
        df['_date_str'] = df['day'].astype(str).str.slice(0, 10)
    else:
        df['_date_str'] = ''

    rt_date = str((realtime or {}).get('date') or trade_date_str or datetime.now().strftime('%Y-%m-%d'))[:10]
    last_date = str(df['_date_str'].iloc[-1] or '')

    if last_date == rt_date:
        historical = df.iloc[:-1].drop(columns=['_date_str'], errors='ignore').copy()
    else:
        historical = df.drop(columns=['_date_str'], errors='ignore').copy()

    rt_price = (realtime or {}).get('current_price')
    if rt_price is not None and float(rt_price) > 0:
        rt_open = float((realtime or {}).get('open') or rt_price)
        rt_high = float((realtime or {}).get('high') or rt_price)
        rt_low = float((realtime or {}).get('low') or rt_price)
        rt_vol = (realtime or {}).get('volume')
        if last_date == rt_date:
            idx = df.index[-1]
            df.at[idx, 'close'] = float(rt_price)
            if rt_high > 0:
                df.at[idx, 'high'] = max(float(df.at[idx, 'high'] or rt_high), rt_high)
            if rt_low > 0:
                prev_low = float(df.at[idx, 'low'] or rt_low)
                df.at[idx, 'low'] = min(prev_low, rt_low) if prev_low > 0 else rt_low
            if rt_vol is not None and float(rt_vol) > 0:
                df.at[idx, 'volume'] = float(rt_vol)
        elif rt_date and (not last_date or rt_date > last_date):
            new_row = {col: np.nan for col in df.columns}
            new_row.update({
                'day': rt_date,
                'date': pd.to_datetime(rt_date, errors='coerce'),
                'open': rt_open,
                'high': rt_high,
                'low': rt_low,
                'close': float(rt_price),
                'volume': float(rt_vol) if rt_vol is not None else 0.0,
            })
            df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)

    aligned = df.drop(columns=['_date_str'], errors='ignore').reset_index(drop=True)
    return aligned, historical.reset_index(drop=True)


def compute_historical_avg_volume(historical_df, window=20):
    """严格基于已完成的历史交易日计算均量。"""
    if historical_df is None or len(historical_df) == 0 or 'volume' not in historical_df.columns:
        return None
    vols = pd.to_numeric(historical_df['volume'], errors='coerce').dropna()
    vols = vols[vols > 0]
    if len(vols) == 0:
        return None
    return float(vols.tail(window).mean())


# ==================== 数据整合函数 ====================

def get_comprehensive_data(code):
    """获取股票的综合数据"""
    result = {
        'code': code,
        'timestamp': datetime.now().isoformat(),
        'realtime': None,
        'minute_5': None,
        'minute_15': None,
        'minute_30': None,
        'timeline': None,
        'daily': None,
        'sector_info': None,  # 板块/行业信息
        'money_flow': None,   # 资金流向
        'fundamental': None,  # 基本面数据
        'industry_comparison': None,  # 行业对比数据
    }
    
    print(f"[API] 获取 {code} 实时行情...")
    result['realtime'] = get_realtime_data(code)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 5分钟K线...")
    result['minute_5'] = get_minute_kline(code, scale=5, datalen=240)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 15分钟K线...")
    result['minute_15'] = get_minute_kline(code, scale=15, datalen=160)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 30分钟K线...")
    result['minute_30'] = get_minute_kline(code, scale=30, datalen=80)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 分时数据...")
    result['timeline'] = get_timeline_data(code)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 日K线...")
    result['daily'] = get_daily_kline(code, count=240)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 板块/行业信息...")
    result['sector_info'] = get_sector_info(code)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 资金流向...")
    result['money_flow'] = get_money_flow(code)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 基本面数据...")
    result['fundamental'] = get_fundamental_data(code)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 行业对比数据...")
    result['industry_comparison'] = get_industry_comparison(code, sector_info=result.get('sector_info'))
    
    # 计算换手率：换手率 = (成交量 / 流通股本) * 100%
    # 成交量单位：股（新浪API的fields[8]返回的是股数，不是手数）
    # 流通股本单位：亿股
    if result['realtime'] and result['fundamental']:
        volume = result['realtime'].get('volume')  # 成交量（股）
        circulating_shares = result['fundamental'].get('circulating_shares')  # 流通股本（亿股）
        
        if volume and circulating_shares and circulating_shares > 0:
            # 换手率 = 成交量（股） / (流通股本亿股 * 100000000股/亿股) * 100%
            # = volume / (circulating_shares * 100000000) * 100
            turnover_rate = volume / (circulating_shares * 100000000) * 100
            result['realtime']['turnover_rate'] = turnover_rate
            print(f"[API] 计算换手率: {turnover_rate:.2f}% (成交量={volume}股, 流通股本={circulating_shares}亿股)")

    try:
        from chan_engine import analyze_multi_timeframe_chan
        if result.get('daily') is not None:
            result['chan'] = analyze_multi_timeframe_chan(
                result.get('daily'),
                result.get('minute_30'),
                result.get('minute_5'),
            )
    except Exception:
        pass
    
    return result


def get_comprehensive_data_with_indicators(code):
    """获取股票的综合数据（包含技术指标）"""
    result = {
        'code': code,
        'timestamp': datetime.now().isoformat(),
        'realtime': None,
        'minute_5': None,
        'minute_15': None,
        'minute_30': None,
        'timeline': None,
        'daily': None,
        'indicators': None,  # 技术指标摘要
        'sector_info': None,  # 板块/行业信息
        'money_flow': None,   # 资金流向
        'fundamental': None,  # 基本面数据
        'industry_comparison': None,  # 行业对比数据
    }
    
    print(f"[API] 获取 {code} 实时行情...")
    result['realtime'] = get_realtime_data(code)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 5分钟K线...")
    result['minute_5'] = get_minute_kline(code, scale=5, datalen=240)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 15分钟K线...")
    result['minute_15'] = get_minute_kline(code, scale=15, datalen=160)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 30分钟K线...")
    result['minute_30'] = get_minute_kline(code, scale=30, datalen=160)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 分时数据...")
    result['timeline'] = get_timeline_data(code)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 日K线...")
    daily_df = get_daily_kline(code, count=240)
    if daily_df is not None and len(daily_df) > 0:
        print(f"[API] 计算 {code} 技术指标...")
        daily_df, _ = align_daily_with_realtime(daily_df, result.get('realtime'))
        daily_df = calculate_indicators(daily_df)
        result['daily'] = daily_df
        
        # 提取最新技术指标摘要
        if len(daily_df) > 0:
            latest = daily_df.iloc[-1]
            indicators_summary = {}
            
            ma_cols = [col for col in daily_df.columns if col.startswith('MA') and not col.startswith('MACD')]
            if ma_cols:
                indicators_summary['MA'] = {col: float(latest[col]) for col in ma_cols if pd.notna(latest[col])}
            
            ema_cols = [col for col in daily_df.columns if col.startswith('EMA')]
            if ema_cols:
                indicators_summary['EMA'] = {col: float(latest[col]) for col in ema_cols if pd.notna(latest[col])}
            
            if 'MACD_DIF' in daily_df.columns and pd.notna(latest['MACD_DIF']):
                indicators_summary['MACD'] = {
                    'DIF': float(latest['MACD_DIF']),
                    'DEA': float(latest.get('MACD_DEA', 0)) if pd.notna(latest.get('MACD_DEA')) else 0,
                    'MACD': float(latest.get('MACD', 0)) if pd.notna(latest.get('MACD')) else 0
                }
            
            if 'RSI14' in daily_df.columns and pd.notna(latest['RSI14']):
                indicators_summary['RSI'] = float(latest['RSI14'])
            
            if 'KDJ_K' in daily_df.columns and pd.notna(latest['KDJ_K']):
                indicators_summary['KDJ'] = {
                    'K': float(latest['KDJ_K']),
                    'D': float(latest.get('KDJ_D', 0)) if pd.notna(latest.get('KDJ_D')) else 0,
                    'J': float(latest.get('KDJ_J', 0)) if pd.notna(latest.get('KDJ_J')) else 0
                }
            
            if 'BOLL_UPPER' in daily_df.columns and pd.notna(latest['BOLL_UPPER']):
                indicators_summary['BOLL'] = {
                    'upper': float(latest['BOLL_UPPER']),
                    'mid': float(latest.get('BOLL_MID', 0)) if pd.notna(latest.get('BOLL_MID')) else 0,
                    'lower': float(latest.get('BOLL_LOWER', 0)) if pd.notna(latest.get('BOLL_LOWER')) else 0
                }
            
            if 'OBV' in daily_df.columns and pd.notna(latest['OBV']):
                indicators_summary['OBV'] = float(latest['OBV'])

            if 'ATR14' in daily_df.columns and pd.notna(latest['ATR14']):
                indicators_summary['ATR14'] = float(latest['ATR14'])
            if 'ATR14_PCT' in daily_df.columns and pd.notna(latest['ATR14_PCT']):
                indicators_summary['ATR14_PCT'] = float(latest['ATR14_PCT'])
            
            result['indicators'] = indicators_summary
    else:
        result['daily'] = None
    
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 板块/行业信息...")
    result['sector_info'] = get_sector_info(code)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 资金流向...")
    result['money_flow'] = get_money_flow(code)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 基本面数据...")
    result['fundamental'] = get_fundamental_data(code)
    time.sleep(0.1)
    
    print(f"[API] 获取 {code} 行业对比数据...")
    result['industry_comparison'] = get_industry_comparison(code, sector_info=result.get('sector_info'))
    
    # 计算换手率：换手率 = (成交量 / 流通股本) * 100%
    # 成交量单位：股（新浪API的fields[8]返回的是股数，不是手数）
    # 流通股本单位：亿股
    if result['realtime'] and result['fundamental']:
        volume = result['realtime'].get('volume')  # 成交量（股）
        circulating_shares = result['fundamental'].get('circulating_shares')  # 流通股本（亿股）
        
        if volume and circulating_shares and circulating_shares > 0:
            # 换手率 = 成交量（股） / (流通股本亿股 * 100000000股/亿股) * 100%
            # = volume / (circulating_shares * 100000000) * 100
            turnover_rate = volume / (circulating_shares * 100000000) * 100
            result['realtime']['turnover_rate'] = turnover_rate
            print(f"[API] 计算换手率: {turnover_rate:.2f}% (成交量={volume}股, 流通股本={circulating_shares}亿股)")

    try:
        from chan_engine import analyze_multi_timeframe_chan
        if result.get('daily') is not None:
            result['chan'] = analyze_multi_timeframe_chan(
                result.get('daily'),
                result.get('minute_30'),
                result.get('minute_5'),
            )
    except Exception:
        pass
    
    return result