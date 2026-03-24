import { useEffect, useRef, useState } from 'react';
import { useGameStore } from '../store/gameStore';
import KLineChart from './KLineChart';
import AgentInfo from './AgentInfo';
import OrderPanel from './OrderPanel';
import TradeDetail from './TradeDetail';
import { Clock, Activity, Zap, LogOut, Play, Pause, FastForward, Save, Newspaper, SkipForward, Bot, X, ListOrdered } from 'lucide-react';
import { toast } from './Toast';

const SPEED_OPTIONS_DAILY = [
  { label: '1x', ms: 3000 },
  { label: '2x', ms: 1500 },
  { label: '5x', ms: 600 },
];

const SPEED_OPTIONS_INTRADAY = [
  { label: '1x', ms: 500 },
  { label: '3x', ms: 150 },
  { label: '10x', ms: 30 },
];

export default function TradingFloor() {
  const {
    stockInfo, simDays, currentTick, marketData, playerStats,
    narration, activeEvent, contagion, reset, mode,
    autoPlay, autoSpeed, setAutoPlay, setAutoSpeed, nextTick,
    sentimentDetail, news, saveSession, fastForward, _ffProgress,
    clearActiveEvent,
  } = useGameStore();

  const isIntraday = mode === 'intraday';
  const SPEED_OPTIONS = isIntraday ? SPEED_OPTIONS_INTRADAY : SPEED_OPTIONS_DAILY;

  const currentCandle = marketData[marketData.length - 1];
  const runningRef = useRef(false);
  const [isThinking, setIsThinking] = useState(false);
  const [pausedByEvent, setPausedByEvent] = useState(false);
  const [rightTab, setRightTab] = useState<'agents' | 'trades'>('agents');

  // Auto-play effect: repeatedly call nextTick with HOLD when autoPlay is on
  useEffect(() => {
    if (!autoPlay) {
      runningRef.current = false;
      return;
    }
    runningRef.current = true;
    let timer: ReturnType<typeof setTimeout>;

    const tick = async () => {
      if (!runningRef.current) return;
      setIsThinking(true);
      await nextTick({ direction: 'HOLD' });
      setIsThinking(false);
      if (runningRef.current) {
        timer = setTimeout(tick, autoSpeed);
      }
    };
    timer = setTimeout(tick, autoSpeed);

    return () => {
      runningRef.current = false;
      setIsThinking(false);
      clearTimeout(timer);
    };
  }, [autoPlay, autoSpeed, nextTick]);

  // Stop auto-play only for major events
  useEffect(() => {
    if (activeEvent && activeEvent.severity === 'major' && autoPlay) {
      setAutoPlay(false);
      setPausedByEvent(true);
    }
  }, [activeEvent, autoPlay, setAutoPlay]);

  // Clear paused-by-event flag when user manually resumes
  useEffect(() => {
    if (autoPlay) setPausedByEvent(false);
  }, [autoPlay]);

  const handleExit = () => {
    if (confirm('确定退出沙盒？（已存档可从首页恢复）')) {
      setAutoPlay(false);
      reset();
    }
  };

  const handleSave = async () => {
    await saveSession();
    toast.success('存档成功');
  };

  const [showGuide, setShowGuide] = useState(() => {
    return !localStorage.getItem('lianghua_guide_seen');
  });

  const dismissGuide = () => {
    setShowGuide(false);
    localStorage.setItem('lianghua_guide_seen', '1');
  };

  return (
    <div className="h-screen flex flex-col bg-zinc-950 p-2 gap-2 text-sm overflow-hidden">

      {/* 新手引导 */}
      {showGuide && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50 flex items-center justify-center" onClick={dismissGuide}>
          <div className="bg-zinc-900 border border-zinc-700 rounded-2xl p-6 max-w-md mx-4 shadow-2xl" onClick={e => e.stopPropagation()}>
            <h2 className="text-lg font-bold text-white mb-4">欢迎来到 A股博弈沙盒</h2>
            <div className="space-y-3 text-sm text-zinc-300">
              <div className="flex gap-2">
                <span className="bg-red-600/20 text-red-400 px-2 py-0.5 rounded text-xs font-bold shrink-0">K线图</span>
                <span>实时显示股价走势，你的每一步操作都会影响价格</span>
              </div>
              <div className="flex gap-2">
                <span className="bg-blue-600/20 text-blue-400 px-2 py-0.5 rounded text-xs font-bold shrink-0">下单区</span>
                <span>底部面板买入/卖出，支持仓位比例按钮（1/4、1/2、3/4、ALL）</span>
              </div>
              <div className="flex gap-2">
                <span className="bg-purple-600/20 text-purple-400 px-2 py-0.5 rounded text-xs font-bold shrink-0">Agent</span>
                <span>右侧面板查看主力、游资、量化、趋势、散户的实时决策</span>
              </div>
              <div className="flex gap-2">
                <span className="bg-amber-600/20 text-amber-400 px-2 py-0.5 rounded text-xs font-bold shrink-0">快捷键</span>
                <span>B=买入 S=卖出 Space=观望 Enter=确认 Esc=重置手数</span>
              </div>
              <div className="flex gap-2">
                <span className="bg-green-600/20 text-green-400 px-2 py-0.5 rounded text-xs font-bold shrink-0">目标</span>
                <span>跑赢AI Agent！模拟结束后揭秘主力全部操作和你的行为弱点</span>
              </div>
            </div>
            <button
              onClick={dismissGuide}
              className="mt-5 w-full bg-blue-600 hover:bg-blue-500 text-white py-2 rounded-lg font-bold transition-colors"
            >
              开始博弈
            </button>
          </div>
        </div>
      )}

      {/* Top Bar */}
      <div className="flex bg-zinc-900 border border-zinc-800 rounded-xl p-3 items-center justify-between shadow-sm">
        <div className="flex items-center gap-6">
          <button
            onClick={handleExit}
            className="text-zinc-600 hover:text-zinc-300 transition-colors p-1"
            title="退出沙盒"
          >
            <LogOut size={18} />
          </button>
          <button
            onClick={handleSave}
            className="text-zinc-600 hover:text-emerald-400 transition-colors p-1"
            title="保存存档"
          >
            <Save size={18} />
          </button>

          <div>
            <div className="text-zinc-400 text-xs mb-1">当前标的</div>
            <div className="font-bold text-lg">{stockInfo?.name}</div>
          </div>

          <div className="h-8 w-px bg-zinc-800" />

          <div>
            <div className="text-zinc-400 text-xs mb-1 flex items-center gap-1">
              <Clock className="w-3 h-3"/> {isIntraday ? '分钟' : '进度'}
            </div>
            <div className="font-medium">
              {isIntraday ? (
                <>
                  <span className="font-mono">{currentCandle?.date?.slice(11, 16) || '--:--'}</span>
                  <span className="text-zinc-600 text-xs ml-1">{currentTick}/{simDays}</span>
                </>
              ) : (
                <>Day {currentTick} <span className="text-zinc-600">/ {simDays}</span></>
              )}
            </div>
          </div>

          <div className="h-8 w-px bg-zinc-800" />

          {/* Auto-play controls */}
          <div className="flex items-center gap-2">
            <button
              onClick={() => setAutoPlay(!autoPlay)}
              className={`p-1.5 rounded-lg transition-colors ${autoPlay ? 'bg-blue-600 text-white' : 'bg-zinc-800 text-zinc-400 hover:text-zinc-200'}`}
              title={autoPlay ? '暂停自动推进' : '自动推进（观望）'}
            >
              {autoPlay ? <Pause size={16} /> : <Play size={16} />}
            </button>
            {SPEED_OPTIONS.map(opt => (
              <button
                key={opt.ms}
                onClick={() => setAutoSpeed(opt.ms)}
                className={`px-2 py-1 rounded text-[10px] font-mono transition-colors ${
                  autoSpeed === opt.ms
                    ? 'bg-zinc-700 text-white'
                    : 'text-zinc-500 hover:text-zinc-300'
                }`}
              >
                <FastForward size={10} className="inline mr-0.5" />{opt.label}
              </button>
            ))}
            <button
              onClick={() => { setAutoPlay(false); fastForward(isIntraday ? 30 : 5); }}
              className="px-2.5 py-1 rounded text-[10px] font-bold bg-amber-700/30 text-amber-400 hover:bg-amber-700/50 transition-colors"
              title={isIntraday ? '快进30分钟（玩家自动观望）' : '快进5天（玩家自动观望）'}
            >
              <SkipForward size={10} className="inline mr-0.5" />{isIntraday ? '快进30min' : '快进5天'}
            </button>
          </div>

          <div className="h-8 w-px bg-zinc-800" />

          <div>
            <div className="text-zinc-400 text-xs mb-1">最新价</div>
            <div className={`font-mono font-bold text-lg ${(currentCandle?.change_pct ?? 0) >= 0 ? 'text-red-500' : 'text-green-500'}`}>
              {currentCandle ? currentCandle.close.toFixed(2) : '-.--'}
              {currentCandle && (
                <span className="text-xs ml-1">
                  {(currentCandle.change_pct ?? 0) >= 0 ? '+' : ''}{currentCandle.change_pct?.toFixed(2) || '0.00'}%
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Player Stats */}
        <div className="flex bg-zinc-950 px-4 py-2 rounded-lg border border-zinc-800 gap-6">
          <div>
            <div className="text-zinc-500 text-xs">可用资金</div>
            <div className="font-mono text-blue-400">{playerStats?.cash ? `¥${playerStats.cash.toLocaleString()}` : '¥0'}</div>
          </div>
          <div>
            <div className="text-zinc-500 text-xs">持仓</div>
            <div className="font-mono">{playerStats?.shares || 0}股 ({Math.floor((playerStats?.shares || 0) / 100)}手)</div>
          </div>
          <div>
            <div className="text-zinc-500 text-xs">总资产</div>
            <div className="font-mono text-zinc-200">{playerStats?.total_value ? `¥${playerStats.total_value.toLocaleString()}` : '¥0'}</div>
          </div>
          <div>
            <div className="text-zinc-500 text-xs">收益率</div>
            <div className={`font-mono font-bold ${(playerStats?.total_return_pct ?? 0) >= 0 ? 'text-red-500' : 'text-green-500'}`}>
              {(playerStats?.total_return_pct ?? 0) > 0 ? '+' : ''}{playerStats?.total_return_pct || 0}%
            </div>
          </div>
        </div>
      </div>

      {/* Main Content Area */}
      <div className="flex-1 flex gap-2 overflow-hidden">

        {/* Left: Chart & Order */}
        <div className="flex-1 flex flex-col gap-2">
          <div className="flex-1 bg-zinc-900 border border-zinc-800 rounded-xl overflow-hidden relative">
            <KLineChart data={marketData} />

            {/* AI思考中提示 */}
            {(isThinking || _ffProgress) && (
              <div className="absolute top-4 right-4 bg-zinc-800/90 border border-zinc-700 backdrop-blur-sm rounded-lg px-3 py-2 flex items-center gap-2 z-20 shadow-lg">
                <Bot size={16} className="text-blue-400 animate-pulse" />
                <span className="text-xs text-blue-300">
                  {_ffProgress
                    ? `快进中 ${_ffProgress.current}/${_ffProgress.total}...`
                    : 'AI思考中...'}
                </span>
                {_ffProgress && (
                  <div className="w-20 h-1.5 bg-zinc-700 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-blue-500 transition-all duration-300"
                      style={{ width: `${(_ffProgress.current / _ffProgress.total) * 100}%` }}
                    />
                  </div>
                )}
              </div>
            )}

            {activeEvent && (
              <div className="absolute top-4 left-4 right-4 bg-purple-900/40 border border-purple-500/50 backdrop-blur-md rounded-lg p-3 flex gap-3 text-purple-200 z-10 shadow-lg">
                <Zap className="w-5 h-5 shrink-0 text-purple-400" />
                <div className="flex-1">
                  <div className="font-bold text-sm mb-0.5">{activeEvent.title}</div>
                  <div className="text-xs opacity-80">{activeEvent.description}</div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  {pausedByEvent && (
                    <button
                      onClick={() => { clearActiveEvent(); setAutoPlay(true); }}
                      className="px-3 py-1.5 bg-blue-600 hover:bg-blue-500 text-white text-xs rounded-lg font-bold transition-colors flex items-center gap-1"
                    >
                      <Play size={12} /> 继续
                    </button>
                  )}
                  <button
                    onClick={clearActiveEvent}
                    className="text-purple-300 hover:text-white transition-colors p-1"
                    title="关闭"
                  >
                    <X size={16} />
                  </button>
                </div>
              </div>
            )}

            {/* 事件暂停提示（事件被关闭后仍显示恢复按钮） */}
            {!activeEvent && pausedByEvent && (
              <div className="absolute top-4 right-4 z-10">
                <button
                  onClick={() => { setPausedByEvent(false); setAutoPlay(true); }}
                  className="bg-blue-600/90 hover:bg-blue-500 text-white text-xs rounded-lg px-3 py-2 font-bold transition-colors flex items-center gap-1.5 shadow-lg backdrop-blur-sm"
                >
                  <Play size={14} /> 恢复自动播放
                </button>
              </div>
            )}

            {narration && (
              <div className="absolute bottom-4 left-4 right-4 bg-zinc-900/80 border border-zinc-700 backdrop-blur-md rounded-lg p-3 text-zinc-300 text-sm z-10 border-l-4 border-l-blue-500 italic">
                "{narration}"
              </div>
            )}
          </div>

          <div className="bg-zinc-900 border border-zinc-800 rounded-xl px-4">
            <OrderPanel />
          </div>
        </div>

        {/* Right: Sentiment, News & Agents */}
        <div className="w-80 flex flex-col gap-2">
          {/* 情绪面板 */}
          <div className="bg-zinc-900 border border-zinc-800 rounded-xl p-4">
            <h3 className="text-zinc-500 font-semibold mb-3 text-xs tracking-wider flex items-center gap-2">
              <Activity size={14}/> 情绪传染网络
            </h3>
            <div className="space-y-3">
              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-red-400/80">贪婪感染率</span>
                  <span className="font-mono text-red-400">{((contagion?.greed_ratio || 0) * 100).toFixed(0)}%</span>
                </div>
                <div className="h-1.5 w-full bg-zinc-950 rounded-full overflow-hidden">
                  <div className="h-full bg-red-500/50 transition-all duration-500" style={{width: `${(contagion?.greed_ratio || 0) * 100}%`}} />
                </div>
              </div>
              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-green-400/80">恐慌感染率</span>
                  <span className="font-mono text-green-400">{((contagion?.fear_ratio || 0) * 100).toFixed(0)}%</span>
                </div>
                <div className="h-1.5 w-full bg-zinc-950 rounded-full overflow-hidden">
                  <div className="h-full bg-green-500/50 transition-all duration-500" style={{width: `${(contagion?.fear_ratio || 0) * 100}%`}} />
                </div>
              </div>
              {/* 情绪详情 */}
              {sentimentDetail && (
                <div className="mt-2 pt-2 border-t border-zinc-800 space-y-1.5">
                  <div className="flex justify-between text-[10px]">
                    <span className="text-zinc-500">恐慌均值</span>
                    <span className="font-mono text-green-400">{sentimentDetail.avg_fear?.toFixed(2) ?? '-'}</span>
                  </div>
                  <div className="flex justify-between text-[10px]">
                    <span className="text-zinc-500">贪婪均值</span>
                    <span className="font-mono text-red-400">{sentimentDetail.avg_greed?.toFixed(2) ?? '-'}</span>
                  </div>
                  <div className="flex justify-between text-[10px]">
                    <span className="text-zinc-500">净情绪</span>
                    <span className={`font-mono font-bold ${(sentimentDetail.net_sentiment ?? 0) >= 0 ? 'text-red-400' : 'text-green-400'}`}>
                      {sentimentDetail.net_sentiment?.toFixed(3) ?? '-'}
                    </span>
                  </div>
                  {sentimentDetail.sentiment_impact && (
                    <div className="text-[10px] text-amber-400/80 italic mt-1">
                      {sentimentDetail.sentiment_impact}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* 新闻面板 */}
          {news.length > 0 && (
            <div className="bg-zinc-900 border border-zinc-800 rounded-xl p-4 max-h-40 overflow-y-auto">
              <h3 className="text-zinc-500 font-semibold mb-2 text-xs tracking-wider flex items-center gap-2">
                <Newspaper size={14}/> 相关新闻
              </h3>
              <div className="space-y-2">
                {news.slice(0, 5).map((n: any, i: number) => (
                  <div key={i} className="text-[11px] leading-relaxed">
                    <div className="text-zinc-300 line-clamp-2">{n.title}</div>
                    <div className="text-zinc-600 text-[10px]">{n.source} · {n.time}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 成交明细 & Agent决策面板 — 标签切换 */}
          <div className="flex-1 bg-zinc-900 border border-zinc-800 rounded-xl flex flex-col overflow-hidden">
            <div className="flex border-b border-zinc-800 shrink-0">
              <button
                onClick={() => setRightTab('agents')}
                className={`flex-1 px-3 py-2 text-xs font-semibold transition-colors flex items-center justify-center gap-1.5 ${
                  rightTab === 'agents'
                    ? 'text-blue-400 border-b-2 border-blue-500 bg-zinc-800/50'
                    : 'text-zinc-500 hover:text-zinc-300'
                }`}
              >
                <Bot size={13} /> Agent看板
              </button>
              <button
                onClick={() => setRightTab('trades')}
                className={`flex-1 px-3 py-2 text-xs font-semibold transition-colors flex items-center justify-center gap-1.5 ${
                  rightTab === 'trades'
                    ? 'text-blue-400 border-b-2 border-blue-500 bg-zinc-800/50'
                    : 'text-zinc-500 hover:text-zinc-300'
                }`}
              >
                <ListOrdered size={13} /> 成交明细
              </button>
            </div>
            <div className="flex-1 p-4 overflow-y-auto">
              {rightTab === 'agents' ? <AgentInfo /> : <TradeDetail />}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
