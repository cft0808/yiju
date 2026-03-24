"""
参数拟合：从历史数据中提取市场特征参数。
计算 Hurst 指数、日波动率、主力异动比率等，用于驱动撮合引擎和Agent行为。
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class MarketParams:
    """撮合引擎和Agent行为的校准参数"""
    alpha: float              # 历史锚定系数 0.65~0.85
    beta: float               # 买压弹性系数 0.01~0.05
    daily_volatility: float   # 日波动率
    trend_strength: float     # Hurst指数（>0.5趋势，<0.5均值回复）
    main_force_ratio: float   # 历史中出现主力异动的交易日占比
    retail_momentum_lag: int   # 散户追涨滞后天数（从历史量价关系估算）
    panic_sell_threshold: float  # 散户恐慌抛售触发跌幅


def calibrate(df: pd.DataFrame) -> MarketParams:
    """
    从历史K线 DataFrame 拟合市场参数。
    """
    closes = df["close"].values.astype(float)
    volumes = df["volume"].values.astype(float)
    returns = np.diff(closes) / closes[:-1]

    # 1. 日波动率
    daily_vol = float(np.std(returns))

    # 2. Hurst 指数（R/S分析法）
    hurst = _calc_hurst(closes)

    # 3. alpha: 趋势越强，历史锚定越高；波动越大，锚定越低
    alpha = float(np.clip(0.75 + (hurst - 0.5) * 0.2 - daily_vol * 2, 0.55, 0.90))

    # 4. beta: 买压弹性，波动率越大beta越大
    beta = float(np.clip(0.02 + daily_vol * 0.5, 0.01, 0.05))

    # 5. 主力异动比率：成交量突放（>2倍均量）且价格波动>2%的天数占比
    vol_ma20 = pd.Series(volumes).rolling(20).mean().values
    change_pcts = df["change_pct"].values if "change_pct" in df.columns else np.abs(returns) * 100
    main_force_days = 0
    for i in range(20, len(volumes)):
        if vol_ma20[i] > 0:
            vol_ratio = volumes[i] / vol_ma20[i]
            price_move = abs(change_pcts[i]) if i < len(change_pcts) else 0
            if vol_ratio > 2.0 and price_move > 2.0:
                main_force_days += 1
    main_force_ratio = main_force_days / max(1, len(volumes) - 20)

    # 6. 散户追涨滞后：通过量价相关性估算
    retail_lag = _estimate_retail_lag(closes, volumes)

    # 7. 恐慌阈值：历史最大连跌后的平均跌幅
    panic_threshold = _estimate_panic_threshold(returns)

    return MarketParams(
        alpha=alpha,
        beta=beta,
        daily_volatility=daily_vol,
        trend_strength=hurst,
        main_force_ratio=main_force_ratio,
        retail_momentum_lag=retail_lag,
        panic_sell_threshold=panic_threshold,
    )


def _calc_hurst(prices: np.ndarray, max_lag: int = 20) -> float:
    """R/S分析法计算Hurst指数"""
    returns = np.diff(np.log(prices + 1e-10))
    if len(returns) < max_lag * 2:
        return 0.5

    lags = range(2, max_lag + 1)
    rs_values = []

    for lag in lags:
        rs_list = []
        for start in range(0, len(returns) - lag, lag):
            chunk = returns[start:start + lag]
            if len(chunk) < lag:
                continue
            mean_r = chunk.mean()
            cumdev = np.cumsum(chunk - mean_r)
            r = cumdev.max() - cumdev.min()
            s = chunk.std()
            if s > 1e-10:
                rs_list.append(r / s)
        if rs_list:
            rs_values.append(np.mean(rs_list))

    if len(rs_values) < 3:
        return 0.5

    log_lags = np.log(list(lags[:len(rs_values)]))
    log_rs = np.log(rs_values)

    # 线性回归斜率即Hurst指数
    coeffs = np.polyfit(log_lags, log_rs, 1)
    hurst = float(np.clip(coeffs[0], 0.2, 0.9))
    return hurst


def _estimate_retail_lag(closes: np.ndarray, volumes: np.ndarray) -> int:
    """
    估算散户追涨滞后天数。
    方法：计算价格上涨后成交量放大的滞后相关性。
    """
    if len(closes) < 30:
        return 2

    returns = np.diff(closes) / closes[:-1]
    vol_changes = np.diff(volumes) / (volumes[:-1] + 1e-6)

    # 只看上涨日
    up_mask = returns > 0.01
    best_lag = 2
    best_corr = 0

    for lag in range(1, 5):
        if lag >= len(returns):
            break
        shifted_vol = vol_changes[lag:]
        price_seg = returns[:len(shifted_vol)]
        mask = up_mask[:len(shifted_vol)]
        if mask.sum() < 5:
            continue
        corr = np.corrcoef(price_seg[mask], shifted_vol[mask])[0, 1]
        if not np.isnan(corr) and corr > best_corr:
            best_corr = corr
            best_lag = lag

    return best_lag


def _estimate_panic_threshold(returns: np.ndarray) -> float:
    """估算散户恐慌抛售阈值（负数）"""
    if len(returns) < 30:
        return -0.05

    # 取历史日跌幅的5%分位数
    threshold = float(np.percentile(returns, 5))
    return float(np.clip(threshold, -0.10, -0.03))
