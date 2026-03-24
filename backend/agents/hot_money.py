"""
游资Agent — 短线打板快进快出策略。
资金量5000万-1亿，风格凶猛：追涨停、半路板、次日卖出。
A股最活跃的短线资金力量。
"""
from typing import Optional

from backend.engine.market_feed import MarketFeed
from backend.engine.matching_engine import Order
from backend.agents.base import BaseAgent, PrivateState
from backend.agents.personality import AgentPersonality


class HotMoneyAgent(BaseAgent):
    """
    游资特征：
    - 追涨停：涨幅>5%且放量时大举买入
    - 半路板：早盘快速拉升时介入
    - T+1次日卖出（持仓超1天即出）
    - 亏损快速止损（-3%即走）
    - 情绪驱动，不太看技术面
    """

    def __init__(self, agent_id: str, initial_cash: float,
                 personality: AgentPersonality, seed: int = 200):
        super().__init__(agent_id, initial_cash, personality, seed)
        self._hold_days = 0  # 持仓天数

    def advance_tick(self):
        """推进持仓天数（每tick调用一次，与决策路径解耦）"""
        pos_lots = self.state.shares // 100
        if pos_lots > 0:
            self._hold_days += 1
        else:
            self._hold_days = 0

    def decide(self, feed: MarketFeed,
               my_state: PrivateState) -> Optional[Order]:
        price = feed.close
        if price <= 0:
            return None
        pos_lots = my_state.shares // 100
        lot_cost = price * 100
        max_affordable = int(my_state.cash / (lot_cost * 1.001)) if lot_cost > 0 else 0
        agg = self.personality.aggression

        # ── 1. T+1 次日卖出（核心特征：短线快出）──
        if pos_lots > 0 and self._hold_days >= 2:
            # 持仓超过1天就出，全仓或大部分走
            sell_ratio = 0.7 + agg * 0.3  # 70%~100%
            vol = max(1, int(pos_lots * sell_ratio))
            return Order(self.agent_id, "SELL", price * 0.998, vol, "MARKET")

        # ── 2. 快速止损 ──
        if pos_lots > 0 and my_state.cost_price > 0:
            pnl = (price - my_state.cost_price) / my_state.cost_price
            stop_loss = -0.03 * (2 - agg)  # -3%~-6%
            if pnl < stop_loss:
                vol = pos_lots  # 全仓止损
                return Order(self.agent_id, "SELL", price * 0.996, vol, "MARKET")

        # ── 2b. 温和做多（小涨+放量，试探性建仓）──
        if (0.5 < feed.change_pct <= 3.0
                and feed.vol_ratio > 0.8
                and pos_lots == 0
                and max_affordable > 0):
            if self._rng.random() < 0.20 + agg * 0.30:
                buy_ratio = 0.10 + agg * 0.15
                vol = max(1, int(my_state.cash * buy_ratio / lot_cost))
                vol = min(vol, max_affordable)
                return Order(self.agent_id, "BUY",
                             price * 1.001, vol, "LIMIT")

        # ── 3. 追涨停/强势股（涨幅>5%且放量）──
        if (feed.change_pct > 5.0
                and feed.vol_ratio > 1.5
                and pos_lots == 0
                and max_affordable > 0):
            # 大举买入：可用资金的 30%~60%
            buy_ratio = 0.30 + agg * 0.30
            vol = max(1, int(my_state.cash * buy_ratio / lot_cost))
            vol = min(vol, max_affordable)
            if self._rng.random() < 0.6 + agg * 0.3:
                return Order(self.agent_id, "BUY", price * 1.003, vol, "MARKET")

        # ── 4. 半路板（涨幅3%~5%，判断能否封板）──
        if (3.0 < feed.change_pct <= 5.0
                and feed.vol_ratio > 1.2
                and pos_lots == 0
                and max_affordable > 0):
            # 趋势确认：MA5上穿且RSI不超买
            ma_ok = feed.ma5 is not None and feed.ma5 > (feed.ma20 or feed.ma5)
            rsi_ok = feed.rsi14 is None or feed.rsi14 < 75
            if ma_ok and rsi_ok:
                buy_ratio = 0.20 + agg * 0.20
                vol = max(1, int(my_state.cash * buy_ratio / lot_cost))
                vol = min(vol, max_affordable)
                if self._rng.random() < 0.4 + agg * 0.2:
                    return Order(self.agent_id, "BUY",
                                 price * 1.002, vol, "LIMIT")

        # ── 4b. 超跌反弹（RSI超卖+放量，技术性抄底）──
        if (-3.0 <= feed.change_pct < -0.5
                and feed.vol_ratio > 1.0
                and pos_lots == 0
                and max_affordable > 0):
            rsi_oversold = feed.rsi14 is not None and feed.rsi14 < 40
            if rsi_oversold and self._rng.random() < 0.15 + agg * 0.25:
                buy_ratio = 0.10 + agg * 0.15
                vol = max(1, int(my_state.cash * buy_ratio / lot_cost))
                vol = min(vol, max_affordable)
                return Order(self.agent_id, "BUY",
                             price * 0.999, vol, "LIMIT")

        # ── 5. 尾盘止盈（持仓且盈利>3%）──
        if pos_lots > 0 and my_state.cost_price > 0:
            pnl = (price - my_state.cost_price) / my_state.cost_price
            if pnl > 0.03 + agg * 0.02:
                vol = max(1, int(pos_lots * 0.6))
                return Order(self.agent_id, "SELL", price, vol, "MARKET")

        return None
