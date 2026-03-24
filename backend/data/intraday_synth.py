"""
从日线 OHLCV 合成分钟级 K 线。
A股交易时段 240 分钟/日: 09:30-11:30 (120min) + 13:00-15:00 (120min)。
使用布朗桥保证路径 Open→Close 且触及 High/Low，
成交量按典型 U 形分布。
"""
import numpy as np
from typing import List

MINUTES_PER_DAY = 240


def _time_labels() -> List[str]:
    """生成240个时间标签"""
    labels: List[str] = []
    for i in range(120):  # 上午 09:30-11:30
        h, m = divmod(9 * 60 + 30 + i, 60)
        labels.append(f"{h:02d}:{m:02d}")
    for i in range(120):  # 下午 13:00-15:00
        h, m = divmod(13 * 60 + i, 60)
        labels.append(f"{h:02d}:{m:02d}")
    return labels


TIME_LABELS = _time_labels()


def _volume_profile(n: int = MINUTES_PER_DAY) -> np.ndarray:
    """A股典型 U 形成交量分布: 早盘放量→午间缩量→尾盘放量"""
    t = np.linspace(0, 1, n)
    profile = (
        np.exp(-40 * t ** 2) * 2.0          # 开盘 15 min 冲量
        + np.exp(-40 * (t - 0.48) ** 2) * 0.6  # 午前小高峰
        + np.exp(-40 * (t - 1.0) ** 2) * 1.5   # 尾盘放量
        + 0.25                                   # 基础水位
    )
    return profile / profile.sum()


def synthesize_minutes(daily_bar: dict, seed: int = 42) -> List[dict]:
    """
    给定一根日线 OHLCV，合成 240 根分钟 K 线。

    算法：布朗桥 (Brownian Bridge) 从 Open→Close，
    再缩放路径至 [Low, High] 区间，保证 OHLC 一致性。
    """
    rng = np.random.default_rng(seed)

    O = float(daily_bar["open"])
    H = float(daily_bar["high"])
    L = float(daily_bar["low"])
    C = float(daily_bar["close"])
    V = max(int(daily_bar.get("volume", 1_000_000)), 10_000)
    date = str(daily_bar["date"])[:10]

    n = MINUTES_PER_DAY
    daily_range = max(H - L, 0.01)
    sigma = daily_range / (4.0 * np.sqrt(n))

    # 布朗桥: increments → cumsum → 修正端点
    increments = rng.normal(0, sigma, n)
    raw_path = np.cumsum(increments)
    t = np.arange(n, dtype=float)
    bridge = raw_path - (t / max(n - 1, 1)) * raw_path[-1]
    drift = O + (C - O) * (t / max(n - 1, 1))
    price_path = drift + bridge

    # 缩放到 [L, H]
    pmin, pmax = price_path.min(), price_path.max()
    if pmax > pmin:
        price_path = L + (price_path - pmin) / (pmax - pmin) * (H - L)
    else:
        price_path[:] = (H + L) / 2.0
    price_path[0] = O
    price_path[-1] = C

    # 成交量 U 形分布
    vol_profile = _volume_profile(n)
    minute_vol = np.maximum((vol_profile * V).astype(int), 100)
    ratio = V / max(minute_vol.sum(), 1)
    minute_vol = np.maximum((minute_vol * ratio).astype(int), 100)

    bars: List[dict] = []
    for i in range(n):
        m_open = price_path[i]
        m_close = price_path[min(i + 1, n - 1)] if i < n - 1 else C

        noise = abs(rng.normal(0, sigma * 0.3))
        m_high = min(max(m_open, m_close) + noise, H)
        m_low = max(min(m_open, m_close) - noise, L)
        m_high = max(m_high, m_open, m_close)
        m_low = min(m_low, m_open, m_close)

        # change_pct: 相对当日开盘价的累计涨跌幅（非分钟to分钟）
        cum_change = (m_close - O) / (O + 1e-9) * 100

        bars.append({
            "date": f"{date} {TIME_LABELS[i]}",
            "time": TIME_LABELS[i],
            "open": round(float(m_open), 2),
            "high": round(float(m_high), 2),
            "low": round(float(m_low), 2),
            "close": round(float(m_close), 2),
            "volume": int(minute_vol[i]),
            "change_pct": round(float(cum_change), 2),
            "day_date": date,
            "day_open": O,
        })

    return bars
