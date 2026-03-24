"""
趋势跟随Agent — 双均线交叉 + RSI过滤策略。
当短期均线上穿长期均线时做多，下穿时平仓。
RSI用于过滤极端超买/超卖信号，减少假突破。
"""
from typing import Optional

from backend.engine.market_feed import MarketFeed
from backend.engine.matching_engine import Order
from backend.agents.base import BaseAgent, PrivateState


class TrendFollowerAgent(BaseAgent):

    def decide(self, feed: MarketFeed,
               my_state: PrivateState) -> Optional[Order]:
        p = self.personality
        price = feed.close
        pos_lots = my_state.shares // 100
        cash = my_state.cash

        # 需要至少有双均线数据
        if feed.ma5 is None or feed.ma20 is None:
            return None

        sensitivity = p.signal_sensitivity
        lag = p.momentum_lag
        history = self.feed_history

        # ── 趋势判断：MA5 vs MA20 ──
        ma_diff = (feed.ma5 - feed.ma20) / feed.ma20  # 正=多头排列

        # 需要足够历史来判断交叉
        if len(history) < max(lag + 1, 2):
            return None

        prev_feed = history[-(lag + 1)] if lag > 0 else history[-1]
        if prev_feed.ma5 is None or prev_feed.ma20 is None:
            return None

        prev_ma_diff = (prev_feed.ma5 - prev_feed.ma20) / prev_feed.ma20

        # RSI 过滤
        rsi = feed.rsi14
        rsi_ok_buy = rsi is None or rsi < 75   # 不在超买区才买
        rsi_ok_sell = rsi is None or rsi > 30   # 不在超卖区才卖

        # ── 金叉买入 ──
        cross_up = prev_ma_diff < 0 and ma_diff > 0
        strong_trend = ma_diff > 0.005 * sensitivity

        lot_cost = price * 100
        if (cross_up or strong_trend) and rsi_ok_buy and pos_lots == 0:
            if cash > lot_cost:
                # 建仓：可用资金的 20%~50%（风险容忍度调节）
                buy_ratio = 0.20 + p.risk_tolerance * 0.30
                vol = max(1, int(cash * buy_ratio / lot_cost))
                max_affordable = int(cash / (lot_cost * 1.001))
                vol = min(vol, max_affordable)
                if self._rng.random() < 0.6 + p.aggression * 0.3:
                    return Order(self.agent_id, "BUY",
                                 price * 1.002, vol, "LIMIT")

        # ── 死叉卖出 ──
        cross_down = prev_ma_diff > 0 and ma_diff < 0

        if cross_down and rsi_ok_sell and pos_lots > 0:
            vol = max(1, int(pos_lots * 0.7))
            return Order(self.agent_id, "SELL",
                         price * 0.998, vol, "LIMIT")

        # ── 趋势延续中加仓 ──
        if (ma_diff > 0.01 and pos_lots > 0
                and feed.change_pct > 1.5 and rsi_ok_buy):
            # 加仓：可用资金的 8%~15%
            add_ratio = 0.08 + p.aggression * 0.07
            add_lots = max(1, int(cash * add_ratio / lot_cost))
            max_affordable = int(cash / (lot_cost * 1.001))
            add_lots = min(add_lots, max_affordable)
            if cash > lot_cost and self._rng.random() < 0.3:
                return Order(self.agent_id, "BUY",
                             price * 1.001, add_lots, "LIMIT")

        # ── 止损 ──
        if pos_lots > 0 and my_state.cost_price > 0:
            pnl = (price - my_state.cost_price) / my_state.cost_price
            stop_loss = -0.05 * (2 - p.risk_tolerance)
            if pnl < stop_loss:
                vol = max(1, pos_lots)
                return Order(self.agent_id, "SELL",
                             price * 0.996, vol, "MARKET")

        return None
