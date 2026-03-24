import { useState, useEffect } from 'react';
import { useGameStore } from '../store/gameStore';
import { TrendingUp, TrendingDown, Pause } from 'lucide-react';
import { toast } from './Toast';

export default function OrderPanel() {
  const { playerStats, marketData, simDays, currentTick, nextTick, reveal } = useGameStore();
  const [direction, setDirection] = useState<'BUY' | 'SELL'>('BUY');
  const [volume, setVolume] = useState(1);
  const [orderType, setOrderType] = useState<'MARKET' | 'LIMIT'>('MARKET');
  const [limitPrice, setLimitPrice] = useState(0);
  const [loading, setLoading] = useState(false);

  const currentPrice = marketData[marketData.length - 1]?.close || 0;
  const cash = playerStats?.cash || 0;
  const shares = playerStats?.shares || 0;
  const posLots = Math.floor(shares / 100);
  const isDone = currentTick >= simDays;

  // 最大可买/卖手数
  const maxBuyLots = currentPrice > 0 ? Math.floor(cash / (currentPrice * 100 * 1.001)) : 0;
  const maxSellLots = posLots;
  const maxLots = direction === 'BUY' ? maxBuyLots : maxSellLots;

  // 预估金额
  const price = orderType === 'LIMIT' ? limitPrice : currentPrice;
  const estimatedAmount = volume * 100 * price;

  useEffect(() => {
    if (currentPrice > 0) setLimitPrice(currentPrice);
  }, [currentPrice]);

  // 键盘快捷键
  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement) return;
      if (isDone || loading) return;
      if (e.key === 'b' || e.key === 'B') { setDirection('BUY'); }
      if (e.key === 's' || e.key === 'S') { setDirection('SELL'); }
      if (e.key === ' ') { e.preventDefault(); handleSkip(); }
      if (e.key === 'Enter') { e.preventDefault(); handleSubmit(); }
      if (e.key === 'Escape') { setVolume(1); }
      if (e.key >= '1' && e.key <= '9') {
        if (e.altKey) {
          // Alt+数字快速设仓位比例
          const ratio = parseInt(e.key) / 10;
          setVolume(Math.max(1, Math.floor(maxLots * ratio)));
          e.preventDefault();
        }
      }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [isDone, loading, maxLots]);

  const handleSubmit = async () => {
    if (loading || isDone) return;
    const dir = direction;
    const vol = volume;
    const px = orderType === 'LIMIT' ? limitPrice : currentPrice;
    setLoading(true);
    await nextTick({
      direction: dir,
      volume: vol,
      price: orderType === 'LIMIT' ? limitPrice : undefined,
      order_type: orderType,
    });
    toast.success(`${dir === 'BUY' ? '买入' : '卖出'} ${vol}手 @${px.toFixed(2)}元 · ${orderType === 'MARKET' ? '市价' : '限价'}`, 2500);
    setLoading(false);
  };

  const handleSkip = async () => {
    if (loading || isDone) return;
    setLoading(true);
    await nextTick();
    setLoading(false);
  };

  if (isDone) {
    return (
      <div className="h-full flex items-center justify-center">
        <button
          onClick={reveal}
          className="bg-blue-600 hover:bg-blue-500 text-white px-8 py-3 rounded-lg font-bold shadow-[0_0_15px_rgba(37,99,235,0.5)] transition-all animate-pulse"
        >
          结算揭秘
        </button>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2 h-full py-2">
      {/* 第一行：方向 + 仓位比例快捷按钮 */}
      <div className="flex items-center gap-3">
        {/* 方向切换 */}
        <div className="flex gap-1">
          <button
            onClick={() => setDirection('BUY')}
            className={`px-4 py-2 rounded-lg font-bold text-sm flex items-center gap-1.5 transition-colors ${
              direction === 'BUY'
                ? 'bg-red-900/60 border border-red-700 text-red-400'
                : 'bg-zinc-800 border border-zinc-700 text-zinc-500 hover:text-zinc-300'
            }`}
          >
            <TrendingUp size={14} /> 买入(B)
          </button>
          <button
            onClick={() => setDirection('SELL')}
            className={`px-4 py-2 rounded-lg font-bold text-sm flex items-center gap-1.5 transition-colors ${
              direction === 'SELL'
                ? 'bg-green-900/60 border border-green-700 text-green-400'
                : 'bg-zinc-800 border border-zinc-700 text-zinc-500 hover:text-zinc-300'
            }`}
            disabled={posLots <= 0}
          >
            <TrendingDown size={14} /> 卖出(S)
          </button>
        </div>

        <div className="h-6 w-px bg-zinc-800" />

        {/* 仓位比例按钮 */}
        <div className="flex items-center gap-1.5">
          <span className="text-zinc-500 text-xs">仓位:</span>
          {[
            { label: '1/4', ratio: 0.25 },
            { label: '1/2', ratio: 0.5 },
            { label: '3/4', ratio: 0.75 },
            { label: 'ALL', ratio: 1.0 },
          ].map(opt => {
            const targetVol = Math.max(1, Math.floor(maxLots * opt.ratio));
            return (
              <button
                key={opt.label}
                onClick={() => setVolume(targetVol)}
                className={`px-2 py-1 rounded text-xs font-mono transition-colors ${
                  volume === targetVol
                    ? 'bg-blue-600 text-white'
                    : 'bg-zinc-800 text-zinc-400 hover:bg-zinc-700'
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        <div className="h-6 w-px bg-zinc-800" />

        {/* 手数输入 */}
        <div className="flex items-center gap-1.5">
          <span className="text-zinc-500 text-xs">手数:</span>
          {[1, 5, 10, 50].map(v => (
            <button
              key={v}
              onClick={() => setVolume(Math.min(v, maxLots || v))}
              className={`px-2 py-1 rounded text-xs font-mono transition-colors ${
                volume === v
                  ? 'bg-blue-600 text-white'
                  : 'bg-zinc-800 text-zinc-400 hover:bg-zinc-700'
              }`}
            >
              {v}
            </button>
          ))}
          <input
            type="number"
            min={1}
            max={maxLots || 999}
            value={volume}
            onChange={e => setVolume(Math.max(1, Math.min(Number(e.target.value), maxLots || 999)))}
            className="w-16 bg-zinc-950 border border-zinc-700 rounded px-2 py-1 text-xs font-mono text-center focus:outline-none focus:border-blue-500"
          />
          <span className="text-zinc-600 text-[10px]">/ {maxLots}</span>
        </div>

        <div className="h-6 w-px bg-zinc-800" />

        {/* 订单类型 */}
        <select
          value={orderType}
          onChange={e => setOrderType(e.target.value as 'MARKET' | 'LIMIT')}
          className="bg-zinc-800 border border-zinc-700 rounded px-2 py-1 text-xs focus:outline-none cursor-pointer"
        >
          <option value="MARKET">市价</option>
          <option value="LIMIT">限价</option>
        </select>
        {orderType === 'LIMIT' && (
          <input
            type="number"
            step={0.01}
            value={limitPrice}
            onChange={e => setLimitPrice(Number(e.target.value))}
            className="w-20 bg-zinc-950 border border-zinc-700 rounded px-2 py-1 text-xs font-mono focus:outline-none focus:border-blue-500"
          />
        )}

        {/* 预估金额 */}
        <div className="text-xs font-mono ml-1">
          <span className={direction === 'BUY' ? 'text-red-400/70' : 'text-green-400/70'}>
            {direction === 'BUY' ? '成本' : '收入'}: {estimatedAmount > 0 ? `¥${estimatedAmount.toLocaleString()}` : '-'}
          </span>
        </div>

        {/* 操作按钮 */}
        <div className="flex gap-2 ml-auto">
          <button
            onClick={handleSkip}
            disabled={loading}
            className="bg-zinc-800 hover:bg-zinc-700 text-zinc-300 px-4 py-2 rounded-lg text-sm font-medium transition-colors flex items-center gap-1.5 disabled:opacity-50"
          >
            <Pause size={14} /> 观望
          </button>
          <button
            onClick={handleSubmit}
            disabled={loading || volume <= 0 || volume > maxLots}
            className={`px-5 py-2 rounded-lg text-sm font-bold transition-all disabled:opacity-40 flex items-center gap-1.5 ${
              direction === 'BUY'
                ? 'bg-red-600 hover:bg-red-500 text-white'
                : 'bg-green-600 hover:bg-green-500 text-white'
            }`}
          >
            {loading ? (
              <svg className="animate-spin h-4 w-4" viewBox="0 0 24 24"><circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none"/><path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"/></svg>
            ) : null}
            {direction === 'BUY' ? '买入(Enter)' : '卖出(Enter)'}
          </button>
        </div>
      </div>
    </div>
  );
}
