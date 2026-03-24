"""
FastAPI 入口 — A股博弈沙盒 API
"""
import json
import os
import time
import traceback
from pathlib import Path

import numpy as np
from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, Dict

from backend.engine.session import SimSession
from backend.data.fetcher import search_stocks

# ── 加载 .env ──
_env_path = Path(__file__).parent.parent / ".env"
if _env_path.exists():
    for line in _env_path.read_text("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

ENV_API_KEY = os.environ.get("LLM_API_KEY", "")
ENV_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.lingyaai.cn")
ENV_MODEL = os.environ.get("LLM_MODEL", "deepseek-v3")

app = FastAPI(title="A股博弈沙盒 v2")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

SAVES_DIR = Path(__file__).parent.parent / "saves"
SAVES_DIR.mkdir(exist_ok=True)

sessions: dict[str, SimSession] = {}


class AgentConfig(BaseModel):
    """可配置的Agent参数"""
    mf_aggression: float = 0.5
    mf_dump_target: float = 0.30
    quant_sensitivity: float = 0.5
    quant_risk_tolerance: float = 0.5
    quant_count: int = 2
    retail_panic_threshold: float = -0.05
    retail_momentum_lag: int = 2
    retail_greed_factor: float = 1.0
    retail_count: int = 10
    trend_count: int = 2


class Config(BaseModel):
    symbol: str
    sim_days: int = 30
    player_cash: float = 100_000
    api_key: str = ""
    base_url: str = ""
    model: str = ""
    agent_config: Optional[AgentConfig] = None
    mode: str = "daily"         # "daily" | "intraday"
    intraday_days: int = 1      # 日内模式模拟天数(1-5)


class PlayerOrder(BaseModel):
    direction: Optional[str] = None  # BUY / SELL / None
    price: Optional[float] = None
    volume: int = 1
    order_type: str = "MARKET"


@app.post("/session/create")
async def create(cfg: Config):
    # 使用 .env 默认值作为后备
    d = cfg.model_dump()
    if not d.get("api_key"):
        d["api_key"] = ENV_API_KEY
    if not d.get("base_url"):
        d["base_url"] = ENV_BASE_URL
    if not d.get("model"):
        d["model"] = ENV_MODEL
    s = SimSession(d)
    info = await s.prepare()
    sid = f"{cfg.symbol}_{id(s)}"
    sessions[sid] = s
    return {"session_id": sid, **info}


@app.post("/session/create_stream")
async def create_stream(cfg: Config):
    """SSE 流式创建会话，实时推送进度"""
    import asyncio as _asyncio

    d = cfg.model_dump()
    if not d.get("api_key"):
        d["api_key"] = ENV_API_KEY
    if not d.get("base_url"):
        d["base_url"] = ENV_BASE_URL
    if not d.get("model"):
        d["model"] = ENV_MODEL

    progress_queue: _asyncio.Queue = _asyncio.Queue()

    async def on_progress(step: int, total: int, msg: str):
        await progress_queue.put({"type": "progress", "step": step, "total": total, "message": msg})

    async def event_generator():
        s = SimSession(d)
        # 启动 prepare 任务
        task = _asyncio.create_task(s.prepare(on_progress=on_progress))
        # 持续推送进度
        while not task.done():
            try:
                evt = await _asyncio.wait_for(progress_queue.get(), timeout=0.5)
                yield f"data: {json.dumps(evt, ensure_ascii=False)}\n\n"
            except _asyncio.TimeoutError:
                continue
        # drain remaining
        while not progress_queue.empty():
            evt = await progress_queue.get()
            yield f"data: {json.dumps(evt, ensure_ascii=False)}\n\n"
        try:
            info = task.result()
            sid = f"{cfg.symbol}_{id(s)}"
            sessions[sid] = s
            final = {"type": "done", "session_id": sid, **info}
            yield f"data: {json.dumps(_numpy_safe(final), ensure_ascii=False, default=str)}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

@app.post("/session/{sid}/step")
async def step(sid: str, order: PlayerOrder = PlayerOrder()):
    s = sessions.get(sid)
    if not s:
        return {"error": "session not found"}
    return await s.step(order.model_dump())


@app.post("/session/{sid}/step_multi")
async def step_multi(sid: str, body: dict = {}):
    s = sessions.get(sid)
    if not s:
        return {"error": "session not found"}
    n = min(int(body.get("n", 5)), 10)  # 最多10天
    return await s.step_multi(n)


@app.get("/session/{sid}/step_multi_stream")
async def step_multi_stream(sid: str, n: int = 5):
    """SSE流式返回每tick结果，前端实时展示进度"""
    s = sessions.get(sid)
    if not s:
        return JSONResponse({"error": "session not found"}, status_code=404)
    n = min(n, 10)

    async def event_generator():
        for i in range(n):
            try:
                r = await s.step(None)
                payload = json.dumps(_numpy_safe(r), ensure_ascii=False, default=str)
                yield f"data: {payload}\n\n"
                if r.get("done"):
                    break
            except Exception as e:
                yield f"data: {json.dumps({'error': str(e)})}\n\n"
                break
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _numpy_safe(obj):
    """递归将 numpy 类型转为原生 Python 类型"""
    if isinstance(obj, dict):
        return {k: _numpy_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_numpy_safe(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    return obj


@app.get("/session/{sid}/reveal")
async def reveal(sid: str):
    s = sessions.get(sid)
    if not s:
        return {"error": "session not found"}
    try:
        data = s.get_reveal_data()
        return JSONResponse(content=_numpy_safe(data))
    except Exception as e:
        traceback.print_exc()
        return {"error": f"reveal failed: {type(e).__name__}: {e}"}


@app.get("/stocks/search")
async def stock_search(q: str = ""):
    return search_stocks(q)


@app.get("/session/{sid}/stats")
async def stats(sid: str):
    s = sessions.get(sid)
    if not s:
        return {"error": "session not found"}
    return s.get_player_stats()


# ── LLM 提供商预设 ──
LLM_PROVIDERS = {
    "lingyaai": {
        "name": "灵芽AI",
        "base_url": "https://api.lingyaai.cn",
        "models": ["deepseek-v3", "qwen3-8b", "gpt-4o-mini", "gemini-2.5-flash", "doubao-seed-1.6-flash"],
    },
    "deepseek": {
        "name": "DeepSeek官方",
        "base_url": "https://api.deepseek.com",
        "models": ["deepseek-chat", "deepseek-reasoner"],
    },
    "openai": {
        "name": "OpenAI",
        "base_url": "https://api.openai.com",
        "models": ["gpt-4o", "gpt-4o-mini", "gpt-4.1-mini", "gpt-4.1-nano"],
    },
    "siliconflow": {
        "name": "SiliconFlow",
        "base_url": "https://api.siliconflow.cn",
        "models": ["deepseek-ai/DeepSeek-V3", "deepseek-ai/DeepSeek-V3.2", "Qwen/Qwen3-8B", "Qwen/Qwen2.5-72B-Instruct"],
    },
    "custom": {
        "name": "自定义",
        "base_url": "",
        "models": [],
    },
}


@app.get("/providers")
async def get_providers():
    return LLM_PROVIDERS


@app.get("/defaults")
async def get_defaults():
    """返回 .env 中的默认配置（隐藏完整 API Key）"""
    masked = ""
    if ENV_API_KEY:
        masked = ENV_API_KEY[:6] + "***" + ENV_API_KEY[-4:] if len(ENV_API_KEY) > 10 else "***"
    return {
        "has_key": bool(ENV_API_KEY),
        "masked_key": masked,
        "base_url": ENV_BASE_URL,
        "model": ENV_MODEL,
    }


# ── 存档系统 ──
@app.post("/session/{sid}/save")
async def save_session(sid: str):
    s = sessions.get(sid)
    if not s:
        return {"error": "session not found"}
    save_data = s.serialize()
    save_id = f"{s.symbol}_{int(time.time())}"
    save_path = SAVES_DIR / f"{save_id}.json"
    save_path.write_text(json.dumps(save_data, ensure_ascii=False, default=str), encoding="utf-8")
    return {"save_id": save_id, "message": "保存成功"}


@app.get("/saves")
async def list_saves():
    saves = []
    for f in sorted(SAVES_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            saves.append({
                "save_id": f.stem,
                "symbol": data.get("symbol", "?"),
                "stock_name": data.get("stock_name", "?"),
                "tick": data.get("current_tick", 0),
                "sim_days": data.get("sim_days", 0),
                "player_return": data.get("player_return_pct", 0),
                "saved_at": f.stat().st_mtime,
            })
        except Exception:
            continue
    return saves


@app.post("/saves/{save_id}/load")
async def load_save(save_id: str):
    save_path = SAVES_DIR / f"{save_id}.json"
    if not save_path.exists():
        return {"error": "save not found"}
    data = json.loads(save_path.read_text(encoding="utf-8"))
    s = SimSession.deserialize(data)
    sid = f"{s.symbol}_{id(s)}"
    sessions[sid] = s
    return {"session_id": sid, **s.get_resume_info()}


@app.delete("/saves/{save_id}")
async def delete_save(save_id: str):
    save_path = SAVES_DIR / f"{save_id}.json"
    if save_path.exists():
        save_path.unlink()
    return {"message": "deleted"}


# ── 新闻接入 ──
@app.get("/news/{symbol}")
async def get_news(symbol: str):
    from backend.data.news_fetcher import fetch_stock_news
    return await fetch_stock_news(symbol)


# ── 数据导出 ──
@app.get("/session/{sid}/export")
async def export_data(sid: str):
    """导出本局模拟数据为JSON（K线+决策+盈亏）"""
    s = sessions.get(sid)
    if not s:
        return {"error": "session not found"}
    ticks = []
    for i, result in enumerate(s.tick_results):
        entry = {
            "tick": i + 1,
            "open": result.open_price,
            "high": result.high,
            "low": result.low,
            "close": result.close_price,
            "volume": result.total_volume,
        }
        if hasattr(s, 'agent_reasonings') and s.agent_reasonings:
            entry["reasonings"] = dict(s.agent_reasonings) if i == len(s.tick_results) - 1 else {}
        ticks.append(entry)
    stats = s.get_player_stats() if hasattr(s, 'get_player_stats') else {}
    return JSONResponse(content=_numpy_safe({
        "symbol": s.symbol,
        "stock_name": getattr(s, 'stock_info', {}).get('name', ''),
        "mode": s.mode,
        "sim_days": s.sim_days,
        "ticks": ticks,
        "player_stats": stats,
    }))


# ── Docker模式：静态文件托管前端 ──
_DIST = Path(__file__).parent.parent / "frontend-app" / "dist"
if _DIST.is_dir():
    from fastapi.staticfiles import StaticFiles
    from starlette.responses import FileResponse

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str):
        file_path = _DIST / full_path
        if file_path.is_file():
            return FileResponse(file_path)
        return FileResponse(_DIST / "index.html")
    # 注意：此路由必须最后挂载，否则会匹配API路由
