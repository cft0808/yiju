import { create } from 'zustand';
import axios from 'axios';

const api = axios.create({ baseURL: 'http://localhost:8000', timeout: 60000 });

export interface AgentConfig {
  mf_aggression: number;
  mf_dump_target: number;
  quant_sensitivity: number;
  quant_risk_tolerance: number;
  quant_count: number;
  retail_panic_threshold: number;
  retail_momentum_lag: number;
  retail_greed_factor: number;
  retail_count: number;
  trend_count: number;
}

interface GameState {
  sessionId: string | null;
  status: 'setup' | 'playing' | 'revealed';
  
  stockInfo: any;
  simDays: number;
  agentPersonalities: any;
  
  currentTick: number;
  marketData: any[];
  playerStats: any;
  narration: string;
  activeEvent: any;
  contagion: any;
  sentimentDetail: any;
  
  revealData: any;
  
  autoPlay: boolean;
  autoSpeed: number;

  // 模式
  mode: 'daily' | 'intraday';

  // 新闻
  news: any[];

  // 存档列表
  saves: any[];

  // 快进进度
  _ffProgress: { current: number; total: number } | null;

  // 创建进度
  _createProgress: { step: number; total: number; message: string } | null;

  // Actions
  createSession: (config: {
    symbol: string, simDays: number, playerCash: number,
    apiKey: string, baseUrl: string, model: string,
    agentConfig?: AgentConfig,
    mode?: string, intradayDays?: number,
  }) => Promise<void>;
  nextTick: (order?: any) => Promise<void>;
  reveal: () => Promise<void>;
  reset: () => void;
  setAutoPlay: (on: boolean) => void;
  setAutoSpeed: (ms: number) => void;
  clearActiveEvent: () => void;
  fastForward: (n?: number) => Promise<void>;
  saveSession: () => Promise<void>;
  loadSaves: () => Promise<void>;
  loadSave: (saveId: string) => Promise<void>;
  deleteSave: (saveId: string) => Promise<void>;
  fetchNews: (symbol: string) => Promise<void>;
}

export const useGameStore = create<GameState>((set, get) => ({
  sessionId: null,
  status: 'setup',
  stockInfo: null,
  simDays: 30,
  agentPersonalities: null,
  
  currentTick: 0,
  marketData: [],
  playerStats: null,
  narration: "",
  activeEvent: null,
  contagion: null,
  sentimentDetail: null,
  revealData: null,
  autoPlay: false,
  autoSpeed: 3000,
  mode: 'daily' as const,
  news: [],
  saves: [],
  _ffProgress: null,

  // 创建进度
  _createProgress: null as { step: number; total: number; message: string } | null,

  createSession: async (config) => {
    try {
      set({ _createProgress: { step: 0, total: 5, message: '连接服务器...' } });
      const body = JSON.stringify({
        symbol: config.symbol,
        sim_days: config.simDays,
        player_cash: config.playerCash,
        api_key: config.apiKey,
        base_url: config.baseUrl,
        model: config.model,
        agent_config: config.agentConfig || null,
        mode: config.mode || 'daily',
        intraday_days: config.intradayDays || 1,
      });

      const response = await fetch('http://localhost:8000/session/create_stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body,
      });

      if (!response.ok || !response.body) {
        throw new Error(`HTTP ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          const raw = line.slice(6).trim();
          if (!raw || raw === '[DONE]') continue;
          try {
            const evt = JSON.parse(raw);
            if (evt.type === 'progress') {
              set({ _createProgress: { step: evt.step, total: evt.total, message: evt.message } });
            } else if (evt.type === 'done') {
              set({
                _createProgress: null,
                sessionId: evt.session_id,
                status: 'playing',
                stockInfo: evt.stock_info,
                simDays: evt.sim_days,
                mode: evt.mode || 'daily',
                agentPersonalities: evt.agent_personalities,
                currentTick: 0,
                marketData: evt.initial_kline || [],
                playerStats: null,
                narration: '',
                activeEvent: null,
                contagion: null,
                sentimentDetail: null,
              });
              get().fetchNews(config.symbol);
            } else if (evt.type === 'error') {
              throw new Error(evt.message);
            }
          } catch (parseErr: any) {
            if (parseErr.message && !parseErr.message.includes('JSON')) throw parseErr;
          }
        }
      }
    } catch (err: any) {
      console.error(err);
      set({ _createProgress: null });
      const msg = err?.message || '';
      if (msg.includes('401') || msg.includes('auth')) {
        alert('API Key 无效，请检查后重试。或留空使用规则引擎模式。');
      } else if (msg.includes('Failed to fetch') || msg.includes('Network')) {
        alert('无法连接后端服务，请确认后端已启动 (port 8000)');
      } else {
        alert(`创建失败: ${msg || '请检查后端是否启动'}`);
      }
    }
  },
  
  nextTick: async (order) => {
    const sid = get().sessionId;
    if (!sid) return;
    try {
      const res = await api.post(`/session/${sid}/step`, order || {});
      const data = res.data;
      if (data.done && !data.tick_result) {
        await get().reveal();
        return;
      }
      
      const newCandle = data.tick_result;
      if (!newCandle) return;
      set(state => ({
        currentTick: newCandle.tick,
        marketData: [...state.marketData, newCandle],
        playerStats: data.player_stats,
        narration: data.narration || state.narration,
        activeEvent: data.event,
        contagion: data.contagion,
        sentimentDetail: newCandle.sentiment_detail || state.sentimentDetail,
      }));
      if (data.done) {
        await get().reveal();
      }
    } catch (err) {
      console.error(err);
    }
  },
  
  reveal: async () => {
    const sid = get().sessionId;
    if (!sid) return;
    try {
      const res = await api.get(`/session/${sid}/reveal`);
      set({
        status: 'revealed',
        revealData: res.data
      });
    } catch (err) {
      console.error(err);
    }
  },

  reset: () => set({
    sessionId: null,
    status: 'setup',
    stockInfo: null,
    simDays: 30,
    agentPersonalities: null,
    currentTick: 0,
    marketData: [],
    playerStats: null,
    narration: "",
    activeEvent: null,
    contagion: null,
    sentimentDetail: null,
    revealData: null,
    autoPlay: false,
    mode: 'daily' as const,
    news: [],
  }),

  setAutoPlay: (on) => set({ autoPlay: on }),
  setAutoSpeed: (ms) => set({ autoSpeed: ms }),
  clearActiveEvent: () => set({ activeEvent: null }),

  fastForward: async (n = 5) => {
    const sid = get().sessionId;
    if (!sid) return;
    set({ _ffProgress: { current: 0, total: n } });
    try {
      const resp = await fetch(`http://localhost:8000/session/${sid}/step_multi_stream?n=${n}`);
      if (!resp.ok || !resp.body) {
        // fallback to POST
        const res = await api.post(`/session/${sid}/step_multi`, { n });
        const { ticks } = res.data;
        if (!ticks || !ticks.length) { set({ _ffProgress: null }); return; }
        const newCandles = ticks.map((t: any) => t.tick_result).filter(Boolean);
        const last = ticks[ticks.length - 1];
        set(state => ({
          marketData: [...state.marketData, ...newCandles],
          currentTick: newCandles[newCandles.length - 1]?.tick ?? state.currentTick,
          playerStats: last.player_stats,
          narration: last.narration || state.narration,
          activeEvent: last.event,
          contagion: last.contagion,
          _ffProgress: null,
        }));
        if (last.done) await get().reveal();
        return;
      }
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let count = 0;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          const payload = line.slice(6).trim();
          if (payload === '[DONE]') break;
          try {
            const data = JSON.parse(payload);
            if (data.error) continue;
            count++;
            const newCandle = data.tick_result;
            if (!newCandle) continue;
            set(state => ({
              currentTick: newCandle.tick,
              marketData: [...state.marketData, newCandle],
              playerStats: data.player_stats,
              narration: data.narration || state.narration,
              activeEvent: data.event,
              contagion: data.contagion,
              sentimentDetail: newCandle.sentiment_detail || state.sentimentDetail,
              _ffProgress: { current: count, total: n },
            }));
            if (data.done) {
              await get().reveal();
              set({ _ffProgress: null });
              return;
            }
          } catch { /* skip bad JSON */ }
        }
      }
      set({ _ffProgress: null });
    } catch (err) {
      console.error(err);
      set({ _ffProgress: null });
    }
  },

  saveSession: async () => {
    const sid = get().sessionId;
    if (!sid) return;
    try {
      const res = await api.post(`/session/${sid}/save`);
      alert(res.data.message || '保存成功');
    } catch (err) {
      console.error(err);
      alert('保存失败');
    }
  },

  loadSaves: async () => {
    try {
      const res = await api.get('/saves');
      set({ saves: res.data });
    } catch (err) {
      console.error(err);
    }
  },

  loadSave: async (saveId: string) => {
    try {
      const res = await api.post(`/saves/${saveId}/load`);
      if (res.data.error) {
        alert(res.data.error);
        return;
      }
      set({
        sessionId: res.data.session_id,
        status: 'playing',
        stockInfo: res.data.stock_info,
        simDays: res.data.sim_days,
        currentTick: res.data.current_tick || 0,
        marketData: res.data.market_data || [],
        playerStats: res.data.player_stats,
        narration: "",
        activeEvent: null,
        contagion: null,
        sentimentDetail: null,
      });
    } catch (err) {
      console.error(err);
      alert('加载存档失败');
    }
  },

  deleteSave: async (saveId: string) => {
    try {
      await api.delete(`/saves/${saveId}`);
      get().loadSaves();
    } catch (err) {
      console.error(err);
    }
  },

  fetchNews: async (symbol: string) => {
    try {
      const res = await api.get(`/news/${symbol}`);
      set({ news: Array.isArray(res.data) ? res.data : [] });
    } catch (err) {
      console.error(err);
    }
  },
}));