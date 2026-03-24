"""
散户群体Agent — 行为金融学五大偏差：
1. 处置效应：盈利早跑，亏损死扛
2. 追涨杀跌：动量偏差，滞后跟进
3. 损失厌恶：跌幅超阈值恐慌抛售
4. 羊群效应：大单信号出现时跟风
5. 过度自信：连赢后仓位过大
"""
from typing import Optional

from backend.engine.market_feed import MarketFeed
from backend.engine.matching_engine import Order
from backend.agents.base import BaseAgent, PrivateState


class RetailCrowdAgent(BaseAgent):

    def decide(self, feed: MarketFeed,
               my_state: PrivateState) -> Optional[Order]:
        p = self.personality
        s = my_state
        price = feed.close
        pos_lots = s.shares // 100

        history = self.feed_history
        lag = p.momentum_lag

        lot_cost = price * 100
        max_affordable = int(s.cash / (lot_cost * 1.001)) if lot_cost > 0 else 0

        # ── 0. 入市建仓：空仓散户试探性买入 ──
        #   新散户进场天然有投资意愿，不需要等动量信号
        if pos_lots == 0 and max_affordable > 0 and len(history) >= 1:
            entry_prob = 0.30 + p.greed_factor * 0.15 + s.greed_level * 0.10
            if self._rng.random() < entry_prob:
                # 首次建仓保守：1~3手
                vol = min(self._rng.randint(1, 3), max_affordable)
                return Order(s.agent_id, "BUY", price * 1.001,
                             vol, "LIMIT")

        # ── 1. 恐慌抛售（损失厌恶）──
        if pos_lots > 0 and s.cost_price > 0:
            pnl = (price - s.cost_price) / s.cost_price
            if pnl < p.panic_threshold:
                # 恐慌卖 50%~80% 持仓
                vol = max(1, int(pos_lots * (0.5 + s.fear_level * 0.3)))
                return Order(s.agent_id, "SELL", price * 0.995,
                             vol, "MARKET")

        # ── 2. 处置效应：盈利达标早跑 ──
        if pos_lots > 0 and s.cost_price > 0:
            pnl = (price - s.cost_price) / s.cost_price
            take_profit_target = 0.03 + self._rng.gauss(0, 0.015)
            if pnl > take_profit_target:
                vol = max(1, int(pos_lots * 0.5))
                return Order(s.agent_id, "SELL", price,
                             vol, "MARKET")

        # ── 2b. 日常调仓：持仓散户小幅加减仓 ──
        if pos_lots > 0 and s.cost_price > 0:
            pnl = (price - s.cost_price) / s.cost_price
            if abs(pnl) < 0.03 and self._rng.random() < 0.12 + p.aggression * 0.08:
                if pnl > 0 and max_affordable > 0:
                    vol = min(self._rng.randint(1, 2), max_affordable)
                    return Order(s.agent_id, "BUY", price * 1.001,
                                 vol, "LIMIT")
                elif pnl <= 0 and pos_lots >= 2:
                    vol = max(1, int(pos_lots * 0.2))
                    return Order(s.agent_id, "SELL", price * 0.999,
                                 vol, "LIMIT")

        # ── 3. 追涨（动量偏差，滞后 lag 天）──
        if len(history) >= lag + 1:
            lag_price = history[-(lag + 1)].close
            momentum = (price - lag_price) / lag_price

            if (momentum > 0.006 * p.greed_factor
                    and s.fear_level < 0.7
                    and max_affordable > 0):
                # 追涨：可用资金的 15%~40%（信心调节）
                buy_ratio = 0.15 + s.confidence * 0.10 + p.aggression * 0.15
                vol = max(1, int(s.cash * buy_ratio / lot_cost))
                vol = min(vol, max_affordable)
                if self._rng.random() < 0.65 + p.aggression * 0.15:
                    return Order(s.agent_id, "BUY",
                                 price * 1.001, vol, "LIMIT")

        # ── 4. 羊群效应：大单信号出现时跟风 ──
        if (feed.large_order_signal
                and feed.change_pct > 0
                and max_affordable > 0):
            if self._rng.random() < 0.50 + p.aggression * 0.15:
                # 跟风买：可用资金的 10%~25%
                vol = max(1, int(s.cash * 0.15 / lot_cost))
                vol = min(vol, max_affordable)
                return Order(s.agent_id, "BUY", price,
                             vol, "MARKET")

        # ── 5. 杀跌（恐慌蔓延）──
        if (len(history) >= 2
                and feed.change_pct < -3.5
                and pos_lots > 0):
            if self._rng.random() < 0.45 + s.fear_level * 0.3:
                vol = max(1, int(pos_lots * 0.3))
                return Order(s.agent_id, "SELL", price * 0.997,
                             vol, "MARKET")

        return None
