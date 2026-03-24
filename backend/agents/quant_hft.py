"""
量化高频Agent — 布林带均值回复策略。
参数由LLM预热针对该股优化。
特点：执行纪律，不受心理状态影响（与散户的本质区别）。
"""
from typing import Optional

from backend.engine.market_feed import MarketFeed
from backend.engine.matching_engine import Order
from backend.agents.base import BaseAgent, PrivateState


class QuantHFTAgent(BaseAgent):

    def decide(self, feed: MarketFeed,
               my_state: PrivateState) -> Optional[Order]:
        if feed.bb_upper is None or feed.bb_lower is None:
            return None

        p = self.personality
        price = feed.close
        pos_lots = my_state.shares // 100
        cash = my_state.cash
        sensitivity = p.signal_sensitivity

        bb_range = feed.bb_upper - feed.bb_lower
        trigger_upper = feed.bb_upper - bb_range * (1 - sensitivity) * 0.3
        trigger_lower = feed.bb_lower + bb_range * (1 - sensitivity) * 0.3

        lot_cost = price * 100
        if price <= trigger_lower and cash > lot_cost:
            # 买入：可用资金的 15%~35%（风险容忍度调节）
            buy_ratio = 0.15 + p.risk_tolerance * 0.20
            vol = max(1, int(cash * buy_ratio / lot_cost))
            max_affordable = int(cash / (lot_cost * 1.001))
            vol = min(vol, max_affordable)
            return Order(self.agent_id, "BUY", price, vol, "LIMIT")

        elif price >= trigger_upper and pos_lots > 0:
            # 卖出：持仓的 40%~70%
            sell_ratio = 0.40 + p.risk_tolerance * 0.30
            vol = max(1, int(pos_lots * sell_ratio))
            return Order(self.agent_id, "SELL", price, vol, "LIMIT")

        return None
