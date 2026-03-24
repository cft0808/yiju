import React, { useState, useEffect } from 'react';
import { useGameStore, AgentConfig } from '../store/gameStore';
import { PlayCircle, Cpu, Globe, Bot, Shield, Swords, Flame, Settings, Save, Trash2, Upload, ChevronDown, ChevronUp } from 'lucide-react';
import StockSearch from './StockSearch';
import axios from 'axios';

const api = axios.create({ baseURL: 'http://localhost:8000' });

const LS_KEY = 'game_sandbox_llm_config';

function loadLLMConfig() {
  try {
    const raw = localStorage.getItem(LS_KEY);
    if (raw) return JSON.parse(raw);
  } catch { /* ignore */ }
  return null;
}

function saveLLMConfig(cfg: { apiKey: string; provider: string; baseUrl: string; model: string }) {
  localStorage.setItem(LS_KEY, JSON.stringify(cfg));
}

const PRESETS = [
  { label: "新手入门", icon: Shield, color: "text-green-400 border-green-800", symbol: "600519", simDays: 20, playerCash: 200000, desc: "贵州茅台·稳健蓝筹" },
  { label: "标准博弈", icon: Swords, color: "text-blue-400 border-blue-800", symbol: "000001", simDays: 30, playerCash: 100000, desc: "平安银行·攻守兼备" },
  { label: "地狱难度", icon: Flame, color: "text-red-400 border-red-800", symbol: "300059", simDays: 60, playerCash: 50000, desc: "东方财富·高波动博弈" },
];

const PROVIDERS: Record<string, { name: string; base_url: string; models: string[] }> = {
  lingyaai: { name: "灵芽AI", base_url: "https://api.lingyaai.cn", models: ["deepseek-v3", "deepseek-v3.2", "qwen3-8b", "gpt-4o-mini", "claude-sonnet-4-6", "gemini-2.5-flash", "doubao-seed-1.6-flash"] },
  deepseek: { name: "DeepSeek", base_url: "https://api.deepseek.com", models: ["deepseek-chat", "deepseek-reasoner"] },
  openai: { name: "OpenAI", base_url: "https://api.openai.com", models: ["gpt-4o", "gpt-4o-mini", "gpt-4.1-mini", "gpt-4.1-nano"] },
  siliconflow: { name: "SiliconFlow", base_url: "https://api.siliconflow.cn", models: ["deepseek-ai/DeepSeek-V3", "Qwen/Qwen2.5-72B-Instruct"] },
  custom: { name: "自定义", base_url: "", models: [] },
};

const DEFAULTS = {
  symbol: "000001",
  simDays: 30,
  playerCash: 100000,
  apiKey: "",
  provider: "lingyaai",
  baseUrl: "https://api.lingyaai.cn",
  model: "deepseek-v3",
  mode: "daily" as "daily" | "intraday",
  intradayDays: 1,
  envHasKey: false,
};

const DEFAULT_AGENT_CONFIG: AgentConfig = {
  mf_aggression: 0.5,
  mf_dump_target: 0.30,
  quant_sensitivity: 0.5,
  quant_risk_tolerance: 0.5,
  quant_count: 2,
  retail_panic_threshold: -0.05,
  retail_momentum_lag: 2,
  retail_greed_factor: 1.0,
  retail_count: 10,
  trend_count: 2,
};

export default function SetupScreen() {
  const { createSession, loadSaves, saves, loadSave, deleteSave, _createProgress } = useGameStore();
  const [form, setForm] = useState(() => {
    const saved = loadLLMConfig();
    return saved ? { ...DEFAULTS, ...saved } : DEFAULTS;
  });
  const [agentCfg, setAgentCfg] = useState(DEFAULT_AGENT_CONFIG);
  const [loading, setLoading] = useState(false);
  const [showAgentConfig, setShowAgentConfig] = useState(false);
  const [showSaves, setShowSaves] = useState(false);

  useEffect(() => { loadSaves(); }, []);

  // 从后端获取 .env 默认值（仅未在 localStorage 存过时应用）
  useEffect(() => {
    const saved = loadLLMConfig();
    if (saved?.apiKey) return; // 已有本地保存的 key，不覆盖
    api.get('/defaults').then(res => {
      const d = res.data;
      if (d.has_key) {
        setForm((f: typeof DEFAULTS) => ({
          ...f,
          envHasKey: true,
          baseUrl: d.base_url || f.baseUrl,
          model: d.model || f.model,
        }));
      }
    }).catch(() => {/* ignore */});
  }, []);

  const handleProviderChange = (provider: string) => {
    const p = PROVIDERS[provider];
    setForm({
      ...form,
      provider,
      baseUrl: p.base_url,
      model: p.models[0] || form.model,
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    // 保存 LLM 配置到 localStorage
    saveLLMConfig({
      apiKey: form.apiKey,
      provider: form.provider,
      baseUrl: form.baseUrl,
      model: form.model,
    });
    setLoading(true);
    await createSession({
      ...form,
      agentConfig: agentCfg,
    });
    setLoading(false);
  };

  const providerInfo = PROVIDERS[form.provider] || PROVIDERS.custom;

  return (
    <div className="min-h-screen flex items-center justify-center bg-zinc-950 p-4">
      <div className="max-w-lg w-full bg-zinc-900 border border-zinc-800 rounded-2xl p-8 shadow-2xl">

        <div className="text-center mb-8">
          <h1 className="text-3xl font-bold bg-gradient-to-r from-blue-400 to-purple-500 bg-clip-text text-transparent mb-2">
            A股博弈沙盒
          </h1>
          <p className="text-zinc-400 text-sm">
            LLM驱动多Agent博弈·真实K线·信息不对称
          </p>
        </div>

        {/* 存档区 */}
        {saves.length > 0 && (
          <div className="mb-4">
            <button
              type="button"
              onClick={() => setShowSaves(!showSaves)}
              className="flex items-center gap-2 text-xs text-zinc-400 hover:text-zinc-200 transition-colors mb-2"
            >
              <Save size={14} />
              <span>已有 {saves.length} 个存档</span>
              {showSaves ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
            </button>
            {showSaves && (
              <div className="space-y-2 max-h-40 overflow-y-auto">
                {saves.map((s: any) => (
                  <div key={s.save_id} className="flex items-center justify-between bg-zinc-950 border border-zinc-800 rounded-lg p-2.5 text-xs">
                    <div className="flex-1">
                      <div className="text-zinc-200 font-medium">{s.stock_name} ({s.symbol})</div>
                      <div className="text-zinc-500">Day {s.tick}/{s.sim_days} · 收益 <span className={s.player_return >= 0 ? 'text-red-400' : 'text-green-400'}>{s.player_return > 0 ? '+' : ''}{s.player_return?.toFixed(1)}%</span></div>
                    </div>
                    <div className="flex gap-1.5">
                      <button
                        onClick={() => loadSave(s.save_id)}
                        className="px-2.5 py-1 bg-blue-600/20 text-blue-400 rounded hover:bg-blue-600/40 transition-colors"
                      >
                        <Upload size={12} />
                      </button>
                      <button
                        onClick={() => { if (confirm('确定删除此存档？')) deleteSave(s.save_id); }}
                        className="px-2.5 py-1 bg-red-600/20 text-red-400 rounded hover:bg-red-600/40 transition-colors"
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-5">
          {/* 难度预设 */}
          <div className="grid grid-cols-3 gap-2">
            {PRESETS.map(p => {
              const Icon = p.icon;
              return (
                <button
                  key={p.label}
                  type="button"
                  onClick={() => setForm({...form, symbol: p.symbol, simDays: p.simDays, playerCash: p.playerCash})}
                  className={`border rounded-lg p-2.5 text-center hover:bg-zinc-800 transition-colors ${p.color} ${form.symbol === p.symbol ? 'bg-zinc-800' : 'bg-zinc-950/50'}`}
                >
                  <Icon className="mx-auto mb-1" size={18} />
                  <div className="text-xs font-bold">{p.label}</div>
                  <div className="text-[10px] text-zinc-500">{p.desc}</div>
                </button>
              );
            })}
          </div>

          {/* 股票搜索 */}
          <div>
            <label className="block text-xs font-semibold text-zinc-400 mb-1 uppercase tracking-wider">标的代码</label>
            <StockSearch value={form.symbol} onChange={symbol => setForm({...form, symbol})} />
          </div>

          {/* 博弈模式 */}
          <div>
            <label className="block text-xs font-semibold text-zinc-400 mb-1 uppercase tracking-wider">博弈模式</label>
            <div className="grid grid-cols-2 gap-2">
              <button type="button"
                onClick={() => setForm({...form, mode: 'daily'})}
                className={`border rounded-lg p-2.5 text-center transition-colors ${
                  form.mode === 'daily' ? 'bg-blue-900/30 border-blue-600 text-blue-300' : 'bg-zinc-950/50 border-zinc-700 text-zinc-500 hover:text-zinc-300'
                }`}
              >
                <div className="text-xs font-bold">📅 日线博弈</div>
                <div className="text-[10px] text-zinc-500 mt-0.5">每天一步 · 策略为王</div>
              </button>
              <button type="button"
                onClick={() => setForm({...form, mode: 'intraday', simDays: 30})}
                className={`border rounded-lg p-2.5 text-center transition-colors ${
                  form.mode === 'intraday' ? 'bg-amber-900/30 border-amber-600 text-amber-300' : 'bg-zinc-950/50 border-zinc-700 text-zinc-500 hover:text-zinc-300'
                }`}
              >
                <div className="text-xs font-bold">⚡ 日内博弈</div>
                <div className="text-[10px] text-zinc-500 mt-0.5">分钟级实时 · 盘感为王</div>
              </button>
            </div>
          </div>

          {/* 模拟天数 + 初始资金 */}
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-zinc-400 mb-1 uppercase tracking-wider">
                {form.mode === 'intraday' ? '日内交易天数' : '模拟天数'}
              </label>
              <input type="number"
                value={form.mode === 'intraday' ? form.intradayDays : form.simDays}
                onChange={e => {
                  const v = Number(e.target.value);
                  if (form.mode === 'intraday') {
                    setForm({...form, intradayDays: Math.max(1, Math.min(5, v))});
                  } else {
                    setForm({...form, simDays: v});
                  }
                }}
                min={form.mode === 'intraday' ? 1 : 5}
                max={form.mode === 'intraday' ? 5 : 90}
                className="w-full bg-zinc-950 border border-zinc-800 rounded-lg p-2 focus:outline-none focus:border-blue-500 transition-colors"
              />
              {form.mode === 'intraday' && (
                <div className="text-[10px] text-zinc-600 mt-0.5">每天240分钟 · 共{(form.intradayDays || 1) * 240}个tick</div>
              )}
            </div>
            <div>
              <label className="block text-xs font-semibold text-zinc-400 mb-1 uppercase tracking-wider">初始资金 (元)</label>
              <input type="number" value={form.playerCash}
                onChange={e => setForm({...form, playerCash: Number(e.target.value)})}
                className="w-full bg-zinc-950 border border-zinc-800 rounded-lg p-2 focus:outline-none focus:border-blue-500 transition-colors"
              />
            </div>
          </div>

          {/* LLM 提供商配置 */}
          <div className="border border-zinc-800 rounded-xl p-4 space-y-3 bg-zinc-950/50">
            <div className="flex items-center justify-between mb-1">
              <div className="flex items-center gap-2">
                <Bot className="h-4 w-4 text-purple-400" />
                <span className="text-xs font-semibold text-purple-400 uppercase tracking-wider">LLM 配置</span>
              </div>
              <span className="text-[10px] text-zinc-600">可选 · 不填则使用纯规则引擎</span>
            </div>

            {/* 提供商选择 */}
            <div>
              <label className="block text-xs text-zinc-500 mb-1">API 提供商</label>
              <div className="grid grid-cols-5 gap-1.5">
                {Object.entries(PROVIDERS).map(([key, p]) => (
                  <button key={key} type="button"
                    onClick={() => handleProviderChange(key)}
                    className={`px-2 py-1.5 rounded-lg text-[10px] font-medium transition-colors border ${
                      form.provider === key
                        ? 'bg-purple-900/40 border-purple-600 text-purple-300'
                        : 'bg-zinc-900 border-zinc-700 text-zinc-500 hover:text-zinc-300'
                    }`}
                  >
                    {p.name}
                  </button>
                ))}
              </div>
            </div>

            {/* API Key */}
            <div>
              <label className="block text-xs text-zinc-500 mb-1">API Key</label>
              <div className="relative">
                <Cpu className="absolute left-3 top-2.5 h-4 w-4 text-zinc-500" />
                <input type="password" placeholder={form.envHasKey ? "已从 .env 读取，可留空" : "sk-..."}
                  value={form.apiKey} onChange={e => setForm({...form, apiKey: e.target.value})}
                  className="w-full bg-zinc-900 border border-zinc-700 rounded-lg py-2 pl-9 pr-3 text-sm focus:outline-none focus:border-purple-500 focus:ring-1 focus:ring-purple-500 transition-colors"
                />
              </div>
              {form.envHasKey && !form.apiKey && (
                <div className="text-[10px] text-green-500 mt-0.5">✓ 后端 .env 已配置 API Key，无需填写</div>
              )}
              {!form.envHasKey && !form.apiKey && (
                <div className="text-[10px] text-zinc-500 mt-0.5">
                  💡 不填写也可以玩！Agent将使用规则引擎决策。填写后Agent由大模型驱动，行为更智能真实。
                  <a href="https://api.lingyaai.cn" target="_blank" rel="noopener" className="text-purple-400 hover:text-purple-300 ml-1">灵芽AI注册→</a>
                </div>
              )}
            </div>

            {/* Base URL (自定义时可编辑) */}
            <div>
              <label className="block text-xs text-zinc-500 mb-1">Base URL</label>
              <div className="relative">
                <Globe className="absolute left-3 top-2.5 h-4 w-4 text-zinc-500" />
                <input
                  value={form.baseUrl}
                  onChange={e => setForm({...form, baseUrl: e.target.value})}
                  readOnly={form.provider !== 'custom'}
                  className={`w-full bg-zinc-900 border border-zinc-700 rounded-lg py-2 pl-9 pr-3 text-sm focus:outline-none focus:border-purple-500 transition-colors ${form.provider !== 'custom' ? 'text-zinc-500' : ''}`}
                />
              </div>
            </div>

            {/* 模型选择 */}
            <div>
              <label className="block text-xs text-zinc-500 mb-1">模型</label>
              {providerInfo.models.length > 0 ? (
                <select value={form.model} onChange={e => setForm({...form, model: e.target.value})}
                  className="w-full bg-zinc-900 border border-zinc-700 rounded-lg py-2 px-3 text-sm focus:outline-none focus:border-purple-500 transition-colors appearance-none cursor-pointer"
                >
                  {providerInfo.models.map((m: string) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
              ) : (
                <input value={form.model} onChange={e => setForm({...form, model: e.target.value})}
                  placeholder="模型名称"
                  className="w-full bg-zinc-900 border border-zinc-700 rounded-lg py-2 px-3 text-sm focus:outline-none focus:border-purple-500 transition-colors"
                />
              )}
            </div>
          </div>

          {/* Agent 参数配置（可折叠） */}
          <div className="border border-zinc-800 rounded-xl overflow-hidden bg-zinc-950/50">
            <button type="button"
              onClick={() => setShowAgentConfig(!showAgentConfig)}
              className="w-full flex items-center justify-between p-4 text-left hover:bg-zinc-900/50 transition-colors"
            >
              <div className="flex items-center gap-2">
                <Settings className="h-4 w-4 text-amber-400" />
                <span className="text-xs font-semibold text-amber-400 uppercase tracking-wider">Agent 参数调节</span>
              </div>
              {showAgentConfig ? <ChevronUp size={14} className="text-zinc-500" /> : <ChevronDown size={14} className="text-zinc-500" />}
            </button>

            {showAgentConfig && (
              <div className="px-4 pb-4 space-y-4">
                {/* 主力 */}
                <div className="space-y-2">
                  <div className="text-[10px] font-bold text-red-400 uppercase tracking-wider">主力 Agent</div>
                  <SliderField label="激进程度" value={agentCfg.mf_aggression} min={0} max={1} step={0.05}
                    onChange={v => setAgentCfg({...agentCfg, mf_aggression: v})} />
                  <SliderField label="出货目标盈利%" value={agentCfg.mf_dump_target} min={0.1} max={0.8} step={0.05}
                    onChange={v => setAgentCfg({...agentCfg, mf_dump_target: v})} format={v => `${(v*100).toFixed(0)}%`} />
                </div>

                {/* 量化 */}
                <div className="space-y-2">
                  <div className="text-[10px] font-bold text-indigo-400 uppercase tracking-wider">量化 Agent</div>
                  <div className="grid grid-cols-2 gap-2">
                    <NumberField label="数量" value={agentCfg.quant_count} min={1} max={5}
                      onChange={v => setAgentCfg({...agentCfg, quant_count: v})} />
                  </div>
                  <SliderField label="信号敏感度" value={agentCfg.quant_sensitivity} min={0.1} max={1} step={0.05}
                    onChange={v => setAgentCfg({...agentCfg, quant_sensitivity: v})} />
                  <SliderField label="风险容忍度" value={agentCfg.quant_risk_tolerance} min={0.1} max={1} step={0.05}
                    onChange={v => setAgentCfg({...agentCfg, quant_risk_tolerance: v})} />
                </div>

                {/* 散户 */}
                <div className="space-y-2">
                  <div className="text-[10px] font-bold text-zinc-400 uppercase tracking-wider">散户 Agent</div>
                  <div className="grid grid-cols-2 gap-2">
                    <NumberField label="数量" value={agentCfg.retail_count} min={5} max={30}
                      onChange={v => setAgentCfg({...agentCfg, retail_count: v})} />
                    <NumberField label="追涨滞后(天)" value={agentCfg.retail_momentum_lag} min={1} max={5}
                      onChange={v => setAgentCfg({...agentCfg, retail_momentum_lag: v})} />
                  </div>
                  <SliderField label="恐慌阈值" value={agentCfg.retail_panic_threshold} min={-0.15} max={-0.01} step={0.005}
                    onChange={v => setAgentCfg({...agentCfg, retail_panic_threshold: v})} format={v => `${(v*100).toFixed(1)}%`} />
                  <SliderField label="贪婪系数" value={agentCfg.retail_greed_factor} min={0.3} max={2.0} step={0.1}
                    onChange={v => setAgentCfg({...agentCfg, retail_greed_factor: v})} />
                </div>

                {/* 趋势 */}
                <div className="space-y-2">
                  <div className="text-[10px] font-bold text-blue-400 uppercase tracking-wider">趋势跟随 Agent</div>
                  <NumberField label="数量" value={agentCfg.trend_count} min={1} max={5}
                    onChange={v => setAgentCfg({...agentCfg, trend_count: v})} />
                </div>

                <button type="button"
                  onClick={() => setAgentCfg(DEFAULT_AGENT_CONFIG)}
                  className="text-[10px] text-zinc-500 hover:text-zinc-300 transition-colors"
                >重置为默认值</button>
              </div>
            )}
          </div>

          <button type="submit" disabled={loading}
            className="w-full mt-6 bg-blue-600 hover:bg-blue-500 text-white font-medium py-3 px-4 rounded-xl flex flex-col items-center justify-center gap-1.5 transition-all disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {loading && _createProgress ? (
              <>
                <div className="flex items-center gap-2">
                  <svg className="animate-spin h-4 w-4 text-white" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"><circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle><path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path></svg>
                  <span className="text-sm">{_createProgress.message}</span>
                </div>
                <div className="w-full bg-blue-900/50 rounded-full h-1.5 mt-1">
                  <div
                    className="bg-blue-300 h-1.5 rounded-full transition-all duration-500"
                    style={{ width: `${(_createProgress.step / _createProgress.total) * 100}%` }}
                  />
                </div>
                <span className="text-[10px] text-blue-200/70">{_createProgress.step} / {_createProgress.total}</span>
              </>
            ) : loading ? (
              <span className="flex items-center gap-2">
                <svg className="animate-spin h-5 w-5 text-white" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"><circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle><path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path></svg>
                初始化世界中...
              </span>
            ) : (
              <>
                <PlayCircle className="h-5 w-5" />
                <span>进入沙盒{!form.apiKey && !form.envHasKey ? '（规则引擎模式）' : ''}</span>
              </>
            )}
          </button>
        </form>
      </div>
    </div>
  );
}

// ── 辅助组件 ──
function SliderField({ label, value, min, max, step, onChange, format }: {
  label: string; value: number; min: number; max: number; step: number;
  onChange: (v: number) => void; format?: (v: number) => string;
}) {
  return (
    <div>
      <div className="flex justify-between text-[10px] mb-0.5">
        <span className="text-zinc-500">{label}</span>
        <span className="text-zinc-300 font-mono">{format ? format(value) : value.toFixed(2)}</span>
      </div>
      <input type="range" min={min} max={max} step={step} value={value}
        onChange={e => onChange(parseFloat(e.target.value))}
        className="w-full h-1 bg-zinc-800 rounded-full appearance-none cursor-pointer accent-amber-500"
      />
    </div>
  );
}

function NumberField({ label, value, min, max, onChange }: {
  label: string; value: number; min: number; max: number; onChange: (v: number) => void;
}) {
  return (
    <div>
      <label className="block text-[10px] text-zinc-500 mb-0.5">{label}</label>
      <input type="number" value={value} min={min} max={max}
        onChange={e => onChange(Math.max(min, Math.min(max, parseInt(e.target.value) || min)))}
        className="w-full bg-zinc-900 border border-zinc-800 rounded-lg py-1.5 px-2 text-xs focus:outline-none focus:border-amber-500 transition-colors"
      />
    </div>
  );
}
