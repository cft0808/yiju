import { useGameStore } from '../store/gameStore';
import { ArrowUpCircle, ArrowDownCircle, BarChart3 } from 'lucide-react';

export default function TradeDetail() {
  const { marketData } = useGameStore();
  const current = marketData[marketData.length - 1];

  if (!current || !current.agent_summary) {
    return null;
  }

  const agents = current.agent_summary as any[];
  const trades = agents.filter((a: any) => a.action !== 'HOLD' && a.volume > 0);

  if (trades.length === 0) {
    return (
      <div className="text-zinc-600 text-xs text-center py-2">今日无Agent成交</div>
    );
  }

  // 统计买卖
  const buyTrades = trades.filter((t: any) => t.action === 'BUY');
  const sellTrades = trades.filter((t: any) => t.action === 'SELL');
  const totalBuyVol = buyTrades.reduce((s: number, t: any) => s + t.volume, 0);
  const totalSellVol = sellTrades.reduce((s: number, t: any) => s + t.volume, 0);

  return (
    <div className="space-y-2">
      <h3 className="text-zinc-500 font-semibold text-xs tracking-wider flex items-center gap-2 sticky top-0 bg-zinc-900 z-10 py-1">
        <BarChart3 size={14} /> 今日成交明细
      </h3>

      {/* 买卖汇总 */}
      <div className="flex gap-3 text-xs">
        <div className="flex items-center gap-1 text-red-400">
          <ArrowUpCircle size={12} />
          <span className="font-mono">买入 {totalBuyVol}手 ({buyTrades.length}笔)</span>
        </div>
        <div className="flex items-center gap-1 text-green-400">
          <ArrowDownCircle size={12} />
          <span className="font-mono">卖出 {totalSellVol}手 ({sellTrades.length}笔)</span>
        </div>
      </div>

      {/* 成交列表 */}
      <div className="space-y-1 max-h-32 overflow-y-auto">
        {trades.map((t: any) => (
          <div
            key={t.id}
            className="flex items-center justify-between text-[11px] px-2 py-1 bg-zinc-950/50 rounded"
          >
            <span className={`font-medium ${
              t.type === 'main_force' ? 'text-red-500' :
              t.type === 'hot_money' ? 'text-orange-400' :
              t.type === 'quant' ? 'text-indigo-400' :
              t.type === 'trend' ? 'text-blue-400' : 'text-zinc-400'
            }`}>
              {t.label}
            </span>
            <span className={`font-mono ${t.action === 'BUY' ? 'text-red-400' : 'text-green-400'}`}>
              {t.action === 'BUY' ? '买' : '卖'} {t.volume}手
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
