"""
AgentPersonality 数据类 — LLM预热输出的性格参数。
"""
from dataclasses import dataclass, field
from typing import List


@dataclass
class AgentPersonality:
    """
    LLM预热输出的性格参数。
    这些参数驱动后续的状态机执行，不需要再调LLM。
    """
    # 通用
    aggression: float = 0.5         # 激进程度 0~1
    risk_tolerance: float = 0.5     # 风险容忍度
    overconfidence_bias: float = 1.0  # 过度自信系数
    loss_aversion: float = 2.0      # 损失厌恶系数（行为金融）

    # 主力专用
    phase_bias: str = "accumulate"  # 初始倾向阶段
    key_price_levels: List[float] = field(default_factory=list)
    dump_target_pct: float = 0.30   # 出货目标盈利率

    # 散户专用
    momentum_lag: int = 2           # 追涨滞后天数
    panic_threshold: float = -0.05  # 恐慌抛售触发跌幅
    greed_factor: float = 1.0       # 贪婪倍数

    # 量化专用
    bb_window: int = 20             # 布林带窗口
    signal_sensitivity: float = 0.5  # 信号敏感度

    # 叙事
    behavioral_notes: str = ""      # LLM生成的性格描述（用于旁白）
