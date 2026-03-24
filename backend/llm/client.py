"""
统一LLM客户端 — 支持灵芽API（OpenAI兼容格式）。
所有LLM调用（warmup、narrator、agent决策）统一走此客户端。
"""
import asyncio
import json
from typing import Optional

import httpx

DEFAULT_BASE_URL = "https://api.lingyaai.cn"
DEFAULT_MODEL = "deepseek-v3"

# 自动尝试的备选模型（从便宜到贵，失败时依次尝试）
_FALLBACK_MODELS = ["deepseek-v3", "qwen3-8b", "gpt-4o-mini"]


class LLMClient:

    def __init__(
        self,
        api_key: str,
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
        timeout: float = 30,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = min(timeout, 20)  # 单次请求最多20秒
        # 复用连接池，避免每次调用都建立新TCP连接
        self._client: Optional[httpx.AsyncClient] = None
        # 预计算 endpoint
        # DeepSeek官方推荐 /chat/completions（不带/v1/），其它OpenAI兼容服务走 /v1/
        base = self.base_url
        if base.endswith("/v1") or "/v1/" in base:
            # 用户已经带了 /v1 前缀
            self._endpoint = f"{base}/chat/completions" if base.endswith("/v1") else f"{base}chat/completions"
        elif "api.deepseek.com" in base:
            # DeepSeek官方：/chat/completions（/v1/也能用，但官方推荐不带）
            self._endpoint = f"{base}/chat/completions"
        else:
            # 其它OpenAI兼容服务（灵芽/OpenAI/SiliconFlow等）
            self._endpoint = f"{base}/v1/chat/completions"

    async def _get_client(self) -> httpx.AsyncClient:
        """获取或创建复用的HTTP客户端"""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=self.timeout,
                proxy=None,
                limits=httpx.Limits(
                    max_connections=20,
                    max_keepalive_connections=10,
                ),
            )
        return self._client

    async def close(self):
        """关闭HTTP客户端"""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def chat(
        self,
        user_prompt: str,
        system_prompt: Optional[str] = None,
        max_tokens: int = 500,
        temperature: float = 0.7,
        response_format: Optional[dict] = None,
    ) -> str:
        """调用Chat Completions接口，返回文本内容。自动重试备选模型。"""
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})

        # 构建尝试顺序：用户选择的模型优先，再加所有不同的备选
        models_to_try = [self.model]
        for m in _FALLBACK_MODELS:
            if m != self.model and m not in models_to_try:
                models_to_try.append(m)

        last_error = None

        for model in models_to_try:
            # 连接级重试：EndOfStream等网络错误时重建连接再试一次
            for attempt in range(2):
                try:
                    client = await self._get_client()
                    body = {
                        "model": model,
                        "messages": messages,
                        "max_tokens": max_tokens,
                        "temperature": temperature,
                    }
                    if response_format:
                        body["response_format"] = response_format
                    # qwen3 系列非流式调用必须关闭 thinking
                    if "qwen3" in model:
                        body["enable_thinking"] = False

                    resp = await client.post(
                        self._endpoint,
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                        },
                        json=body,
                    )

                    # 非200 状态码处理
                    if resp.status_code != 200:
                        err_text = resp.text[:200]
                        print(f"[LLM] {model} HTTP {resp.status_code}: {err_text}")
                        if resp.status_code == 401:
                            raise RuntimeError(
                                f"API认证失败(401): 请检查API Key是否正确。{err_text}")
                        if resp.status_code == 503:
                            last_error = f"{model}: 503 Service Unavailable"
                            await asyncio.sleep(0.3)
                            break  # 换下一个模型
                        last_error = f"{model}: HTTP {resp.status_code} {err_text}"
                        break  # 换下一个模型

                    data = resp.json()
                    content = data["choices"][0]["message"]["content"]
                    if model != self.model:
                        print(f"[LLM] fallback to {model} succeeded")
                    return content

                except RuntimeError:
                    raise
                except (httpx.RemoteProtocolError, httpx.ReadError, httpx.ConnectError, httpx.ConnectTimeout) as e:
                    # 连接失败/被服务端关闭（EndOfStream），重建连接重试
                    if attempt == 0:
                        print(f"[LLM] {model} connection error, reconnecting...")
                        await self.close()
                        await asyncio.sleep(0.5)
                        continue
                    print(f"[LLM] {model} exception after retry: {type(e).__name__}: {e}")
                    last_error = f"{model}: {type(e).__name__}: {e}"
                    break
                except Exception as e:
                    print(f"[LLM] {model} exception: {type(e).__name__}: {e}")
                    last_error = f"{model}: {type(e).__name__}: {e}"
                    break

        raise RuntimeError(f"All models failed. Last error: {last_error}")

    async def chat_json(
        self,
        user_prompt: str,
        system_prompt: Optional[str] = None,
        max_tokens: int = 500,
        temperature: float = 0.3,
    ) -> dict:
        """调用LLM并解析返回的JSON。失败时返回空dict。"""
        text = await self.chat(
            user_prompt, system_prompt, max_tokens, temperature,
            response_format={"type": "json_object"},
        )
        # 提取JSON：处理可能被```json包裹的情况
        text = text.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            # 去掉首尾的```行
            lines = [l for l in lines if not l.strip().startswith("```")]
            text = "\n".join(lines)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # 尝试找到第一个{和最后一个}之间的内容
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end != -1:
                try:
                    return json.loads(text[start:end + 1])
                except json.JSONDecodeError:
                    pass
            print(f"[LLM] JSON parse failed, raw text: {text[:200]}")
            return {}
