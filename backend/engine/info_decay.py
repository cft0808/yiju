"""
信息衰减链：不同Agent类型看到不同质量的市场信息。
这不是随机加噪声——而是模拟真实市场中不同参与者的认知带宽差异。
"""
from dataclasses import dataclass

import numpy as np

from backend.engine.market_feed import MarketFeed


@dataclass(frozen=True)
class DecayProfile:
    """每种Agent的信息感知能力配置"""
    price_noise_std: float    # 价格感知噪声标准差（占价格比例）
    volume_noise_std: float   # 成交量感知噪声
    indicator_delay: int      # 技术指标延迟tick数（散户看到的是过去的MA/RSI）
    large_order_detect: float # 大单识别概率（0~1，主力100%，散户30%）
    sentiment_bias: float     # 情绪感知偏差（>0偏乐观，<0偏悲观）


# 各角色的信息衰减配置
DECAY_PROFILES = {
    "main_force": DecayProfile(
        price_noise_std=0.0005,
        volume_noise_std=0.02,
        indicator_delay=0,
        large_order_detect=0.95,
        sentiment_bias=0.0,
    ),
    "quant": DecayProfile(
        price_noise_std=0.001,
        volume_noise_std=0.05,
        indicator_delay=0,
        large_order_detect=0.80,
        sentiment_bias=0.0,
    ),
    "trend": DecayProfile(
        price_noise_std=0.003,
        volume_noise_std=0.10,
        indicator_delay=1,
        large_order_detect=0.50,
        sentiment_bias=0.05,
    ),
    "retail": DecayProfile(
        price_noise_std=0.008,
        volume_noise_std=0.20,
        indicator_delay=2,
        large_order_detect=0.30,
        sentiment_bias=0.0,
    ),
}


def apply_decay(feed: MarketFeed, agent_type: str,
                feed_history: list, rng: np.random.Generator) -> MarketFeed:
    """
    将完美的 MarketFeed 通过衰减滤镜，生成该Agent感知到的版本。
    """
    profile = DECAY_PROFILES.get(agent_type, DECAY_PROFILES["retail"])

    # 价格感知加噪
    price_noise = 1 + rng.normal(0, profile.price_noise_std)
    perceived_close = feed.close * price_noise
    perceived_high = feed.high * price_noise
    perceived_low = feed.low * price_noise

    # 成交量感知加噪（散户往往低估真实成交量）
    vol_noise = 1 + rng.normal(-profile.volume_noise_std * 0.3,
                                profile.volume_noise_std)
    perceived_volume = max(1, int(feed.volume * vol_noise))

    # 技术指标延迟：散户看到的是N天前的指标
    delay = profile.indicator_delay
    if delay > 0 and len(feed_history) > delay:
        delayed = feed_history[-delay]
        delayed_ma5 = delayed.ma5
        delayed_ma10 = delayed.ma10
        delayed_rsi14 = delayed.rsi14
    else:
        delayed_ma5 = feed.ma5
        delayed_ma10 = feed.ma10
        delayed_rsi14 = feed.rsi14

    # 大单信号识别（概率性感知）
    perceived_large_order = (feed.large_order_signal
                             and rng.random() < profile.large_order_detect)

    # 情绪感知偏差
    biased_sentiment = float(np.clip(
        feed.sentiment_score + profile.sentiment_bias + rng.normal(0, 0.1),
        -1, 1
    ))

    return MarketFeed(
        date=feed.date,
        open=feed.open,
        high=round(perceived_high, 2),
        low=round(perceived_low, 2),
        close=round(perceived_close, 2),
        volume=perceived_volume,
        change_pct=feed.change_pct,
        tick_index=feed.tick_index,
        ma5=delayed_ma5,
        ma10=delayed_ma10,
        ma20=feed.ma20,
        rsi14=delayed_rsi14,
        macd=feed.macd,
        macd_signal=feed.macd_signal,
        bb_upper=feed.bb_upper,
        bb_lower=feed.bb_lower,
        vol_ratio=feed.vol_ratio * vol_noise,
        large_order_signal=perceived_large_order,
        sentiment_score=biased_sentiment,
    )
