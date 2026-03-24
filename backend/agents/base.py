"""
Agent基类 — 强制信息隔离接口。
所有Agent必须继承此基类，decide()签名强制只接受 MarketFeed 和 PrivateState。
"""
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional, List

from backend.engine.market_feed import MarketFeed
from backend.engine.matching_engine import Order
from backend.agents.personality import AgentPersonality


@dataclass
class PrivateState:
    """Agent私有状态——只有自己知道，不共享给任何人。"""
    agent_id: str
    cash: float
    initial_cash: float = 0.0       # 初始资金（用于计算最终收益）
    shares: int = 0
    cost_price: float = 0.0         # 持仓均价
    unrealized_pnl: float = 0.0     # 浮盈浮亏

    # 心理状态（行为金融）
    confidence: float = 1.0         # 信心系数
    fear_level: float = 0.0         # 恐惧程度（0~1）
    greed_level: float = 0.0        # 贪婪程度（0~1）
    consecutive_wins: int = 0
    consecutive_losses: int = 0
    reference_price: float = 0.0    # 心理锚定价格


class BaseAgent(ABC):
    """
    所有Agent必须继承此基类。
    decide() 的签名强制只接受 MarketFeed 和 PrivateState，
    物理上无法访问其他Agent的内部状态。
    """

    def __init__(self, agent_id: str, initial_cash: float,
                 personality: AgentPersonality, seed: int = 0):
        self.personality = personality
        self.state = PrivateState(
            agent_id=agent_id,
            cash=initial_cash,
            initial_cash=initial_cash,
        )
        self._feed_history: List[MarketFeed] = []
        self._rng = random.Random(seed)

    @property
    def agent_id(self) -> str:
        return self.state.agent_id

    @abstractmethod
    def decide(self, feed: MarketFeed,
               my_state: PrivateState) -> Optional[Order]:
        """
        核心决策接口。
        feed:     公开市场信息（所有Agent相同，但经过信息衰减后可能不同）
        my_state: 只有自己知道的私有状态
        """
        pass

    def observe(self, feed: MarketFeed, executed_volume: int,
                executed_price: float, direction: str):
        """接收成交回报，更新私有状态"""
        self._feed_history.append(feed)
        if executed_volume > 0:
            self._update_position(executed_price, executed_volume, direction)
        # 每tick都更新心理状态（不论是否成交）
        self._update_psychology(feed)

    def _update_position(self, price: float, volume: int, direction: str):
        s = self.state
        shares = volume * 100  # 手→股
        cost = price * shares
        if direction == "BUY":
            total_cost = s.cost_price * s.shares + cost
            s.shares += shares
            s.cost_price = total_cost / s.shares if s.shares > 0 else price
            s.cash -= cost * (1 + 0.0003)
        elif direction == "SELL":
            s.shares = max(0, s.shares - shares)
            s.cash += cost * (1 - 0.0013)
            if s.shares == 0:
                s.cost_price = 0.0

    def _update_psychology(self, feed: MarketFeed):
        """心理状态随市场动态更新"""
        s = self.state
        p = self.personality

        # 浮盈浮亏更新
        if s.cost_price > 0 and s.shares > 0:
            s.unrealized_pnl = (feed.close - s.cost_price) / s.cost_price
            pnl_pct = s.unrealized_pnl
            if pnl_pct > 0.05:
                s.confidence = min(2.0, s.confidence * (1 + p.overconfidence_bias * 0.1))
                s.consecutive_wins += 1
                s.consecutive_losses = 0
            elif pnl_pct < -0.03:
                s.confidence = max(0.3, s.confidence * (1 - p.loss_aversion * 0.05))
                s.consecutive_losses += 1
                s.consecutive_wins = 0

        # 恐惧随跌幅积累
        if feed.change_pct < -3:
            s.fear_level = min(1.0, s.fear_level + 0.2)
        else:
            s.fear_level = max(0.0, s.fear_level - 0.05)

        # 贪婪随连涨积累
        if feed.change_pct > 3:
            s.greed_level = min(1.0, s.greed_level + 0.15)
        else:
            s.greed_level = max(0.0, s.greed_level - 0.08)

    @property
    def feed_history(self) -> List[MarketFeed]:
        return self._feed_history
