#!/bin/bash
# ============================================
#  A股博弈沙盒 — 一键启动脚本
#  用法: chmod +x start.sh && ./start.sh
# ============================================

set -e

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
BACKEND_PORT=8000
FRONTEND_DIR="$ROOT_DIR/frontend-app"

cleanup() {
    echo ""
    echo "🛑 正在关闭所有服务..."
    if [ -n "$BACKEND_PID" ]; then
        kill "$BACKEND_PID" 2>/dev/null || true
    fi
    if [ -n "$FRONTEND_PID" ]; then
        kill "$FRONTEND_PID" 2>/dev/null || true
    fi
    echo "✅ 已全部关闭，再见！"
    exit 0
}
trap cleanup SIGINT SIGTERM

# ---------- 检查依赖 ----------
echo "🔍 检查环境依赖..."

if ! command -v python &>/dev/null && ! command -v python3 &>/dev/null; then
    echo "❌ 未找到 Python，请先安装 Python 3.10+"
    exit 1
fi
PYTHON=$(command -v python3 || command -v python)

if ! command -v node &>/dev/null; then
    echo "❌ 未找到 Node.js，请先安装 Node.js 18+"
    exit 1
fi

# ---------- 安装后端依赖 ----------
echo "📦 检查后端 Python 依赖..."
if [ -f "$ROOT_DIR/backend/requirements.txt" ]; then
    "$PYTHON" -m pip install -q -r "$ROOT_DIR/backend/requirements.txt" 2>/dev/null || true
fi

# ---------- 安装前端依赖 ----------
if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
    echo "📦 安装前端依赖 (首次启动)..."
    cd "$FRONTEND_DIR" && npm install
fi

# ---------- 释放端口(如果被占用) ----------
if lsof -i :"$BACKEND_PORT" &>/dev/null; then
    echo "⚠️  端口 $BACKEND_PORT 被占用，正在释放..."
    lsof -ti :"$BACKEND_PORT" | while read pid; do
        kill "$pid" 2>/dev/null || true
    done
    sleep 1
fi

# ---------- 启动后端 ----------
echo "🚀 启动后端 FastAPI (端口 $BACKEND_PORT)..."
cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR"
"$PYTHON" -m uvicorn backend.main:app \
    --host 127.0.0.1 \
    --port "$BACKEND_PORT" \
    --reload \
    --log-level info &
BACKEND_PID=$!
sleep 2

# 验证后端是否启动成功
if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
    echo "❌ 后端启动失败，请检查日志"
    exit 1
fi
echo "✅ 后端已启动 → http://localhost:$BACKEND_PORT/docs"

# ---------- 启动前端 ----------
echo "🚀 启动前端 Vite 开发服务器..."
cd "$FRONTEND_DIR"
npx vite --host &
FRONTEND_PID=$!
sleep 2

echo ""
echo "=========================================="
echo "  🎮 A股博弈沙盒 已就绪！"
echo "=========================================="
echo "  前端界面:  http://localhost:5173"
echo "  后端 API:  http://localhost:$BACKEND_PORT/docs"
echo "  按 Ctrl+C 一键停止所有服务"
echo "=========================================="
echo ""

# 等待子进程
wait
