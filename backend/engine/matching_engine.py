"""
撮合引擎：非线性冲击模型。

价格合成方程：
close_sim = α × hist_close
          + β × sign(P) × √|P| × σ_daily × hist_close   ← 平方根冲击项
          + λ × (1 / liquidity) × P³ × hist_close        ← 流动性断裂项
          + ε                                              ← 随机扰动
"""
from dataclasses import dataclass
from typing import List, Optional

import numpy as np

from backend.data.calibrator import MarketParams


@dataclass
class Order:
    agent_id: str
    direction: str      # 'BUY' | 'SELL'
    price: float
    volume: int         # 手（100股/手）
    order_type: str = 'LIMIT'


@dataclass
class Trade:
    agent_id: str
    direction: str
    price: float
    volume: int
    tick: int


@dataclass
class TickResult:
    tick: int
    date: str
    hist_close: float     # 历史真实收盘价（保存用于对比）
    open: float
    high: float
    low: float
    close: float          # 合成价格
    volume: int
    trades: List[Trade]
    agent_positions: dict
    agent_cash: dict
    net_pressure: float   # 净买压（记录用于分析）


class MatchingEngine:
    """
    非线性冲击模型撮合引擎。

    特点：
    - 温和买卖压力 → 近似线性，价格反应小（α主导）
    - 强共识 → 平方根项放大，价格快速运动
    - 极端共识 + 低流动性 → 立方项爆发，模拟涨停/跌停前的非线性加速
    - liquidity 随成交量动态变化，缩量时价格更敏感
    """

    def __init__(self, history: List[dict], params: MarketParams):
        self.history = history
        self.params = params
        self.current_tick = 0
        self.agent_positions: dict = {}
        self.agent_cash: dict = {}
        self._initial_cash: dict = {}  # 记录初始资金用于加权
        self._rng = np.random.default_rng(seed=42)
        self._recent_volumes: List[float] = []
        # 追踪上一个模拟收盘价，用于累积偏离模型
        self._prev_close: float = history[0]["close"] if history else 0.0

    def register_agent(self, agent_id: str, initial_cash: float,
                       initial_shares: int = 0):
        self.agent_positions[agent_id] = initial_shares
        self.agent_cash[agent_id] = initial_cash
        self._initial_cash[agent_id] = initial_cash

    def process_tick(self, orders: List[Order]) -> TickResult:
        if self.current_tick >= len(self.history):
            raise StopIteration("Simulation complete")

        hist = self.history[self.current_tick]
        hist_close = hist["close"]

        # 1. 计算资金加权净买压
        # 大资金Agent的买卖对价格冲击远大于散户
        buy_weight = 0.0
        sell_weight = 0.0
        for o in orders:
            # 根据Agent初始资金量计算权重：资金越大冲击越大
            cash_base = self._initial_cash.get(o.agent_id, 100_000)
            # 用对数缩放：1亿资金 → 权重~4.6，10万资金 → 权重~1
            weight = max(1.0, np.log10(cash_base / 100_000 + 1) + 1)
            vol_weighted = o.volume * weight
            if o.direction == "BUY":
                buy_weight += vol_weighted
            else:
                sell_weight += vol_weighted
        total_weight = buy_weight + sell_weight + 1e-6
        P = (buy_weight - sell_weight) / total_weight  # -1 ~ +1

        # 2. 非线性价格合成（累积偏离模型）
        # alpha 随 tick 推进快速衰减：指数曲线，前1/3就放手大部分控制权
        tick_ratio = min(1.0, self.current_tick / max(len(self.history), 1))
        alpha_decay = 0.4 * (1 - np.exp(-3 * tick_ratio))  # 指数衰减，max 0.4
        alpha = max(0.30, self.params.alpha - alpha_decay)
        # beta 同步增强，Agent 冲击力随模拟深入增大
        beta_boost = 1.0 + tick_ratio * 3.0  # 1x → 4x
        beta = self.params.beta * beta_boost
        sigma = self.params.daily_volatility

        # 动态流动性
        total_vol = buy_weight + sell_weight  # 加权总量
        self._recent_volumes.append(total_vol)
        avg_vol = np.mean(self._recent_volumes[-5:]) if self._recent_volumes else total_vol
        base_vol = np.mean(self._recent_volumes) if len(self._recent_volumes) > 5 else avg_vol
        liquidity = max(0.3, avg_vol / (base_vol + 1e-6))

        # 三项冲击（相对于hist_close的百分比偏移）
        sqrt_impact = beta * np.sign(P) * np.sqrt(abs(P)) * sigma * hist_close
        lambda_coeff = beta * 0.5
        cubic_impact = lambda_coeff * (1.0 / liquidity) * (P ** 3) * hist_close
        total_impact = sqrt_impact + cubic_impact
        epsilon = self._rng.normal(0, sigma * hist_close * 0.3)

        # ★ 冲击在开盘/收盘之间随机分配，产生自然的阴阳线交替
        #   open_share 大 → 高开低走(阴线)；open_share 小 → 低开高走(阳线)
        open_share = float(self._rng.uniform(0.2, 0.8))
        close_impact = total_impact * (1 - open_share)
        open_impact = total_impact * open_share

        # 核心公式：blend(历史价格, 前一日模拟价) + 交易冲击 + 噪声
        # alpha 控制向历史真实价的回归强度：
        #   alpha高 → 模拟价紧跟历史走势
        #   alpha低 → 模拟价更多受Agent驱动自由运动
        base_price = alpha * hist_close + (1 - alpha) * self._prev_close
        close_sim = base_price + close_impact + epsilon

        # 3. 涨跌停约束（A股±10%，基于前一日模拟收盘价）
        limit_ref = self._prev_close
        limit = limit_ref * 0.10
        close_sim = float(np.clip(close_sim, limit_ref - limit, limit_ref + limit))

        # 4. 生成OHLV
        open_base = alpha * hist["open"] + (1 - alpha) * self._prev_close
        open_sim = open_base + open_impact + self._rng.normal(0, sigma * hist_close * 0.1)
        # 涨跌停同样约束开盘价
        open_sim = float(np.clip(open_sim, limit_ref - limit, limit_ref + limit))

        hl_ratio = (hist["high"] - hist["low"]) / (hist_close + 1e-6)
        noise = self._rng.uniform(0.85, 1.15)
        high_sim = max(close_sim, open_sim) * (1 + hl_ratio * noise * 0.3)
        low_sim = min(close_sim, open_sim) * (1 - hl_ratio * noise * 0.2)

        # 确保 OHLC 逻辑一致
        high_sim = max(high_sim, open_sim, close_sim)
        low_sim = min(low_sim, open_sim, close_sim)

        # 更新前一日收盘价
        self._prev_close = close_sim

        # 5. 撮合成交
        avg_price = (open_sim + close_sim) / 2
        trades = self._match_orders(orders, avg_price)

        # 6. 更新持仓现金
        for t in trades:
            value = t.price * t.volume * 100
            if t.direction == "BUY":
                self.agent_positions[t.agent_id] = \
                    self.agent_positions.get(t.agent_id, 0) + t.volume * 100
                self.agent_cash[t.agent_id] = \
                    self.agent_cash.get(t.agent_id, 0) - value * 1.0003
            elif t.direction == "SELL":
                self.agent_positions[t.agent_id] = \
                    max(0, self.agent_positions.get(t.agent_id, 0) - t.volume * 100)
                self.agent_cash[t.agent_id] = \
                    self.agent_cash.get(t.agent_id, 0) + value * 0.9987

        result = TickResult(
            tick=self.current_tick,
            date=str(hist["date"]),
            hist_close=hist_close,
            open=round(open_sim, 2),
            high=round(high_sim, 2),
            low=round(low_sim, 2),
            close=round(close_sim, 2),
            volume=int(hist["volume"] * self._rng.uniform(0.88, 1.12)),
            trades=trades,
            agent_positions=dict(self.agent_positions),
            agent_cash=dict(self.agent_cash),
            net_pressure=P,
        )
        self.current_tick += 1
        return result

    def _match_orders(self, orders: List[Order],
                      avg_price: float) -> List[Trade]:
        trades = []
        for o in orders:
            if o.order_type == "MARKET":
                exec_price = avg_price
            elif o.direction == "BUY" and o.price >= avg_price:
                exec_price = min(o.price, avg_price * 1.002)
            elif o.direction == "SELL" and o.price <= avg_price:
                exec_price = max(o.price, avg_price * 0.998)
            else:
                continue  # 未成交
            trades.append(Trade(o.agent_id, o.direction,
                                exec_price, o.volume, self.current_tick))
        return trades

    @property
    def current_hist_bar(self) -> Optional[dict]:
        if self.current_tick < len(self.history):
            return self.history[self.current_tick]
        return None
