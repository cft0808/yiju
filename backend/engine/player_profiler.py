"""
玩家行为画像：基于交易记录分析认知偏差。
结算时生成"行为金融体检报告"。
"""
from dataclasses import dataclass
from typing import List, Dict

import numpy as np


@dataclass
class BehaviorReport:
    """玩家行为金融体检报告"""
    # 六大偏差得分（0~100，越高越严重）
    disposition_score: float
    loss_aversion_score: float
    overconfidence_score: float
    anchoring_score: float
    herding_score: float
    recency_score: float

    overall_grade: str
    behavioral_type: str
    weakness_summary: str
    advice: str

    vs_random_pct: float
    vs_buyhold_pct: float
    vs_best_agent_pct: float


class PlayerProfiler:

    def __init__(self):
        self.player_trades: List[dict] = []
        self.market_states: List[dict] = []

    def record_trade(self, tick: int, direction: str,
                     price: float, volume: int,
                     feed_snapshot: dict):
        self.player_trades.append({
            "tick": tick, "direction": direction,
            "price": price, "volume": volume,
            "change_pct": feed_snapshot.get("change_pct", 0),
            "large_order": feed_snapshot.get("large_order_signal", False),
            "sentiment": feed_snapshot.get("sentiment_score", 0),
        })

    def record_market_state(self, tick: int, feed_snapshot: dict):
        self.market_states.append({"tick": tick, **feed_snapshot})

    def generate_report(self, player_return: float,
                        agent_returns: Dict[str, float],
                        random_return: float = 0.0,
                        buyhold_return: float = 0.0) -> BehaviorReport:
        trades = self.player_trades
        if not trades:
            return self._empty_report(player_return, buyhold_return)

        disposition = self._calc_disposition(trades)
        loss_aversion = self._calc_loss_aversion(trades)
        overconfidence = self._calc_overconfidence(trades)
        anchoring = self._calc_anchoring(trades)
        herding = self._calc_herding(trades)
        recency = self._calc_recency(trades)

        scores = [disposition, loss_aversion, overconfidence,
                  anchoring, herding, recency]
        avg_score = np.mean(scores)

        if avg_score < 25:
            grade, btype = "A", "纪律型选手"
        elif avg_score < 40:
            grade, btype = "B", "理性投资者"
        elif avg_score < 55:
            grade, btype = "C", "普通散户"
        elif avg_score < 70:
            grade, btype = "D", "情绪化交易者"
        else:
            grade, btype = "F", "典型韭菜"

        bias_names = ["处置效应", "损失厌恶", "过度自信",
                      "锚定效应", "羊群效应", "近因效应"]
        worst_idx = int(np.argmax(scores))
        weakness = f"你最大的弱点是{bias_names[worst_idx]}（得分{scores[worst_idx]:.0f}/100）"

        advices = {
            0: "建议设定止盈止损纪律，不要让浮盈变浮亏",
            1: "跌的时候别急着割，先分析是洗盘还是真跌",
            2: "赢了几次别飘，保持固定仓位比例",
            3: "不要老盯着成本价，关注趋势而非纠结解套",
            4: "看到大单别急着跟，可能是主力烟幕弹",
            5: "不要只看最近几天行情就做决策，拉长视角",
        }

        best_agent = max(agent_returns, key=agent_returns.get) if agent_returns else ""
        best_agent_ret = agent_returns.get(best_agent, 0)

        return BehaviorReport(
            disposition_score=disposition,
            loss_aversion_score=loss_aversion,
            overconfidence_score=overconfidence,
            anchoring_score=anchoring,
            herding_score=herding,
            recency_score=recency,
            overall_grade=grade,
            behavioral_type=btype,
            weakness_summary=weakness,
            advice=advices.get(worst_idx, "保持理性"),
            vs_random_pct=round(player_return - random_return, 2),
            vs_buyhold_pct=round(player_return - buyhold_return, 2),
            vs_best_agent_pct=round(player_return - best_agent_ret, 2),
        )

    def _calc_disposition(self, trades) -> float:
        profit_sells = [t for t in trades
                        if t["direction"] == "SELL" and t["change_pct"] > 0]
        loss_holds = [t for t in trades
                      if t["direction"] != "SELL" and t["change_pct"] < -2]
        if not profit_sells and not loss_holds:
            return 30.0
        ratio = len(profit_sells) / (len(profit_sells) + len(loss_holds) + 1)
        return float(np.clip(ratio * 100, 0, 100))

    def _calc_loss_aversion(self, trades) -> float:
        sells = [t for t in trades if t["direction"] == "SELL"]
        panic_sells = [t for t in sells if t["change_pct"] < -3]
        if not sells:
            return 20.0
        return float(np.clip(len(panic_sells) / len(sells) * 100, 0, 100))

    def _calc_overconfidence(self, trades) -> float:
        buys_after_rise = [t for t in trades
                          if t["direction"] == "BUY" and t["change_pct"] > 2]
        total_buys = [t for t in trades if t["direction"] == "BUY"]
        if not total_buys:
            return 20.0
        return float(np.clip(len(buys_after_rise) / len(total_buys) * 100, 0, 100))

    def _calc_anchoring(self, trades) -> float:
        prices = [t["price"] for t in trades if t.get("price") is not None]
        if len(prices) < 3:
            return 20.0
        cv = float(np.std(prices)) / (float(np.mean(prices)) + 1e-6)
        return float(np.clip((1 - cv) * 80, 0, 100))

    def _calc_herding(self, trades) -> float:
        buys_after_signal = [t for t in trades
                            if t["direction"] == "BUY" and t["large_order"]]
        total_buys = [t for t in trades if t["direction"] == "BUY"]
        if not total_buys:
            return 20.0
        return float(np.clip(len(buys_after_signal) / len(total_buys) * 100, 0, 100))

    def _calc_recency(self, trades) -> float:
        if len(trades) < 5:
            return 30.0
        recent = trades[-5:]
        same_dir = sum(1 for t in recent
                      if (t["direction"] == "BUY" and t["change_pct"] > 0)
                      or (t["direction"] == "SELL" and t["change_pct"] < 0))
        return float(np.clip(same_dir / 5 * 100, 0, 100))

    def _empty_report(self, player_return, buyhold_return):
        return BehaviorReport(
            disposition_score=0, loss_aversion_score=0,
            overconfidence_score=0, anchoring_score=0,
            herding_score=0, recency_score=0,
            overall_grade="N/A", behavioral_type="观望者",
            weakness_summary="你全程没有交易，错过了所有机会",
            advice="实战才能发现自己的认知偏差",
            vs_random_pct=round(player_return, 2),
            vs_buyhold_pct=round(player_return - buyhold_return, 2),
            vs_best_agent_pct=0,
        )
