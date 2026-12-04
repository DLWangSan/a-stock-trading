/**
 * API服务 - 与后端通信
 */
import { resolveDefaultApiBaseUrl, useConfigStore } from '../store/configStore';
import { useAuthStore, type AuthUser } from '../store/authStore';

const API_BASE_URL = resolveDefaultApiBaseUrl();

function getLocalAIOverrides(): {
  override_api_key?: string;
  override_provider?: string;
  override_model?: string;
} {
  const state = useConfigStore.getState();
  const provider = state.getDefaultAiProvider();
  const apiKey = state.getProviderApiKey(provider);
  const model = state.getProviderModel(provider);
  const payload: {
    override_api_key?: string;
    override_provider?: string;
    override_model?: string;
  } = {};
  if (provider) payload.override_provider = provider;
  if (apiKey) payload.override_api_key = apiKey;
  if (model) payload.override_model = model;
  return payload;
}

export interface StockRealtime {
  code: string;
  name: string;
  current_price: number;
  change_percent: number;
  volume: number;
  amount: number;
  high: number;
  low: number;
  open: number;
  yesterday_close: number;
  turnover_rate?: number; // 换手率
}

export interface StockComprehensive {
  code: string;
  realtime: StockRealtime;
  daily_count: number;
  daily?: any[];
  indicators?: any;
  money_flow?: any;
  fundamental?: any;
  industry_comparison?: any;
}

export interface WatchlistItem {
  id: number;
  code: string;
  name: string;
  sort_order: number;
}

export type TradingStyle = 'ultra_short' | 'short' | 'medium' | 'long';
export type RiskLevel = 'conservative' | 'balanced' | 'aggressive';

export interface TradingProfile {
  style: TradingStyle;
  style_label: string;
  holding_horizon: string;
  focus: string;
  risk_level: RiskLevel;
  max_single_position_pct: number;
  max_total_position_pct: number;
  default_stop_loss_pct: number;
  default_take_profit_pct: number;
  available_cash: number;
  allow_intraday_t: boolean;
  notes: string;
  updated_at?: string | null;
}

export interface Position {
  id: number;
  code: string;
  name: string;
  quantity: number;
  available_quantity: number;
  avg_cost: number;
  opened_at?: string | null;
  target_price?: number | null;
  stop_loss_price?: number | null;
  thesis: string;
  notes: string;
  current_price?: number | null;
  change_percent?: number | null;
  market_value?: number | null;
  cost_value: number;
  profit?: number | null;
  profit_pct?: number | null;
  position_pct?: number | null;
  updated_at?: string | null;
}

export interface Portfolio {
  profile: TradingProfile;
  positions: Position[];
  summary: {
    position_count: number;
    total_cost: number;
    total_market_value?: number | null;
    total_profit?: number | null;
    total_profit_pct?: number | null;
    market_data_complete: boolean;
    available_cash: number;
    total_assets: number;
    total_position_pct: number;
    remaining_position_capacity: number;
    available_for_new_position: number;
  };
}

export interface FourLightsCandidate {
  code: string;
  name: string;
  current_price: number;
  change_percent: number;
  amount: number;
  turnover_rate: number;
  score: number;
  rank: number;
  light_count: number;
  actionable: boolean;
  lights: Record<'trend' | 'momentum' | 'volume' | 'capital', boolean>;
  details: Record<string, number | string | null>;
  score_reasons: string[];
  risk_flags: string[];
}

export interface FourLightsScan {
  run_id: string;
  strategy: 'four_lights';
  description: string;
  strategy_style: 'short_ultra';
  holding_horizon: string;
  session: 'morning' | 'afternoon';
  scan_time: string;
  validation_target: string;
  universe_count: number;
  preselected_count: number;
  count: number;
  actionable_count: number;
  stocks: FourLightsCandidate[];
}

export interface FourLightsRun {
  run_id: string;
  strategy: string;
  session: 'morning' | 'afternoon';
  created_at: string;
  validation_status: 'pending' | 'validated';
  validated_at?: string | null;
  validated_count?: number;
  win_count?: number;
  avg_return_pct?: number | null;
  stocks: Array<{
    code: string;
    name: string;
    signal_price: number;
    score: number;
    light_count: number;
    lights: FourLightsCandidate['lights'] | Record<string, boolean>;
    details?: Record<string, any>;
    validation_status: 'pending' | 'validated';
    validation_price?: number | null;
    validation_return_pct?: number | null;
    validated_at?: string | null;
  }>;
}

export interface MarketRegime {
  timestamp: string;
  regime_code: 'ice_point' | 'recovery' | 'bull_rush' | 'divergence' | 'ebb_tide';
  regime_label: string;
  advice: string;
  suggested_max_position_pct: number;
  allow_aggressive_relay: boolean;
  indices: Array<{
    name: string;
    code: string;
    price?: number | null;
    change_percent?: number | null;
    above_ma20?: boolean | null;
  }>;
  breadth: {
    sample_count: number;
    advancers: number;
    decliners: number;
    breadth_ratio?: number | null;
    median_change_pct?: number | null;
    top_liquid_amount_yi?: number | null;
  };
  limit_stats: {
    limit_up_count?: number | null;
    limit_down_count?: number | null;
    broken_limit_count?: number | null;
    broken_rate_pct?: number | null;
    max_consecutive_boards?: number | null;
  };
  top_sectors: Array<{ industry: string; limit_up_count: number }>;
}

export interface ChanTimeframeResult {
  timeframe: string;
  available: boolean;
  bar_count: number;
  bi_count: number;
  zhongshu_count: number;
  latest_zhongshu?: {
    zd: number;
    zg: number;
    dd: number;
    gg: number;
    start_time: string;
    end_time: string;
    bi_count: number;
    width_pct: number;
  } | null;
  bis: Array<{
    bi_index: number;
    direction: 'up' | 'down';
    start_time: string;
    end_time: string;
    start_price: number;
    end_price: number;
    amplitude_pct: number;
    macd_area: number;
  }>;
  fractals: Array<{
    type: 'top' | 'bottom';
    time: string;
    price: number;
  }>;
  divergence: {
    bullish_divergence: boolean;
    bearish_divergence: boolean;
    divergence_ratio?: number | null;
    note: string;
  };
  evaluation: {
    primary_signal: string;
    signals: string[];
    signal_strength: number;
    position_vs_zs: string;
    support_level?: number | null;
    resistance_level?: number | null;
    stop_loss_ref?: number | null;
    target_ref?: number | null;
    entry_zone?: number[] | null;
    risk_reward_ratio?: number | null;
    action_hint?: string;
  };
}

export interface ChanAnalysis {
  daily: ChanTimeframeResult;
  min30: ChanTimeframeResult;
  min5?: ChanTimeframeResult | null;
  resonance: {
    type: string;
    score: number;
    daily_signal: string;
    min30_signal: string;
    min5_signal: string;
    notes: string[];
  };
}

export interface ChanCandidate {
  code: string;
  name: string;
  current_price: number;
  change_percent: number;
  amount: number;
  turnover_rate: number;
  chan_signal: string;
  resonance_type: string;
  action_stance?: string;
  entry_zone?: number[] | null;
  action_hint?: string;
  stop_loss_ref?: number | null;
  target_ref?: number | null;
  risk_reward_ratio?: number | null;
  score: number;
  rank: number;
  actionable: boolean;
  recommended: boolean;
  checks: Record<'chan_structure' | 'no_top_risk' | 'volume_price' | 'capital_support', boolean>;
  details: Record<string, number | string | number[] | null>;
  score_reasons: string[];
  risk_flags: string[];
  holding_horizon: string;
}

export interface PortfolioAdviceSimulation {
  add_lots: number;
  add_shares: number;
  estimated_cash: number;
  new_avg_cost: number;
  new_required_gain_pct: number;
  new_position_pct?: number | null;
  within_budget: boolean;
}

export interface PortfolioAdviceItem {
  code: string;
  name: string;
  status: 'loss' | 'profit' | 'unavailable';
  current_price?: number;
  avg_cost?: number;
  quantity?: number;
  available_quantity?: number;
  position_pct?: number;
  profit_yuan?: number;
  pnl_pct?: number;
  required_gain_pct?: number;
  breakeven_gap_yuan?: number;
  action_badge: string;
  action_tone: 'danger' | 'warning' | 'opportunity' | 'info' | 'profit' | 'neutral';
  headline_instruction: string;
  action_steps: string[];
  levels?: {
    vwap?: number | null;
    ma5?: number | null;
    ma10?: number | null;
    ma20?: number | null;
    atr14_pct?: number | null;
    support?: number | null;
    support_source?: string;
    resistance?: number | null;
    resistance_source?: string;
    trailing_stop?: number | null;
    take_profit_target?: number | null;
    min30_zs_zd?: number | null;
    min30_zs_zg?: number | null;
  };
  chan?: {
    daily_signal: string;
    min30_signal: string;
    daily_position?: string;
    min30_position?: string;
    structure_summary?: string;
    resonance_type: string;
  };
  capital_flow?: {
    today_main_net_wan?: number | null;
    flow_5d_sum_wan?: number | null;
    flow_5d_pos_days?: number | null;
    capital_label?: string;
  };
  stock_diagnosis?: {
    trend_stage?: string;
    trend_label?: string;
    momentum_label?: string;
    capital_label?: string;
    structure_summary?: string;
    vol_ratio?: number | null;
    rsi14?: number | null;
    macd_state?: string;
    support_detail?: string;
    resistance_detail?: string;
  };
  t_trade_plan?: {
    enabled: boolean;
    max_t_lots: number;
    suggested_t_lots: number;
    buy_zone_price: number;
    sell_zone_price: number;
    net_profit_per_cycle_yuan: number;
    cost_drop_per_cycle: number;
    estimated_cycles_to_breakeven?: number | null;
  };
  add_position_plan?: {
    allowed: boolean;
    block_reason?: string | null;
    max_add_lots: number;
    usable_cash_for_stock: number;
    simulations: PortfolioAdviceSimulation[];
  };
}

export interface PortfolioAdvice {
  generated_at: string;
  market_regime: MarketRegime;
  stats: {
    total_holdings: number;
    loss_count: number;
    profit_count: number;
  };
  items: PortfolioAdviceItem[];
}

export interface ChanScan {
  run_id: string;
  strategy: 'chan';
  description: string;
  holding_horizon: string;
  session: 'morning' | 'afternoon';
  scan_time: string;
  validation_target: string;
  universe_count: number;
  preselected_count: number;
  count: number;
  actionable_count: number;
  market_regime?: MarketRegime;
  stocks: ChanCandidate[];
}

export interface BacktestResult {
  strategy: string;
  days: number;
  params: Record<string, number | boolean | string>;
  summary: {
    stock_count: number;
    total_trades: number;
    win_rate_pct: number;
    avg_trade_return_pct: number;
    profit_factor: number;
    avg_next_open_pct?: number;
    avg_portfolio_return_pct: number;
    worst_stock_drawdown_pct: number;
  };
  signal_breakdown?: Record<string, {
    count: number;
    win_rate_pct: number;
    avg_return_pct: number;
    profit_factor: number;
    avg_next_open_pct?: number;
  }>;
  recommendation?: string;
  per_stock: Array<{
    code: string;
    trade_count: number;
    return_pct: number;
    max_drawdown_pct: number;
  }>;
  recent_trades: Array<{
    code: string;
    signal: string;
    entry_date: string;
    entry_price: number;
    exit_date: string;
    exit_price: number;
    hold_days: number;
    shares: number;
    return_pct: number;
    reason: string;
  }>;
}

export interface OvernightCandidate {
  code: string;
  name: string;
  current_price: number;
  change_percent: number;
  amount: number;
  turnover_rate: number;
  score: number;
  rank: number;
  pass_count: number;
  actionable: boolean;
  recommended: boolean;
  checks: Record<'gain_band' | 'liquidity' | 'limit_memory' | 'above_ma5' | 'volume_active', boolean>;
  details: Record<string, number | string | null>;
  score_reasons: string[];
  risk_flags: string[];
  sell_plan: string;
  holding_horizon: string;
}

export interface OvernightScan {
  run_id: string;
  strategy: 'overnight';
  description: string;
  strategy_style: 'overnight_ultra';
  holding_horizon: string;
  session: 'afternoon';
  scan_time: string;
  validation_target: string;
  afternoon_ready: boolean;
  timing_note: string;
  universe_count: number;
  preselected_count: number;
  count: number;
  actionable_count: number;
  stocks: OvernightCandidate[];
  rules: Record<string, string>;
}

export interface Agent {
  id: number;
  name: string;
  type: 'default' | 'intraday_t' | 'review';
  prompt: string;
  enabled: boolean;
  ai_provider: string | null;
  model: string | null;
  sort_order: number;
}

export interface AnalysisResult {
  analysis: string;
  agent_name: string;
  agent_type: string;
  timestamp: string;
  recommendation?: {
    buy_price: number;
    sell_price: number;
  };
}

export interface DebateStep {
  phase: 'analysis' | 'debate';
  round: number;
  agent_id: number;
  agent_name: string;
  content: string;
  timestamp: string;
}

export interface DebateResult {
  steps: DebateStep[];
  report_md: string;
  analysis_rounds: number;
  debate_rounds: number;
}

export interface TradingPlan {
  code: string;
  current_price: number;
  atr14: number;
  chan_daily_signal: string;
  chan_30m_signal: string;
  regime_code: string;
  regime_label: string;
  is_holding: boolean;
  holding_quantity: number;
  available_quantity: number;
  avg_cost?: number | null;
  pnl_pct?: number | null;
  action_code: string;
  action_label: string;
  pullback_buy_low: number;
  pullback_buy_high: number;
  breakout_trigger: number;
  stop_loss: number;
  take_profit_1: number;
  take_profit_2: number;
  risk_reward_ratio: number;
  suggested_position_pct: number;
  suggested_lots: number;
  suggested_amount: number;
  is_simulated_capital?: boolean;
  base_capital_ref?: number;
  t_trade_buy?: number | null;
  t_trade_sell?: number | null;
  t_lots?: number;
  support_anchor?: string;
  resist_anchor?: string;
  trigger_condition: string;
  invalidation_condition: string;
  reason?: string;
  source?: 'quant_baseline' | 'ai_calibrated' | string;
}

export interface DebateJobStatus {
  job_id: string;
  code: string;
  name: string;
  agent_ids: number[];
  analysis_rounds: number;
  debate_rounds: number;
  meta?: {
    mode?: string;
    codes?: string[];
    decision_agent_id?: number;
    trading_plan?: TradingPlan;
  };
  status: 'queued' | 'running' | 'completed' | 'failed' | 'canceled';
  progress: number;
  steps: DebateStep[];
  report_md: string;
  error?: string | null;
  created_at: string;
  updated_at: string;
}

class StockAPI {
  private baseURL: string;

  constructor(baseURL: string = API_BASE_URL) {
    const storedUrl = useConfigStore.getState().apiBaseURL;
    if (
      storedUrl
      && !(typeof window !== 'undefined' && window.location.port !== '5173' && storedUrl.includes('127.0.0.1:5010'))
    ) {
      this.baseURL = storedUrl.replace(/\/+$/, '');
    } else {
      this.baseURL = baseURL.replace(/\/+$/, '');
    }
  }

  getBaseURL() {
    return this.baseURL;
  }

  setBaseURL(url: string) {
    this.baseURL = url;
  }

  private async request<T>(endpoint: string, options?: RequestInit): Promise<T> {
    const token = useAuthStore.getState().token;
    const authHeaders: Record<string, string> = token
      ? { Authorization: `Bearer ${token}` }
      : {};

    const response = await fetch(`${this.baseURL}${endpoint}`, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...authHeaders,
        ...options?.headers,
      },
    });

    if (!response.ok) {
      let message = response.statusText;
      if (response.status === 502 || response.status === 504) {
        message = '网关/代理请求超时(502)，扫描耗时略长或上游行情连接波动，请再试一次';
      }
      try {
        const body = await response.json();
        message = body?.error?.message || body?.error || body?.message || message;
      } catch {
        // 非 JSON 错误响应保留 HTTP 状态文本或超时提示
      }
      if (
        response.status === 401 &&
        !endpoint.startsWith('/api/auth/login') &&
        !endpoint.startsWith('/api/auth/register') &&
        !endpoint.startsWith('/api/auth/change-password')
      ) {
        useAuthStore.getState().clearAuth();
      }
      throw new Error(`API Error: ${message}`);
    }

    return response.json();
  }

  // 数据获取API
  async getRealtime(code: string): Promise<StockRealtime> {
    const response = await this.request<any>(`/api/sina/realtime/${code}`);
    // 后端返回格式可能是 { data: {...} } 或直接返回数据
    return response.data || response;
  }

  async getComprehensive(code: string): Promise<StockComprehensive> {
    const response = await this.request<any>(`/api/sina/comprehensive_with_indicators/${code}`);
    // 后端返回格式可能是 { data: {...} } 或直接返回数据
    return response.data || response;
  }

  async getSentiment(code: string, days: number = 7): Promise<any> {
    return this.request(`/api/sentiment/all/${code}?days=${days}&latest=10&hot=10`);
  }

  // 自选股API
  async getWatchlist(): Promise<WatchlistItem[]> {
    const data = await this.request<{ success: boolean; data: WatchlistItem[] }>('/api/watchlist');
    return data.data;
  }

  async addWatchlist(code: string, name?: string): Promise<WatchlistItem> {
    const data = await this.request<{ success: boolean; data: WatchlistItem }>('/api/watchlist', {
      method: 'POST',
      body: JSON.stringify({ code, name }),
    });
    return data.data;
  }

  async removeWatchlist(code: string): Promise<boolean> {
    const data = await this.request<{ success: boolean }>(`/api/watchlist/${code}`, {
      method: 'DELETE',
    });
    return data.success;
  }

  async updateWatchlistOrder(orders: Array<{ code: string; sort_order: number }>): Promise<boolean> {
    const data = await this.request<{ success: boolean }>('/api/watchlist/order', {
      method: 'POST',
      body: JSON.stringify({ orders }),
    });
    return data.success;
  }

  // 持仓与交易画像
  async getPortfolio(): Promise<Portfolio> {
    const data = await this.request<{ success: boolean; data: Portfolio }>('/api/portfolio');
    return data.data;
  }

  async getPortfolioAdvice(): Promise<PortfolioAdvice> {
    const data = await this.request<{ success: boolean; data: PortfolioAdvice }>('/api/portfolio/advice');
    return data.data;
  }

  async updateTradingProfile(updates: Partial<TradingProfile>): Promise<TradingProfile> {
    const data = await this.request<{ success: boolean; data: TradingProfile }>('/api/trading-profile', {
      method: 'PUT',
      body: JSON.stringify(updates),
    });
    return data.data;
  }

  async addPosition(position: {
    code: string;
    name?: string;
    quantity: number;
    available_quantity: number;
    avg_cost: number;
    opened_at?: string | null;
    target_price?: number | null;
    stop_loss_price?: number | null;
    thesis?: string;
    notes?: string;
  }): Promise<Position> {
    const data = await this.request<{ success: boolean; data: Position }>('/api/portfolio/positions', {
      method: 'POST',
      body: JSON.stringify(position),
    });
    return data.data;
  }

  async updatePosition(id: number, updates: Partial<Position>): Promise<Position> {
    const data = await this.request<{ success: boolean; data: Position }>(`/api/portfolio/positions/${id}`, {
      method: 'PUT',
      body: JSON.stringify(updates),
    });
    return data.data;
  }

  async removePosition(id: number): Promise<boolean> {
    const data = await this.request<{ success: boolean }>(`/api/portfolio/positions/${id}`, {
      method: 'DELETE',
    });
    return data.success;
  }

  async sellPosition(
    id: number,
    quantity: number,
    price: number,
  ): Promise<{
    deleted: boolean;
    position: Position | null;
    trade: {
      code: string;
      name: string;
      quantity: number;
      price: number;
      gross_amount: number;
      fee_rate: number;
      fee_min: number;
      fee: number;
      net_amount: number;
      cost_basis: number;
      realized_pnl: number;
      remaining_quantity: number;
      available_cash: number;
    };
  }> {
    const data = await this.request<{
      success: boolean;
      data: {
        deleted: boolean;
        position: Position | null;
        trade: {
          code: string;
          name: string;
          quantity: number;
          price: number;
          gross_amount: number;
          fee_rate: number;
          fee_min: number;
          fee: number;
          net_amount: number;
          cost_basis: number;
          realized_pnl: number;
          remaining_quantity: number;
          available_cash: number;
        };
      };
    }>(`/api/portfolio/positions/${id}/sell`, {
      method: 'POST',
      body: JSON.stringify({ quantity, price }),
    });
    return data.data;
  }

  async buyPosition(payload: {
    code: string;
    quantity: number;
    price: number;
    name?: string;
    target_price?: number | null;
    stop_loss_price?: number | null;
    thesis?: string;
  }): Promise<{
    position: Position;
    trade: {
      code: string;
      name: string;
      quantity: number;
      price: number;
      gross_amount: number;
      fee: number;
      total_cash_spent: number;
      new_avg_cost: number;
      total_quantity: number;
      available_quantity: number;
      available_cash: number;
    };
  }> {
    const data = await this.request<{ success: boolean; data: any }>('/api/portfolio/buy', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    return data.data;
  }

  async startPortfolioAnalysis(agentIds: number[]): Promise<{ job_id: string; name: string }> {
    const data = await this.request<{
      success: boolean;
      data: { job_id: string; name: string };
    }>('/api/portfolio/analyze', {
      method: 'POST',
      body: JSON.stringify({ agent_ids: agentIds, ...getLocalAIOverrides() }),
    });
    return data.data;
  }

  // 配置API
  async getConfig(key: string): Promise<string | null> {
    const data = await this.request<{ success: boolean; data: Record<string, string> }>(`/api/config/${key}`);
    return data.data[key] || null;
  }

  async getAllConfigs(): Promise<Record<string, string>> {
    const data = await this.request<{ success: boolean; data: Record<string, string> }>('/api/config');
    return data.data;
  }

  async setConfig(key: string, value: string): Promise<boolean> {
    const data = await this.request<{ success: boolean }>(`/api/config/${key}`, {
      method: 'POST',
      body: JSON.stringify({ value }),
    });
    return data.success;
  }

  // Agent API
  async getAgents(enabledOnly: boolean = false): Promise<Agent[]> {
    const data = await this.request<{ success: boolean; data: Agent[] }>(
      `/api/agents?enabled_only=${enabledOnly}`
    );
    return data.data;
  }

  async createAgent(agent: Partial<Agent>): Promise<number> {
    const data = await this.request<{ success: boolean; data: { id: number } }>('/api/agents', {
      method: 'POST',
      body: JSON.stringify(agent),
    });
    return data.data.id;
  }

  async updateAgent(id: number, updates: Partial<Agent>): Promise<boolean> {
    const data = await this.request<{ success: boolean }>(`/api/agents/${id}`, {
      method: 'PUT',
      body: JSON.stringify(updates),
    });
    return data.success;
  }

  async deleteAgent(id: number): Promise<boolean> {
    const data = await this.request<{ success: boolean }>(`/api/agents/${id}`, {
      method: 'DELETE',
    });
    return data.success;
  }

  // AI分析API
  async analyzeStock(code: string, agentId: number, useCache: boolean = true): Promise<AnalysisResult> {
    const data = await this.request<{ success: boolean; data: AnalysisResult }>(`/api/ai/analyze/${code}`, {
      method: 'POST',
      body: JSON.stringify({ agent_id: agentId, use_cache: useCache, ...getLocalAIOverrides() }),
    });
    return data.data;
  }

  async debateStock(
    code: string,
    agentIds: number[],
    analysisRounds: number = 3,
    debateRounds: number = 3
  ): Promise<DebateResult> {
    const data = await this.request<{ success: boolean; data: DebateResult }>(`/api/ai/debate/${code}`, {
      method: 'POST',
      body: JSON.stringify({
        agent_ids: agentIds,
        analysis_rounds: analysisRounds,
        debate_rounds: debateRounds,
        ...getLocalAIOverrides(),
      }),
    });
    return data.data;
  }

  async startDebateJob(
    code: string,
    agentIds: number[],
    analysisRounds: number = 3,
    debateRounds: number = 3
  ): Promise<{ job_id: string; name: string }> {
    const data = await this.request<{ success: boolean; data: { job_id: string; name: string } }>(`/api/ai/debate/start/${code}`, {
      method: 'POST',
      body: JSON.stringify({
        agent_ids: agentIds,
        analysis_rounds: analysisRounds,
        debate_rounds: debateRounds,
        ...getLocalAIOverrides(),
      }),
    });
    return data.data;
  }

  async getDebateJobStatus(jobId: string): Promise<DebateJobStatus> {
    const data = await this.request<{ success: boolean; data: DebateJobStatus }>(`/api/ai/debate/status/${jobId}`);
    return data.data;
  }

  async listDebateJobs(status?: string, limit: number = 50): Promise<DebateJobStatus[]> {
    const params = new URLSearchParams();
    if (status) params.append('status', status);
    params.append('limit', String(limit));
    const data = await this.request<{ success: boolean; data: DebateJobStatus[] }>(`/api/ai/debate/jobs?${params.toString()}`);
    return data.data;
  }

  async startMultiSelectDebate(
    codes: string[],
    agentIds: number[],
    analysisRounds: number = 2,
    debateRounds: number = 1,
    candidateContext?: string,
    strategyProfile?: {
      strategy?: string;
      label?: string;
      holding_horizon?: string;
      entry_window?: string;
      exit_plan?: string;
      decision_lens?: string;
      candidate_summary?: string;
    }
  ): Promise<{ job_id: string; name: string; strategy?: string; holding_horizon?: string }> {
    const data = await this.request<{
      success: boolean;
      data: { job_id: string; name: string; strategy?: string; holding_horizon?: string };
    }>('/api/ai/debate/start_multi', {
      method: 'POST',
      body: JSON.stringify({
        codes,
        agent_ids: agentIds,
        analysis_rounds: analysisRounds,
        debate_rounds: debateRounds,
        candidate_context: candidateContext,
        strategy_profile: strategyProfile,
        ...getLocalAIOverrides(),
      }),
    });
    return data.data;
  }

  async getStrongStocks(limitTime: string): Promise<any> {
    return this.request(`/api/strategy/strong_stocks?limit_time=${encodeURIComponent(limitTime)}`);
  }

  async getMarketRegime(refresh = false): Promise<MarketRegime> {
    const data = await this.request<{ success: boolean; data: MarketRegime }>(
      `/api/market/regime?refresh=${refresh ? 'true' : 'false'}`
    );
    return data.data;
  }

  async getChanAnalysis(code: string, include5m = false): Promise<ChanAnalysis> {
    const data = await this.request<{ success: boolean; data: ChanAnalysis }>(
      `/api/chan/${code}?include_5m=${include5m ? 'true' : 'false'}`
    );
    return data.data;
  }

  async scanChanStrategy(session: 'auto' | 'morning' | 'afternoon' = 'auto'): Promise<ChanScan> {
    const data = await this.request<{ success: boolean; data: ChanScan }>('/api/strategy/chan/scan', {
      method: 'POST',
      body: JSON.stringify({ session, top_n: 5 }),
    });
    return data.data;
  }

  async getChanHistory(limit = 10): Promise<FourLightsRun[]> {
    const data = await this.request<{ success: boolean; data: FourLightsRun[] }>(
      `/api/strategy/chan/history?limit=${limit}&validate=true`
    );
    return data.data;
  }

  async deleteChanHistory(runId: string): Promise<number> {
    const data = await this.request<{ success: boolean; data: { deleted: number } }>(
      `/api/strategy/chan/history/${encodeURIComponent(runId)}`,
      { method: 'DELETE' }
    );
    return data.data.deleted;
  }

  async clearChanHistory(): Promise<number> {
    const data = await this.request<{ success: boolean; data: { deleted: number } }>(
      '/api/strategy/chan/history',
      { method: 'DELETE' }
    );
    return data.data.deleted;
  }

  async runBacktest(payload: {
    codes: string[];
    strategy: 'chan' | 'four_lights' | 'overnight' | 'strong_stocks';
    days?: number;
    stop_loss_pct?: number;
    take_profit_pct?: number;
    max_hold_days?: number;
    signal_mode?: '2b_3b' | '3b' | '2b' | 'all';
    exit_timing?: 'auto' | 't1_open' | 't1_close' | 't2_open' | 't2_close' | 't3_close' | 'trailing';
    use_rsrs_filter?: boolean;
  }): Promise<BacktestResult> {
    const data = await this.request<{ success: boolean; data: BacktestResult }>('/api/strategy/backtest', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    return data.data;
  }

  async scanFourLights(session: 'auto' | 'morning' | 'afternoon' = 'auto'): Promise<FourLightsScan> {
    const data = await this.request<{ success: boolean; data: FourLightsScan }>('/api/strategy/four_lights/scan', {
      method: 'POST',
      body: JSON.stringify({ session, top_n: 5 }),
    });
    return data.data;
  }

  async getFourLightsHistory(limit = 10): Promise<FourLightsRun[]> {
    const data = await this.request<{ success: boolean; data: FourLightsRun[] }>(
      `/api/strategy/four_lights/history?limit=${limit}&validate=true`
    );
    return data.data;
  }

  async deleteFourLightsHistory(runId: string): Promise<number> {
    const data = await this.request<{ success: boolean; data: { deleted: number } }>(
      `/api/strategy/four_lights/history/${encodeURIComponent(runId)}`,
      { method: 'DELETE' }
    );
    return data.data.deleted;
  }

  async clearFourLightsHistory(): Promise<number> {
    const data = await this.request<{ success: boolean; data: { deleted: number } }>(
      '/api/strategy/four_lights/history',
      { method: 'DELETE' }
    );
    return data.data.deleted;
  }

  async scanOvernight(): Promise<OvernightScan> {
    const data = await this.request<{ success: boolean; data: OvernightScan }>('/api/strategy/overnight/scan', {
      method: 'POST',
      body: JSON.stringify({ top_n: 5 }),
    });
    return data.data;
  }

  async getOvernightHistory(limit = 10): Promise<FourLightsRun[]> {
    const data = await this.request<{ success: boolean; data: FourLightsRun[] }>(
      `/api/strategy/overnight/history?limit=${limit}&validate=true`
    );
    return data.data;
  }

  async deleteOvernightHistory(runId: string): Promise<number> {
    const data = await this.request<{ success: boolean; data: { deleted: number } }>(
      `/api/strategy/overnight/history/${encodeURIComponent(runId)}`,
      { method: 'DELETE' }
    );
    return data.data.deleted;
  }

  async clearOvernightHistory(): Promise<number> {
    const data = await this.request<{ success: boolean; data: { deleted: number } }>(
      '/api/strategy/overnight/history',
      { method: 'DELETE' }
    );
    return data.data.deleted;
  }

  async stopDebateJob(jobId: string): Promise<boolean> {
    const data = await this.request<{ success: boolean }>(`/api/ai/debate/stop/${jobId}`, {
      method: 'POST',
    });
    return data.success;
  }

  async deleteDebateJob(jobId: string): Promise<boolean> {
    const data = await this.request<{ success: boolean }>(`/api/ai/debate/delete/${jobId}`, {
      method: 'DELETE',
    });
    return data.success;
  }

  // AI服务工具API（通过POST Body传递Key，避免进入URL日志）
  async getAIModels(provider: string, apiKey?: string): Promise<string[]> {
    const data = await this.request<{ success: boolean; data: string[] }>('/api/ai/models', {
      method: 'POST',
      body: JSON.stringify({ provider, api_key: apiKey || undefined }),
    });
    return data.data;
  }

  async testAIConnection(provider: string, apiKey: string, model?: string): Promise<{ success: boolean; message: string; response?: string }> {
    const data = await this.request<{ success: boolean; message: string; response?: string }>('/api/ai/test', {
      method: 'POST',
      body: JSON.stringify({ provider, api_key: apiKey, model }),
    });
    return data;
  }

  // 用户认证与长效会话 API
  async getAuthStatus(): Promise<{ has_users: boolean; has_legacy_data: boolean; session_days: number }> {
    const response = await this.request<{
      success: boolean;
      data: { has_users: boolean; has_legacy_data: boolean; session_days: number };
    }>('/api/auth/status');
    return response.data;
  }

  async register(
    username: string,
    password: string,
    displayName?: string,
    claimLegacy = false
  ): Promise<{ user: AuthUser; token: string; expires_in: number; expires_at: string; expires_in_days: number }> {
    const response = await this.request<{
      success: boolean;
      data: { user: AuthUser; token: string; expires_in: number; expires_at: string; expires_in_days: number };
    }>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify({
        username,
        password,
        display_name: displayName || username,
        claim_legacy: claimLegacy,
      }),
    });
    return response.data;
  }

  async login(
    username: string,
    password: string
  ): Promise<{ user: AuthUser; token: string; expires_in: number; expires_at: string; expires_in_days: number }> {
    const response = await this.request<{
      success: boolean;
      data: { user: AuthUser; token: string; expires_in: number; expires_at: string; expires_in_days: number };
    }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    });
    return response.data;
  }

  async getMe(): Promise<{
    user: AuthUser;
    expires_in_days: number;
    token?: string;
    expires_in?: number;
    expires_at?: string;
  }> {
    const response = await this.request<{
      success: boolean;
      data: {
        user: AuthUser;
        expires_in_days: number;
        token?: string;
        expires_in?: number;
        expires_at?: string;
      };
    }>('/api/auth/me');
    return response.data;
  }

  async changePassword(
    oldPassword: string,
    newPassword: string
  ): Promise<{ user: AuthUser; token: string; expires_in: number; expires_at: string }> {
    const response = await this.request<{
      success: boolean;
      data: { user: AuthUser; token: string; expires_in: number; expires_at: string };
    }>('/api/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
    });
    return response.data;
  }
}

export const stockAPI = new StockAPI();

