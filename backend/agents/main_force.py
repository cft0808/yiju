"""
主力四阶段操盘状态机 + 烟幕弹机制。
阶段：吸筹 → 洗盘 → 拉升 → 出货
每阶段随机释放反向信号混淆市场（原创机制6）。
"""
from typing import Optional

from backend.engine.market_feed import MarketFeed
from backend.engine.matching_engine import Order
from backend.agents.base import BaseAgent, PrivateState
from backend.agents.personality import AgentPersonality


class MainForceAgent(BaseAgent):
    PHASES = ["accumulate", "washout", "pump", "dump"]

    def __init__(self, agent_id: str, initial_cash: float,
                 personality: AgentPersonality,
                 float_shares: int, seed: int = 1):
        super().__init__(agent_id, initial_cash, personality, seed)
        self.phase = personality.phase_bias
        self.phase_tick = 0
        self.float_shares = float_shares
        self.target_shares = int(float_shares * 0.04)

        agg = personality.aggression
        self.phase_durations = {
            "accumulate": int(8 - agg * 3),
            "washout":    int(3 + agg * 2),
            "pump":       int(5 + agg * 3),
            "dump":       int(7 - agg * 2),
        }

    def advance_tick(self):
        """推进阶段计时器（每tick调用一次，与决策路径解耦）"""
        self.phase_tick += 1
        duration = self.phase_durations.get(self.phase, 6)
        if self.phase_tick >= duration:
            self._advance_phase()

    def decide(self, feed: MarketFeed,
               my_state: PrivateState) -> Optional[Order]:
        # 先检查烟幕弹，有则优先执行
        smoke = self._generate_smoke_screen(feed, my_state)
        if smoke:
            return smoke

        return self._act(feed, my_state)

    def _advance_phase(self):
        idx = self.PHASES.index(self.phase)
        self.phase = self.PHASES[(idx + 1) % len(self.PHASES)]
        self.phase_tick = 0

    def _act(self, feed: MarketFeed,
             my_state: PrivateState) -> Optional[Order]:
        price = feed.close
        if price <= 0:
            return None
        pos_lots = my_state.shares // 100
        agg = self.personality.aggression
        lot_cost = price * 100  # 每手成本
        max_affordable = int(my_state.cash / (lot_cost * 1.001)) if lot_cost > 0 else 0

        if self.phase == "accumulate":
            # 吸筹：每次投入可用资金的 2%~5%（激进度调节）
            if my_state.shares < self.target_shares and max_affordable > 0:
                ratio = 0.02 + agg * 0.03  # 2%~5%
                vol = max(1, int(my_state.cash * ratio / lot_cost))
                vol = min(vol, max_affordable)
                return Order(self.agent_id, "BUY",
                             price * 0.998, vol, "LIMIT")

        elif self.phase == "washout":
            # 洗盘：抛出持仓的 5%~12%
            if pos_lots > 5:
                ratio = 0.05 + agg * 0.07
                vol = max(1, int(pos_lots * ratio))
                return Order(self.agent_id, "SELL",
                             price * 0.994, vol, "LIMIT")

        elif self.phase == "pump":
            # 拉升：每次投入可用资金的 5%~15%
            if max_affordable > 0:
                ratio = 0.05 + agg * 0.10
                vol = max(1, int(my_state.cash * ratio / lot_cost))
                vol = min(vol, max_affordable)
                return Order(self.agent_id, "BUY",
                             price * 1.004, vol, "LIMIT")

        elif self.phase == "dump":
            # 出货：卖出持仓的 8%~18%
            if pos_lots > 10:
                ratio = 0.08 + agg * 0.10
                vol = max(1, int(pos_lots * ratio))
                return Order(self.agent_id, "SELL",
                             price * 1.001, vol, "LIMIT")

        return None

    # ── ★ 烟幕弹（原创机制6）──
    def _generate_smoke_screen(self, feed: MarketFeed,
                               my_state: PrivateState) -> Optional[Order]:
        """
        每个阶段随机释放反向信号。
        概率 = 15~30%（由 personality.aggression 调节）
        """
        smoke_prob = 0.15 + self.personality.aggression * 0.15
        if self._rng.random() > smoke_prob:
            return None

        price = feed.close
        pos_lots = my_state.shares // 100

        lot_cost = price * 100
        if self.phase == "accumulate":
            # 吸筹阶段释放"小单卖出"信号
            if pos_lots > 5:
                vol = max(1, int(pos_lots * self._rng.uniform(0.005, 0.015)))
                return Order(self.agent_id, "SELL", price * 1.005, vol, "LIMIT")

        elif self.phase == "pump":
            # 拉升阶段偶尔"砸盘"，洗掉跟风散户
            if pos_lots > 10:
                vol = max(1, int(pos_lots * self._rng.uniform(0.02, 0.05)))
                return Order(self.agent_id, "SELL", price * 0.992, vol, "LIMIT")

        elif self.phase == "dump":
            # 出货阶段偶尔"大单买入"，假装还在
            if my_state.cash > lot_cost:
                vol = max(1, int(my_state.cash * self._rng.uniform(0.01, 0.03) / lot_cost))
                return Order(self.agent_id, "BUY", price * 1.003, vol, "LIMIT")

        return None
