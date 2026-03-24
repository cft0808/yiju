"""
LLM预热层：开局一次调用LLM，为所有Agent生成性格参数。
"""
import asyncio

from backend.agents.personality import AgentPersonality
from backend.llm.client import LLMClient


WARMUP_SYSTEM = """你是金融市场行为分析专家。
根据给定的股票历史数据特征，为指定类型的市场参与者生成行为参数。
严格返回JSON，不要有其他内容。"""


async def warmup_all_agents(
    stock_summary: dict,
    llm_client: LLMClient,
) -> dict[str, AgentPersonality]:
    agent_types = {
        "main_force": _build_main_force_prompt(stock_summary),
        "quant_hft": _build_quant_prompt(stock_summary),
        "trend": _build_trend_prompt(stock_summary),
        "retail": _build_retail_prompt(stock_summary),
    }

    tasks = [
        _call_llm_for_personality(prompt, atype, llm_client)
        for atype, prompt in agent_types.items()
    ]
    personalities = await asyncio.gather(*tasks)
    return dict(zip(agent_types.keys(), personalities))


def _build_main_force_prompt(s: dict) -> str:
    return f"""
分析以下股票，为主力资金生成行为参数：

股票：{s['name']}({s['symbol']})
近一年涨跌：{s['annual_return']:.1%}
日波动率：{s['daily_vol']:.2%}
趋势强度(Hurst)：{s['hurst']:.2f}（>0.5趋势市，<0.5均值回复）
主力换手特征：{s['main_force_ratio']:.1%}的交易日出现主力异动
近期价格区间：{s['price_low']:.2f} ~ {s['price_high']:.2f}
当前价格：{s['current_price']:.2f}

返回JSON（所有字段必须存在）：
{{
    "aggression": 0.0到1.0,
    "phase_bias": "accumulate或pump或dump",
    "key_price_levels": [三个关键价位的浮点数],
    "dump_target_pct": 0.0到1.0,
    "risk_tolerance": 0.0到1.0,
    "overconfidence_bias": 0.8到1.5,
    "loss_aversion": 1.0到3.0,
    "behavioral_notes": "一句话描述这只股票主力的操盘风格"
}}"""


def _build_retail_prompt(s: dict) -> str:
    return f"""
分析以下股票，为散户投资者群体生成行为参数：

股票：{s['name']} 日波动率：{s['daily_vol']:.2%}
散户追涨特征：历史数据显示散户平均滞后{s.get('retail_lag', 2)}天跟进
恐慌特征：跌幅超过{abs(s.get('panic_threshold', -0.05)):.1%}时散户大量出逃

返回JSON：
{{
    "momentum_lag": 1到4的整数,
    "panic_threshold": -0.03到-0.08的负数,
    "greed_factor": 0.8到1.5,
    "loss_aversion": 1.5到3.0,
    "overconfidence_bias": 0.8到1.3,
    "aggression": 0.2到0.7,
    "risk_tolerance": 0.2到0.6,
    "behavioral_notes": "一句话描述这只股票散户的典型行为"
}}"""


def _build_quant_prompt(s: dict) -> str:
    return f"""
分析以下股票，为量化策略生成最优参数：

股票：{s['name']} Hurst={s['hurst']:.2f} 日波动率={s['daily_vol']:.2%}

返回JSON：
{{
    "bb_window": 10到30的整数,
    "signal_sensitivity": 0.3到0.8,
    "aggression": 0.4到0.9,
    "risk_tolerance": 0.5到0.9,
    "overconfidence_bias": 1.0,
    "loss_aversion": 1.0到2.0,
    "behavioral_notes": "一句话描述最适合这只股票的量化策略"
}}"""


def _build_trend_prompt(s: dict) -> str:
    return f"""
分析以下股票，为趋势跟随策略生成参数：

股票：{s['name']} 趋势强度Hurst={s['hurst']:.2f}

返回JSON：
{{
    "aggression": 0.4到0.8,
    "signal_sensitivity": 0.4到0.9,
    "risk_tolerance": 0.4到0.8,
    "momentum_lag": 0到3的整数,
    "overconfidence_bias": 0.9到1.4,
    "loss_aversion": 1.0到2.5,
    "behavioral_notes": "一句话描述趋势跟随在这只股票上的适用性"
}}"""


async def _call_llm_for_personality(
    prompt: str, agent_type: str, client: LLMClient,
) -> AgentPersonality:
    try:
        params = await client.chat_json(
            user_prompt=prompt,
            system_prompt=WARMUP_SYSTEM,
            max_tokens=400,
            temperature=0.5,
        )
        if params:
            return AgentPersonality(**{
                k: v for k, v in params.items()
                if k in AgentPersonality.__dataclass_fields__
            })
    except Exception as e:
        print(f"LLM warmup failed for {agent_type}: {e}, using defaults")
    return AgentPersonality()
