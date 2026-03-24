"""
数据拉取层：获取 A 股历史数据。
优先使用搜狐财经API（轻量、无依赖问题），失败则回退到AKShare。
"""
import json
import os
import re
import ssl
import socket
from datetime import datetime, timedelta
from typing import Optional
from urllib.parse import urlencode

import pandas as pd

# 绕过macOS系统代理
os.environ.pop("http_proxy", None)
os.environ.pop("https_proxy", None)
os.environ.pop("HTTP_PROXY", None)
os.environ.pop("HTTPS_PROXY", None)
os.environ["no_proxy"] = "*"
os.environ["NO_PROXY"] = "*"

import urllib.request
urllib.request.getproxies = lambda: {}


def _raw_https_get(host: str, path: str, timeout: float = 15) -> bytes:
    """使用原始socket发起HTTPS GET请求，完全绕过代理。"""
    ctx = ssl.create_default_context()
    with socket.create_connection((host, 443), timeout=timeout) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as ssock:
            req = f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: Mozilla/5.0\r\nConnection: close\r\n\r\n"
            ssock.sendall(req.encode())
            data = b""
            while True:
                chunk = ssock.recv(8192)
                if not chunk:
                    break
                data += chunk
    # 分离header和body
    parts = data.split(b"\r\n\r\n", 1)
    if len(parts) < 2:
        return b""
    return parts[1]


def _fetch_from_sohu(symbol: str, days: int = 365) -> Optional[pd.DataFrame]:
    """通过搜狐财经API获取历史K线。"""
    try:
        end_date = datetime.now().strftime("%Y%m%d")
        start_date = (datetime.now() - timedelta(days=days + 30)).strftime("%Y%m%d")

        code = f"cn_{symbol}"
        path = f"/hisHq?code={code}&start={start_date}&end={end_date}&stat=1&order=A&period=d&callback=cb&rt=jsonp"

        body = _raw_https_get("q.stock.sohu.com", path)
        text = body.decode("utf-8", errors="ignore")

        # 提取JSONP: cb([...])
        match = re.search(r"cb\((\[.*\])\)", text, re.DOTALL)
        if not match:
            return None

        arr = json.loads(match.group(1))
        if not arr or arr[0].get("status") != 0:
            return None

        hq = arr[0]["hq"]
        rows = []
        for item in hq:
            # [日期, 开盘, 收盘, 涨跌, 涨跌幅, 最低, 最高, 成交量(手), 成交额(万), 换手率]
            rows.append({
                "date": pd.to_datetime(item[0]),
                "open": float(item[1]),
                "close": float(item[2]),
                "low": float(item[5]),
                "high": float(item[6]),
                "volume": int(item[7]) * 100,  # 手→股
                "change_pct": float(item[4].rstrip("%")),
            })

        df = pd.DataFrame(rows)
        df = df.sort_values("date").reset_index(drop=True)

        if len(df) > days:
            df = df.tail(days).reset_index(drop=True)

        return df
    except Exception as e:
        print(f"sohu fetch failed: {e}")
        return None


def _fetch_from_akshare(symbol: str, days: int = 365) -> Optional[pd.DataFrame]:
    """通过AKShare获取历史K线（fallback）。"""
    try:
        import akshare as ak
        df = ak.stock_zh_a_hist(
            symbol=symbol, period="daily", adjust="qfq",
        )
        df = df.rename(columns={
            "日期": "date", "开盘": "open", "最高": "high",
            "最低": "low", "收盘": "close",
            "成交量": "volume", "涨跌幅": "change_pct",
        })
        df["date"] = pd.to_datetime(df["date"])
        df = df.sort_values("date").reset_index(drop=True)
        keep_cols = ["date", "open", "high", "low", "close", "volume", "change_pct"]
        df = df[[c for c in keep_cols if c in df.columns]]
        if len(df) > days:
            df = df.tail(days).reset_index(drop=True)
        return df
    except Exception as e:
        print(f"akshare fetch failed: {e}")
        return None


def fetch_stock_history(symbol: str, days: int = 365) -> pd.DataFrame:
    """拉取指定股票的日K线历史数据。优先搜狐，失败回退AKShare。"""
    df = _fetch_from_sohu(symbol, days)
    if df is not None and len(df) > 0:
        print(f"[fetcher] sohu OK, {len(df)} bars for {symbol}")
        return df

    df = _fetch_from_akshare(symbol, days)
    if df is not None and len(df) > 0:
        print(f"[fetcher] akshare OK, {len(df)} bars for {symbol}")
        return df

    raise RuntimeError(f"无法获取 {symbol} 的历史数据，请检查网络连接。")


def _fetch_info_from_sohu(symbol: str) -> Optional[dict]:
    """通过搜狐获取股票名称。"""
    try:
        code = f"cn_{symbol}"
        path = f"/hisHq?code={code}&start=20250101&end=20250301&stat=1&order=D&period=d&callback=cb&rt=jsonp"
        body = _raw_https_get("q.stock.sohu.com", path)
        text = body.decode("utf-8", errors="ignore")
        # 搜狐的这个接口不直接返回名称，用代码映射常见股票
        # 但更简单的方法是先成功获取数据就行，名称用代码代替
        return {
            "symbol": symbol,
            "name": symbol,  # 搜狐API不返回名称，后面会尝试akshare
            "float_shares": 5_000_000_000,
        }
    except Exception:
        return None


def fetch_stock_info(symbol: str) -> dict:
    """拉取股票基本信息（名称、流通股本等）。"""
    try:
        import akshare as ak
        info_df = ak.stock_individual_info_em(symbol=symbol)
        info_dict = {}
        for _, row in info_df.iterrows():
            info_dict[row.iloc[0]] = row.iloc[1]

        name = info_dict.get("股票简称", symbol)
        float_shares_raw = info_dict.get("流通股", "5000000000")
        try:
            float_shares = int(float(str(float_shares_raw).replace(",", "")))
        except (ValueError, TypeError):
            float_shares = 5_000_000_000

        return {
            "symbol": symbol,
            "name": name,
            "float_shares": float_shares,
        }
    except Exception as e:
        print(f"fetch_stock_info (akshare) failed: {e}")
        # 使用常见股票名称映射
        name_map = {
            "000001": "平安银行", "600519": "贵州茅台", "300059": "东方财富",
            "601318": "中国平安", "600036": "招商银行", "000858": "五粮液",
            "002594": "比亚迪", "601012": "隆基绿能", "300750": "宁德时代",
            "000725": "京东方A", "600900": "长江电力", "601398": "工商银行",
        }
        return {
            "symbol": symbol,
            "name": name_map.get(symbol, symbol),
            "float_shares": 5_000_000_000,
        }


# 常见A股列表（离线缓存，覆盖主要标的）
_BUILTIN_STOCKS = [
    {"symbol": "000001", "name": "平安银行"}, {"symbol": "000002", "name": "万科A"},
    {"symbol": "000063", "name": "中兴通讯"}, {"symbol": "000333", "name": "美的集团"},
    {"symbol": "000538", "name": "云南白药"}, {"symbol": "000568", "name": "泸州老窖"},
    {"symbol": "000651", "name": "格力电器"}, {"symbol": "000725", "name": "京东方A"},
    {"symbol": "000858", "name": "五粮液"}, {"symbol": "002049", "name": "紫光国微"},
    {"symbol": "002230", "name": "科大讯飞"}, {"symbol": "002415", "name": "海康威视"},
    {"symbol": "002594", "name": "比亚迪"}, {"symbol": "300059", "name": "东方财富"},
    {"symbol": "300122", "name": "智飞生物"}, {"symbol": "300274", "name": "阳光电源"},
    {"symbol": "300750", "name": "宁德时代"}, {"symbol": "300760", "name": "迈瑞医疗"},
    {"symbol": "600009", "name": "上海机场"}, {"symbol": "600016", "name": "民生银行"},
    {"symbol": "600028", "name": "中国石化"}, {"symbol": "600030", "name": "中信证券"},
    {"symbol": "600036", "name": "招商银行"}, {"symbol": "600050", "name": "中国联通"},
    {"symbol": "600104", "name": "上汽集团"}, {"symbol": "600276", "name": "恒瑞医药"},
    {"symbol": "600309", "name": "万华化学"}, {"symbol": "600519", "name": "贵州茅台"},
    {"symbol": "600585", "name": "海螺水泥"}, {"symbol": "600690", "name": "海尔智家"},
    {"symbol": "600887", "name": "伊利股份"}, {"symbol": "600900", "name": "长江电力"},
    {"symbol": "601012", "name": "隆基绿能"}, {"symbol": "601088", "name": "中国神华"},
    {"symbol": "601166", "name": "兴业银行"}, {"symbol": "601318", "name": "中国平安"},
    {"symbol": "601398", "name": "工商银行"}, {"symbol": "601899", "name": "紫金矿业"},
    {"symbol": "603259", "name": "药明康德"}, {"symbol": "603288", "name": "海天味业"},
    {"symbol": "688981", "name": "中芯国际"},
]

_stock_list_cache = None


def search_stocks(query: str, limit: int = 10) -> list[dict]:
    """搜索A股股票，支持代码前缀和名称模糊匹配。"""
    global _stock_list_cache

    # 先尝试从akshare加载完整列表
    if _stock_list_cache is None:
        try:
            import akshare as ak
            df = ak.stock_zh_a_spot_em()
            _stock_list_cache = df[["代码", "名称"]].rename(
                columns={"代码": "symbol", "名称": "name"}
            ).to_dict("records")
        except Exception as e:
            print(f"search_stocks akshare failed: {e}, using builtin list")
            _stock_list_cache = _BUILTIN_STOCKS

    q = query.strip().lower()
    if not q:
        return []

    results = []
    for s in _stock_list_cache:
        if q in s["symbol"] or q in s["name"].lower():
            results.append(s)
            if len(results) >= limit:
                break
    return results
