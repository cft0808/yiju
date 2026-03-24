"""
统一本地缓存层 — 缓存股票数据、校准参数、Agent性格参数。
避免每次创建会话都重复拉取网络数据和调用LLM。

缓存目录: 项目根目录/.cache/
文件格式:
  - stock_data/{symbol}.parquet   股票日K线数据（每日刷新）
  - stock_info/{symbol}.json      股票基本信息（每日刷新）
  - calibrator/{symbol}.json      校准参数（跟随数据更新）
  - personality/{symbol}.json     Agent性格（24小时有效）
"""
import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Optional

import pandas as pd

CACHE_DIR = Path(__file__).parent.parent.parent / ".cache"

# 各类缓存的有效期（秒）
TTL_STOCK_DATA = 6 * 3600      # 股票K线: 6小时（盘中可能有更新）
TTL_STOCK_INFO = 24 * 3600     # 股票信息: 24小时
TTL_CALIBRATOR = 6 * 3600      # 校准参数: 跟随K线
TTL_PERSONALITY = 24 * 3600    # 性格参数: 24小时


def _ensure_dir(subdir: str) -> Path:
    p = CACHE_DIR / subdir
    p.mkdir(parents=True, exist_ok=True)
    return p


def _is_valid(path: Path, ttl: float) -> bool:
    """缓存文件是否在有效期内"""
    if not path.exists():
        return False
    age = time.time() - path.stat().st_mtime
    return age < ttl


# ── 股票K线缓存 ──

def get_stock_data(symbol: str) -> Optional[pd.DataFrame]:
    path = _ensure_dir("stock_data") / f"{symbol}.parquet"
    if not _is_valid(path, TTL_STOCK_DATA):
        return None
    try:
        return pd.read_parquet(path)
    except Exception:
        return None


def set_stock_data(symbol: str, df: pd.DataFrame):
    path = _ensure_dir("stock_data") / f"{symbol}.parquet"
    df.to_parquet(path, index=False)


# ── 股票信息缓存 ──

def get_stock_info(symbol: str) -> Optional[dict]:
    path = _ensure_dir("stock_info") / f"{symbol}.json"
    if not _is_valid(path, TTL_STOCK_INFO):
        return None
    try:
        return json.loads(path.read_text("utf-8"))
    except Exception:
        return None


def set_stock_info(symbol: str, info: dict):
    path = _ensure_dir("stock_info") / f"{symbol}.json"
    path.write_text(json.dumps(info, ensure_ascii=False), "utf-8")


# ── 校准参数缓存 ──

def get_calibrator(symbol: str) -> Optional[dict]:
    path = _ensure_dir("calibrator") / f"{symbol}.json"
    if not _is_valid(path, TTL_CALIBRATOR):
        return None
    try:
        return json.loads(path.read_text("utf-8"))
    except Exception:
        return None


def set_calibrator(symbol: str, params):
    """params: MarketParams dataclass"""
    path = _ensure_dir("calibrator") / f"{symbol}.json"
    path.write_text(json.dumps(asdict(params), ensure_ascii=False), "utf-8")


# ── Agent性格缓存 ──

def get_personality(symbol: str) -> Optional[dict]:
    """返回 {agent_type: {field: value}} 字典，或 None"""
    path = _ensure_dir("personality") / f"{symbol}.json"
    if not _is_valid(path, TTL_PERSONALITY):
        return None
    try:
        return json.loads(path.read_text("utf-8"))
    except Exception:
        return None


def set_personality(symbol: str, personalities: dict):
    """personalities: {agent_type: AgentPersonality}"""
    path = _ensure_dir("personality") / f"{symbol}.json"
    data = {}
    for k, v in personalities.items():
        data[k] = asdict(v) if hasattr(v, '__dataclass_fields__') else v
    path.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
