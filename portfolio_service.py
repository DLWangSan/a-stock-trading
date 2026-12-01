#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""持仓、交易画像及 AI 上下文服务。"""

from datetime import datetime
from typing import Optional

from data_fetchers import get_realtime_data
from db import get_config, set_config
from models import Position, TradingProfile, Watchlist


STYLE_META = {
    'ultra_short': {
        'label': '超短线',
        'horizon': '盘中至2个交易日',
        'focus': '真实分钟量价、VWAP、盘口强弱、板块情绪与即时止损',
    },
    'short': {
        'label': '短线',
        'horizon': '3至20个交易日',
        'focus': '趋势、量价、资金、题材持续性与关键支撑阻力',
    },
    'medium': {
        'label': '中线',
        'horizon': '1至6个月',
        'focus': '日周趋势、盈利变化、行业景气与估值修复',
    },
    'long': {
        'label': '长线',
        'horizon': '6个月以上',
        'focus': '商业质量、长期盈利、估值安全边际与投资逻辑',
    },
}

RISK_LEVELS = {'conservative', 'balanced', 'aggressive'}

# A股交易单位：1手 = 100股
LOT_SIZE = 100

# A股买入/卖出费用参数（卖出含万五印花税+佣金，买入仅佣金）
BUY_FEE_RATE = 0.00025
SELL_FEE_RATE = 0.00075
SELL_FEE_MIN = 5.0
BUY_FEE_MIN = 5.0

A_SHARE_LOT_RULES = (
    'A股交易单位：1手=100股。买入/加仓建议数量必须按手（100的整数倍），且至少1手；'
    '减仓/做T卖出除“一次性清掉全部可卖（含不足1手零股）”外，也必须按手，'
    '禁止出现50股、30股这类非整手建议；数量表述优先用手（如2手=200股）。'
)


def calc_buy_fee(price: float, quantity: int) -> float:
    """计算买入手续费：成交额 * 万2.5，最低5元。"""
    amount = float(price) * int(quantity)
    if amount <= 0:
        return 0.0
    return round(max(amount * BUY_FEE_RATE, BUY_FEE_MIN), 2)


def calc_sell_fee(price: float, quantity: int) -> float:
    """计算卖出综合费用（含印花税与佣金）：成交额 * 万7.5，最低5元。"""
    amount = float(price) * int(quantity)
    if amount <= 0:
        return 0.0
    return round(max(amount * SELL_FEE_RATE, SELL_FEE_MIN), 2)


def _scope_user(query, model, user_id: Optional[int]):
    if user_id is not None:
        return query.filter(model.user_id == user_id)
    return query


def sync_t1_available_quantities(db, today: Optional[datetime] = None, user_id: Optional[int] = None) -> int:
    """跨交易日自动执行 T+1 可卖数量解冻（把前一日以前买入的持仓解锁为可卖）。"""
    now = today or datetime.now()
    today_str = now.strftime('%Y-%m-%d')
    last_sync = get_config(db, 'last_t1_sync_date', user_id=user_id)
    if last_sync == today_str:
        return 0

    unlocked = 0
    for pos in _scope_user(db.query(Position), Position, user_id).all():
        ref_dt = pos.updated_at or pos.created_at
        if last_sync is not None and last_sync < today_str and (ref_dt is None or ref_dt.strftime('%Y-%m-%d') < today_str):
            if pos.available_quantity < pos.quantity:
                pos.available_quantity = pos.quantity
                unlocked += 1
        elif last_sync is None and ref_dt is not None and ref_dt.strftime('%Y-%m-%d') < today_str:
            if pos.available_quantity < pos.quantity:
                pos.available_quantity = pos.quantity
                unlocked += 1

    set_config(db, 'last_t1_sync_date', today_str, user_id=user_id)
    if unlocked:
        db.commit()
    return unlocked


def apply_buy_trade(
    db,
    code: str,
    quantity: int,
    price: float,
    name: Optional[str] = None,
    target_price: Optional[float] = None,
    stop_loss_price: Optional[float] = None,
    thesis: str = '',
    user_id: Optional[int] = None,
) -> dict:
    """执行买入（遵循A股100股整手与T+1锁仓：当日买入不增加今日可卖数量）。"""
    code = str(code).strip()
    if not code.isdigit() or len(code) != 6:
        raise ValueError('股票代码必须是6位数字')
    quantity = int(quantity)
    price = float(price)
    if quantity <= 0 or quantity % LOT_SIZE != 0:
        raise ValueError(f'买入数量必须是{LOT_SIZE}股的整数倍（至少1手）')
    if price <= 0:
        raise ValueError('买入价格必须大于0')

    sync_t1_available_quantities(db, user_id=user_id)
    profile = get_or_create_profile(db, user_id=user_id)
    gross = round(price * quantity, 2)
    fee = calc_buy_fee(price, quantity)
    total_cost_cash = round(gross + fee, 2)
    available_cash = float(profile.available_cash or 0.0)
    if total_cost_cash > available_cash + 1e-6:
        raise ValueError(f'可用现金不足（需 ¥{total_cost_cash:.2f}，当前可用 ¥{available_cash:.2f}）')

    position = _scope_user(db.query(Position).filter(Position.code == code), Position, user_id).first()
    if position is None:
        resolved_name = (name or '').strip()
        if not resolved_name:
            realtime = get_realtime_data(code)
            resolved_name = (realtime or {}).get('name') or code
        position = Position(
            user_id=user_id,
            code=code,
            name=resolved_name,
            quantity=quantity,
            available_quantity=0,  # T+1：当日新开仓不可当日卖出
            avg_cost=round(total_cost_cash / quantity, 4),
            opened_at=datetime.now(),
            target_price=target_price,
            stop_loss_price=stop_loss_price,
            thesis=(thesis or '').strip(),
        )
        db.add(position)
    else:
        old_cost = float(position.avg_cost) * int(position.quantity)
        new_qty = int(position.quantity) + quantity
        position.avg_cost = round((old_cost + total_cost_cash) / new_qty, 4)
        position.quantity = new_qty
        # available_quantity 保持不变（T+1约束）
        if target_price is not None:
            position.target_price = target_price
        if stop_loss_price is not None:
            position.stop_loss_price = stop_loss_price
        if thesis:
            position.thesis = thesis.strip()

    if not _scope_user(db.query(Watchlist).filter(Watchlist.code == code), Watchlist, user_id).first():
        db.add(Watchlist(user_id=user_id, code=code, name=position.name))

    profile.available_cash = round(max(0.0, available_cash - total_cost_cash), 2)
    db.commit()
    db.refresh(position)
    db.refresh(profile)

    return {
        'position': serialize_position(position),
        'trade': {
            'code': position.code,
            'name': position.name,
            'quantity': quantity,
            'price': price,
            'gross_amount': gross,
            'fee': fee,
            'total_cash_spent': total_cost_cash,
            'new_avg_cost': position.avg_cost,
            'total_quantity': position.quantity,
            'available_quantity': position.available_quantity,
            'available_cash': profile.available_cash,
        },
    }


def validate_sell_quantity(quantity: int, available_quantity: int, total_quantity: Optional[int] = None) -> int:
    """
    校验卖出数量：
    - 卖出全部可卖（含零股清仓）允许
    - 部分卖出必须按手，至少1手（100股）
    """
    quantity = int(quantity)
    available_quantity = int(available_quantity)
    if quantity <= 0:
        raise ValueError('卖出数量必须大于0')
    if available_quantity <= 0:
        raise ValueError('今日无可卖数量')
    if quantity > available_quantity:
        raise ValueError(f'卖出数量不能超过今日可卖 {available_quantity} 股')
    if total_quantity is not None and quantity > int(total_quantity):
        raise ValueError(f'卖出数量不能超过总持仓 {int(total_quantity)} 股')
    if quantity == available_quantity:
        return quantity
    if quantity < LOT_SIZE:
        raise ValueError(
            f'部分卖出至少1手（{LOT_SIZE}股）；不足1手请一次性卖出全部可卖 {available_quantity} 股'
        )
    if quantity % LOT_SIZE != 0:
        raise ValueError(f'部分卖出数量必须是{LOT_SIZE}股的整数倍（按手卖出）')
    return quantity


def apply_sell_trade(db, position: Position, quantity: int, price: float, user_id: Optional[int] = None) -> dict:
    """
    执行卖出：
    - 扣减总持仓与今日可卖
    - 剩余持仓成本价不变
    - 现金增加 = 成交额 - 手续费
    - 卖光则删除持仓
    """
    quantity = validate_sell_quantity(
        quantity,
        position.available_quantity,
        position.quantity,
    )
    price = float(price)
    if price <= 0:
        raise ValueError('卖出价格必须大于0')

    owner_id = user_id if user_id is not None else position.user_id
    profile = get_or_create_profile(db, user_id=owner_id)
    code = position.code
    name = position.name
    avg_cost = position.avg_cost
    gross = round(price * quantity, 2)
    fee = calc_sell_fee(price, quantity)
    net = round(gross - fee, 2)
    cost_basis = round(avg_cost * quantity, 2)
    realized_pnl = round(net - cost_basis, 2)

    remaining_qty = position.quantity - quantity
    remaining_available = position.available_quantity - quantity
    deleted = False
    if remaining_qty <= 0:
        db.delete(position)
        deleted = True
    else:
        position.quantity = remaining_qty
        position.available_quantity = remaining_available

    profile.available_cash = round(max(0.0, (profile.available_cash or 0.0) + net), 2)
    db.commit()
    if not deleted:
        db.refresh(position)
    db.refresh(profile)

    return {
        'deleted': deleted,
        'position': None if deleted else serialize_position(position),
        'trade': {
            'code': code,
            'name': name,
            'quantity': quantity,
            'price': price,
            'gross_amount': gross,
            'fee_rate': SELL_FEE_RATE,
            'fee_min': SELL_FEE_MIN,
            'fee': fee,
            'net_amount': net,
            'cost_basis': cost_basis,
            'realized_pnl': realized_pnl,
            'remaining_quantity': 0 if deleted else remaining_qty,
            'available_cash': profile.available_cash,
        },
    }


def get_or_create_profile(db, user_id: Optional[int] = None) -> TradingProfile:
    if user_id is not None:
        profile = db.query(TradingProfile).filter(TradingProfile.user_id == user_id).first()
        if profile:
            return profile
        profile = TradingProfile(user_id=user_id)
        db.add(profile)
        db.commit()
        db.refresh(profile)
        return profile
    profile = db.query(TradingProfile).filter(TradingProfile.user_id.is_(None)).first()
    if not profile:
        profile = db.query(TradingProfile).first()
    if profile:
        return profile
    profile = TradingProfile()
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def serialize_profile(profile: TradingProfile) -> dict:
    meta = STYLE_META.get(profile.style, STYLE_META['short'])
    return {
        'style': profile.style,
        'style_label': meta['label'],
        'holding_horizon': meta['horizon'],
        'focus': meta['focus'],
        'risk_level': profile.risk_level,
        'max_single_position_pct': profile.max_single_position_pct,
        'max_total_position_pct': profile.max_total_position_pct,
        'default_stop_loss_pct': profile.default_stop_loss_pct,
        'default_take_profit_pct': profile.default_take_profit_pct,
        'available_cash': profile.available_cash or 0,
        'allow_intraday_t': profile.allow_intraday_t,
        'notes': profile.notes or '',
        'updated_at': profile.updated_at.isoformat() if profile.updated_at else None,
    }


def serialize_position(position: Position, realtime: Optional[dict] = None) -> dict:
    current_price = realtime.get('current_price') if realtime else None
    market_value = current_price * position.quantity if current_price is not None else None
    cost_value = position.avg_cost * position.quantity
    profit = market_value - cost_value if market_value is not None else None
    profit_pct = (
        (current_price - position.avg_cost) / position.avg_cost * 100
        if current_price is not None and position.avg_cost > 0
        else None
    )
    return {
        'id': position.id,
        'code': position.code,
        'name': (realtime or {}).get('name') or position.name or position.code,
        'quantity': position.quantity,
        'available_quantity': position.available_quantity,
        'avg_cost': position.avg_cost,
        'opened_at': position.opened_at.isoformat() if position.opened_at else None,
        'target_price': position.target_price,
        'stop_loss_price': position.stop_loss_price,
        'thesis': position.thesis or '',
        'notes': position.notes or '',
        'current_price': current_price,
        'change_percent': (realtime or {}).get('change_percent'),
        'market_value': market_value,
        'cost_value': cost_value,
        'profit': profit,
        'profit_pct': profit_pct,
        'updated_at': position.updated_at.isoformat() if position.updated_at else None,
    }


def build_portfolio_snapshot(db, user_id: Optional[int] = None) -> dict:
    """获取含实时价格、仓位比例和账户汇总的组合快照。"""
    sync_t1_available_quantities(db, user_id=user_id)
    profile = get_or_create_profile(db, user_id=user_id)
    positions = _scope_user(db.query(Position), Position, user_id).order_by(Position.updated_at.desc()).all()
    rows = []
    for position in positions:
        try:
            realtime = get_realtime_data(position.code)
        except Exception:
            realtime = None
        rows.append(serialize_position(position, realtime))

    total_cost = sum(item['cost_value'] for item in rows)
    known_market_value = sum(
        item['market_value'] for item in rows if item['market_value'] is not None
    )
    market_data_complete = all(item['market_value'] is not None for item in rows)
    available_cash = max(0.0, profile.available_cash or 0.0)
    total_assets = available_cash + known_market_value
    total_profit = known_market_value - total_cost if market_data_complete else None
    total_position_pct = (
        known_market_value / total_assets * 100 if total_assets > 0 else 0.0
    )
    max_position_value = total_assets * profile.max_total_position_pct / 100
    remaining_position_capacity = max(0.0, max_position_value - known_market_value)

    for item in rows:
        item['position_pct'] = (
            item['market_value'] / total_assets * 100
            if item['market_value'] is not None and total_assets > 0
            else None
        )

    return {
        'profile': profile,
        'positions': rows,
        'summary': {
            'position_count': len(rows),
            'total_cost': total_cost,
            'total_market_value': known_market_value if rows else 0.0,
            'market_data_complete': market_data_complete,
            'total_profit': total_profit,
            'total_profit_pct': (
                total_profit / total_cost * 100
                if total_profit is not None and total_cost > 0
                else None
            ),
            'available_cash': available_cash,
            'total_assets': total_assets,
            'total_position_pct': total_position_pct,
            'remaining_position_capacity': remaining_position_capacity,
            'available_for_new_position': min(available_cash, remaining_position_capacity),
        },
    }


def build_ai_portfolio_context(db, code: Optional[str] = None, user_id: Optional[int] = None) -> str:
    """生成给 LLM 使用的确定性持仓/风格上下文。"""
    snapshot = build_portfolio_snapshot(db, user_id=user_id)
    profile = snapshot['profile']
    profile_data = serialize_profile(profile)
    positions = snapshot['positions']
    summary = snapshot['summary']

    lines = [
        '【用户交易上下文】',
        f"交易风格: {profile_data['style_label']} ({profile_data['holding_horizon']})",
        f"风险偏好: {profile.risk_level}",
        f"分析重点: {profile_data['focus']}",
        f"单票最大仓位: {profile.max_single_position_pct:.1f}%",
        f"总仓位上限: {profile.max_total_position_pct:.1f}%",
        f"默认止损/止盈: {profile.default_stop_loss_pct:.1f}% / {profile.default_take_profit_pct:.1f}%",
        f"允许日内做T: {'是' if profile.allow_intraday_t else '否'}",
        '【账户资金（勿混淆）】',
        f"可用现金(账户现金余额): {summary['available_cash']:.2f}元",
        f"持仓市值: {summary['total_market_value']:.2f}元",
        f"估算总资产(=可用现金+持仓市值): {summary['total_assets']:.2f}元",
        f"当前总仓位: {summary['total_position_pct']:.1f}%",
        f"总仓位上限下剩余容量: {summary['remaining_position_capacity']:.2f}元",
        (
            f"受总仓位约束后的可新开仓额度(=min(可用现金, 剩余容量)): "
            f"{summary['available_for_new_position']:.2f}元"
        ),
        '注意: “可新开仓额度”不是可用现金；可用现金以“可用现金(账户现金余额)”为准。',
    ]
    if not summary['market_data_complete']:
        lines.append('注意: 部分持仓实时行情缺失，组合市值与仓位为不完整估算。')
    if profile.notes:
        lines.append(f"用户补充: {profile.notes}")

    if not positions:
        lines.append('当前没有已录入持仓。请以观察/建仓建议为主，不要虚构持仓数量。')
    else:
        lines.append('当前持仓:')
        for item in positions:
            opened_at = datetime.fromisoformat(item['opened_at']) if item['opened_at'] else None
            holding_days = (datetime.now() - opened_at).days if opened_at else None
            days_text = f'{holding_days}天' if holding_days is not None else '未知'
            target_mark = ' [当前分析标的]' if code and item['code'] == code else ''
            lots = item['quantity'] / LOT_SIZE
            avail_lots = item['available_quantity'] / LOT_SIZE
            lines.append(
                f"- {item['name']}({item['code']}){target_mark}: "
                f"总持仓{item['quantity']}股({lots:g}手), "
                f"今日可卖{item['available_quantity']}股({avail_lots:g}手), 成本{item['avg_cost']:.2f}, "
                f"现价{item['current_price'] if item['current_price'] is not None else '缺失'}, "
                f"浮盈亏{item['profit_pct'] if item['profit_pct'] is not None else '缺失'}%, "
                f"仓位{item['position_pct'] if item['position_pct'] is not None else '缺失'}%, "
                f"持有{days_text}, 目标价{item['target_price'] if item['target_price'] is not None else '未设'}, "
                f"止损价{item['stop_loss_price'] if item['stop_loss_price'] is not None else '未设'}"
            )
            if item['thesis']:
                lines.append(f"  持仓逻辑: {item['thesis']}")
        if code and not any(item['code'] == code for item in positions):
            lines.append(f'当前分析标的 {code} 尚未持有，应按新开仓约束计算。')

    lines.extend([
        '输出要求:',
        '- 给出明确动作：买入/加仓/持有/减仓/清仓/做T/暂不交易。',
        '- 必须给出价格区间、建议数量或仓位、止损、止盈、建议有效期和失效条件。',
        f'- {A_SHARE_LOT_RULES}',
        '- 按仓位百分比换算股数时，必须向下取整到整手；若折合不足1手，应改为观望或说明资金不够开仓。',
        '- A股实行T+1；做T卖出数量不得超过“今日可卖”数量。',
        '- 明确不等于强制交易；证据不足时可暂不交易，但必须写出等待的触发条件。',
    ])
    return '\n'.join(lines)
