"""
Agent LLM决策引擎 — 每tick每个Agent都由LLM分析市场后做出买卖决策。
这是整个博弈沙盒的核心：让大模型扮演不同角色的市场参与者。
"""
import asyncio
import json
from typing import Optional, List

from backend.llm.client import LLMClient
from backend.engine.market_feed import MarketFeed
from backend.engine.matching_engine import Order
from backend.agents.base import PrivateState

# ── 各类Agent的System Prompt ──────────────────────────────

MAIN_FORCE_SYSTEM = """你是A股市场的一个主力资金操盘手。你掌控约1.5亿资金，目标是通过"吸筹→洗盘→拉升→出货"四阶段操作获取超额利润。

你的操盘原则：
- 吸筹阶段：低价小量买入，不引起市场注意，利用阴跌吓走散户
- 洗盘阶段：短暂抛售制造恐慌，清洗浮筹，但不跌破成本线
- 拉升阶段：大量买入推高价格，吸引跟风盘，放量上攻
- 出货阶段：边拉边卖，维持表面强势，暗中减仓
- 偶尔释放反向信号（烟幕弹）迷惑其他参与者

你必须根据当前持仓、市场价格、技术指标和你的阶段目标做出决策。
回答必须是严格的JSON格式。"""

QUANT_SYSTEM = """你是一个量化交易算法，严格基于技术指标信号进行交易。

你的交易规则：
- 布林带突破下轨时买入，突破上轨时卖出（均值回归策略）
- RSI低于30时超卖买入，高于70时超买卖出
- MACD金叉时考虑买入，死叉时考虑卖出
- 量比异常放大时谨慎操作
- 严格止损：亏损超过5%必须平仓
- 不受情绪影响，纯粹的数学信号驱动

你是纪律性极强的机构量化基金，每次下单都有明确的技术理由。
回答必须是严格的JSON格式。"""

TREND_SYSTEM = """你是一个趋势跟随投资者，只在确认趋势后才入场。

你的交易规则：
- 关注MA5与MA20的金叉/死叉信号
- 趋势确认后才入场，不猜底不猜顶
- 持仓期间只要趋势不破就不离场
- RSI方向和成交量配合趋势才下单
- 震荡市中减少操作，等待方向明确
- 仓位管理：趋势越强，仓位越大

你是耐心的趋势投资者，宁可错过也不做错。
回答必须是严格的JSON格式。"""

RETAIL_SYSTEM = """你是一个普通散户投资者，有以下人性特点：
- 追涨杀跌：看到连续上涨就忍不住买入，看到下跌就恐慌卖出
- 处置效应：赚了一点就急着卖，亏了却死扛不肯止损
- 羊群效应：看到放量大涨就觉得是机会，跟风买入
- 容易后悔：卖了之后涨了会后悔，没买结果涨了也会后悔
- 过度自信：连续盈利后会加大仓位
- 信息滞后：反应比机构慢1-3天

{personality_desc}

你的资金有限，每次操作都要考虑风险承受能力。你不是完全理性的，会受情绪驱动。
回答必须是严格的JSON格式。"""

HOT_MONEY_SYSTEM = """你是A股市场的一个游资操盘手。你掌控5000万-1亿资金，专做短线打板。

你的操盘风格：
- 追涨停：涨幅超过5%且放量的股票果断介入，目标封板
- 半路板：涨幅3-5%时判断能否封板，如果趋势好果断买入
- 快进快出：T+1次日必须卖出，不留过夜仓
- 严格止损：亏损超过3%立即割肉走人
- 资金使用率高：看好时一次投入30-60%资金
- 盘感驱动：根据量价关系和市场情绪做决策

你是短线之王，不恋战，见好就收，亏了就跑。
回答必须是严格的JSON格式。"""


def _build_market_context(feed: MarketFeed, feed_history: List[MarketFeed]) -> str:
    """构建市场上下文信息"""
    # 近5天K线摘要
    recent = feed_history[-5:] if len(feed_history) >= 5 else feed_history
    recent_summary = ""
    for f in recent:
        recent_summary += f"  {f.date}: 开{f.open:.2f} 高{f.high:.2f} 低{f.low:.2f} 收{f.close:.2f} 涨跌{f.change_pct:+.2f}%\n"

    indicators = []
    if feed.ma5 is not None:
        indicators.append(f"MA5={feed.ma5:.2f}")
    if feed.ma10 is not None:
        indicators.append(f"MA10={feed.ma10:.2f}")
    if feed.ma20 is not None:
        indicators.append(f"MA20={feed.ma20:.2f}")
    if feed.rsi14 is not None:
        indicators.append(f"RSI14={feed.rsi14:.1f}")
    if feed.macd is not None:
        indicators.append(f"MACD={feed.macd:.4f}")
    if feed.macd_signal is not None:
        indicators.append(f"MACD信号={feed.macd_signal:.4f}")
    if feed.bb_upper is not None:
        indicators.append(f"布林上轨={feed.bb_upper:.2f}")
    if feed.bb_lower is not None:
        indicators.append(f"布林下轨={feed.bb_lower:.2f}")
    indicators.append(f"量比={feed.vol_ratio:.2f}")

    context = f"""【当日行情】第{feed.tick_index + 1}个交易日 {feed.date}
价格：开{feed.open:.2f} 高{feed.high:.2f} 低{feed.low:.2f} 收{feed.close:.2f}
涨跌幅：{feed.change_pct:+.2f}%  成交量：{feed.volume:,}
大单异动：{'有' if feed.large_order_signal else '无'}  市场情绪：{feed.sentiment_score:+.2f}

【技术指标】
{', '.join(indicators)}

【近期走势】
{recent_summary}"""
    return context


def _build_position_context(state: PrivateState) -> str:
    """构建持仓上下文"""
    pos_lots = state.shares // 100
    pnl_str = ""
    if state.cost_price > 0 and state.shares > 0:
        pnl_pct = (state.unrealized_pnl * 100)
        pnl_str = f"浮盈浮亏：{pnl_pct:+.2f}%"

    return f"""【你的持仓】
现金：{state.cash:,.0f}元
持股：{state.shares}股（{pos_lots}手）
成本价：{state.cost_price:.2f}元
{pnl_str}
心理状态：恐惧{state.fear_level:.1f} 贪婪{state.greed_level:.1f} 信心{state.confidence:.1f}"""


DECISION_FORMAT = """
请分析当前市场状况，做出你的交易决策。返回JSON：
{{
    "action": "BUY" 或 "SELL" 或 "HOLD",
    "volume": 手数（整数，1手=100股，HOLD时为0），
    "reasoning": "30字以内的决策理由"
}}

注意：
- 买入时确保你有足够的现金（volume × 当前价格 × 100 ≤ 可用现金）
- 卖出时确保你有足够的持仓（volume ≤ 持有手数）
- 没有明确信号时选择HOLD
- 手数要与你的资金量匹配：资金越多，操作手数应越大
- 建议操作量：可用资金的5%-30%对应的手数（保守5%-10%，激进15%-30%）"""


def _build_volume_hint(state: PrivateState, price: float) -> str:
    """构建手数范围引导，告诉LLM合理的操作范围"""
    lot_cost = price * 100
    if lot_cost <= 0:
        return ""
    max_lots = int(state.cash / (lot_cost * 1.001))
    pos_lots = state.shares // 100
    conservative = max(1, int(max_lots * 0.05))
    moderate = max(1, int(max_lots * 0.15))
    aggressive = max(1, int(max_lots * 0.30))
    return f"""
【手数参考】当前价{price:.2f}元，每手成本{lot_cost:.0f}元
可买入范围：保守{conservative}手 / 适中{moderate}手 / 激进{aggressive}手 / 最大{max_lots}手
可卖出范围：最多{pos_lots}手（当前持仓）"""


async def decide_single_agent(
    client: LLMClient,
    agent_type: str,
    feed: MarketFeed,
    state: PrivateState,
    feed_history: List[MarketFeed],
    personality_desc: str = "",
    agent_context: dict = None,
) -> tuple[Optional[Order], str]:
    """
    为单个Agent调用LLM做决策。
    返回 (Order或None, reasoning字符串)。
    agent_context: 额外上下文（主力阶段、游资持仓天数等）
    """
    # 快速路径：无持仓且资金不足买1手 → 直接HOLD，不浪费LLM调用
    min_cost = feed.close * 100 * 1.001
    if state.shares == 0 and state.cash < min_cost and agent_type != "main_force":
        return None, "资金不足，观望"

    system_prompts = {
        "main_force": MAIN_FORCE_SYSTEM,
        "quant": QUANT_SYSTEM,
        "trend": TREND_SYSTEM,
        "hot_money": HOT_MONEY_SYSTEM,
        "retail": RETAIL_SYSTEM.format(
            personality_desc=personality_desc or "你是一个比较保守的散户。"
        ),
    }
    system = system_prompts.get(agent_type, RETAIL_SYSTEM.format(personality_desc=""))

    market_ctx = _build_market_context(feed, feed_history)
    position_ctx = _build_position_context(state)
    volume_hint = _build_volume_hint(state, feed.close)

    # ★ 注入Agent特有上下文（阶段、持仓天数等）
    extra_ctx = ""
    ctx = agent_context or {}
    if agent_type == "main_force" and "phase" in ctx:
        phase_names = {"accumulate": "吸筹", "washout": "洗盘", "pump": "拉升", "dump": "出货"}
        phase_cn = phase_names.get(ctx["phase"], ctx["phase"])
        phase_day = ctx.get("phase_tick", 0)
        phase_dur = ctx.get("phase_duration", 0)
        extra_ctx = f"""\n【当前操盘阶段】{phase_cn}（第{phase_day}/{phase_dur}天）
★ 严格执行当前阶段策略：
- 吸筹→低位分散买入，控制量不引注意
- 洗盘→必须卖出制造恐慌，清洗浮筹
- 拉升→大量买入推升价格，吸引跟风
- 出货→必须边拉边卖，持仓要减下来
你现在处于【{phase_cn}】阶段，请严格按此阶段目标操作！"""
    elif agent_type == "hot_money" and "hold_days" in ctx:
        hd = ctx["hold_days"]
        if hd >= 1:
            extra_ctx = f"\n【持仓天数】已持仓{hd}天。游资原则：T+1次日必须卖出！持仓超1天必须清仓！"
        else:
            extra_ctx = "\n【持仓天数】当日新建仓或空仓。"

    user_prompt = f"{market_ctx}\n\n{position_ctx}\n{volume_hint}{extra_ctx}\n\n{DECISION_FORMAT}"

    try:
        result = await client.chat_json(
            user_prompt=user_prompt,
            system_prompt=system,
            max_tokens=150,
            temperature=0.7,
        )
        if not result:
            return None, "LLM返回解析失败"

        action = result.get("action", "HOLD").upper()
        volume = int(result.get("volume", 0))
        reasoning = result.get("reasoning", "无")

        if action == "HOLD" or volume <= 0:
            return None, reasoning

        # 安全校验
        price = feed.close
        if action == "BUY":
            max_affordable = int(state.cash / (price * 100 * 1.001))
            volume = min(volume, max_affordable)
            if volume <= 0:
                return None, f"{reasoning}（资金不足）"
            return Order(state.agent_id, "BUY", price, volume, "MARKET"), reasoning

        elif action == "SELL":
            pos_lots = state.shares // 100
            volume = min(volume, pos_lots)
            if volume <= 0:
                return None, f"{reasoning}（无持仓）"
            return Order(state.agent_id, "SELL", price, volume, "MARKET"), reasoning

        return None, reasoning

    except Exception as e:
        return None, f"LLM调用异常: {str(e)[:30]}"


async def decide_retail_batch(
    client: LLMClient,
    feed: MarketFeed,
    retail_states: dict[str, PrivateState],
    feed_history: List[MarketFeed],
) -> dict[str, tuple[Optional[Order], str]]:
    """
    批量调用LLM为所有散户做决策（一次调用返回多个决策，节省API调用）。
    """
    market_ctx = _build_market_context(feed, feed_history)

    # 构建所有散户的持仓摘要
    retail_summaries = []
    for aid, state in retail_states.items():
        pos_lots = state.shares // 100
        pnl = f"{state.unrealized_pnl * 100:+.1f}%" if state.shares > 0 else "空仓"
        retail_summaries.append(
            f"  {aid}: 现金{state.cash:,.0f} 持仓{pos_lots}手 "
            f"成本{state.cost_price:.2f} {pnl} "
            f"恐惧{state.fear_level:.1f} 贪婪{state.greed_level:.1f}"
        )

    ids = list(retail_states.keys())
    # ★ 精简prompt，减少token消耗和超时风险
    user_prompt = f"""{market_ctx}

【散户群体】（共{len(ids)}人）
{chr(10).join(retail_summaries)}

为每个散户做独立决策。散户个性各异：激进者追涨杀跌，保守者观望居多。
返回JSON：
{{"decisions": [{{"agent_id": "xxx", "action": "BUY/SELL/HOLD", "volume": 手数, "reasoning": "一句话"}}]}}
必须包含全部{len(ids)}人。"""

    results: dict[str, tuple[Optional[Order], str]] = {}

    try:
        resp = await client.chat_json(
            user_prompt=user_prompt,
            system_prompt="你是散户行为模拟器。模拟人性弱点：追涨杀跌、恐慌抛售、贪婪追高。返回严格JSON。",
            max_tokens=1200,
            temperature=0.8,
        )

        decisions = resp.get("decisions", [])
        decision_map = {d.get("agent_id", ""): d for d in decisions if isinstance(d, dict)}

        for aid, state in retail_states.items():
            d = decision_map.get(aid, {})
            action = d.get("action", "HOLD").upper()
            volume = int(d.get("volume", 0))
            reasoning = d.get("reasoning", "观望")

            if action == "HOLD" or volume <= 0:
                results[aid] = (None, reasoning)
                continue

            price = feed.close
            if action == "BUY":
                max_affordable = int(state.cash / (price * 100 * 1.001))
                volume = min(volume, max_affordable)
                if volume <= 0:
                    results[aid] = (None, f"{reasoning}（资金不足）")
                    continue
                results[aid] = (Order(aid, "BUY", price, volume, "MARKET"), reasoning)

            elif action == "SELL":
                pos_lots = state.shares // 100
                volume = min(volume, pos_lots)
                if volume <= 0:
                    results[aid] = (None, f"{reasoning}（无持仓）")
                    continue
                results[aid] = (Order(aid, "SELL", price, volume, "MARKET"), reasoning)
            else:
                results[aid] = (None, reasoning)

    except Exception as e:
        # 全部fallback为观望
        for aid in retail_states:
            results[aid] = (None, f"批量调用异常: {str(e)[:20]}")

    # 补全未返回的散户
    for aid in retail_states:
        if aid not in results:
            results[aid] = (None, "未获得决策")

    return results


async def decide_all_agents(
    client: LLMClient,
    agents: list,
    feed: MarketFeed,
    feed_history: List[MarketFeed],
    timeout: float = 20,
) -> dict[str, tuple[Optional[Order], str]]:
    """
    并发调用LLM为所有Agent做决策。
    返回 {agent_id: (Order或None, reasoning)}
    """
    results: dict[str, tuple[Optional[Order], str]] = {}

    # 分类Agent
    individual_agents = []  # 主力、量化、趋势
    retail_states: dict[str, PrivateState] = {}

    for agent in agents:
        if agent.agent_id.startswith("retail"):
            retail_states[agent.agent_id] = agent.state
        else:
            if agent.agent_id == "main_force":
                atype = "main_force"
            elif agent.agent_id.startswith("quant"):
                atype = "quant"
            elif agent.agent_id.startswith("hot_money"):
                atype = "hot_money"
            else:
                atype = "trend"
            individual_agents.append((agent, atype))

    # 构建并发任务
    tasks = []

    # 个体Agent决策
    for agent, atype in individual_agents:
        personality_desc = getattr(agent.personality, 'behavioral_notes', '')
        # ★ 构建Agent特有上下文
        agent_ctx = {}
        if atype == "main_force":
            agent_ctx["phase"] = getattr(agent, "phase", "accumulate")
            agent_ctx["phase_tick"] = getattr(agent, "phase_tick", 0)
            durations = getattr(agent, "phase_durations", {})
            agent_ctx["phase_duration"] = durations.get(agent_ctx["phase"], 6)
        elif atype == "hot_money":
            agent_ctx["hold_days"] = getattr(agent, "_hold_days", 0)
        tasks.append(
            _decide_with_timeout(
                decide_single_agent(
                    client, atype, feed, agent.state,
                    agent.feed_history or feed_history,
                    personality_desc,
                    agent_context=agent_ctx,
                ),
                agent.agent_id,
                timeout,
            )
        )

    # 散户批量决策
    if retail_states:
        tasks.append(
            _decide_retail_with_timeout(
                decide_retail_batch(client, feed, retail_states, feed_history),
                timeout,
            )
        )

    # 并发执行
    task_results = await asyncio.gather(*tasks, return_exceptions=True)

    # 收集结果
    for r in task_results:
        if isinstance(r, Exception):
            print(f"[LLM] gather exception: {type(r).__name__}: {r}")
            continue
        if isinstance(r, dict):
            # 散户批量结果
            results.update(r)
        elif isinstance(r, tuple) and len(r) == 3:
            # 个体结果: (agent_id, order, reasoning)
            aid, order, reasoning = r
            results[aid] = (order, reasoning)

    return results


async def _decide_with_timeout(
    coro, agent_id: str, timeout: float,
) -> tuple[str, Optional[Order], str]:
    """带超时的单Agent决策"""
    try:
        order, reasoning = await asyncio.wait_for(coro, timeout=timeout)
        return (agent_id, order, reasoning)
    except asyncio.TimeoutError:
        print(f"[LLM] {agent_id} decision timed out after {timeout}s")
        return (agent_id, None, "决策超时")
    except Exception as e:
        print(f"[LLM] {agent_id} decision error: {type(e).__name__}: {e}")
        return (agent_id, None, f"异常: {str(e)[:50]}")


async def _decide_retail_with_timeout(
    coro, timeout: float,
) -> dict[str, tuple[Optional[Order], str]]:
    """带超时的散户批量决策"""
    try:
        return await asyncio.wait_for(coro, timeout=timeout)
    except asyncio.TimeoutError:
        print(f"[LLM] retail batch timed out after {timeout}s")
        return {}
    except Exception as e:
        print(f"[LLM] retail batch error: {type(e).__name__}: {e}")
        return {}
