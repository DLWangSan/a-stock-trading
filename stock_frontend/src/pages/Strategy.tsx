import { useQuery, useQueryClient } from '@tanstack/react-query';
import { stockAPI } from '../services/api';
import { Link, useNavigate } from 'react-router-dom';
import { useEffect, useRef, useState } from 'react';
import LoadingSpinner from '../components/LoadingSpinner';
import { getDefaultAgentIds, STRATEGY_LABELS } from '../utils/agentSelection';
import type {
  BacktestResult,
  ChanCandidate,
  ChanScan,
  FourLightsCandidate,
  FourLightsRun,
  FourLightsScan,
  MarketRegime,
  OvernightCandidate,
  OvernightScan,
} from '../services/api';

interface StrongStock {
  code: string;
  name: string;
  t1_limit_time: string;
  t2_limit_time: string;
  consecutive_days: number;
  break_count: number;
  industry: string;
  current_price: number | null;
  change_percent: number | null;
  volume: number | null;
  amount: number | null;
  score: number;
  rank: number;
  eligible: boolean;
  recommended: boolean;
  score_reasons: string[];
  risk_flags: string[];
  hard_filter_reasons: string[];
}

interface StrongStocksResponse {
  strategy: string;
  description: string;
  params: {
    limit_time: string;
  };
  trade_dates: {
    T: string;
    'T-1': string;
    'T-2': string;
  };
  count: number;
  recommended_count: number;
  stocks: StrongStock[];
}

const TIME_OPTIONS = [
  '09:30', '09:45', '10:00', '10:15', '10:30', '10:45',
  '11:00', '11:15', '11:30', '13:00', '13:30', '14:00', '14:30', '15:00'
];

export default function Strategy() {
  const [activeStrategy, setActiveStrategy] = useState<'chan' | 'strong' | 'four_lights' | 'overnight'>('strong');
  const [limitTime, setLimitTime] = useState('11:30');
  const [chanSession, setChanSession] = useState<'auto' | 'morning' | 'afternoon'>('auto');
  const [chanData, setChanData] = useState<ChanScan | null>(null);
  const [chanScanning, setChanScanning] = useState(false);
  const [chanError, setChanError] = useState<string | null>(null);
  const [fourLightsSession, setFourLightsSession] = useState<'auto' | 'morning' | 'afternoon'>('auto');
  const [fourLightsData, setFourLightsData] = useState<FourLightsScan | null>(null);
  const [fourLightsScanning, setFourLightsScanning] = useState(false);
  const [fourLightsError, setFourLightsError] = useState<string | null>(null);
  const [overnightData, setOvernightData] = useState<OvernightScan | null>(null);
  const [overnightScanning, setOvernightScanning] = useState(false);
  const [overnightError, setOvernightError] = useState<string | null>(null);
  const [backtestCodes, setBacktestCodes] = useState('600519,000001,300750');
  const [backtestStrategy, setBacktestStrategy] = useState<'chan' | 'four_lights' | 'overnight' | 'strong_stocks'>('chan');
  const [backtestSignalMode, setBacktestSignalMode] = useState<'2b_3b' | '3b' | '2b' | 'all'>('2b_3b');
  const [backtestExitTiming, setBacktestExitTiming] = useState<'auto' | 't1_open' | 't1_close' | 't2_open' | 't2_close' | 't3_close' | 'trailing'>('t3_close');
  const [backtestDays, setBacktestDays] = useState<90 | 180 | 360>(180);
  const [backtestUseRsrs, setBacktestUseRsrs] = useState(true);
  const [backtestLoading, setBacktestLoading] = useState(false);
  const [backtestError, setBacktestError] = useState<string | null>(null);
  const [backtestResult, setBacktestResult] = useState<BacktestResult | null>(null);
  const [selectedCodes, setSelectedCodes] = useState<string[]>([]);
  const [showMultiModal, setShowMultiModal] = useState(false);
  const [selectedAgentIds, setSelectedAgentIds] = useState<number[]>([]);
  const [multiMode, setMultiMode] = useState<'fast' | 'balanced' | 'deep'>('fast');
  const [multiError, setMultiError] = useState<string | null>(null);
  const [addingMap, setAddingMap] = useState<Record<string, boolean>>({});
  const [addedMap, setAddedMap] = useState<Record<string, boolean>>({});
  const navigate = useNavigate();
  const prevShowMultiModalRef = useRef(false);

  const { data: regimeData, refetch: refetchRegime, isFetching: regimeFetching } = useQuery<MarketRegime>({
    queryKey: ['market-regime'],
    queryFn: () => stockAPI.getMarketRegime(false),
    staleTime: 60000,
  });

  const { data, isLoading, error, refetch, isFetching } = useQuery<StrongStocksResponse>({
    queryKey: ['strong-stocks', limitTime],
    queryFn: () => stockAPI.getStrongStocks(limitTime),
    refetchInterval: 60000, // 每分钟刷新一次
    enabled: activeStrategy === 'strong',
  });

  const { data: chanHistory = [], refetch: refetchChanHistory } = useQuery<FourLightsRun[]>({
    queryKey: ['chan-history'],
    queryFn: () => stockAPI.getChanHistory(10),
    enabled: activeStrategy === 'chan',
  });

  const { data: fourLightsHistory = [], refetch: refetchFourLightsHistory } = useQuery<FourLightsRun[]>({
    queryKey: ['four-lights-history'],
    queryFn: () => stockAPI.getFourLightsHistory(10),
    enabled: activeStrategy === 'four_lights',
  });

  const { data: overnightHistory = [], refetch: refetchOvernightHistory } = useQuery<FourLightsRun[]>({
    queryKey: ['overnight-history'],
    queryFn: () => stockAPI.getOvernightHistory(10),
    enabled: activeStrategy === 'overnight',
  });

  const { data: agents, isLoading: agentsLoading } = useQuery({
    queryKey: ['agents', 'enabled'],
    queryFn: () => stockAPI.getAgents(true),
    enabled: showMultiModal,
  });

  useEffect(() => {
    if (showMultiModal && !prevShowMultiModalRef.current && agents && agents.length > 0) {
      setSelectedAgentIds(getDefaultAgentIds(agents, 5, activeStrategy));
    }
    prevShowMultiModalRef.current = showMultiModal;
  }, [showMultiModal, agents, activeStrategy]);

  const formatNumber = (num: number | null | undefined): string => {
    if (num === null || num === undefined) return '-';
    if (num >= 100000000) {
      return (num / 100000000).toFixed(2) + '亿';
    } else if (num >= 10000) {
      return (num / 10000).toFixed(2) + '万';
    }
    return num.toFixed(2);
  };

  // 格式化涨停时间显示（将092500转为09:25:00）
  const formatLimitTime = (time: string | null | undefined): string => {
    if (!time) return '-';
    const str = String(time);
    if (str.includes(':')) return str;
    if (str.length === 6) {
      return `${str.slice(0, 2)}:${str.slice(2, 4)}:${str.slice(4, 6)}`;
    } else if (str.length === 5) {
      return `0${str.slice(0, 1)}:${str.slice(1, 3)}:${str.slice(3, 5)}`;
    }
    return str;
  };

  const toggleSelectCode = (code: string) => {
    setSelectedCodes((prev) =>
      prev.includes(code) ? prev.filter((c) => c !== code) : [...prev, code]
    );
  };

  const activeStocksCodes: string[] = (
    activeStrategy === 'chan'
      ? chanData?.stocks.map((s) => s.code)
      : activeStrategy === 'strong'
        ? data?.stocks.map((s) => s.code)
        : activeStrategy === 'four_lights'
          ? fourLightsData?.stocks.map((s) => s.code)
          : overnightData?.stocks.map((s) => s.code)
  ) || [];

  const allSelected =
    activeStocksCodes.length > 0 && activeStocksCodes.every((code) => selectedCodes.includes(code));

  const handleSelectAll = () => {
    setSelectedCodes(activeStocksCodes);
  };

  const handleClearSelection = () => {
    setSelectedCodes([]);
  };

  const handleScanChan = async () => {
    setChanScanning(true);
    setChanError(null);
    setSelectedCodes([]);
    try {
      const result = await stockAPI.scanChanStrategy(chanSession);
      setChanData(result);
      setSelectedCodes(result.stocks.map((stock) => stock.code));
      await refetchChanHistory();
      await refetchRegime();
    } catch (e) {
      setChanError(e instanceof Error ? e.message : '缠论共振策略扫描失败');
    } finally {
      setChanScanning(false);
    }
  };

  const handleSelectBacktestStrategy = (nextStrategy: 'chan' | 'four_lights' | 'overnight' | 'strong_stocks') => {
    setBacktestStrategy(nextStrategy);
    if (nextStrategy === 'overnight' || nextStrategy === 'strong_stocks') {
      setBacktestExitTiming('t2_close');
    } else if (nextStrategy === 'chan') {
      setBacktestExitTiming('t3_close');
    } else {
      setBacktestExitTiming('trailing');
    }
  };

  const handleRunBacktest = async () => {
    const codes = backtestCodes
      .split(/[,，\s]+/)
      .map((s) => s.trim())
      .filter((s) => /^\d{6}$/.test(s));
    if (codes.length === 0) {
      setBacktestError('请输入至少1个6位A股代码');
      return;
    }
    setBacktestLoading(true);
    setBacktestError(null);
    try {
      const res = await stockAPI.runBacktest({
        codes,
        strategy: backtestStrategy,
        days: backtestDays,
        take_profit_pct: 18,
        max_hold_days: 20,
        signal_mode: backtestStrategy === 'chan' ? backtestSignalMode : undefined,
        exit_timing: backtestExitTiming,
        use_rsrs_filter: backtestUseRsrs,
      });
      setBacktestResult(res);
    } catch (e) {
      setBacktestError(e instanceof Error ? e.message : '回测执行失败');
    } finally {
      setBacktestLoading(false);
    }
  };

  const handleScanFourLights = async () => {
    setFourLightsScanning(true);
    setFourLightsError(null);
    setSelectedCodes([]);
    try {
      const result = await stockAPI.scanFourLights(fourLightsSession);
      setFourLightsData(result);
      setSelectedCodes(result.stocks.map((stock) => stock.code));
      await refetchFourLightsHistory();
    } catch (e) {
      setFourLightsError(e instanceof Error ? e.message : '四灯策略扫描失败');
    } finally {
      setFourLightsScanning(false);
    }
  };

  const handleScanOvernight = async () => {
    setOvernightScanning(true);
    setOvernightError(null);
    setSelectedCodes([]);
    try {
      const result = await stockAPI.scanOvernight();
      setOvernightData(result);
      setSelectedCodes(result.stocks.map((stock) => stock.code));
      await refetchOvernightHistory();
    } catch (e) {
      setOvernightError(e instanceof Error ? e.message : '隔夜策略扫描失败');
    } finally {
      setOvernightScanning(false);
    }
  };

  const handleAddWatchlist = async (code: string, name: string) => {
    if (addingMap[code]) return;
    setAddingMap((prev) => ({ ...prev, [code]: true }));
    try {
      await stockAPI.addWatchlist(code, name);
      setAddedMap((prev) => ({ ...prev, [code]: true }));
    } catch (e) {
      console.error('加入自选失败:', e);
      alert('加入自选失败');
    } finally {
      setAddingMap((prev) => ({ ...prev, [code]: false }));
    }
  };

  const handleOpenMulti = () => {
    if (selectedCodes.length < 2) {
      setMultiError('请至少勾选2只股票');
      return;
    }
    setMultiError(null);
    setShowMultiModal(true);
  };

  const handleStartMulti = async () => {
    if (selectedCodes.length < 2) {
      setMultiError('请至少勾选2只股票');
      return;
    }
    if (selectedAgentIds.length < 2) {
      setMultiError('至少选择2个Agent参与辩论');
      return;
    }
    setMultiError(null);
    try {
      const modeConfig = {
        fast: { analysisRounds: 1, debateRounds: 1 },
        balanced: { analysisRounds: 2, debateRounds: 1 },
        deep: { analysisRounds: 3, debateRounds: 2 },
      }[multiMode];
      const candidateContext = activeStrategy === 'chan'
        ? chanData?.stocks
          .filter((stock) => selectedCodes.includes(stock.code))
          .map((stock) => (
            `${stock.rank}. ${stock.name}(${stock.code})：缠论信号=${stock.chan_signal}，`
            + `共振=${stock.resonance_type}，评分${stock.score}，`
            + `中枢[${stock.details.daily_zs_zd ?? '-'}, ${stock.details.daily_zs_zg ?? '-'}]，`
            + `止损参考=${stock.details.stop_loss_ref ?? '-'}`
          ))
          .join('\n')
        : activeStrategy === 'four_lights'
        ? fourLightsData?.stocks
          .filter((stock) => selectedCodes.includes(stock.code))
          .map((stock) => (
            `${stock.rank}. ${stock.name}(${stock.code})：四灯${stock.light_count}/4，`
            + `评分${stock.score}，建议持有1至5个交易日，`
            + `点亮${Object.entries(stock.lights).filter(([, on]) => on).map(([key]) => key).join('/')}`
          ))
          .join('\n')
        : activeStrategy === 'overnight'
          ? overnightData?.stocks
            .filter((stock) => selectedCodes.includes(stock.code))
            .map((stock) => (
              `${stock.rank}. ${stock.name}(${stock.code})：隔夜通过${stock.pass_count}/5，`
              + `评分${stock.score}，持有周期隔夜至次日早盘，卖出计划：${stock.sell_plan}`
            ))
            .join('\n')
          : data?.stocks
            .filter((stock) => selectedCodes.includes(stock.code))
            .map((stock) => (
              `${stock.rank}. ${stock.name}(${stock.code})：强势评分${stock.score}，`
              + `连板${stock.consecutive_days}，T-1涨停${stock.t1_limit_time || '-'}，`
              + `T-2涨停${stock.t2_limit_time || '-'}，建议1至3日接力`
            ))
            .join('\n');
      const strategyProfile = {
        strategy: activeStrategy,
        label: STRATEGY_LABELS[activeStrategy],
        holding_horizon:
          activeStrategy === 'chan'
            ? '3至10个交易日'
            : activeStrategy === 'overnight'
              ? '隔夜至次日早盘'
              : activeStrategy === 'four_lights'
                ? '1至5个交易日'
                : '1至3个交易日，偏超短接力',
        entry_window:
          activeStrategy === 'chan'
            ? '日线或30分钟二买/三买回踩企稳后分批介入'
            : activeStrategy === 'overnight'
              ? '更适合14:20后复核执行'
              : activeStrategy === 'four_lights'
                ? '三灯以上共振时分批介入'
                : '确认强势延续后再介入',
        exit_plan:
          activeStrategy === 'chan'
            ? '有效跌破中枢ZG/止损参考位止损；次级别顶背驰或一卖分批止盈'
            : activeStrategy === 'overnight'
              ? '次日集合竞价或开盘优先卖出；高开冲高乏力减仓，低开弱势直接止损'
              : activeStrategy === 'four_lights'
                ? '达到目标或关键灯熄灭后减仓；最长持有不超过5个交易日'
                : '次日冲高优先兑现；转弱立刻降仓，不恋战',
        candidate_summary: candidateContext,
      };
      const res = await stockAPI.startMultiSelectDebate(
        selectedCodes,
        selectedAgentIds,
        modeConfig.analysisRounds,
        modeConfig.debateRounds,
        candidateContext,
        strategyProfile
      );
      setShowMultiModal(false);
      const params = new URLSearchParams();
      params.set('job_id', res.job_id);
      params.set('code', selectedCodes.join(','));
      navigate(`/ai-debate?${params.toString()}`);
    } catch (e) {
      console.error('多选一任务启动失败:', e);
      setMultiError('启动多选一任务失败，请稍后重试');
    }
  };

  return (
    <div className="px-4 sm:px-6 lg:px-8">
      {/* A股市场情绪周期看板 */}
      {regimeData && (
        <div className={`mb-6 rounded-xl border p-4 shadow-sm ${
          regimeData.regime_code === 'ebb_tide'
            ? 'border-red-300 bg-red-50/80 dark:border-red-800 dark:bg-red-900/20'
            : regimeData.regime_code === 'ice_point'
              ? 'border-amber-300 bg-amber-50/80 dark:border-amber-800 dark:bg-amber-900/20'
              : 'border-emerald-200 bg-emerald-50/70 dark:border-emerald-800 dark:bg-emerald-900/20'
        }`}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <span className="rounded-full bg-gray-900 px-3 py-1 text-xs font-bold text-white dark:bg-white dark:text-gray-900">
                情绪周期：{regimeData.regime_label}
              </span>
              <span className="text-sm font-medium text-gray-800 dark:text-gray-200">
                建议总仓位上限：{regimeData.suggested_max_position_pct}% · 接力允许：{regimeData.allow_aggressive_relay ? '是' : '否（避险）'}
              </span>
            </div>
            <button
              onClick={() => void refetchRegime()}
              disabled={regimeFetching}
              className="rounded border border-gray-300 bg-white px-2.5 py-1 text-xs text-gray-700 hover:bg-gray-50 dark:border-gray-600 dark:bg-gray-800 dark:text-gray-200"
            >
              {regimeFetching ? '刷新中...' : '刷新情绪'}
            </button>
          </div>
          <div className="mt-2 flex flex-wrap gap-4 text-xs text-gray-600 dark:text-gray-300">
            <span>涨跌比：{regimeData.breadth.breadth_ratio ?? '--'}（涨{regimeData.breadth.advancers}/跌{regimeData.breadth.decliners}）</span>
            <span>涨停：{regimeData.limit_stats.limit_up_count ?? '--'} · 跌停：{regimeData.limit_stats.limit_down_count ?? '--'}</span>
            <span>炸板率：{regimeData.limit_stats.broken_rate_pct != null ? `${regimeData.limit_stats.broken_rate_pct}%` : '--'} · 最高连板：{regimeData.limit_stats.max_consecutive_boards ?? '--'}板</span>
            {regimeData.top_sectors.length > 0 && (
              <span>主线：{regimeData.top_sectors.slice(0, 3).map((s) => `${s.industry}(${s.limit_up_count})`).join('、')}</span>
            )}
          </div>
          <p className="mt-1.5 text-xs text-gray-700 dark:text-gray-300">{regimeData.advice}</p>
        </div>
      )}

      {/* 策略卡片 - 始终显示 */}
      <div className="mb-6 grid grid-cols-1 gap-6 md:grid-cols-2 xl:grid-cols-4">
        {/* 缠论多周期共振策略 */}
        <div
          onClick={() => { setActiveStrategy('chan'); setSelectedCodes([]); }}
          className={`cursor-pointer rounded-xl bg-gradient-to-br from-emerald-500 to-teal-700 p-6 text-white shadow-lg ring-offset-2 ${
            activeStrategy === 'chan' ? 'ring-4 ring-emerald-300' : ''
          }`}
        >
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-2xl font-bold">缠论趋势低吸</h2>
              <p className="mt-1 text-sm text-emerald-100">MA20&gt;MA60 + 不追高二买/三买 · RSRS过滤</p>
            </div>
            <div className="text-right">
              <div className="text-4xl font-bold">{chanData?.count || 0}</div>
              <div className="text-sm text-emerald-100">结构候选</div>
            </div>
          </div>
          <div className="rounded-lg bg-white/10 p-3">
            <div className="mb-3 flex flex-wrap gap-2 text-xs">
              {['三买3B', '二买2B', '底背驰1B', '中枢ZD/ZG'].map((label) => (
                <span key={label} className="rounded-full bg-white/20 px-2 py-1">{label}</span>
              ))}
            </div>
            <div className="flex items-center gap-2">
              <select
                value={chanSession}
                onChange={(e) => setChanSession(e.target.value as typeof chanSession)}
                onClick={(e) => e.stopPropagation()}
                className="rounded-lg border border-white/30 bg-white/20 px-2 py-2 text-xs"
              >
                <option value="auto" className="text-gray-900">自动时段</option>
                <option value="morning" className="text-gray-900">早盘扫描</option>
                <option value="afternoon" className="text-gray-900">尾盘扫描</option>
              </select>
              <button
                onClick={(e) => { e.stopPropagation(); setActiveStrategy('chan'); void handleScanChan(); }}
                disabled={chanScanning}
                className="rounded-lg bg-white px-3 py-2 text-xs font-semibold text-emerald-700 disabled:opacity-60"
              >
                {chanScanning ? '扫描中...' : '扫描结构'}
              </button>
            </div>
            {chanData && (
              <div className="mt-3 text-xs text-emerald-100">
                可操作 {chanData.actionable_count} 只 · {chanData.validation_target}
              </div>
            )}
          </div>
        </div>
        {/* 强势股策略 */}
        <div
          onClick={() => { setActiveStrategy('strong'); setSelectedCodes([]); }}
          className={`cursor-pointer bg-gradient-to-br from-blue-500 to-blue-700 rounded-xl p-6 text-white shadow-lg ring-offset-2 ${
            activeStrategy === 'strong' ? 'ring-4 ring-blue-300' : ''
          }`}
        >
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-2xl font-bold">龙头首阴低吸</h2>
              <p className="mt-1 text-xs text-blue-100">涨停基因回踩均线 · 优选T+2兑现</p>
            </div>
            {isLoading ? (
              <div className="text-right">
                <div className="h-10 w-16 bg-blue-400/50 rounded animate-pulse"></div>
                <div className="text-sm text-blue-100 mt-1">加载中...</div>
              </div>
            ) : (
              <div className="text-right">
                <div className="text-4xl font-bold">{data?.count || 0}</div>
                <div className="text-sm text-blue-100">符合条件</div>
              </div>
            )}
          </div>
          
          {/* 参数设置 */}
          <div className="mb-4 p-3 bg-blue-600/50 rounded-lg">
            <div className="flex items-center justify-between">
              <div>
                <div className="text-sm text-blue-100 mb-1">涨停截止时间</div>
                <div className="text-xs text-blue-200">T-1和T-2共用</div>
              </div>
              <select
                value={limitTime}
                onChange={(e) => setLimitTime(e.target.value)}
                className="px-3 py-2 text-sm bg-white/20 border border-blue-400/50 rounded-lg text-white focus:outline-none focus:ring-2 focus:ring-blue-300"
              >
                {TIME_OPTIONS.map((time) => (
                  <option key={time} value={time} className="text-gray-900">
                    {time}
                  </option>
                ))}
              </select>
            </div>
          </div>
          
          {isLoading ? (
            <div className="space-y-2">
              <div className="h-4 w-32 bg-blue-400/50 rounded animate-pulse"></div>
              <div className="h-4 w-36 bg-blue-400/50 rounded animate-pulse"></div>
              <div className="h-4 w-36 bg-blue-400/50 rounded animate-pulse"></div>
            </div>
          ) : data?.trade_dates ? (
            <div className="space-y-1 text-sm text-blue-100">
              <div>T 日: {data.trade_dates.T}</div>
              <div>T-1日: {data.trade_dates['T-1']}</div>
              <div>T-2日: {data.trade_dates['T-2']}</div>
            </div>
          ) : null}
        </div>

        {/* 全市场四灯策略 */}
        <div
          onClick={() => { setActiveStrategy('four_lights'); setSelectedCodes([]); }}
          className={`cursor-pointer rounded-xl bg-gradient-to-br from-purple-500 to-indigo-700 p-6 text-white shadow-lg ring-offset-2 ${
            activeStrategy === 'four_lights' ? 'ring-4 ring-purple-300' : ''
          }`}
        >
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-2xl font-bold">黄金坑乖离四灯</h2>
              <p className="mt-1 text-sm text-purple-100">MA60护航超跌低吸 · 建议持有2至7日</p>
            </div>
            <div className="text-right">
              <div className="text-4xl font-bold">{fourLightsData?.count || 0}</div>
              <div className="text-sm text-purple-100">建议候选</div>
            </div>
          </div>
          <div className="rounded-lg bg-white/10 p-3">
            <div className="mb-3 flex flex-wrap gap-2 text-xs">
              {['底线趋势', '乖离超跌', '缩量企稳', '洗盘/资金'].map((label) => (
                <span key={label} className="rounded-full bg-white/20 px-2 py-1">{label}</span>
              ))}
            </div>
            <div className="flex items-center gap-2">
              <select
                value={fourLightsSession}
                onChange={(e) => setFourLightsSession(e.target.value as typeof fourLightsSession)}
                onClick={(e) => e.stopPropagation()}
                className="rounded-lg border border-white/30 bg-white/20 px-3 py-2 text-sm"
              >
                <option value="auto" className="text-gray-900">自动识别时段</option>
                <option value="morning" className="text-gray-900">早盘扫描</option>
                <option value="afternoon" className="text-gray-900">尾盘扫描</option>
              </select>
              <button
                onClick={(e) => { e.stopPropagation(); setActiveStrategy('four_lights'); void handleScanFourLights(); }}
                disabled={fourLightsScanning}
                className="rounded-lg bg-white px-4 py-2 text-sm font-semibold text-purple-700 disabled:opacity-60"
              >
                {fourLightsScanning ? '扫描中...' : '立即扫描并记录'}
              </button>
            </div>
            {fourLightsData && (
              <div className="mt-3 text-xs text-purple-100">
                {fourLightsData.session === 'morning' ? '早盘信号' : '尾盘信号'} · {fourLightsData.validation_target}
              </div>
            )}
          </div>
        </div>

        {/* 尾盘隔夜策略 */}
        <div
          onClick={() => { setActiveStrategy('overnight'); setSelectedCodes([]); }}
          className={`cursor-pointer rounded-xl bg-gradient-to-br from-rose-500 to-orange-600 p-6 text-white shadow-lg ring-offset-2 ${
            activeStrategy === 'overnight' ? 'ring-4 ring-rose-300' : ''
          }`}
        >
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-2xl font-bold">尾盘超跌反转</h2>
              <p className="mt-1 text-sm text-rose-100">多头急跌低吸(-5.5%~-1.5%) · 1至2日反抽</p>
            </div>
            <div className="text-right">
              <div className="text-4xl font-bold">{overnightData?.count || 0}</div>
              <div className="text-sm text-rose-100">低吸候选</div>
            </div>
          </div>
          <div className="rounded-lg bg-white/10 p-3">
            <div className="mb-3 flex flex-wrap gap-2 text-xs">
              {['急跌带', '多头/基因', 'MA60支撑', '缩量承接', '流动性'].map((label) => (
                <span key={label} className="rounded-full bg-white/20 px-2 py-1">{label}</span>
              ))}
            </div>
            <button
              onClick={(e) => { e.stopPropagation(); setActiveStrategy('overnight'); void handleScanOvernight(); }}
              disabled={overnightScanning}
              className="rounded-lg bg-white px-4 py-2 text-sm font-semibold text-rose-700 disabled:opacity-60"
            >
              {overnightScanning ? '扫描中...' : '立即扫描并记录'}
            </button>
            {overnightData && (
              <div className="mt-3 text-xs text-rose-100">
                {overnightData.timing_note} · {overnightData.validation_target}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 风险提示 - 始终显示 */}
      <div className="mb-6 text-center">
        <p className="text-sm text-yellow-600 dark:text-yellow-400 flex items-center justify-center gap-2">
          <svg className="h-5 w-5" fill="currentColor" viewBox="0 0 20 20">
            <path fillRule="evenodd" d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z" clipRule="evenodd" />
          </svg>
          <span>固定策略筛选，仅供参考学习。股市有风险，投资需谨慎，不构成投资建议。</span>
        </p>
      </div>

      {/* 筛选结果标题和刷新按钮 - 始终显示 */}
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-xl font-semibold text-gray-900 dark:text-white">
          {activeStrategy === 'chan'
            ? '缠论多周期共振候选'
            : activeStrategy === 'strong'
              ? '强势股筛选结果'
              : activeStrategy === 'four_lights'
                ? '四灯共振建议'
                : '尾盘隔夜建议'}
        </h2>
        <div className="flex flex-wrap items-center gap-2 sm:gap-3">
          {activeStocksCodes.length > 0 && (
            <div className="flex items-center gap-2 rounded-lg border border-gray-200 bg-white px-2.5 py-1.5 text-xs dark:border-gray-700 dark:bg-gray-800">
              <span className="text-gray-500 dark:text-gray-400">
                已选 {selectedCodes.length}/{activeStocksCodes.length}
              </span>
              <button
                type="button"
                onClick={handleSelectAll}
                disabled={allSelected}
                className="rounded px-2 py-1 font-medium text-blue-600 hover:bg-blue-50 disabled:opacity-40 dark:text-blue-400 dark:hover:bg-blue-900/30"
              >
                全选
              </button>
              <button
                type="button"
                onClick={handleClearSelection}
                disabled={selectedCodes.length === 0}
                className="rounded px-2 py-1 font-medium text-gray-600 hover:bg-gray-100 disabled:opacity-40 dark:text-gray-300 dark:hover:bg-gray-700"
              >
                取消全选
              </button>
            </div>
          )}
          {selectedCodes.length >= 2 && (
            <button
              onClick={handleOpenMulti}
              className="flex items-center gap-2 px-4 py-2 bg-purple-600 text-white rounded-lg hover:bg-purple-700 transition-colors"
            >
              多选一 AI分析
            </button>
          )}
          <button
            onClick={() => (
              activeStrategy === 'chan'
                ? handleScanChan()
                : activeStrategy === 'strong'
                  ? refetch()
                  : activeStrategy === 'four_lights'
                    ? handleScanFourLights()
                    : handleScanOvernight()
            )}
            disabled={
              activeStrategy === 'chan'
                ? chanScanning
                : activeStrategy === 'strong'
                  ? isFetching
                  : activeStrategy === 'four_lights'
                    ? fourLightsScanning
                    : overnightScanning
            }
            className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            <svg className={`h-5 w-5 ${(
              activeStrategy === 'chan' ? chanScanning : activeStrategy === 'strong' ? isFetching : activeStrategy === 'four_lights' ? fourLightsScanning : overnightScanning
            ) ? 'animate-spin' : ''}`} fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
            </svg>
            {(
              activeStrategy === 'chan' ? chanScanning : activeStrategy === 'strong' ? isFetching : activeStrategy === 'four_lights' ? fourLightsScanning : overnightScanning
            )
              ? '扫描中...'
              : activeStrategy === 'strong'
                ? '刷新数据'
                : '重新扫描'}
          </button>
        </div>
      </div>

      {/* 股票列表 - 根据状态渲染 */}
      {activeStrategy === 'chan' ? (
        <ChanResults
          data={chanData}
          history={chanHistory}
          scanning={chanScanning}
          error={chanError}
          selectedCodes={selectedCodes}
          onToggle={toggleSelectCode}
          onAddWatchlist={handleAddWatchlist}
          addingMap={addingMap}
          addedMap={addedMap}
        />
      ) : activeStrategy === 'strong' ? (isLoading ? (
        <div className="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 p-12">
          <div className="flex flex-col items-center justify-center">
            <LoadingSpinner size="large" />
            <p className="mt-4 text-gray-500 dark:text-gray-400">正在加载数据...</p>
          </div>
        </div>
      ) : error ? (
        <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-4">
          <h3 className="text-red-800 dark:text-red-300 font-medium">加载数据失败</h3>
          <p className="text-red-600 dark:text-red-400 text-sm mt-1">{String(error)}</p>
          <button
            onClick={() => refetch()}
            className="mt-3 px-4 py-2 bg-red-600 text-white rounded hover:bg-red-700 transition-colors"
          >
            重试
          </button>
        </div>
      ) : !data || data.stocks.length === 0 ? (
        <div className="text-center py-12 bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700">
          <svg className="mx-auto h-12 w-12 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M20 13V6a2 2 0 00-2-2H6a2 2 0 00-2 2v7m16 0v5a2 2 0 01-2 2H6a2 2 0 01-2-2v-5m16 0h-2.586a1 1 0 00-.707.293l-2.414 2.414a1 1 0 01-.707.293h-3.172a1 1 0 01-.707-.293l-2.414-2.414A1 1 0 006.586 13H4" />
          </svg>
          <p className="mt-2 text-gray-500 dark:text-gray-400">暂无符合条件的股票</p>
        </div>
      ) : (
        <div className="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 overflow-hidden shadow">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-gray-200 dark:divide-gray-700">
              <thead className="bg-gray-50 dark:bg-gray-900">
                <tr>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    <label className="inline-flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={allSelected}
                        onChange={() => (allSelected ? handleClearSelection() : handleSelectAll())}
                        className="rounded"
                      />
                      <span>全选</span>
                    </label>
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    代码
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    名称
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    评分
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    行业
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    T-1涨停
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    T-2涨停
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    连板
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    炸板
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    当前价
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    涨跌幅
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    成交量
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    操作
                  </th>
                </tr>
              </thead>
              <tbody className="bg-white dark:bg-gray-800 divide-y divide-gray-200 dark:divide-gray-700">
                {data.stocks.map((stock) => (
                  <tr key={stock.code} className="hover:bg-gray-50 dark:hover:bg-gray-700/50 transition-colors">
                    <td className="px-4 py-4 whitespace-nowrap text-sm">
                      <input
                        type="checkbox"
                        checked={selectedCodes.includes(stock.code)}
                        onChange={() => toggleSelectCode(stock.code)}
                        className="rounded"
                      />
                    </td>
                    <td className="px-4 py-4 whitespace-nowrap text-sm font-medium text-gray-900 dark:text-white">
                      {stock.code}
                    </td>
                    <td className="px-4 py-4 whitespace-nowrap text-sm text-gray-900 dark:text-white">
                      <div>{stock.name}</div>
                      {stock.recommended && (
                        <span className="mt-1 inline-block rounded-full bg-purple-100 px-2 py-0.5 text-xs text-purple-700 dark:bg-purple-900/30 dark:text-purple-300">
                          Top推荐
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-4 text-sm">
                      <div className={`font-semibold ${stock.eligible ? 'text-purple-600' : 'text-gray-400'}`}>
                        #{stock.rank} · {stock.score.toFixed(1)}
                      </div>
                      <div className="mt-1 max-w-48 text-xs text-gray-500" title={[...stock.score_reasons, ...stock.risk_flags, ...stock.hard_filter_reasons].join('；')}>
                        {stock.eligible
                          ? stock.score_reasons[0] || '数据有限'
                          : stock.hard_filter_reasons[0] || '未通过硬过滤'}
                      </div>
                    </td>
                    <td className="px-4 py-4 whitespace-nowrap text-sm text-gray-500 dark:text-gray-400">
                      {stock.industry || '-'}
                    </td>
                    <td className="px-4 py-4 whitespace-nowrap text-sm text-gray-500 dark:text-gray-400">
                      {formatLimitTime(stock.t1_limit_time)}
                    </td>
                    <td className="px-4 py-4 whitespace-nowrap text-sm text-gray-500 dark:text-gray-400">
                      {formatLimitTime(stock.t2_limit_time)}
                    </td>
                    <td className="px-4 py-4 whitespace-nowrap text-sm">
                      {stock.consecutive_days > 0 ? (
                        <span className="px-2 py-1 text-xs font-semibold rounded-full bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400">
                          {stock.consecutive_days}连板
                        </span>
                      ) : '-'}
                    </td>
                    <td className="px-4 py-4 whitespace-nowrap text-sm text-gray-500 dark:text-gray-400">
                      {stock.break_count > 0 ? (
                        <span className="px-2 py-1 text-xs font-semibold rounded-full bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400">
                          {stock.break_count}次
                        </span>
                      ) : '-'}
                    </td>
                    <td className="px-4 py-4 whitespace-nowrap text-sm font-medium text-gray-900 dark:text-white">
                      {stock.current_price ? `¥${stock.current_price.toFixed(2)}` : '-'}
                    </td>
                    <td className="px-4 py-4 whitespace-nowrap text-sm font-semibold">
                      {stock.change_percent !== null ? (
                        <span
                          className={
                            stock.change_percent >= 0
                              ? 'text-red-600 dark:text-red-400'
                              : 'text-green-600 dark:text-green-400'
                          }
                        >
                          {stock.change_percent >= 0 ? '+' : ''}
                          {stock.change_percent.toFixed(2)}%
                        </span>
                      ) : (
                        '-'
                      )}
                    </td>
                    <td className="px-4 py-4 whitespace-nowrap text-sm text-gray-500 dark:text-gray-400">
                      {formatNumber(stock.volume)}
                    </td>
                    <td className="px-4 py-4 whitespace-nowrap text-sm">
                      <div className="flex items-center gap-2">
                        <Link
                          to={`/stock/${stock.code}`}
                          className="inline-flex items-center px-3 py-1 border border-transparent text-sm font-medium rounded-md text-white bg-blue-600 hover:bg-blue-700 transition-colors"
                        >
                          详情
                        </Link>
                        <button
                          onClick={() => handleAddWatchlist(stock.code, stock.name)}
                          disabled={addingMap[stock.code] || addedMap[stock.code]}
                          className="inline-flex items-center px-3 py-1 border border-transparent text-sm font-medium rounded-md text-white bg-emerald-600 hover:bg-emerald-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                          {addedMap[stock.code] ? '已加入' : addingMap[stock.code] ? '加入中' : '加入自选'}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )) : activeStrategy === 'four_lights' ? (
        <FourLightsResults
          data={fourLightsData}
          history={fourLightsHistory}
          scanning={fourLightsScanning}
          error={fourLightsError}
          selectedCodes={selectedCodes}
          onToggle={toggleSelectCode}
          onAddWatchlist={handleAddWatchlist}
          addingMap={addingMap}
          addedMap={addedMap}
        />
      ) : (
        <OvernightResults
          data={overnightData}
          history={overnightHistory}
          scanning={overnightScanning}
          error={overnightError}
          selectedCodes={selectedCodes}
          onToggle={toggleSelectCode}
          onAddWatchlist={handleAddWatchlist}
          addingMap={addingMap}
          addedMap={addedMap}
        />
      )}

      {/* 轻量级历史回测面板 */}
      <section className="mt-8 rounded-xl border border-gray-200 bg-white p-5 shadow-sm dark:border-gray-700 dark:bg-gray-800">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-lg font-semibold text-gray-900 dark:text-white">策略历史回测验证（含 T+1 / 整手 / 税费）</h3>
            <p className="text-xs text-gray-500">基于前复权日线无未来函数逐日回测，检验策略胜率、盈亏比与最大回撤。</p>
          </div>
          {selectedCodes.length > 0 && (
            <button
              type="button"
              onClick={() => {
                setBacktestCodes(selectedCodes.join(','));
                const mapped =
                  activeStrategy === 'strong'
                    ? 'strong_stocks'
                    : activeStrategy === 'overnight'
                      ? 'overnight'
                      : activeStrategy === 'four_lights'
                        ? 'four_lights'
                        : 'chan';
                handleSelectBacktestStrategy(mapped);
              }}
              className="rounded border border-emerald-300 px-3 py-1 text-xs text-emerald-700 dark:border-emerald-700 dark:text-emerald-300"
            >
              填入已勾选股票 ({selectedCodes.length})
            </button>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <input
            type="text"
            value={backtestCodes}
            onChange={(e) => setBacktestCodes(e.target.value)}
            placeholder="输入6位股票代码，逗号分隔，如 600519,000001,300750"
            className="min-w-64 flex-1 rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm dark:border-gray-600 dark:bg-gray-700"
          />
          <select
            value={backtestStrategy}
            onChange={(e) => handleSelectBacktestStrategy(e.target.value as 'chan' | 'four_lights' | 'overnight' | 'strong_stocks')}
            className="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm dark:border-gray-600 dark:bg-gray-700"
          >
            <option value="chan">缠论趋势低吸（不追高二买/三买）</option>
            <option value="four_lights">黄金坑乖离反转（升级四灯）</option>
            <option value="overnight">尾盘超跌反转（MA20&gt;MA60急跌低吸）</option>
            <option value="strong_stocks">龙头首阴低吸（近10日涨停基因回踩）</option>
          </select>
          {backtestStrategy === 'chan' && (
            <select
              value={backtestSignalMode}
              onChange={(e) => setBacktestSignalMode(e.target.value as '2b_3b' | '3b' | '2b' | 'all')}
              className="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm dark:border-gray-600 dark:bg-gray-700"
            >
              <option value="2b_3b">仅 2B+3B (默认推荐)</option>
              <option value="3b">仅 3B (主升回踩)</option>
              <option value="2b">仅 2B (缩量低吸)</option>
              <option value="all">全部 (含1B/中枢支撑)</option>
            </select>
          )}
          <select
            value={backtestExitTiming}
            onChange={(e) => setBacktestExitTiming(e.target.value as typeof backtestExitTiming)}
            className="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm dark:border-gray-600 dark:bg-gray-700"
            title="选择回测卖出时机"
          >
            <option value="t2_close">第三天收盘卖出 (T+2 收盘·低吸首选)</option>
            <option value="t1_open">第二天开盘价卖出 (T+1 开盘)</option>
            <option value="t1_close">第二天收盘价卖出 (T+1 收盘)</option>
            <option value="t2_open">第三天开盘价卖出 (T+2 开盘)</option>
            <option value="t3_close">第四天收盘卖出 (T+3 收盘)</option>
            <option value="trailing">波段追踪 / 移动止盈持有</option>
          </select>
          <select
            value={backtestDays}
            onChange={(e) => setBacktestDays(Number(e.target.value) as 90 | 180 | 360)}
            className="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm dark:border-gray-600 dark:bg-gray-700"
          >
            <option value={90}>近90日</option>
            <option value={180}>近180日</option>
            <option value={360}>近360日</option>
          </select>
          <label className="inline-flex items-center gap-1.5 text-xs text-gray-600 dark:text-gray-300 cursor-pointer">
            <input
              type="checkbox"
              checked={backtestUseRsrs}
              onChange={(e) => setBacktestUseRsrs(e.target.checked)}
              className="rounded"
            />
            <span>RSRS择时过滤</span>
          </label>
          <button
            type="button"
            onClick={() => void handleRunBacktest()}
            disabled={backtestLoading}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {backtestLoading ? '回测中...' : `运行${backtestDays}日回测`}
          </button>
        </div>
        {backtestError && <div className="mt-3 text-sm text-red-600">{backtestError}</div>}
        {backtestResult && (
          <div className="mt-4 space-y-3">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-6">
              <div className="rounded-lg bg-gray-50 p-3 dark:bg-gray-900">
                <div className="text-xs text-gray-500">交易笔数</div>
                <div className="text-lg font-bold">{backtestResult.summary.total_trades}</div>
              </div>
              <div className="rounded-lg bg-gray-50 p-3 dark:bg-gray-900">
                <div className="text-xs text-gray-500">胜率</div>
                <div className="text-lg font-bold text-red-600">{backtestResult.summary.win_rate_pct}%</div>
              </div>
              <div className="rounded-lg bg-gray-50 p-3 dark:bg-gray-900">
                <div className="text-xs text-gray-500">单笔均益</div>
                <div className="text-lg font-bold">{backtestResult.summary.avg_trade_return_pct}%</div>
              </div>
              <div className="rounded-lg bg-gray-50 p-3 dark:bg-gray-900">
                <div className="text-xs text-gray-500">次日开盘均溢价</div>
                <div className={`text-lg font-bold ${(backtestResult.summary.avg_next_open_pct ?? 0) >= 0 ? 'text-red-600' : 'text-green-600'}`}>
                  {(backtestResult.summary.avg_next_open_pct ?? 0) >= 0 ? '+' : ''}
                  {backtestResult.summary.avg_next_open_pct ?? 0}%
                </div>
              </div>
              <div className="rounded-lg bg-gray-50 p-3 dark:bg-gray-900">
                <div className="text-xs text-gray-500">盈亏比</div>
                <div className="text-lg font-bold">{backtestResult.summary.profit_factor}</div>
              </div>
              <div className="rounded-lg bg-gray-50 p-3 dark:bg-gray-900">
                <div className="text-xs text-gray-500">最大回撤</div>
                <div className="text-lg font-bold text-amber-600">{backtestResult.summary.worst_stock_drawdown_pct}%</div>
              </div>
            </div>
            {backtestResult.signal_breakdown && Object.keys(backtestResult.signal_breakdown).length > 0 && (
              <div className="flex flex-wrap items-center gap-2 rounded-lg border border-indigo-100 bg-indigo-50/60 p-3 text-xs dark:border-indigo-900 dark:bg-indigo-950/30">
                <span className="font-semibold text-indigo-800 dark:text-indigo-200">信号胜率拆解：</span>
                {Object.entries(backtestResult.signal_breakdown).map(([sig, stat]) => (
                  <span key={sig} className="rounded bg-white px-2.5 py-1 font-medium text-gray-700 shadow-sm dark:bg-gray-800 dark:text-gray-200">
                    {sig}: {stat.count}笔 · 胜率 {stat.win_rate_pct}% · 均益 {stat.avg_return_pct >= 0 ? '+' : ''}{stat.avg_return_pct}%
                  </span>
                ))}
                {backtestResult.recommendation && (
                  <div className="mt-1 w-full text-indigo-700 dark:text-indigo-300">
                    策略建议：{backtestResult.recommendation}
                  </div>
                )}
              </div>
            )}
            {backtestResult.recent_trades.length > 0 && (
              <div className="overflow-x-auto text-xs">
                <table className="min-w-full divide-y divide-gray-200 dark:divide-gray-700">
                  <thead>
                    <tr className="text-left text-gray-500">
                      <th className="py-2 pr-3">代码</th>
                      <th className="py-2 pr-3">信号</th>
                      <th className="py-2 pr-3">买入日 / 价</th>
                      <th className="py-2 pr-3">卖出日 / 价</th>
                      <th className="py-2 pr-3">持有天数</th>
                      <th className="py-2 pr-3">净收益</th>
                      <th className="py-2 pr-3">退出原因</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100 dark:divide-gray-800">
                    {backtestResult.recent_trades.slice(0, 8).map((t, idx) => (
                      <tr key={`${t.code}-${t.entry_date}-${idx}`}>
                        <td className="py-1.5 pr-3 font-medium">{t.code}</td>
                        <td className="py-1.5 pr-3">{t.signal}</td>
                        <td className="py-1.5 pr-3">{t.entry_date} @ {t.entry_price}</td>
                        <td className="py-1.5 pr-3">{t.exit_date} @ {t.exit_price}</td>
                        <td className="py-1.5 pr-3">{t.hold_days}天</td>
                        <td className={`py-1.5 pr-3 font-semibold ${t.return_pct >= 0 ? 'text-red-600' : 'text-green-600'}`}>
                          {t.return_pct >= 0 ? '+' : ''}{t.return_pct}%
                        </td>
                        <td className="py-1.5 pr-3">{t.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </section>

      {/* 多选一 模态 */}
      {showMultiModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white dark:bg-gray-800 rounded-lg shadow-xl max-w-2xl w-full max-h-[90vh] overflow-hidden flex flex-col">
            <div className="flex items-center justify-between p-6 border-b border-gray-200 dark:border-gray-700">
              <h2 className="text-xl font-bold text-gray-900 dark:text-white">
                策略多选一 · {STRATEGY_LABELS[activeStrategy] || '通用'}
              </h2>
              <button
                onClick={() => {
                  setShowMultiModal(false);
                  setMultiError(null);
                }}
                className="text-gray-400 hover:text-gray-600 dark:hover:text-gray-300"
              >
                <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-6 space-y-4">
              <div className="text-sm text-gray-600 dark:text-gray-400">
                本次按「{STRATEGY_LABELS[activeStrategy]}」约束选股：会把持有周期、退出计划和策略硬约束注入全部 Agent。
                系统必须给出1只主选，最多1只备选；若机会偏弱，可建议观望或等待触发，但仍必须选出相对最优的一只。
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
                  选择模式
                </label>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  <button
                    onClick={() => setMultiMode('fast')}
                    className={`px-3 py-2 rounded-lg text-sm border ${
                      multiMode === 'fast'
                        ? 'border-purple-600 bg-purple-50 dark:bg-purple-900/30 text-purple-700 dark:text-purple-300'
                        : 'border-gray-200 dark:border-gray-700 text-gray-600 dark:text-gray-300'
                    }`}
                  >
                    快速模式
                    <div className="text-xs opacity-70">思考1 / 辩论1</div>
                  </button>
                  <button
                    onClick={() => setMultiMode('balanced')}
                    className={`px-3 py-2 rounded-lg text-sm border ${
                      multiMode === 'balanced'
                        ? 'border-purple-600 bg-purple-50 dark:bg-purple-900/30 text-purple-700 dark:text-purple-300'
                        : 'border-gray-200 dark:border-gray-700 text-gray-600 dark:text-gray-300'
                    }`}
                  >
                    均衡模式
                    <div className="text-xs opacity-70">思考2 / 辩论1</div>
                  </button>
                  <button
                    onClick={() => setMultiMode('deep')}
                    className={`px-3 py-2 rounded-lg text-sm border ${
                      multiMode === 'deep'
                        ? 'border-purple-600 bg-purple-50 dark:bg-purple-900/30 text-purple-700 dark:text-purple-300'
                        : 'border-gray-200 dark:border-gray-700 text-gray-600 dark:text-gray-300'
                    }`}
                  >
                    深入模式
                    <div className="text-xs opacity-70">思考3 / 辩论2</div>
                  </button>
                </div>
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
                  选择参与辩论的Agent（默认核心5个，可继续增选）
                </label>
                {agents && agents.length > 0 && (
                  <div className="mb-3 flex flex-wrap gap-2">
                    <button
                      onClick={() => setSelectedAgentIds(getDefaultAgentIds(agents, 5, activeStrategy))}
                      className="rounded bg-purple-100 px-2 py-1 text-xs text-purple-700 dark:bg-purple-900/30 dark:text-purple-300"
                    >
                      核心5个
                    </button>
                    <button
                      onClick={() => setSelectedAgentIds(agents.map((agent) => agent.id))}
                      className="rounded bg-gray-100 px-2 py-1 text-xs dark:bg-gray-700"
                    >
                      全选
                    </button>
                    <button
                      onClick={() => setSelectedAgentIds([])}
                      className="rounded bg-gray-100 px-2 py-1 text-xs dark:bg-gray-700"
                    >
                      清空
                    </button>
                  </div>
                )}
                {agentsLoading ? (
                  <div className="text-gray-500">加载中...</div>
                ) : agents && agents.length > 0 ? (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {agents.map((agent) => (
                      <label
                        key={agent.id}
                        className="flex items-center gap-2 p-2 border border-gray-200 dark:border-gray-700 rounded-lg cursor-pointer hover:bg-gray-50 dark:hover:bg-gray-700"
                      >
                        <input
                          type="checkbox"
                          checked={selectedAgentIds.includes(agent.id)}
                          onChange={() =>
                            setSelectedAgentIds((prev) =>
                              prev.includes(agent.id) ? prev.filter((id) => id !== agent.id) : [...prev, agent.id]
                            )
                          }
                          className="rounded"
                        />
                        <span className="text-sm text-gray-900 dark:text-white">
                          {agent.name} ({agent.type})
                        </span>
                      </label>
                    ))}
                  </div>
                ) : (
                  <div className="text-gray-500">暂无启用的Agent，请先在配置页面添加</div>
                )}
              </div>
              {multiError && (
                <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-3 text-red-700 dark:text-red-400 text-sm">
                  {multiError}
                </div>
              )}

              <button
                onClick={handleStartMulti}
                className="w-full px-6 py-3 bg-purple-600 text-white rounded-lg hover:bg-purple-700 transition-all font-semibold"
              >
                启动多选一分析
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function ChanResults({
  data,
  history,
  scanning,
  error,
  selectedCodes,
  onToggle,
  onAddWatchlist,
  addingMap,
  addedMap,
}: {
  data: ChanScan | null;
  history: FourLightsRun[];
  scanning: boolean;
  error: string | null;
  selectedCodes: string[];
  onToggle: (code: string) => void;
  onAddWatchlist: (code: string, name: string) => Promise<void>;
  addingMap: Record<string, boolean>;
  addedMap: Record<string, boolean>;
}) {
  if (scanning && !data) {
    return (
      <div className="rounded-lg border border-gray-200 bg-white p-12 dark:border-gray-700 dark:bg-gray-800">
        <div className="flex flex-col items-center">
          <LoadingSpinner size="large" />
          <p className="mt-4 text-gray-500">正在扫描全市场并划分日线+30m缠论中枢与买卖点...</p>
        </div>
      </div>
    );
  }
  if (error) {
    return <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-red-700">{error}</div>;
  }
  if (!data) {
    return (
      <div className="rounded-lg border border-dashed border-emerald-300 bg-emerald-50/50 py-14 text-center dark:border-emerald-800 dark:bg-emerald-900/10">
        <div className="text-lg font-medium text-emerald-800 dark:text-emerald-300">尚未执行缠论共振扫描</div>
        <p className="mt-2 text-sm text-gray-500">点击上方「扫描结构」，基于日线+30分钟缠论二买/三买/底背驰寻找高盈亏比买点。</p>
        {history.length > 0 && <SignalHistory history={history} strategy="chan" />}
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800 dark:border-emerald-800 dark:bg-emerald-900/20 dark:text-emerald-200">
        本次从 {data.universe_count} 只高流动性标的中初筛 {data.preselected_count} 只，选出 {data.count} 只结构候选（其中 {data.actionable_count} 只达到可执行共振标准）。
        周期：{data.holding_horizon}；{data.validation_target}。
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        {data.stocks.map((stock: ChanCandidate) => (
          <article key={stock.code} className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm dark:border-gray-700 dark:bg-gray-800">
            <div className="flex items-start justify-between gap-3">
              <label className="flex items-start gap-3">
                <input
                  type="checkbox"
                  checked={selectedCodes.includes(stock.code)}
                  onChange={() => onToggle(stock.code)}
                  className="mt-1 rounded"
                />
                <span>
                  <span className="block text-lg font-semibold text-gray-900 dark:text-white">
                    #{stock.rank} {stock.name} <span className="text-sm text-gray-500">{stock.code}</span>
                    <span className={`ml-2 rounded-full px-2 py-0.5 text-xs ${
                      stock.actionable
                        ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300'
                        : 'bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300'
                    }`}>
                      {stock.chan_signal} · {stock.action_stance || (stock.actionable ? '可操作' : '观察')}
                    </span>
                  </span>
                  <span className="text-sm text-gray-500">
                    ¥{stock.current_price.toFixed(2)} · {stock.change_percent >= 0 ? '+' : ''}{stock.change_percent.toFixed(2)}%
                    {' '}· 换手 {stock.turnover_rate.toFixed(2)}% · {stock.resonance_type}
                  </span>
                </span>
              </label>
              <div className="text-right">
                <div className="text-2xl font-bold text-emerald-600">{stock.score.toFixed(1)}</div>
                <div className="text-xs text-gray-500">盈亏比 {stock.details.risk_reward_ratio ?? '--'}</div>
              </div>
            </div>
            <div className="mt-3 text-xs text-gray-600 dark:text-gray-300 space-y-1">
              <div>
                日线中枢：[{stock.details.daily_zs_zd ?? '--'}, {stock.details.daily_zs_zg ?? '--'}]
                {' '}· 30m中枢：[{stock.details.min30_zs_zd ?? '--'}, {stock.details.min30_zs_zg ?? '--'}]
              </div>
              <div>
                止损参考：{stock.details.stop_loss_ref ?? '--'} · 目标参考：{stock.details.target_ref ?? '--'}
                {' '}· 近20日涨停：{stock.details.recent_limit_days_20d ?? 0}次
              </div>
              {(stock.entry_zone || stock.action_hint) && (
                <div className="mt-1 rounded bg-emerald-50 px-2.5 py-1.5 font-medium text-emerald-800 dark:bg-emerald-900/20 dark:text-emerald-200">
                  {stock.entry_zone && stock.entry_zone.length === 2 ? `建议买点 [${stock.entry_zone[0]} ~ ${stock.entry_zone[1]}] · ` : ''}
                  {stock.action_hint || ''}
                </div>
              )}
            </div>
            {stock.score_reasons.length > 0 && (
              <p className="mt-2 text-xs text-emerald-700 dark:text-emerald-300">亮点：{stock.score_reasons.join('；')}</p>
            )}
            {stock.risk_flags.length > 0 && (
              <p className="mt-1 text-xs text-amber-600">注意：{stock.risk_flags.join('；')}</p>
            )}
            <div className="mt-4 flex gap-2">
              <Link to={`/stock/${stock.code}`} className="rounded bg-blue-600 px-3 py-1.5 text-sm text-white">详情(看中枢图)</Link>
              <button
                onClick={() => void onAddWatchlist(stock.code, stock.name)}
                disabled={addingMap[stock.code] || addedMap[stock.code]}
                className="rounded bg-emerald-600 px-3 py-1.5 text-sm text-white disabled:opacity-50"
              >
                {addedMap[stock.code] ? '已加入' : addingMap[stock.code] ? '加入中' : '加入自选'}
              </button>
            </div>
          </article>
        ))}
      </div>
      <SignalHistory history={history} strategy="chan" />
    </div>
  );
}

const LIGHT_LABELS: Record<keyof FourLightsCandidate['lights'], string> = {
  trend: '底线趋势',
  momentum: '乖离超跌',
  volume: '缩量企稳',
  capital: '洗盘/资金',
};

const LIGHT_TITLES: Record<keyof FourLightsCandidate['lights'], string> = {
  trend: '现价 ≥ MA60*0.92 且 MA60 走平或向上，拒绝下降趋势破位股',
  momentum: '短线回踩乖离 BIAS10 ≤ -3.0% 或 RSI14 ≤ 44，买在分歧超跌带',
  volume: '成交额≥2亿、下影承接 CLV ≥ 0.35 且缩量未恐慌放量',
  capital: '近5日资金流净流入支持，或缩量洗盘(量比≤0.90)筹码锁定',
};

function FourLightsResults({
  data,
  history,
  scanning,
  error,
  selectedCodes,
  onToggle,
  onAddWatchlist,
  addingMap,
  addedMap,
}: {
  data: FourLightsScan | null;
  history: FourLightsRun[];
  scanning: boolean;
  error: string | null;
  selectedCodes: string[];
  onToggle: (code: string) => void;
  onAddWatchlist: (code: string, name: string) => Promise<void>;
  addingMap: Record<string, boolean>;
  addedMap: Record<string, boolean>;
}) {
  if (scanning && !data) {
    return (
      <div className="rounded-lg border border-gray-200 bg-white p-12 dark:border-gray-700 dark:bg-gray-800">
        <div className="flex flex-col items-center">
          <LoadingSpinner size="large" />
          <p className="mt-4 text-gray-500">正在扫描全市场并计算四灯，通常需要10至30秒...</p>
        </div>
      </div>
    );
  }
  if (error) {
    return <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-red-700">{error}</div>;
  }
  if (!data) {
    return (
      <div className="rounded-lg border border-dashed border-purple-300 bg-purple-50/50 py-14 text-center dark:border-purple-800 dark:bg-purple-900/10">
        <div className="text-lg font-medium text-purple-800 dark:text-purple-300">尚未执行四灯扫描</div>
        <p className="mt-2 text-sm text-gray-500">早盘信号在14:30后验证；尾盘信号在下一交易日验证。</p>
        {history.length > 0 && <SignalHistory history={history} strategy="four_lights" />}
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="rounded-lg border border-purple-200 bg-purple-50 p-4 text-sm text-purple-800 dark:border-purple-800 dark:bg-purple-900/20 dark:text-purple-200">
        本次从成交额靠前的 {data.universe_count} 只全市场高流动性股票中预筛
        {' '}{data.preselected_count} 只，得到 {data.count} 只评分靠前候选，其中
        {' '}{data.actionable_count} 只达到三灯以上可操作标准；其余仅供观察和Agent复核。
        策略周期：{data.holding_horizon}。信号时段：{data.session === 'morning' ? '早盘' : '尾盘'}；{data.validation_target}。
      </div>
      {data.stocks.length === 0 ? (
        <div className="rounded-lg border border-gray-200 bg-white py-12 text-center text-gray-500 dark:border-gray-700 dark:bg-gray-800">
          当前没有达到三灯共振的标的，建议暂不交易。
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {data.stocks.map((stock) => (
            <article key={stock.code} className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm dark:border-gray-700 dark:bg-gray-800">
              <div className="flex items-start justify-between gap-3">
                <label className="flex items-start gap-3">
                  <input
                    type="checkbox"
                    checked={selectedCodes.includes(stock.code)}
                    onChange={() => onToggle(stock.code)}
                    className="mt-1 rounded"
                  />
                  <span>
                    <span className="block text-lg font-semibold text-gray-900 dark:text-white">
                      #{stock.rank} {stock.name} <span className="text-sm text-gray-500">{stock.code}</span>
                      <span className={`ml-2 rounded-full px-2 py-0.5 text-xs ${
                        stock.actionable
                          ? 'bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-300'
                          : 'bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300'
                      }`}>
                        {stock.actionable ? '可操作候选' : '观察候选'}
                      </span>
                    </span>
                    <span className="text-sm text-gray-500">
                      ¥{stock.current_price.toFixed(2)} · {stock.change_percent >= 0 ? '+' : ''}{stock.change_percent.toFixed(2)}%
                      {' '}· 换手 {stock.turnover_rate.toFixed(2)}%
                    </span>
                  </span>
                </label>
                <div className="text-right">
                  <div className="text-2xl font-bold text-purple-600">{stock.score.toFixed(1)}</div>
                  <div className="text-xs text-gray-500">{stock.light_count}/4 灯</div>
                </div>
              </div>
              <div className="mt-4 grid grid-cols-4 gap-2">
                {(Object.keys(LIGHT_LABELS) as Array<keyof FourLightsCandidate['lights']>).map((key) => (
                  <div
                    key={key}
                    title={LIGHT_TITLES[key]}
                    className={`rounded-lg px-2 py-2 text-center text-xs font-medium ${
                      stock.lights[key]
                        ? 'border border-red-200 bg-gradient-to-b from-red-50 to-red-100 text-red-700 shadow-sm shadow-red-200 dark:border-red-800 dark:from-red-900/40 dark:to-red-900/20 dark:text-red-300'
                        : 'bg-gray-100 text-gray-400 dark:bg-gray-700'
                    }`}
                  >
                    <div className={`text-lg ${stock.lights[key] ? 'drop-shadow-[0_0_4px_rgba(220,38,38,0.65)]' : ''}`}>
                      {stock.lights[key] ? '●' : '○'}
                    </div>
                    {LIGHT_LABELS[key]}
                  </div>
                ))}
              </div>
              <div className="mt-3 text-xs text-gray-500">
                <div className="mb-1">
                  趋势参考：现价 {stock.current_price.toFixed(2)}
                  {' '}· MA5 {stock.details.ma5 ?? '--'}
                  {' '}· MA10 {stock.details.ma10 ?? '--'}
                  {' '}· MA20 {stock.details.ma20 ?? '--'}
                  {' '}· DIF {stock.details.macd_dif ?? '--'} / DEA {stock.details.macd_dea ?? '--'}
                </div>
                RSI {stock.details.rsi14 ?? '--'} · 5日涨幅 {stock.details.return_5d ?? '--'}%
                {' '}· 预计量比 {stock.details.projected_volume_ratio ?? '--'}
                {' '}· {stock.details.main_net_inflow_5d_wan != null
                  ? `5日主力净流入 ${stock.details.main_net_inflow_5d_wan} 万`
                  : stock.details.main_net_inflow_today_wan != null
                    ? `当日主力净流入 ${stock.details.main_net_inflow_today_wan} 万（降级）`
                    : '主力资金暂缺'}
              </div>
              {stock.risk_flags.length > 0 && (
                <p className="mt-2 text-xs text-amber-600">注意：{stock.risk_flags.join('；')}</p>
              )}
              <div className="mt-4 flex gap-2">
                <Link to={`/stock/${stock.code}`} className="rounded bg-blue-600 px-3 py-1.5 text-sm text-white">详情</Link>
                <button
                  onClick={() => void onAddWatchlist(stock.code, stock.name)}
                  disabled={addingMap[stock.code] || addedMap[stock.code]}
                  className="rounded bg-emerald-600 px-3 py-1.5 text-sm text-white disabled:opacity-50"
                >
                  {addedMap[stock.code] ? '已加入' : addingMap[stock.code] ? '加入中' : '加入自选'}
                </button>
              </div>
            </article>
          ))}
        </div>
      )}
      <SignalHistory history={history} strategy="four_lights" />
    </div>
  );
}

const OVERNIGHT_CHECK_LABELS: Record<keyof OvernightCandidate['checks'], string> = {
  gain_band: '急跌洗盘带',
  liquidity: '流动性',
  limit_memory: '多头/基因',
  above_ma5: 'MA60支撑',
  volume_active: '缩量承接',
};

function OvernightResults({
  data,
  history,
  scanning,
  error,
  selectedCodes,
  onToggle,
  onAddWatchlist,
  addingMap,
  addedMap,
}: {
  data: OvernightScan | null;
  history: FourLightsRun[];
  scanning: boolean;
  error: string | null;
  selectedCodes: string[];
  onToggle: (code: string) => void;
  onAddWatchlist: (code: string, name: string) => Promise<void>;
  addingMap: Record<string, boolean>;
  addedMap: Record<string, boolean>;
}) {
  if (scanning && !data) {
    return (
      <div className="rounded-lg border border-gray-200 bg-white p-12 dark:border-gray-700 dark:bg-gray-800">
        <div className="flex flex-col items-center">
          <LoadingSpinner size="large" />
          <p className="mt-4 text-gray-500">正在扫描尾盘隔夜候选，通常需要10至30秒...</p>
        </div>
      </div>
    );
  }
  if (error) {
    return <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-red-700">{error}</div>;
  }
  if (!data) {
    return (
      <div className="rounded-lg border border-dashed border-rose-300 bg-rose-50/50 py-14 text-center dark:border-rose-800 dark:bg-rose-900/10">
        <div className="text-lg font-medium text-rose-800 dark:text-rose-300">尚未执行隔夜扫描</div>
        <p className="mt-2 text-sm text-gray-500">建议14:20后扫描；默认次日竞价或开盘卖出，下一交易日验证。</p>
        {history.length > 0 && <SignalHistory history={history} strategy="overnight" />}
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800 dark:border-rose-800 dark:bg-rose-900/20 dark:text-rose-200">
        本次从 {data.universe_count} 只高流动性股票中预筛 {data.preselected_count} 只，
        得到 {data.count} 只隔夜候选，其中 {data.actionable_count} 只达到可操作标准。
        持有周期：{data.holding_horizon}。{data.timing_note}；{data.validation_target}。
      </div>
      {data.stocks.length === 0 ? (
        <div className="rounded-lg border border-gray-200 bg-white py-12 text-center text-gray-500 dark:border-gray-700 dark:bg-gray-800">
          当前没有符合隔夜条件的标的，建议空仓观望。
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {data.stocks.map((stock) => (
            <article key={stock.code} className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm dark:border-gray-700 dark:bg-gray-800">
              <div className="flex items-start justify-between gap-3">
                <label className="flex items-start gap-3">
                  <input
                    type="checkbox"
                    checked={selectedCodes.includes(stock.code)}
                    onChange={() => onToggle(stock.code)}
                    className="mt-1 rounded"
                  />
                  <span>
                    <span className="block text-lg font-semibold text-gray-900 dark:text-white">
                      #{stock.rank} {stock.name} <span className="text-sm text-gray-500">{stock.code}</span>
                      <span className={`ml-2 rounded-full px-2 py-0.5 text-xs ${
                        stock.actionable
                          ? 'bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-300'
                          : 'bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300'
                      }`}>
                        {stock.actionable ? '可操作隔夜' : '观察候选'}
                      </span>
                    </span>
                    <span className="text-sm text-gray-500">
                      ¥{stock.current_price.toFixed(2)} · {stock.change_percent >= 0 ? '+' : ''}{stock.change_percent.toFixed(2)}%
                      {' '}· 换手 {stock.turnover_rate.toFixed(2)}%
                      {' '}· 流通市值 {stock.details.circulating_market_cap_yi ?? '--'} 亿
                    </span>
                  </span>
                </label>
                <div className="text-right">
                  <div className="text-2xl font-bold text-rose-600">{stock.score.toFixed(1)}</div>
                  <div className="text-xs text-gray-500">{stock.pass_count}/5 项</div>
                </div>
              </div>
              <div className="mt-4 grid grid-cols-5 gap-2">
                {(Object.keys(OVERNIGHT_CHECK_LABELS) as Array<keyof OvernightCandidate['checks']>).map((key) => (
                  <div
                    key={key}
                    className={`rounded-lg px-1 py-2 text-center text-[11px] font-medium ${
                      stock.checks[key]
                        ? 'border border-red-200 bg-gradient-to-b from-red-50 to-red-100 text-red-700'
                        : 'bg-gray-100 text-gray-400'
                    }`}
                  >
                    <div>{stock.checks[key] ? '●' : '○'}</div>
                    {OVERNIGHT_CHECK_LABELS[key]}
                  </div>
                ))}
              </div>
              <div className="mt-3 text-xs text-gray-500">
                MA5 {stock.details.ma5 ?? '--'} · 预计量比 {stock.details.projected_volume_ratio ?? '--'}
                {' '}· 近5日涨停 {stock.details.recent_limit_days ?? 0} 次
              </div>
              <p className="mt-2 text-xs text-rose-700 dark:text-rose-300">{stock.sell_plan}</p>
              {stock.risk_flags.length > 0 && (
                <p className="mt-2 text-xs text-amber-600">注意：{stock.risk_flags.join('；')}</p>
              )}
              <div className="mt-4 flex gap-2">
                <Link to={`/stock/${stock.code}`} className="rounded bg-blue-600 px-3 py-1.5 text-sm text-white">详情</Link>
                <button
                  onClick={() => void onAddWatchlist(stock.code, stock.name)}
                  disabled={addingMap[stock.code] || addedMap[stock.code]}
                  className="rounded bg-emerald-600 px-3 py-1.5 text-sm text-white disabled:opacity-50"
                >
                  {addedMap[stock.code] ? '已加入' : addingMap[stock.code] ? '加入中' : '加入自选'}
                </button>
              </div>
            </article>
          ))}
        </div>
      )}
      <SignalHistory history={history} strategy="overnight" />
    </div>
  );
}

const SIGNAL_CHECK_LABELS: Record<string, string> = {
  // 缠论
  chan_structure: '缠论结构',
  no_top_risk: '无顶背驰/三卖',
  volume_price: '量价配合',
  capital_support: '资金支撑',
  // 四灯
  trend: '底线趋势',
  momentum: '乖离超跌',
  volume: '缩量企稳',
  capital: '洗盘/资金',
  // 尾盘反转
  gain_band: '急跌洗盘带',
  liquidity: '流动性',
  limit_memory: '多头/基因',
  above_ma5: 'MA60支撑',
  volume_active: '缩量承接',
};

function formatDateTime(iso?: string | null): string {
  if (!iso) return '--';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

function SignalHistory({
  history,
  strategy,
}: {
  history: FourLightsRun[];
  strategy: 'chan' | 'four_lights' | 'overnight';
}) {
  const queryClient = useQueryClient();
  const [deletingRunId, setDeletingRunId] = useState<string | null>(null);
  const [clearing, setClearing] = useState(false);
  const [expandedRunId, setExpandedRunId] = useState<string | null>(null);
  const [focusedCode, setFocusedCode] = useState<string | null>(null);
  const queryKey =
    strategy === 'chan'
      ? ['chan-history']
      : strategy === 'four_lights'
        ? ['four-lights-history']
        : ['overnight-history'];

  const summaryStats = (() => {
    const allStocks = history.flatMap((r) => r.stocks || []);
    const validated = allStocks.filter(
      (s) => s.validation_status === 'validated' && s.validation_return_pct != null
    );
    const wins = validated.filter((s) => (s.validation_return_pct ?? 0) > 0).length;
    const avgRet =
      validated.length > 0
        ? validated.reduce((acc, s) => acc + (s.validation_return_pct ?? 0), 0) / validated.length
        : null;
    return {
      totalSignals: allStocks.length,
      validatedCount: validated.length,
      winRatePct: validated.length > 0 ? Math.round((wins / validated.length) * 1000) / 10 : null,
      avgReturnPct: avgRet != null ? Math.round(avgRet * 100) / 100 : null,
    };
  })();

  const handleDelete = async (run: FourLightsRun) => {
    const label = new Date(run.created_at).toLocaleString('zh-CN');
    if (!window.confirm(`确认删除 ${label} 的整次扫描及验证记录吗？`)) return;
    setDeletingRunId(run.run_id);
    try {
      if (strategy === 'chan') {
        await stockAPI.deleteChanHistory(run.run_id);
      } else if (strategy === 'four_lights') {
        await stockAPI.deleteFourLightsHistory(run.run_id);
      } else {
        await stockAPI.deleteOvernightHistory(run.run_id);
      }
      if (expandedRunId === run.run_id) setExpandedRunId(null);
      await queryClient.invalidateQueries({ queryKey });
    } catch (error) {
      window.alert(error instanceof Error ? error.message : '删除历史记录失败');
    } finally {
      setDeletingRunId(null);
    }
  };

  const handleClearAll = async () => {
    if (!window.confirm('确认清空当前策略的全部历史信号与验证记录吗？此操作不可恢复。')) return;
    setClearing(true);
    try {
      if (strategy === 'chan') {
        await stockAPI.clearChanHistory();
      } else if (strategy === 'four_lights') {
        await stockAPI.clearFourLightsHistory();
      } else {
        await stockAPI.clearOvernightHistory();
      }
      setExpandedRunId(null);
      await queryClient.invalidateQueries({ queryKey });
    } catch (error) {
      window.alert(error instanceof Error ? error.message : '清空历史记录失败');
    } finally {
      setClearing(false);
    }
  };

  const toggleRun = (runId: string, code?: string) => {
    if (expandedRunId === runId && !code) {
      setExpandedRunId(null);
      setFocusedCode(null);
    } else {
      setExpandedRunId(runId);
      setFocusedCode(code || null);
    }
  };

  if (history.length === 0) return null;
  return (
    <section className="mt-6 text-left">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-gray-900 dark:text-white">
            历史信号验证（点击记录可展开当时评分、指标与验证时间点）
          </h3>
          <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-gray-500 dark:text-gray-400">
            <span>累计记录 {summaryStats.totalSignals} 条 · 已验证 {summaryStats.validatedCount} 条</span>
            {summaryStats.winRatePct != null && (
              <span className="font-semibold text-gray-800 dark:text-gray-200">
                实盘验证胜率：<span className={summaryStats.winRatePct >= 50 ? 'text-red-600' : 'text-green-600'}>{summaryStats.winRatePct}%</span>
              </span>
            )}
            {summaryStats.avgReturnPct != null && (
              <span className="font-semibold text-gray-800 dark:text-gray-200">
                验证均益：
                <span className={summaryStats.avgReturnPct >= 0 ? 'text-red-600' : 'text-green-600'}>
                  {summaryStats.avgReturnPct >= 0 ? '+' : ''}
                  {summaryStats.avgReturnPct}%
                </span>
              </span>
            )}
          </div>
        </div>
        <button
          type="button"
          onClick={() => void handleClearAll()}
          disabled={clearing}
          className="rounded border border-red-200 px-2 py-1 text-xs text-red-600 hover:bg-red-50 disabled:opacity-50 dark:border-red-800 dark:hover:bg-red-900/20"
        >
          {clearing ? '清空中...' : '清空全部'}
        </button>
      </div>
      <div className="space-y-2.5">
        {history.slice(0, 10).map((run) => {
          const isExpanded = expandedRunId === run.run_id;
          const runValidatedAt =
            run.validated_at ||
            run.stocks.find((s) => s.validated_at)?.validated_at ||
            null;
          const runRets = run.stocks
            .filter((s) => s.validation_status === 'validated' && s.validation_return_pct != null)
            .map((s) => s.validation_return_pct as number);
          const runAvg =
            run.avg_return_pct != null
              ? run.avg_return_pct
              : runRets.length > 0
                ? Math.round((runRets.reduce((a, b) => a + b, 0) / runRets.length) * 100) / 100
                : null;

          return (
            <div
              key={run.run_id}
              className={`rounded-lg border bg-white text-sm transition-colors dark:bg-gray-800 ${
                isExpanded
                  ? 'border-blue-400 shadow-sm dark:border-blue-600'
                  : 'border-gray-200 dark:border-gray-700'
              }`}
            >
              <div
                role="button"
                tabIndex={0}
                onClick={() => toggleRun(run.run_id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    toggleRun(run.run_id);
                  }
                }}
                className="cursor-pointer p-3 hover:bg-gray-50/70 dark:hover:bg-gray-700/40"
              >
                <div className="mb-2 flex flex-wrap items-center justify-between gap-3 text-xs text-gray-500 dark:text-gray-400">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-gray-800 dark:text-gray-200">
                      扫描：{formatDateTime(run.created_at)}
                    </span>
                    <span className="rounded bg-gray-100 px-1.5 py-0.5 dark:bg-gray-700">
                      {run.session === 'morning' ? '早盘' : '尾盘'}
                    </span>
                    {runValidatedAt ? (
                      <span className="text-emerald-700 dark:text-emerald-300">
                        验证时间：{formatDateTime(runValidatedAt)}
                      </span>
                    ) : (
                      <span className="text-amber-600 dark:text-amber-400">
                        待验证（{run.session === 'morning' ? '当日14:30后/次日' : '下一交易日'}自动核算）
                      </span>
                    )}
                    {runAvg != null && (
                      <span className={`font-semibold ${runAvg >= 0 ? 'text-red-600' : 'text-green-600'}`}>
                        均益 {runAvg >= 0 ? '+' : ''}
                        {runAvg}%
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-blue-600 dark:text-blue-400 font-medium">
                      {isExpanded ? '收起详情 ▲' : '查看详情 ▼'}
                    </span>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleDelete(run);
                      }}
                      disabled={deletingRunId === run.run_id}
                      className="rounded border border-red-200 px-2 py-0.5 text-xs text-red-600 hover:bg-red-50 disabled:opacity-50 dark:border-red-800 dark:hover:bg-red-900/20"
                    >
                      {deletingRunId === run.run_id ? '删除中...' : '删除'}
                    </button>
                  </div>
                </div>

                <div className="flex flex-wrap gap-2">
                  {run.stocks.map((stock) => {
                    const ret = stock.validation_return_pct;
                    return (
                      <button
                        type="button"
                        key={stock.code}
                        onClick={(e) => {
                          e.stopPropagation();
                          toggleRun(run.run_id, stock.code);
                        }}
                        className={`rounded px-2.5 py-1 text-xs transition-colors ${
                          isExpanded && focusedCode === stock.code
                            ? 'bg-blue-600 text-white'
                            : 'bg-gray-100 text-gray-800 hover:bg-blue-50 dark:bg-gray-700 dark:text-gray-200 dark:hover:bg-gray-600'
                        }`}
                      >
                        <span className="font-medium">{stock.name || stock.code}</span>
                        <span className="mx-1 opacity-75">({Number(stock.score || 0).toFixed(0)}分)</span>
                        {ret == null ? (
                          <span className="opacity-70">待验证</span>
                        ) : (
                          <span
                            className={`font-semibold ${
                              isExpanded && focusedCode === stock.code
                                ? 'text-white'
                                : ret >= 0
                                  ? 'text-red-600 dark:text-red-400'
                                  : 'text-green-600 dark:text-green-400'
                            }`}
                          >
                            {ret >= 0 ? '+' : ''}
                            {ret.toFixed(2)}%
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>

              {isExpanded && (
                <div className="border-t border-gray-200 bg-gray-50/60 p-4 dark:border-gray-700 dark:bg-gray-900/50">
                  <div className="grid gap-3 md:grid-cols-2">
                    {run.stocks.map((stock) => {
                      const d = stock.details || {};
                      const lightsEntries = Object.entries(stock.lights || {});
                      const isFocused = focusedCode === stock.code;
                      const ret = stock.validation_return_pct;
                      const reasons = Array.isArray(d.score_reasons) ? (d.score_reasons as string[]) : [];
                      const risks = Array.isArray(d.risk_flags) ? (d.risk_flags as string[]) : [];
                      return (
                        <div
                          key={stock.code}
                          className={`rounded-lg border bg-white p-3.5 text-xs dark:bg-gray-800 ${
                            isFocused
                              ? 'border-blue-500 ring-2 ring-blue-200 dark:ring-blue-900'
                              : 'border-gray-200 dark:border-gray-700'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div>
                              <Link
                                to={`/stock/${stock.code}`}
                                className="text-sm font-bold text-blue-600 hover:underline dark:text-blue-400"
                              >
                                {stock.name || stock.code} ({stock.code})
                              </Link>
                              {d.market_regime_label && (
                                <span className="ml-2 rounded bg-gray-100 px-1.5 py-0.5 text-[11px] text-gray-600 dark:bg-gray-700 dark:text-gray-300">
                                  当时情绪：{String(d.market_regime_label)}
                                </span>
                              )}
                            </div>
                            <div className="text-right">
                              <span className="text-base font-bold text-indigo-600 dark:text-indigo-400">
                                {Number(stock.score || 0).toFixed(1)}分
                              </span>
                              <span className="ml-1.5 text-gray-500">· {stock.light_count}项通过</span>
                            </div>
                          </div>

                          {/* 价格与验证时间对比 */}
                          <div className="mt-2 rounded bg-gray-50 p-2 dark:bg-gray-900/70">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span>
                                信号价：<b>¥{Number(stock.signal_price).toFixed(2)}</b>
                                {' → '}
                                验证价：
                                <b>
                                  {stock.validation_price != null
                                    ? `¥${Number(stock.validation_price).toFixed(2)}`
                                    : '待验证'}
                                </b>
                              </span>
                              {ret != null && (
                                <span className={`font-bold ${ret >= 0 ? 'text-red-600' : 'text-green-600'}`}>
                                  {ret >= 0 ? '+' : ''}
                                  {ret.toFixed(2)}%
                                </span>
                              )}
                            </div>
                            <div className="mt-1 flex flex-wrap gap-3 text-[11px] text-gray-500">
                              <span>扫描时间：{formatDateTime(run.created_at)}</span>
                              <span>
                                验证时间：{stock.validated_at ? formatDateTime(stock.validated_at) : '尚未到达验证窗口'}
                              </span>
                            </div>
                          </div>

                          {/* 检查项 / 亮灯详情 */}
                          {lightsEntries.length > 0 && (
                            <div className="mt-2 flex flex-wrap gap-1.5">
                              {lightsEntries.map(([k, ok]) => (
                                <span
                                  key={k}
                                  className={`rounded px-2 py-0.5 text-[11px] ${
                                    ok
                                      ? 'bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-900/30 dark:text-emerald-300 dark:border-emerald-800'
                                      : 'bg-gray-100 text-gray-400 dark:bg-gray-700'
                                  }`}
                                >
                                  {ok ? '●' : '○'} {SIGNAL_CHECK_LABELS[k] || k}
                                </span>
                              ))}
                            </div>
                          )}

                          {/* 当时指标快照 */}
                          <div className="mt-2 space-y-1 text-[11px] text-gray-600 dark:text-gray-300">
                            <div className="flex flex-wrap gap-x-3 gap-y-0.5">
                              {d.change_percent != null && <span>当时涨幅：{Number(d.change_percent) >= 0 ? '+' : ''}{Number(d.change_percent).toFixed(2)}%</span>}
                              {d.turnover_rate != null && <span>换手：{Number(d.turnover_rate).toFixed(2)}%</span>}
                              {d.chan_signal && <span>缠论信号：{String(d.chan_signal)}</span>}
                              {d.resonance_type && d.resonance_type !== 'NONE' && <span>共振：{String(d.resonance_type)}</span>}
                              {d.bias10 != null && <span>BIAS10：{d.bias10}%</span>}
                              {d.rsi14 != null && <span>RSI14：{d.rsi14}</span>}
                              {d.clv != null && <span>CLV：{d.clv}</span>}
                              {d.rsrs_right != null && <span>RSRS：{d.rsrs_right}</span>}
                              {d.projected_volume_ratio != null && <span>量比：{d.projected_volume_ratio}</span>}
                              {d.main_net_inflow_5d_wan != null && <span>5日主力：{d.main_net_inflow_5d_wan}万</span>}
                            </div>
                            {(d.ma5 != null || d.ma10 != null || d.ma20 != null || d.ma60 != null) && (
                              <div>
                                均线：MA5 {d.ma5 ?? '--'} · MA10 {d.ma10 ?? '--'} · MA20 {d.ma20 ?? '--'}
                                {d.ma60 != null ? ` · MA60 ${d.ma60}` : ''}
                              </div>
                            )}
                            {(d.daily_zs_zd != null || d.stop_loss_ref != null || d.target_ref != null) && (
                              <div>
                                {d.daily_zs_zd != null && `日线中枢 [${d.daily_zs_zd}, ${d.daily_zs_zg ?? '--'}] · `}
                                {d.stop_loss_ref != null && `止损参考 ${d.stop_loss_ref} · `}
                                {d.target_ref != null && `目标参考 ${d.target_ref}`}
                              </div>
                            )}
                            {(d.action_hint || d.sell_plan) && (
                              <div className="rounded bg-blue-50 px-2 py-1 text-blue-800 dark:bg-blue-900/20 dark:text-blue-200">
                                当时计划：{String(d.action_hint || d.sell_plan)}
                              </div>
                            )}
                            {reasons.length > 0 && (
                              <div className="text-emerald-700 dark:text-emerald-300">
                                亮点：{reasons.join('；')}
                              </div>
                            )}
                            {risks.length > 0 && (
                              <div className="text-amber-600 dark:text-amber-400">
                                风险提示：{risks.join('；')}
                              </div>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
