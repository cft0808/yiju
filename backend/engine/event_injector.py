"""
A股特色事件注入系统。
随机在模拟过程中触发市场事件，不同Agent基于性格差异化反应。
"""
import numpy as np
from dataclasses import dataclass
from typing import Optional, List


@dataclass(frozen=True)
class MarketEvent:
    """一个不可篡改的市场事件"""
    event_type: str
    title: str
    description: str
    impact_direction: int       # +1利好, -1利空, 0中性
    impact_magnitude: float     # 影响强度 0~1
    duration: int               # 影响持续天数
    severity: str = "minor"     # "major" | "minor" — 只有major才打断auto-play
    # 各角色差异化反应系数
    main_force_reaction: float = 0.0
    quant_reaction: float = 0.0
    retail_reaction: float = 0.0
    trend_reaction: float = 0.0


EVENT_POOL = [
    # ── 利空事件 ──
    MarketEvent(
        "shareholder_reduce", "大股东拟减持公告",
        "公司前十大股东之一计划减持不超过2%股份",
        impact_direction=-1, impact_magnitude=0.6, duration=3,
        severity="minor",
        main_force_reaction=-0.3,
        quant_reaction=-0.5,
        retail_reaction=-0.8,
        trend_reaction=-0.4,
    ),
    MarketEvent(
        "performance_warning", "业绩预告不及预期",
        "公司发布业绩预告，净利润同比下降30%~50%",
        impact_direction=-1, impact_magnitude=0.8, duration=5,
        severity="major",
        main_force_reaction=-0.6,
        quant_reaction=-0.7,
        retail_reaction=-0.9,
        trend_reaction=-0.6,
    ),
    MarketEvent(
        "limit_down_open", "早盘大幅低开",
        "受隔夜消息面影响，竞价阶段大幅低开超3%",
        impact_direction=-1, impact_magnitude=0.5, duration=1,
        severity="minor",
        main_force_reaction=0.2,
        quant_reaction=-0.3,
        retail_reaction=-0.7,
        trend_reaction=-0.5,
    ),
    # ── 利好事件 ──
    MarketEvent(
        "policy_boost", "行业政策利好",
        "国务院发布支持该行业发展的新政策",
        impact_direction=1, impact_magnitude=0.7, duration=4,
        severity="major",
        main_force_reaction=0.5,
        quant_reaction=0.3,
        retail_reaction=0.6,
        trend_reaction=0.7,
    ),
    MarketEvent(
        "institution_buy", "知名机构调研",
        "多家知名基金公司密集调研该公司",
        impact_direction=1, impact_magnitude=0.4, duration=2,
        severity="minor",
        main_force_reaction=0.3,
        quant_reaction=0.2,
        retail_reaction=0.4,
        trend_reaction=0.3,
    ),
    MarketEvent(
        "limit_up_board", "封涨停板",
        "买盘汹涌，股价触及涨停板",
        impact_direction=1, impact_magnitude=0.9, duration=2,
        severity="major",
        main_force_reaction=-0.2,
        quant_reaction=-0.1,
        retail_reaction=0.9,
        trend_reaction=0.5,
    ),
    # ── 中性/混合事件 ──
    MarketEvent(
        "dragon_tiger_list", "登上龙虎榜",
        "当日成交活跃，登上交易所龙虎榜公示",
        impact_direction=0, impact_magnitude=0.5, duration=2,
        severity="minor",
        main_force_reaction=0.0,
        quant_reaction=0.1,
        retail_reaction=0.5,
        trend_reaction=0.2,
    ),
    MarketEvent(
        "margin_call_wave", "两融平仓潮",
        "融资盘触及平仓线，可能引发连锁卖出",
        impact_direction=-1, impact_magnitude=0.7, duration=2,
        severity="major",
        main_force_reaction=0.4,
        quant_reaction=-0.4,
        retail_reaction=-0.6,
        trend_reaction=-0.5,
    ),
]


class EventInjector:
    """
    在模拟过程中随机注入市场事件。
    典型频率：30天内触发 3~6 个事件。
    """

    def __init__(self, sim_days: int, seed: int = 42):
        self._rng = np.random.default_rng(seed)
        self.sim_days = sim_days
        self.active_events: List[tuple] = []  # (event, remaining_ticks)

        # 预生成事件时刻表
        n_events = self._rng.integers(3, 7)
        self.event_schedule: dict[int, MarketEvent] = {}
        event_ticks = sorted(self._rng.choice(
            range(3, sim_days - 2), size=min(n_events, sim_days - 5),
            replace=False,
        ))
        for tick in event_ticks:
            event = self._rng.choice(EVENT_POOL)
            self.event_schedule[int(tick)] = event

    def check_event(self, tick: int) -> Optional[MarketEvent]:
        """检查当前tick是否有新事件触发"""
        event = self.event_schedule.get(tick)
        if event:
            self.active_events.append((event, event.duration))
        # 衰减已有事件
        self.active_events = [
            (e, d - 1) for e, d in self.active_events if d > 1
        ]
        return event

    def get_active_impact(self, agent_type: str) -> float:
        """
        返回当前所有活跃事件对指定Agent类型的综合影响。
        返回值范围约 -1 ~ +1。
        """
        if not self.active_events:
            return 0.0

        total = 0.0
        for event, remaining in self.active_events:
            decay = remaining / event.duration
            if agent_type == "main_force":
                total += event.main_force_reaction * decay
            elif agent_type.startswith("quant"):
                total += event.quant_reaction * decay
            elif agent_type.startswith("retail"):
                total += event.retail_reaction * decay
            elif agent_type.startswith("hot_money"):
                # 游资对事件反应：利好时大胆追，利空时快跑
                total += event.retail_reaction * decay * 1.2
            elif agent_type == "trend":
                total += event.trend_reaction * decay

        return float(np.clip(total, -1, 1))
