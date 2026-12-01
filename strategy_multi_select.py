#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""策略感知的多选一辩论上下文。"""

from typing import Any, Dict, List, Optional

from portfolio_service import A_SHARE_LOT_RULES


STRATEGY_PROFILES: Dict[str, Dict[str, Any]] = {
    'general': {
        'label': '通用多选一',
        'holding_horizon': '由账户风格决定，通常短线至中线',
        'entry_window': '不限特定时段',
        'exit_plan': '按个股逻辑、缠论结构止损与账户风控退出',
        'selection_focus': [
            '综合风险收益比与缠论结构位置',
            '与现有持仓的相关性与集中度',
            '可执行的买卖触发条件',
        ],
        'hard_constraints': [
            '必须给出相对最优主选标的（或明确判定全市场退潮建议空仓观望）',
            '若市场情绪处于退潮防御或所有候选均存在明显风险/盈亏比不足，允许且鼓励给出“空仓观望 / NO TRADE”结论',
            '不得建议卖出超过可卖数量，仓位必须符合总仓位上限与可用现金',
            A_SHARE_LOT_RULES,
        ],
        'decision_lens': '结合市场情绪周期比较候选的综合质量，宁缺毋滥',
        'preferred_agents': [
            '缠论结构Agent',
            '技术分析Agent',
            '资金流Agent',
            '行业对比Agent',
            '看空Agent',
        ],
        'report_sections': [
            '市场情绪周期与账户约束',
            '主选标的（或空仓观望结论）',
            '操作态度（可执行/等待触发/空仓观望）',
            '备选标的',
            '仓位与资金安排',
            '进出场计划',
            '风控与失效条件',
        ],
    },
    'chan': {
        'label': '缠论多周期共振',
        'holding_horizon': '3至10个交易日',
        'entry_window': '日线或30分钟二买/三买回踩企稳时分批介入',
        'exit_plan': '有效跌破中枢ZG/止损参考位无条件止损；次级别出现顶背驰或一卖分批止盈',
        'selection_focus': [
            '日线与30分钟缠论买卖点（3B/2B/1B）及中枢区间[ZD, ZG]',
            '回踩缩量与MACD面积背驰动力学质量',
            '是否处于强势主线板块及A股股性基因',
        ],
        'hard_constraints': [
            '必须优先检验结构止损位与目标空间的盈亏比（建议>=1.5:1）',
            '若候选触发三卖(3S)/顶背驰(1S)或大盘处于退潮期，允许直接建议空仓观望（NO TRADE）',
            '止损位必须锚定缠论中枢上沿ZG或关键分型低点',
            A_SHARE_LOT_RULES,
        ],
        'decision_lens': '优先选多周期共振纯度高、回踩不进中枢且盈亏比清晰的标的',
        'preferred_agents': [
            '缠论结构Agent',
            '技术分析Agent',
            '资金流Agent',
            '行业对比Agent',
            '看空Agent',
        ],
        'report_sections': [
            '市场情绪与缠论环境',
            '主选标的（含中枢与买卖点）',
            '操作态度（可执行/等待触发/空仓观望）',
            '备选标的',
            '仓位与分批计划',
            '进出场与结构止损计划',
            '背驰与失效条件',
        ],
    },
    'strong': {
        'label': '强势股接力',
        'holding_horizon': '1至3个交易日，偏超短接力',
        'entry_window': '确认强势延续或弱转强分歧转一致后再介入',
        'exit_plan': '次日冲高优先兑现；转弱立刻降仓，不恋战',
        'selection_focus': [
            '连板或早盘涨停带来的股性与辨识度',
            '市场情绪周期（炸板率、最高连板、跌停数）能否支撑接力',
            '分时VWAP承接与情绪退潮风险',
        ],
        'hard_constraints': [
            '若市场处于退潮防御期或冰点期（allow_aggressive_relay=False），必须果断建议空仓观望（NO TRADE），严禁逆势接飞刀',
            '高位加速但情绪分歧时，可列观察主选但操作态度须设为观望或仅极轻仓触发',
            '单票仓位从严，优先考虑T+1次日流动性与隔日风险',
            A_SHARE_LOT_RULES,
        ],
        'decision_lens': '仅在情绪允许时选核心辨识度标的；退潮期直接空仓避险',
        'preferred_agents': [
            '龙头分歧低吸Agent',
            '技术分析Agent',
            '资金流Agent',
            '舆情Agent',
            '看空Agent',
        ],
        'report_sections': [
            '情绪周期与接力环境',
            '主选标的（或空仓避险结论）',
            '操作态度（可执行/等待触发/空仓观望）',
            '备选标的',
            '仓位安排',
            '次日卖出/止损计划',
            '失效条件',
        ],
    },
    'four_lights': {
        'label': '四灯共振短线',
        'holding_horizon': '1至5个交易日',
        'entry_window': '三灯以上且量价资金共振时分批介入',
        'exit_plan': '达到目标或任一关键灯熄灭后减仓；最长持有不超过5个交易日',
        'selection_focus': [
            '趋势、动量、量价、资金四灯质量及缠论中枢位置',
            '是否只是反弹而非趋势确认',
            '持有期内的波动与回撤承受力',
        ],
        'hard_constraints': [
            '允许在退潮期或四灯质量普遍不足时建议空仓观望（NO TRADE）',
            '观察候选也可作为待触发观察标的，须写清入场触发条件',
            '缺少趋势确认时可建议轻仓或等待触发',
            A_SHARE_LOT_RULES,
        ],
        'decision_lens': '优先选灯数高且缠论结构无顶背驰、适合1至5日持有的标的',
        'preferred_agents': [
            '缠论结构Agent',
            '技术分析Agent',
            '资金流Agent',
            '行业对比Agent',
            '看空Agent',
        ],
        'report_sections': [
            '四灯与市场环境评估',
            '主选标的（或空仓观望结论）',
            '操作态度（可执行/等待触发/空仓观望）',
            '备选标的',
            '仓位与分批计划',
            '1至5日持有与退出计划',
            '风控与失效条件',
        ],
    },
    'overnight': {
        'label': '尾盘隔夜超短',
        'holding_horizon': '隔夜至次日早盘',
        'entry_window': '更适合14:20后复核执行，避免过早隔夜',
        'exit_plan': '次日集合竞价或开盘优先卖出；高开冲高乏力减仓，低开弱势直接止损',
        'selection_focus': [
            '次日竞价/开盘兑现概率',
            '涨停记忆与隔夜情绪延续',
            '尾盘承接与隔夜回撤风险',
        ],
        'hard_constraints': [
            '默认不做中线演绎，只评估隔夜到次日早盘',
            '若市场情绪退潮或隔夜赔率不佳，允许直接建议空仓观望（NO TRADE），严禁硬买',
            '仅在赔率明确时建议尾盘轻仓试错，并写清次日开盘退出纪律',
            A_SHARE_LOT_RULES,
        ],
        'decision_lens': '优先选隔夜赔率最好、次日最好卖的标的，退潮期直接空仓',
        'preferred_agents': [
            '技术分析Agent',
            '资金流Agent',
            '日内做T Agent',
            '舆情Agent',
            '看空Agent',
        ],
        'report_sections': [
            '隔夜情绪环境判断',
            '主选标的（或空仓观望结论）',
            '操作态度（可执行/等待触发/空仓观望）',
            '备选标的',
            '尾盘仓位安排',
            '次日竞价/开盘卖出计划',
            '隔夜风控与失效条件',
        ],
    },
}


def normalize_strategy_key(strategy: Optional[str]) -> str:
    key = str(strategy or 'general').strip().lower()
    return key if key in STRATEGY_PROFILES else 'general'


def build_strategy_profile(
    strategy: Optional[str] = None,
    candidate_lines: Optional[List[str]] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    key = normalize_strategy_key(strategy)
    base = dict(STRATEGY_PROFILES[key])
    profile = {
        'strategy': key,
        'label': base['label'],
        'holding_horizon': base['holding_horizon'],
        'entry_window': base['entry_window'],
        'exit_plan': base['exit_plan'],
        'selection_focus': list(base['selection_focus']),
        'hard_constraints': list(base['hard_constraints']),
        'decision_lens': base['decision_lens'],
        'preferred_agents': list(base['preferred_agents']),
        'report_sections': list(base['report_sections']),
        'candidate_summary': '\n'.join(candidate_lines or [])[:8000],
    }
    if extra:
        for field in (
            'holding_horizon',
            'entry_window',
            'exit_plan',
            'decision_lens',
            'candidate_summary',
            'label',
        ):
            value = extra.get(field)
            if value:
                profile[field] = value
        for field in ('selection_focus', 'hard_constraints', 'report_sections', 'preferred_agents'):
            value = extra.get(field)
            if isinstance(value, list) and value:
                profile[field] = value
    return profile


def format_strategy_brief(profile: Dict[str, Any]) -> str:
    focus = '\n'.join(f'- {item}' for item in profile.get('selection_focus') or [])
    constraints = '\n'.join(f'- {item}' for item in profile.get('hard_constraints') or [])
    sections = ' / '.join(profile.get('report_sections') or [])
    candidate_summary = profile.get('candidate_summary') or '无额外量化摘要'
    return '\n'.join([
        '【策略多选一约束】',
        f"策略：{profile.get('label')} ({profile.get('strategy')})",
        f"建议持有：{profile.get('holding_horizon')}",
        f"介入窗口：{profile.get('entry_window')}",
        f"退出计划：{profile.get('exit_plan')}",
        f"决策视角：{profile.get('decision_lens')}",
        '选择重点：',
        focus,
        '硬约束：',
        constraints,
        '选股纪律：优先评估市场情绪周期与结构盈亏比；允许建议“可执行买入 / 等待触发 / 空仓观望(NO TRADE)”，',
        '若市场处于退潮防御或所有候选性价比不足，请果断建议空仓观望，禁止为交差而强行买入。',
        f'交易单位：{A_SHARE_LOT_RULES}',
        f'最终报告必须覆盖：{sections}',
        '候选量化摘要：',
        candidate_summary,
        '所有Agent必须在上述策略周期内评估，不要用更长周期的逻辑覆盖策略假设。',
    ])


def build_strategy_multi_instruction(profile: Dict[str, Any]) -> str:
    return (
        f"This is a strategy-aware multi-stock selection for {profile.get('label')}. "
        f"Holding horizon: {profile.get('holding_horizon')}. "
        f"Exit plan: {profile.get('exit_plan')}. "
        "Compare the candidates strictly within this strategy horizon, Chan Theory structure, and the Market Regime Snapshot. "
        "You may choose ONE primary candidate (and at most ONE backup), OR explicitly recommend NO TRADE / 空仓观望 "
        "if the market regime is defensive (退潮/冰点) or no candidate has acceptable risk-reward. "
        "Never fabricate missing market/auction data."
    )


def build_strategy_decision_prompt(
    profile: Dict[str, Any],
    strategy_brief: str,
    combined_data: str,
    portfolio_context: str,
    transcript: str,
) -> str:
    sections = '\n'.join(
        f'{index}. {title}'
        for index, title in enumerate(profile.get('report_sections') or [], start=1)
    )
    return (
        "You are the final decision maker for a strategy-aware A-share multi-select task.\n"
        "Respect the Market Regime Snapshot, strategy holding horizon, Chan Theory structural levels, and exit plan above all.\n"
        "You may name ONE primary candidate (and optional backup) with clear action stance (可执行买入 / 挂单低吸 / 右侧突破触发), "
        "OR recommend 空仓等待条件触发 ONLY when the market regime is extreme panic (跌停潮) and every candidate shows top-divergence/breakdown.\n"
        "Avoid lazy '观望/不操作' answers: whenever a candidate holds key Chan support, prefer specifying an exact pullback buy zone, "
        "trial position size (10%-20%), and tight stop-loss instead.\n\n"
        f"{strategy_brief}\n\n"
        f"Candidates:\n{combined_data}\n\n"
        f"{portfolio_context}\n\n"
        f"Debate Transcript:\n{transcript}\n\n"
        "Output a Chinese Markdown report with these sections:\n"
        f"{sections}\n\n"
        "If selecting a stock, include: code, name, Chan structure/strategy rationale, action stance, "
        "entry range, suggested position percentage and amount, structural stop loss, take profit, "
        "exact sell timing, validity period and invalidation conditions. If recommending 空仓观望, explain why and list re-entry conditions. "
        "Quantity suggestions must follow A-share lot rules: 1 lot = 100 shares; "
        "never suggest odd lots like 50 shares except when clearing remaining odd shares."
    )
