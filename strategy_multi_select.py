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
        'label': '缠论趋势低吸',
        'holding_horizon': '3至6个交易日',
        'entry_window': 'MA20>MA60多头护航下，出现二买/三买/中枢支撑且当日不追高(-4.5%~+2.0%)时低吸',
        'exit_plan': '有效跌破中枢ZG/止损参考位止损；次级别冲高反抽或第4日收盘(T+3)前后分批兑现',
        'selection_focus': [
            'MA20>MA60多头格局下的日线/30分钟2B/3B/中枢支撑结构位置',
            '是否处于缩量不追高的回踩承接带(-4.5%~+2.0%)',
            'RSRS右偏强度与盈亏比是否清晰',
        ],
        'hard_constraints': [
            '必须优先检验结构止损位与目标空间的盈亏比（建议>=1.5:1）',
            '禁止在偏离均线过远的大阳线上追高',
            '止损位必须锚定缠论中枢上沿ZG或关键分型低点',
            A_SHARE_LOT_RULES,
        ],
        'decision_lens': '优先选MA20>MA60保护下、不追高回踩2B/3B支撑位且RSRS未转弱的标的',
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
        'label': '龙头首阴低吸',
        'holding_horizon': '2至3个交易日（优选T+2反抽兑现）',
        'entry_window': '近10日有涨停基因且MA20向上，今日缩量回踩均线(-5.5%~-0.8%)时低吸',
        'exit_plan': '优选持有至第3天(T+2)反抽高抛兑现；有效跌破MA20或极端止损线无条件离场',
        'selection_focus': [
            '近10日涨停记忆带来的股性辨识度与资金记忆',
            '今日是否属于良性分歧首阴回踩(-5.5%~+1.0%)而非高位放量接力',
            'MA20支撑有效性及分时承接力度',
        ],
        'hard_constraints': [
            '严禁在高开暴涨(>5%)位置盲目追高接力，优先围绕首阴回踩均线低吸',
            '关注次日/第三日反抽修复概率与止损空间',
            '单票仓位从严，遵循T+1与整手约束',
            A_SHARE_LOT_RULES,
        ],
        'decision_lens': '专选具备涨停基因、今日缩量首阴回踩MA20支撑且次日反抽赔率最高的标的',
        'preferred_agents': [
            '龙头分歧低吸Agent',
            '技术分析Agent',
            '资金流Agent',
            '舆情Agent',
            '看空Agent',
        ],
        'report_sections': [
            '情绪周期与首阴低吸环境',
            '主选标的（或等待触发结论）',
            '操作态度（可执行/等待触发/结构破位回避）',
            '备选标的',
            '仓位安排',
            'T+1/T+2反抽卖出与止损计划',
            '失效条件',
        ],
    },
    'four_lights': {
        'label': '黄金坑乖离四灯低吸',
        'holding_horizon': '2至7个交易日',
        'entry_window': 'MA60走平/向上护航下，捕捉短线超跌乖离(BIAS10<=-3.0%/RSI<=44)与缩量企稳买点',
        'exit_plan': '反抽至MA10/8%止盈带分批兑现，跌破-6%结构止损或持有满7日平仓',
        'selection_focus': [
            '长期MA60是否稳健护航（避免阴跌破位股）',
            '短线超跌乖离程度(BIAS10/RSI)与下影企稳CLV承接质量',
            '是否呈现缩量洗盘或资金净流入保护',
        ],
        'hard_constraints': [
            '剔除追高多头加速股，严格围绕黄金坑超跌低吸',
            '需明确挂单低吸价格区间、止盈目标与-6%防线',
            A_SHARE_LOT_RULES,
        ],
        'decision_lens': '优先选底线趋势完好(MA60向上)、短线乖离超跌充分且下影缩量企稳的标的',
        'preferred_agents': [
            '缠论结构Agent',
            '技术分析Agent',
            '资金流Agent',
            '行业对比Agent',
            '看空Agent',
        ],
        'report_sections': [
            '黄金坑四灯与市场环境评估',
            '主选标的',
            '操作态度（可执行/等待触发/结构破位回避）',
            '备选标的',
            '仓位与分批计划',
            '2至7日反抽修复退出计划',
            '风控与失效条件',
        ],
    },
    'overnight': {
        'label': '尾盘超跌反转',
        'holding_horizon': '尾盘低吸 · 持有1至2个交易日',
        'entry_window': '14:25后确认MA20>MA60且处于-5.5%~-1.5%洗盘区间再低吸',
        'exit_plan': '次日早盘冲高减半，其余优选持有至T+2收盘高抛兑现，跌破MA60严格止损',
        'selection_focus': [
            'MA20>MA60中期上升结构是否完整',
            '当日急跌(-5.5%~-1.5%)是否属于缩量洗盘而非放量砸盘出货',
            '尾盘CLV承接与次日/T+2反抽修复赔率',
        ],
        'hard_constraints': [
            '严禁在尾盘追涨当天大阳线，仅在强趋势急跌洗盘带低吸',
            '跌破60日生命线或恐慌放量破位时果断放弃或止损',
            A_SHARE_LOT_RULES,
        ],
        'decision_lens': '优先选多头趋势完好、尾盘缩量急跌不破MA60且次日/T+2反抽概率最高标的',
        'preferred_agents': [
            '技术分析Agent',
            '资金流Agent',
            '日内做T Agent',
            '舆情Agent',
            '看空Agent',
        ],
        'report_sections': [
            '尾盘超跌情绪环境判断',
            '主选标的',
            '操作态度（可执行/等待触发/结构破位回避）',
            '备选标的',
            '尾盘仓位安排',
            '次日与T+2反抽卖出计划',
            '风控与失效条件',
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
