#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""A股市场情绪周期与环境识别引擎。"""

from datetime import datetime
from statistics import median
from threading import Lock
import time
from typing import Any, Dict, List, Optional

from data_fetchers import get_daily_kline, get_realtime_data
from quant_factors import compute_rsrs_series


_REGIME_CACHE: Dict[str, Any] = {'ts': 0.0, 'data': None}
_REGIME_LOCK = Lock()


def _safe_float(value: Any) -> Optional[float]:
    try:
        v = float(value)
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def _fetch_liquid_snapshot_safe(pages: int = 3) -> List[Dict[str, Any]]:
    try:
        from four_lights_strategy import fetch_liquid_a_share_snapshot
        return fetch_liquid_a_share_snapshot(pages=pages)
    except Exception:
        return []


def get_market_regime(force_refresh: bool = False) -> Dict[str, Any]:
    """计算当前A股市场情绪周期、指数趋势、涨跌停生态及仓位风控建议。"""
    now_ts = time.time()
    with _REGIME_LOCK:
        if not force_refresh and _REGIME_CACHE['data'] and (now_ts - _REGIME_CACHE['ts'] < 180):
            return _REGIME_CACHE['data']

    index_specs = [
        ('上证指数', 'sh000001'),
        ('深证成指', 'sz399001'),
        ('创业板指', 'sz399006'),
    ]
    indices: List[Dict[str, Any]] = []
    index_changes: List[float] = []
    above_ma20_count = 0

    index_rsrs = None
    for name, code in index_specs:
        item: Dict[str, Any] = {
            'name': name,
            'code': code,
            'price': None,
            'change_percent': None,
            'above_ma20': None,
        }
        try:
            quote = get_realtime_data(code) or {}
            price = _safe_float(quote.get('current_price'))
            change = _safe_float(quote.get('change_percent'))
            item['price'] = price
            item['change_percent'] = round(change, 2) if change is not None else None
            if change is not None:
                index_changes.append(change)
            daily = get_daily_kline(code, count=180 if code == 'sh000001' else 30)
            if code == 'sh000001' and daily is not None and len(daily) >= 30:
                index_rsrs = compute_rsrs_series(daily, reg_window=18, z_window=120).get('latest')
            if daily is not None and len(daily) >= 20 and price is not None:
                ma20 = float(daily['close'].tail(20).mean())
                item['ma20'] = round(ma20, 2)
                item['above_ma20'] = price >= ma20
                if item['above_ma20']:
                    above_ma20_count += 1
        except Exception:
            pass
        indices.append(item)

    # 流动性样本宽度与行业热点聚合
    snapshot = _fetch_liquid_snapshot_safe(pages=3)
    changes = [
        float(row['changepercent'])
        for row in snapshot
        if row.get('changepercent') not in (None, '')
    ]
    advancers = sum(1 for c in changes if c > 0)
    decliners = sum(1 for c in changes if c < 0)
    breadth_ratio = round(advancers / max(decliners, 1), 2) if changes else None
    median_change = round(median(changes), 2) if changes else None
    total_liquid_amount_yi = round(
        sum(_safe_float(row.get('amount')) or 0.0 for row in snapshot) / 1e8, 1
    ) if snapshot else None

    # 涨跌停与炸板生态
    limit_up_count = None
    limit_down_count = None
    broken_limit_count = None
    broken_rate_pct = None
    max_consecutive_boards = None
    top_sectors: List[Dict[str, Any]] = []

    try:
        import akshare as ak
        date_text = datetime.now().strftime('%Y%m%d')
        up_df = None
        try:
            up_df = ak.stock_zt_pool_em(date=date_text)
        except Exception:
            up_df = None
        if up_df is not None:
            limit_up_count = int(len(up_df))
            for col in ('连板数', '连板'):
                if col in up_df.columns and len(up_df) > 0:
                    vals = [int(v) for v in up_df[col].dropna().tolist() if str(v).isdigit()]
                    if vals:
                        max_consecutive_boards = max(vals)
                    break
            if '所属行业' in up_df.columns and len(up_df) > 0:
                counts = up_df['所属行业'].astype(str).value_counts().head(5)
                top_sectors = [
                    {'industry': str(k), 'limit_up_count': int(v)}
                    for k, v in counts.items()
                    if k and k != 'nan'
                ]

        try:
            dt_fn = getattr(ak, 'stock_dt_pool_em', None) or getattr(ak, 'stock_zt_pool_dtgc_em', None)
            down_df = dt_fn(date=date_text) if dt_fn else None
            if down_df is not None:
                limit_down_count = int(len(down_df))
        except Exception:
            pass

        try:
            zb_df = ak.stock_zt_pool_zbgc_em(date=date_text)
            if zb_df is not None:
                broken_limit_count = int(len(zb_df))
        except Exception:
            pass

        if limit_up_count is not None and broken_limit_count is not None:
            denom = limit_up_count + broken_limit_count
            if denom > 0:
                broken_rate_pct = round(broken_limit_count / denom * 100.0, 1)
    except Exception:
        pass

    avg_index_change = sum(index_changes) / len(index_changes) if index_changes else 0.0

    # 情绪周期状态机
    regime_code = 'divergence'
    regime_label = '分歧震荡'
    advice = '控制节奏，优先围绕主线板块缠论二买/三买低吸，不盲目追高。'
    suggested_max_position_pct = 60
    allow_aggressive_relay = True

    if (
        (limit_down_count is not None and limit_down_count >= 25)
        or (avg_index_change <= -1.6 and breadth_ratio is not None and breadth_ratio < 0.50)
        or (broken_rate_pct is not None and broken_rate_pct >= 48 and avg_index_change < -0.6)
    ):
        regime_code = 'ebb_tide'
        regime_label = '退潮防御'
        advice = '市场处于亏钱效应扩散或退潮防御阶段：严控单票仓位、禁止高位接力，可挂关键支撑位低吸或持仓借反抽做T降本。'
        suggested_max_position_pct = 30
        allow_aggressive_relay = False
    elif (
        (limit_up_count is not None and limit_up_count <= 25)
        or (breadth_ratio is not None and breadth_ratio < 0.45 and above_ma20_count == 0)
    ):
        regime_code = 'ice_point'
        regime_label = '冰点待修'
        advice = '市场情绪进入冰点：可轻仓围绕先手核心标的做底背驰/一买低吸试错，持仓优先反抽做T降本，切忌盲目追涨。'
        suggested_max_position_pct = 40
        allow_aggressive_relay = False
    elif (
        (limit_up_count is not None and limit_up_count >= 65)
        and (broken_rate_pct is None or broken_rate_pct < 28)
        and (breadth_ratio is None or breadth_ratio >= 1.3)
    ):
        regime_code = 'bull_rush'
        regime_label = '主升共振'
        advice = '赚钱效应强，适合沿主线做缠论三买主升或核心接力，但仍需防范次日高潮分歧。'
        suggested_max_position_pct = 85
        allow_aggressive_relay = True
    elif avg_index_change >= 0.4 and (breadth_ratio is None or breadth_ratio >= 1.1) and (limit_down_count or 0) <= 10:
        regime_code = 'recovery'
        regime_label = '修复启动'
        advice = '情绪转暖，可围绕前排主线及缠论二买/三买逐步加仓，注意量能持续性。'
        suggested_max_position_pct = 70
        allow_aggressive_relay = True

    result = {
        'timestamp': datetime.now().isoformat(),
        'regime_code': regime_code,
        'regime_label': regime_label,
        'advice': advice,
        'suggested_max_position_pct': suggested_max_position_pct,
        'allow_aggressive_relay': allow_aggressive_relay,
        'indices': indices,
        'index_rsrs': index_rsrs,
        'avg_index_change_pct': round(avg_index_change, 2),
        'above_ma20_index_count': above_ma20_count,
        'breadth': {
            'sample_count': len(changes),
            'advancers': advancers,
            'decliners': decliners,
            'breadth_ratio': breadth_ratio,
            'median_change_pct': median_change,
            'top_liquid_amount_yi': total_liquid_amount_yi,
        },
        'limit_stats': {
            'limit_up_count': limit_up_count,
            'limit_down_count': limit_down_count,
            'broken_limit_count': broken_limit_count,
            'broken_rate_pct': broken_rate_pct,
            'max_consecutive_boards': max_consecutive_boards,
        },
        'top_sectors': top_sectors,
    }

    with _REGIME_LOCK:
        _REGIME_CACHE['ts'] = now_ts
        _REGIME_CACHE['data'] = result
    return result


def format_market_regime_for_ai(regime: Optional[Dict[str, Any]] = None) -> str:
    """将市场情绪周期格式化为AI决策上下文。"""
    data = regime or get_market_regime()
    lines = ['【A股市场情绪周期与环境】']
    for idx in data.get('indices') or []:
        chg = idx.get('change_percent')
        ma_tag = (
            '站上MA20' if idx.get('above_ma20') is True
            else ('跌破MA20' if idx.get('above_ma20') is False else 'MA20未知')
        )
        lines.append(
            f"- {idx['name']}: {idx.get('price') if idx.get('price') is not None else '缺失'} "
            f"({f'{chg:+.2f}%' if chg is not None else '缺失'}, {ma_tag})"
        )

    b = data.get('breadth') or {}
    if b.get('sample_count'):
        lines.append(
            f"- 市场宽度(前{b['sample_count']}流动性样本): 上涨{b['advancers']} / 下跌{b['decliners']}, "
            f"涨跌比={b.get('breadth_ratio')}, 中位数={b.get('median_change_pct'):+.2f}%, "
            f"成交总额={b.get('top_liquid_amount_yi')}亿"
        )

    ls = data.get('limit_stats') or {}
    broken_rate = ls.get('broken_rate_pct')
    broken_rate_str = f" (炸板率 {broken_rate}%)" if broken_rate is not None else ''
    lines.append(
        f"- 涨跌停生态: 涨停{ls.get('limit_up_count') if ls.get('limit_up_count') is not None else '缺失'}家, "
        f"跌停{ls.get('limit_down_count') if ls.get('limit_down_count') is not None else '缺失'}家, "
        f"炸板{ls.get('broken_limit_count') if ls.get('broken_limit_count') is not None else '缺失'}家"
        f"{broken_rate_str}, "
        f"最高连板={ls.get('max_consecutive_boards') if ls.get('max_consecutive_boards') is not None else '缺失'}"
    )

    sectors = data.get('top_sectors') or []
    if sectors:
        lines.append(
            "- 涨停主线板块: " + '、'.join(f"{s['industry']}({s['limit_up_count']}家)" for s in sectors)
        )

    lines.append(
        f"- 情绪周期判定: 【{data.get('regime_label')}】({data.get('regime_code')}), "
        f"建议总仓位上限={data.get('suggested_max_position_pct')}%, "
        f"允许激进接力={'是' if data.get('allow_aggressive_relay') else '否'}"
    )
    ir = data.get('index_rsrs') or {}
    if ir.get('available'):
        lines.append(
            f"- 大盘 RSRS 阻力支撑强度(上证): 右偏分={ir.get('rsrs_right')} (β={ir.get('beta')}, R²={ir.get('r2')}) -> {ir.get('label')}"
        )
    lines.append(f"- 周期交易指导: {data.get('advice')}")
    lines.append('- 约束：仅基于上述客观数据推理，缺失指标明确标注缺失，禁止编造竞价/盘口数据。')
    return '\n'.join(lines)
