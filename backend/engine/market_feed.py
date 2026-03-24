"""
信息隔离层 — 整个系统最重要的设计约束。
Agent唯一允许观察的信息源，frozen=True确保不可篡改。
"""
from dataclasses import dataclass
from typing import List, Optional

import numpy as np


@dataclass(frozen=True)
class MarketFeed:
    """
    Agent唯一允许观察的信息源。
    frozen=True 确保不可篡改，Agent无法注入假信息。

    设计原则：只暴露真实市场中任何人都能看到的公开信息。
    任何Agent的持仓、意图、内部状态永远不出现在这里。
    """
    # ── 公开行情（所有人都能看到）──────────────────────────
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: int           # 只有总成交量，不知道是谁买卖的
    change_pct: float     # 今日涨跌幅
    tick_index: int       # 第几个模拟日

    # ── 技术指标（从历史K线计算，公开可复现）──────────────
    ma5: Optional[float]
    ma10: Optional[float]
    ma20: Optional[float]
    rsi14: Optional[float]
    macd: Optional[float]
    macd_signal: Optional[float]
    bb_upper: Optional[float]
    bb_lower: Optional[float]
    vol_ratio: float      # 成交量/20日均量

    # ── 推断信号（可以从公开数据推断，但有噪声）──────────
    large_order_signal: bool   # 大单异动（成交量突放+价格异动），暗示主力但不精确
    sentiment_score: float     # -1~1，从价量关系推断的情绪，不是任何Agent的真实意图

    # ── 绝对禁止的字段（永远不在这里）──────────────────────
    # ❌ 没有 main_force.shares
    # ❌ 没有 retail.panic_level
    # ❌ 没有任何Agent的持仓、意图、内部心理状态


def build_feed(hist_bar: dict, tick_index: int,
               recent_bars: List[dict]) -> MarketFeed:
    """
    从历史K线和撮合结果构建 MarketFeed。
    recent_bars 只用于计算技术指标，不含任何Agent信息。
    """
    closes = [b["close"] for b in recent_bars]
    volumes = [b["volume"] for b in recent_bars]

    # 技术指标（纯价格计算）
    ma5 = float(np.mean(closes[-5:])) if len(closes) >= 5 else None
    ma10 = float(np.mean(closes[-10:])) if len(closes) >= 10 else None
    ma20 = float(np.mean(closes[-20:])) if len(closes) >= 20 else None

    rsi14 = _calc_rsi(closes) if len(closes) >= 15 else None
    macd_val, macd_sig = _calc_macd(closes) if len(closes) >= 26 else (None, None)
    bb_u, bb_l = _calc_bb(closes) if len(closes) >= 20 else (None, None)

    vol_ma20 = float(np.mean(volumes[-20:])) if len(volumes) >= 20 else float(np.mean(volumes))
    vol_ratio = hist_bar["volume"] / (vol_ma20 + 1e-6)

    # 大单信号：量比>2且涨跌幅绝对值>2%（公开可观测的推断，有误差）
    price_move = abs(hist_bar["close"] - hist_bar["open"]) / (hist_bar["open"] + 1e-6)
    large_order = vol_ratio > 2.0 and price_move > 0.02

    # 情绪分数：价格相对布林带位置
    if bb_u and bb_l and bb_u != bb_l:
        sentiment = (hist_bar["close"] - (bb_u + bb_l) / 2) / ((bb_u - bb_l) / 2)
        sentiment = float(np.clip(sentiment, -1, 1))
    else:
        sentiment = 0.0

    return MarketFeed(
        date=str(hist_bar["date"]),
        open=hist_bar["open"], high=hist_bar["high"],
        low=hist_bar["low"], close=hist_bar["close"],
        volume=int(hist_bar["volume"]),
        change_pct=hist_bar.get("change_pct", 0.0),
        tick_index=tick_index,
        ma5=ma5, ma10=ma10, ma20=ma20,
        rsi14=rsi14, macd=macd_val, macd_signal=macd_sig,
        bb_upper=bb_u, bb_lower=bb_l,
        vol_ratio=vol_ratio,
        large_order_signal=large_order,
        sentiment_score=sentiment,
    )


def _calc_rsi(closes: list, period: int = 14) -> float:
    delta = np.diff(closes)
    gain = np.where(delta > 0, delta, 0)
    loss = np.where(delta < 0, -delta, 0)
    avg_gain = float(np.mean(gain[-period:]))
    avg_loss = float(np.mean(loss[-period:]))
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return float(100 - 100 / (1 + rs))


def _calc_macd(closes: list, fast: int = 12, slow: int = 26) -> tuple:
    def ema(arr, n):
        k = 2 / (n + 1)
        result = arr[0]
        for v in arr[1:]:
            result = v * k + result * (1 - k)
        return result

    ema12 = ema(closes[-fast:], fast)
    ema26 = ema(closes[-slow:], slow)
    macd = ema12 - ema26
    return float(macd), float(macd * 0.9)


def _calc_bb(closes: list, period: int = 20, std_mult: int = 2) -> tuple:
    arr = np.array(closes[-period:])
    ma = arr.mean()
    std = arr.std()
    return float(ma + std_mult * std), float(ma - std_mult * std)
