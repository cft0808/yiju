"""
关键节点LLM旁白生成器。
只在真正重要的市场事件时触发LLM生成旁白。
目标：30天模拟触发 5~10 次，不超过 12 次。
"""
from typing import List, Optional

from backend.engine.market_feed import MarketFeed
from backend.llm.client import LLMClient

# 触发条件（满足任一即触发）
TRIGGER_RULES = [
    ("突破20日新高", lambda f, h: len(h) >= 20 and f.close > max(x.high for x in h[-20:])),
    ("单日暴跌", lambda f, h: f.change_pct < -7.0),
    ("放量异动", lambda f, h: f.vol_ratio > 3.0),
    ("主力信号", lambda f, h: f.large_order_signal and f.change_pct > 3),
    ("跌破20日低点", lambda f, h: len(h) >= 20 and f.close < min(x.low for x in h[-20:])),
]


class LLMNarrator:

    def __init__(self, llm_client: Optional[LLMClient], personalities: dict):
        self.llm_client = llm_client
        self.personalities = personalities
        self._triggered_count = 0
        self._max_triggers = 12

    def should_narrate(self, feed: MarketFeed,
                       history: List[MarketFeed]) -> tuple[bool, str]:
        if self._triggered_count >= self._max_triggers:
            return False, ""
        for desc, rule in TRIGGER_RULES:
            try:
                if rule(feed, history):
                    return True, desc
            except Exception:
                pass
        return False, ""

    async def generate_narration(
        self,
        feed: MarketFeed,
        trigger_reason: str,
        main_force_phase: str,
        player_pnl: float,
    ) -> str:
        self._triggered_count += 1
        if not self.llm_client:
            return f"【{trigger_reason}】市场出现异动，请注意风险。"

        mf_notes = getattr(
            self.personalities.get("main_force"), "behavioral_notes", "") or ""
        retail_notes = getattr(
            self.personalities.get("retail"), "behavioral_notes", "") or ""

        prompt = f"""
市场事件：{trigger_reason}
当日：{feed.date}  价格：{feed.close:.2f}  涨跌：{feed.change_pct:+.2f}%
成交量比：{feed.vol_ratio:.1f}倍  大单信号：{'有' if feed.large_order_signal else '无'}
玩家当前盈亏：{player_pnl:+.1%}
主力当前阶段（仅你知道）：{main_force_phase}
主力风格：{mf_notes}
散户特征：{retail_notes}

请用50字以内，用旁白视角点评此刻的市场动态。
可以适当暗示主力意图，但不要直接说破。语气像一个老股民在茶余饭后复盘。
"""
        try:
            return await self.llm_client.chat(
                user_prompt=prompt,
                max_tokens=120,
            )
        except Exception:
            return f"【{trigger_reason}】市场出现异动，请注意风险。"
