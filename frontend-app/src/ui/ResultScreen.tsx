import { useGameStore } from '../store/gameStore';
import { RefreshCw, AlertTriangle, BarChart2, ShieldCheck, Download } from 'lucide-react';
import {
  RadarChart, PolarGrid, PolarAngleAxis, Radar, ResponsiveContainer,
  LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid, Legend,
} from 'recharts';
import axios from 'axios';

export default function ResultScreen() {
  const { revealData, reset, sessionId } = useGameStore();

  const handleExport = async () => {
    if (!sessionId) return;
    try {
      const res = await axios.get(`http://localhost:8000/session/${sessionId}/export`);
      const blob = new Blob([JSON.stringify(res.data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `sandbox_${res.data.symbol}_${Date.now()}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      console.error('导出失败', e);
    }
  };

  if (!revealData) {
    return (
      <div className="h-screen bg-zinc-950 flex flex-col items-center justify-center text-zinc-500 gap-4">
        <RefreshCw className="animate-spin w-8 h-8 text-blue-500" />
        <div>LLM正在生成认知心理分析报告，请稍候...</div>
      </div>
    );
  }

  const report = revealData.behavior_report || {};
  const scores = report.scores || {};
  const playerStats = revealData.player_stats || {};
  const equityCurve = revealData.equity_curve || [];

  // 雷达图数据
  const radarData = Object.entries(scores).map(([name, value]) => ({
    bias: name,
    score: value as number,
  }));

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-300 p-8 overflow-y-auto">
      <div className="max-w-5xl mx-auto space-y-6">

        {/* Header */}
        <div className="text-center mb-8">
          <h1 className="text-3xl font-bold text-white mb-2 tracking-wider">
            认知偏差与行为诊断报告
          </h1>
          <p className="text-zinc-500">
            {(playerStats.total_return_pct ?? 0) >= 0 ? '本次博弈表现良好' : '本次被市场教育了'}
          </p>
        </div>

        {/* Stats Cards */}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <StatCard
            label="最终收益率"
            value={`${(playerStats.total_return_pct ?? 0) > 0 ? '+' : ''}${(playerStats.total_return_pct ?? 0).toFixed(2)}%`}
            color={(playerStats.total_return_pct ?? 0) >= 0 ? 'text-red-500' : 'text-green-500'}
          />
          <StatCard label="总资产" value={`¥${(playerStats.total_value ?? 0).toLocaleString()}`} color="text-white" />
          <StatCard label="行为评分" value={report.overall_grade || 'C'} color="text-yellow-500" />
          <StatCard label="行为类型" value={report.behavioral_type || '普通散户'} color="text-blue-400" />
        </div>

        {/* Charts Row */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {/* Radar Chart */}
          {radarData.length > 0 && (
            <div className="bg-zinc-900 border border-zinc-800 rounded-2xl p-6">
              <h2 className="text-lg font-bold text-white mb-4">认知偏差雷达图</h2>
              <ResponsiveContainer width="100%" height={280}>
                <RadarChart data={radarData}>
                  <PolarGrid stroke="#3f3f46" />
                  <PolarAngleAxis dataKey="bias" tick={{ fill: '#a1a1aa', fontSize: 11 }} />
                  <Radar
                    dataKey="score"
                    stroke="#f59e0b"
                    fill="#f59e0b"
                    fillOpacity={0.25}
                    strokeWidth={2}
                  />
                </RadarChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Equity Curve */}
          {equityCurve.length > 0 && (
            <div className="bg-zinc-900 border border-zinc-800 rounded-2xl p-6">
              <h2 className="text-lg font-bold text-white mb-4">权益曲线对比</h2>
              <ResponsiveContainer width="100%" height={280}>
                <LineChart data={equityCurve}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#27272a" />
                  <XAxis dataKey="tick" tick={{ fill: '#52525b', fontSize: 10 }} />
                  <YAxis
                    tick={{ fill: '#52525b', fontSize: 10 }}
                    tickFormatter={(v: number) => `${(v / 10000).toFixed(1)}万`}
                  />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#18181b', border: '1px solid #3f3f46', borderRadius: 8, fontSize: 12 }}
                    formatter={(v: any, name: any) => [`¥${Number(v).toLocaleString()}`, name === 'player' ? '你的资产' : '持有不动']}
                  />
                  <Legend formatter={(v: string) => v === 'player' ? '你的资产' : '持有不动'} />
                  <Line type="monotone" dataKey="player" stroke="#3b82f6" strokeWidth={2} dot={false} />
                  <Line type="monotone" dataKey="buyhold" stroke="#6b7280" strokeWidth={1.5} dot={false} strokeDasharray="5 3" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        {/* Bias Details */}
        {radarData.length > 0 && (
          <div className="bg-zinc-900 border border-zinc-800 rounded-2xl p-6">
            <h2 className="text-lg font-bold text-white mb-4 flex items-center gap-2">
              <AlertTriangle className="text-orange-500" size={20} />
              认知偏差详情
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {radarData.map(({ bias, score }) => (
                <div key={bias} className="bg-zinc-950 p-4 rounded-xl border border-zinc-800/50">
                  <div className="flex justify-between items-center mb-2">
                    <span className="font-bold text-zinc-200">{bias}</span>
                    <span className={`font-mono text-sm font-bold ${
                      score > 60 ? 'text-red-400' : score > 30 ? 'text-yellow-400' : 'text-green-400'
                    }`}>
                      {score}
                    </span>
                  </div>
                  <div className="h-1.5 bg-zinc-800 rounded-full overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all ${
                        score > 60 ? 'bg-red-500' : score > 30 ? 'bg-yellow-500' : 'bg-green-500'
                      }`}
                      style={{ width: `${Math.min(score, 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Advice */}
        {report.advice && (
          <div className="bg-zinc-900 border border-zinc-800 rounded-2xl p-6">
            <h2 className="text-lg font-bold text-white mb-4 flex items-center gap-2">
              <BarChart2 className="text-green-500" size={20} /> 改进建议
            </h2>
            <p className="text-zinc-400 text-sm leading-relaxed whitespace-pre-line">
              {typeof report.advice === 'string' ? report.advice : (report.advice || []).join('\n')}
            </p>
            {report.weakness_summary && (
              <p className="text-zinc-500 text-xs mt-3 border-t border-zinc-800 pt-3">
                {report.weakness_summary}
              </p>
            )}
          </div>
        )}

        {/* Agent Returns */}
        {revealData.agent_final_returns && (
          <div className="bg-zinc-900 border border-zinc-800 rounded-2xl p-6">
            <h2 className="text-lg font-bold text-white mb-4">各方收益对比</h2>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {Object.entries(revealData.agent_final_returns as Record<string, number>)
                .filter(([id]) => !id.startsWith('retail_'))
                .map(([id, ret]) => (
                  <div key={id} className="bg-zinc-950 rounded-lg p-3 text-center">
                    <div className="text-zinc-500 text-xs mb-1">{id}</div>
                    <div className={`font-mono font-bold ${ret >= 0 ? 'text-red-400' : 'text-green-400'}`}>
                      {ret > 0 ? '+' : ''}{ret}%
                    </div>
                  </div>
                ))}
            </div>
          </div>
        )}

        {/* Agent 验证面板 */}
        {revealData.agent_validation && (
          <div className="bg-zinc-900 border border-zinc-800 rounded-2xl p-6">
            <h2 className="text-lg font-bold text-white mb-4 flex items-center gap-2">
              <ShieldCheck className="text-cyan-500" size={20} />
              Agent 策略验证
            </h2>
            <p className="text-zinc-500 text-xs mb-4">对比各类Agent收益与买入持有策略、随机交易策略的差异，验证Agent决策的有效性</p>
            <div className="space-y-3">
              {Object.entries(revealData.agent_validation as Record<string, any>).map(([type, v]: [string, any]) => {
                const gradeColor = v.grade === '优秀' ? 'text-green-400 bg-green-900/30 border-green-700'
                  : v.grade === '合格' ? 'text-blue-400 bg-blue-900/30 border-blue-700'
                  : 'text-yellow-400 bg-yellow-900/30 border-yellow-700';
                return (
                  <div key={type} className="bg-zinc-950 rounded-xl border border-zinc-800/50 p-4">
                    <div className="flex items-center justify-between mb-2">
                      <span className="font-bold text-zinc-200">{type}</span>
                      <span className={`px-2 py-0.5 rounded text-xs font-bold border ${gradeColor}`}>
                        {v.grade}
                      </span>
                    </div>
                    <div className="grid grid-cols-3 gap-3 text-center">
                      <div>
                        <div className="text-zinc-600 text-[10px]">Agent收益</div>
                        <div className={`font-mono text-sm font-bold ${v.avg_return >= 0 ? 'text-red-400' : 'text-green-400'}`}>
                          {v.avg_return > 0 ? '+' : ''}{v.avg_return?.toFixed(2)}%
                        </div>
                      </div>
                      <div>
                        <div className="text-zinc-600 text-[10px]">买入持有</div>
                        <div className={`font-mono text-sm ${v.buyhold_return >= 0 ? 'text-red-400/60' : 'text-green-400/60'}`}>
                          {v.buyhold_return > 0 ? '+' : ''}{v.buyhold_return?.toFixed(2)}%
                        </div>
                      </div>
                      <div>
                        <div className="text-zinc-600 text-[10px]">随机基准</div>
                        <div className="font-mono text-sm text-zinc-500">
                          {v.random_avg > 0 ? '+' : ''}{v.random_avg?.toFixed(2)}%
                        </div>
                      </div>
                    </div>
                    {v.summary && (
                      <div className="text-[11px] text-zinc-400 mt-2 pt-2 border-t border-zinc-800">
                        {v.summary}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Footer */}
        <div className="py-8 flex justify-center gap-4 border-t border-zinc-800 mt-8">
          <button
            onClick={handleExport}
            className="bg-zinc-800 hover:bg-zinc-700 text-zinc-300 px-6 py-3 rounded-xl font-medium transition-colors shadow-lg flex items-center gap-2"
          >
            <Download size={18} />
            导出数据
          </button>
          <button
            onClick={() => reset()}
            className="bg-blue-600 hover:bg-blue-500 text-white px-8 py-3 rounded-xl font-medium transition-colors shadow-lg"
          >
            重新开始沙盒推演
          </button>
        </div>

      </div>
    </div>
  );
}

function StatCard({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <div className="bg-zinc-900 border border-zinc-800 rounded-2xl p-5">
      <div className="text-zinc-500 text-sm mb-1">{label}</div>
      <div className={`text-2xl font-black font-mono tracking-tight ${color}`}>{value}</div>
    </div>
  );
}
