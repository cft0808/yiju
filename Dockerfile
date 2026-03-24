# ── A股博弈沙盒 Dockerfile ──
# 多阶段构建：前端 → 后端，最终合并为单容器
#
# 用法:
#   docker compose up --build
# 或:
#   docker build -t game-sandbox . && docker run -p 8000:8000 game-sandbox

# ── Stage 1: 前端构建 ──
FROM node:20-alpine AS frontend-build
WORKDIR /app/frontend
COPY frontend-app/package.json frontend-app/package-lock.json ./
RUN npm ci
COPY frontend-app/ ./
RUN npm run build

# ── Stage 2: 后端运行 ──
FROM python:3.11-slim
WORKDIR /app

# 安装依赖
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# 复制后端代码
COPY backend/ /app/backend/

# 复制前端构建产物
COPY --from=frontend-build /app/frontend/dist /app/frontend-app/dist

# 复制配置文件
COPY start.sh /app/start.sh
RUN chmod +x /app/start.sh

# 创建必要目录
RUN mkdir -p /app/saves /app/.cache

ENV PYTHONPATH=/app

EXPOSE 8000

# 直接启动后端（前端由 FastAPI 静态文件或 Nginx 代理）
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
