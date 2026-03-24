import { useGameStore } from '../store/gameStore';
import { Bot, TrendingUp, Crosshair, Anchor, Users, ArrowUpCircle, ArrowDownCircle, MinusCircle, Flame } from 'lucide-react';

const TYPE_CONFIG: Record<string, { icon: any; color: string }> = {
  main_force: { icon: Anchor, color: 'text-red-500' },
  hot_money: { icon: Flame, color: 'text-orange-400' },
  quant: { icon: Crosshair, color: 'text-indigo-400' },
  trend: { icon: TrendingUp, color: 'text-blue-400' },
  retail: { icon: Users, color: 'text-zinc-400' },
};

export default function AgentInfo() {
  const { marketData } = useGameStore();
  const currentTick = marketData.length - 1;
  const currentCandle = marketData[currentTick];

  if (!currentCandle || !currentCandle.agent_summary) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-zinc-600">
        <Bot size={32} className="mb-2 opacity-50"/>
        <p className="text-xs">等待Agent决策...</p>
      </div>
    );
  }

  const agents = currentCandle.agent_summary as any[];

  // 按类型分组：主力、量化、趋势单独显示，散户汇总
  const keyAgents = agents.filter((a: any) => a.type !== 'retail');
  const retailAgents = agents.filter((a: any) => a.type === 'retail');

  // 散户汇总统计
  const retailBuy = retailAgents.filter((a: any) => a.action === 'BUY').length;
  const retailSell = retailAgents.filter((a: any) => a.action === 'SELL').length;
  const retailHold = retailAgents.length - retailBuy - retailSell;

  return (
    <div className="flex flex-col gap-3 text-xs h-full w-full overflow-y-auto">
      <h3 className="text-zinc-500 font-semibold tracking-wider sticky top-0 bg-zinc-900 z-10 py-1">
        Agent 决策面板
      </h3>

      {/* 关键Agent详情 */}
      {keyAgents.map((agent: any) => {
        const cfg = TYPE_CONFIG[agent.type] || TYPE_CONFIG.retail;
        const Icon = cfg.icon;
        const srcBadge = agent.decision_source === 'llm' ? '🤖' :
                         agent.decision_source === 'llm_timeout' ? '⏰' : '📐';
        const srcTip = agent.decision_source === 'llm' ? 'AI决策' :
                       agent.decision_source === 'llm_timeout' ? 'AI超时·规则回退' : '规则引擎';
        return (
          <div key={agent.id} className="p-3 bg-zinc-950/50 border border-zinc-800 rounded-lg">
            <div className="flex items-center justify-between mb-1.5">
              <span className={`font-bold flex items-center gap-1.5 ${cfg.color}`}>
                <Icon size={14} />
                {agent.label}
                {agent.phase && (
                  <span className="text-[10px] font-normal px-1.5 py-0.5 rounded bg-red-900/30 text-red-300 border border-red-800/50">
                    {agent.phase}
                  </span>
                )}
              </span>
              <div className="flex items-center gap-1.5">
                <span className="text-[10px] opacity-60" title={srcTip}>{srcBadge}</span>
                <ActionBadge action={agent.action} volume={agent.volume} />
              </div>
            </div>

            {/* LLM决策理由 */}
            {agent.reasoning && (
              <p className="text-[11px] text-zinc-400 italic mb-1.5 leading-relaxed">
                {agent.reasoning}
              </p>
            )}

            <div className="grid grid-cols-2 gap-1 text-[10px] text-zinc-500 font-mono">
              <div>持仓: <span className="text-zinc-300">{(agent.position / 100).toFixed(0)}手</span></div>
              <div>方向: <span className="text-zinc-300">{agent.action}</span></div>
            </div>
          </div>
        );
      })}

      {/* 散户群体汇总 */}
      {retailAgents.length > 0 && (
        <div className="p-3 bg-zinc-950/50 border border-zinc-800 rounded-lg">
          <div className="flex items-center justify-between mb-2">
            <span className="font-bold text-zinc-400 flex items-center gap-1.5">
              <Users size={14} />
              散户群体 ({retailAgents.length}人)
            </span>
          </div>

          <div className="flex gap-3 mb-2">
            <div className="flex items-center gap-1 text-red-400">
              <ArrowUpCircle size={12} />
              <span className="font-mono">{retailBuy}人买入</span>
            </div>
            <div className="flex items-center gap-1 text-green-400">
              <ArrowDownCircle size={12} />
              <span className="font-mono">{retailSell}人卖出</span>
            </div>
            <div className="flex items-center gap-1 text-zinc-500">
              <MinusCircle size={12} />
              <span className="font-mono">{retailHold}人观望</span>
            </div>
          </div>

          {/* 显示有操作的散户的理由（最多3条） */}
          {retailAgents
            .filter((a: any) => a.action !== 'HOLD' && a.reasoning)
            .slice(0, 3)
            .map((a: any) => (
              <div key={a.id} className="text-[10px] text-zinc-500 border-t border-zinc-800/50 pt-1 mt-1">
                <span className={a.action === 'BUY' ? 'text-red-400' : 'text-green-400'}>
                  {a.label}
                </span>
                : {a.reasoning}
              </div>
            ))}
        </div>
      )}
    </div>
  );
}

function ActionBadge({ action, volume }: { action: string; volume: number }) {
  if (action === 'BUY') {
    return (
      <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-red-900/40 text-red-400">
        买入 {volume}手
      </span>
    );
  }
  if (action === 'SELL') {
    return (
      <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-green-900/40 text-green-400">
        卖出 {volume}手
      </span>
    );
  }
  return (
    <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-zinc-800 text-zinc-500">
      观望
    </span>
  );
}
