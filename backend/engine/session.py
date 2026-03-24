"""
会话管理器 — 串联数据、引擎、Agent和原创组件。
"""
import asyncio
import random
from typing import List, Optional

import numpy as np

from backend.data.fetcher import fetch_stock_history, fetch_stock_info
from backend.data.calibrator import calibrate
from backend.engine.market_feed import build_feed, MarketFeed
from backend.engine.matching_engine import MatchingEngine, Order
from backend.engine.llm_narrator import LLMNarrator
from backend.engine.info_decay import apply_decay
from backend.engine.event_injector import EventInjector
from backend.engine.player_profiler import PlayerProfiler
from backend.agents.llm_warmup import warmup_all_agents
from backend.agents.main_force import MainForceAgent
from backend.agents.retail_crowd import RetailCrowdAgent
from backend.agents.quant_hft import QuantHFTAgent
from backend.agents.trend_follower import TrendFollowerAgent
from backend.agents.hot_money import HotMoneyAgent
from backend.agents.sentiment_network import SentimentNetwork
from backend.agents.personality import AgentPersonality
from backend.llm.client import LLMClient
from backend.llm.agent_decision import decide_all_agents
from backend.data.intraday_synth import synthesize_minutes, MINUTES_PER_DAY
from backend.data import cache as _cache


class SimSession:

    def __init__(self, config: dict):
        self.symbol = config["symbol"]
        self.sim_days = config.get("sim_days", 30)
        self.player_cash = config.get("player_cash", 100_000)
        self.api_key = config.get("api_key", "")
        self.base_url = config.get("base_url", "https://api.lingyaai.cn")
        self.model = config.get("model", "deepseek-v3")
        self.agent_cfg = config.get("agent_config") or {}
        self.config_raw = config

        # 日内模式
        self.mode = config.get("mode", "daily")  # "daily" | "intraday"
        self.intraday_days = config.get("intraday_days", 1)
        self._llm_interval = 30  # 日内模式下每30分钟调用一次LLM

        self.history_bars: List[dict] = []
        self.sim_window: List[dict] = []
        self.pre_history: List[dict] = []
        self.feed_history: List[MarketFeed] = []
        self.tick_results = []
        self.params = None
        self.engine: Optional[MatchingEngine] = None
        self.agents: list = []
        self.narrator: Optional[LLMNarrator] = None
        self.event_injector: Optional[EventInjector] = None
        self.sentiment_net: Optional[SentimentNetwork] = None
        self.player_profiler: PlayerProfiler = PlayerProfiler()
        self.personalities: dict = {}
        self.stock_info: dict = {}
        self.narrations: List[dict] = []
        self.llm_client: Optional[LLMClient] = None
        self.agent_reasonings: dict = {}
        self.agent_decisions_log: list = []
        self._pending_narration: str = ""

    async def prepare(self, on_progress=None) -> dict:
        """
        开局准备：数据拉取 → 参数拟合 → LLM预热 → 初始化引擎。
        优先使用本地缓存以加速启动。
        on_progress: 可选回调 async callable(step, total, msg)
        """
        async def _progress(step: int, total: int, msg: str):
            if on_progress:
                await on_progress(step, total, msg)
            print(f"[prepare {step}/{total}] {msg}")

        loop = asyncio.get_event_loop()

        await _progress(1, 5, "正在拉取历史数据...")
        # 1. 拉取数据（带缓存）
        cached_info = _cache.get_stock_info(self.symbol)
        if cached_info:
            self.stock_info = cached_info
            print(f"[cache] stock_info hit for {self.symbol}")
        else:
            self.stock_info = await loop.run_in_executor(
                None, fetch_stock_info, self.symbol)
            _cache.set_stock_info(self.symbol, self.stock_info)

        cached_df = _cache.get_stock_data(self.symbol)
        if cached_df is not None:
            df = cached_df
            print(f"[cache] stock_data hit for {self.symbol}, {len(df)} bars")
        else:
            df = await loop.run_in_executor(
                None, fetch_stock_history, self.symbol, 365)
            _cache.set_stock_data(self.symbol, df)

        await _progress(2, 5, "正在拟合市场参数...")
        # 2. 参数拟合（带缓存）
        cached_params = _cache.get_calibrator(self.symbol)
        if cached_params:
            from backend.data.calibrator import MarketParams
            self.params = MarketParams(**cached_params)
            print(f"[cache] calibrator hit for {self.symbol}")
        else:
            self.params = await loop.run_in_executor(None, calibrate, df)
            _cache.set_calibrator(self.symbol, self.params)

        await _progress(3, 5, "正在构建股票画像...")
        # 3. 构建股票摘要
        stock_summary = self._build_stock_summary(df)

        await _progress(4, 5, "AI正在分析每个Agent的交易性格..." if self.api_key else "正在初始化Agent...")
        # 4. LLM预热（带性格缓存）
        if self.api_key:
            cached_pers = _cache.get_personality(self.symbol)
            if cached_pers:
                self.personalities = {
                    k: AgentPersonality(**v) for k, v in cached_pers.items()
                }
                print(f"[cache] personality hit for {self.symbol}")
            else:
                warmup_client = LLMClient(
                    api_key=self.api_key,
                    base_url=self.base_url,
                    model=self.model,
                )
                self.personalities = await warmup_all_agents(
                    stock_summary, warmup_client)
                _cache.set_personality(self.symbol, self.personalities)
        else:
            self.personalities = {
                k: AgentPersonality()
                for k in ["main_force", "quant_hft", "trend", "retail"]
            }

        await _progress(5, 5, "正在构建博弈世界...")
        # 5. 选取模拟窗口
        self.history_bars = df.to_dict("records")
        max_start = max(0, len(self.history_bars) - self.sim_days - 20)
        start = max_start // 2
        daily_sim_window = self.history_bars[start: start + self.sim_days]
        self.pre_history = self.history_bars[max(0, start - 60): start]

        if self.mode == "intraday":
            # 日内模式：将日线展开为分钟线
            n_days = min(self.intraday_days, len(daily_sim_window))
            intraday_bars = []
            for day_idx in range(n_days):
                day_bar = daily_sim_window[day_idx]
                seed = hash(str(day_bar["date"])) & 0xFFFFFFFF
                minutes = synthesize_minutes(day_bar, seed=seed)
                intraday_bars.extend(minutes)
            self.sim_window = intraday_bars
            self.sim_days = len(intraday_bars)
            # 调整引擎参数：分钟级波动更小，锚定更强
            from copy import copy as _copy
            self.params = _copy(self.params)
            self.params.alpha = min(0.95, self.params.alpha + 0.10)
            self.params.daily_volatility /= np.sqrt(MINUTES_PER_DAY)
            self.params.beta = min(0.08, self.params.beta * 3)
        else:
            self.sim_window = daily_sim_window

        # 6. 初始化撮合引擎
        self.engine = MatchingEngine(self.sim_window, self.params)
        float_shares = self.stock_info.get("float_shares", 5_000_000_000)

        # 7. 创建Agent（含异质性参数）
        rng = random.Random(42)
        ac = self.agent_cfg

        # 主力
        mf_personality = self.personalities["main_force"]
        mf_personality.aggression = ac.get("mf_aggression", mf_personality.aggression)
        mf_personality.dump_target_pct = ac.get("mf_dump_target", mf_personality.dump_target_pct)
        mf = MainForceAgent("main_force", 150_000_000,
                            mf_personality,
                            int(float_shares), seed=1)
        self.agents.append(mf)
        self.engine.register_agent("main_force", 150_000_000)

        # 量化
        quant_count = ac.get("quant_count", 2)
        quant_p = self.personalities["quant_hft"]
        quant_p.signal_sensitivity = ac.get("quant_sensitivity", quant_p.signal_sensitivity)
        quant_p.risk_tolerance = ac.get("quant_risk_tolerance", quant_p.risk_tolerance)
        for i in range(quant_count):
            q = QuantHFTAgent(f"quant_{i}", 30_000_000,
                              self.personalities["quant_hft"], seed=10 + i)
            self.agents.append(q)
            self.engine.register_agent(f"quant_{i}", 30_000_000)

        # 趋势跟随
        trend_count = ac.get("trend_count", 2)
        for i in range(trend_count):
            t = TrendFollowerAgent(f"trend_{i}", 20_000_000,
                                   self.personalities["trend"], seed=50 + i)
            self.agents.append(t)
            self.engine.register_agent(f"trend_{i}", 20_000_000)

        # 游资（短线打板）
        hot_money_count = ac.get("hot_money_count", 2)
        hm_personality = self.personalities.get("hot_money", AgentPersonality(
            aggression=0.8, risk_tolerance=0.7,
            behavioral_notes="游资：短线凶猛，追涨停快进快出",
        ))
        for i in range(hot_money_count):
            hm_cash = rng.randint(50_000_000, 100_000_000)
            hm = HotMoneyAgent(f"hot_money_{i}", hm_cash,
                               hm_personality, seed=200 + i)
            self.agents.append(hm)
            self.engine.register_agent(f"hot_money_{i}", hm_cash)

        # 散户（10个，异质性参数）
        retail_base = self.personalities["retail"]
        retail_count = ac.get("retail_count", 10)
        user_panic = ac.get("retail_panic_threshold", retail_base.panic_threshold)
        user_lag = ac.get("retail_momentum_lag", retail_base.momentum_lag)
        user_greed = ac.get("retail_greed_factor", retail_base.greed_factor)
        for i in range(retail_count):
            p = AgentPersonality(
                momentum_lag=rng.choice([max(1, user_lag - 1), user_lag, user_lag, user_lag + 1]),
                panic_threshold=rng.gauss(user_panic, 0.01),
                greed_factor=rng.uniform(user_greed * 0.7, user_greed * 1.4),
                loss_aversion=rng.uniform(1.5, 2.8),
                overconfidence_bias=rng.uniform(0.85, 1.3),
                aggression=rng.uniform(0.2, 0.7),
                risk_tolerance=rng.uniform(0.2, 0.6),
                behavioral_notes=retail_base.behavioral_notes,
            )
            cash = rng.randint(30_000, 300_000)
            r = RetailCrowdAgent(f"retail_{i}", cash, p, seed=100 + i)
            self.agents.append(r)
            self.engine.register_agent(f"retail_{i}", cash)

        # 玩家
        self.engine.register_agent("player", self.player_cash)

        # 8. LLM客户端
        if self.api_key:
            self.llm_client = LLMClient(
                api_key=self.api_key,
                base_url=self.base_url,
                model=self.model,
            )

        # 9. 旁白器
        self.narrator = LLMNarrator(self.llm_client, self.personalities)

        # 10. 原创组件
        self.event_injector = EventInjector(self.sim_days, seed=42)
        retail_ids = [a.agent_id for a in self.agents
                      if a.agent_id.startswith("retail")]
        self.sentiment_net = SentimentNetwork(retail_ids, seed=42)

        # 构建初始K线数据（模拟窗口前的历史数据，供前端图表展示）
        # 日内模式不返回日线历史（时间格式不兼容分钟线）
        initial_kline = []
        for bar in ([] if self.mode == "intraday" else self.pre_history):
            initial_kline.append({
                "tick": -1,
                "date": str(bar.get("date", ""))[:10],
                "open": bar["open"],
                "high": bar["high"],
                "low": bar["low"],
                "close": bar["close"],
                "volume": bar.get("volume", 0),
                "change_pct": round(
                    (bar["close"] - bar["open"]) / (bar["open"] + 1e-9) * 100, 2
                ),
                "is_history": True,
            })

        return {
            "stock_info": self.stock_info,
            "sim_days": self.sim_days,
            "mode": self.mode,
            "start_date": str(self.sim_window[0]["date"]),
            "params": {
                "alpha": self.params.alpha,
                "beta": self.params.beta,
                "daily_volatility": self.params.daily_volatility,
            },
            "agent_personalities": {
                k: v.behavioral_notes
                for k, v in self.personalities.items()
            },
            "initial_kline": initial_kline,
        }

    async def step(self, player_order_dict: Optional[dict] = None) -> dict:
        """推进一个tick，返回结果"""
        if not self.engine or self.engine.current_tick >= len(self.sim_window):
            return {"done": True}

        tick = self.engine.current_tick
        hist = self.engine.current_hist_bar

        # 构建本tick的MarketFeed
        all_bars = self.pre_history + [
            r.__dict__ if hasattr(r, "__dict__") else r
            for r in self.tick_results
        ] + [hist]
        feed = build_feed(hist, tick, all_bars[-60:])

        # ★ 检查事件注入
        event = self.event_injector.check_event(tick)

        # ★ 情绪传染网络
        retail_states = {
            a.agent_id: a.state for a in self.agents
            if a.agent_id.startswith("retail")
        }
        sentiment_boosts = self.sentiment_net.propagate(
            feed.change_pct, retail_states)

        for agent in self.agents:
            if agent.agent_id in sentiment_boosts:
                fear_b, greed_b = sentiment_boosts[agent.agent_id]
                agent.state.fear_level = min(1.0, agent.state.fear_level + fear_b)
                agent.state.greed_level = min(1.0, agent.state.greed_level + greed_b)

        # 各Agent决策（LLM驱动 or 规则引擎fallback）
        orders = []
        self.agent_reasonings = {}
        rng = np.random.default_rng(tick)

        # ★ 推进Agent内部状态（阶段、持仓天数等），与决策路径解耦
        for agent in self.agents:
            if hasattr(agent, 'advance_tick'):
                agent.advance_tick()

        # 日内模式：大部分tick用规则引擎（快），仅每N分钟调LLM
        use_llm = bool(self.llm_client)
        if self.mode == "intraday" and self.llm_client:
            use_llm = (tick % self._llm_interval == 0)

        # ★ 信号强度检测：信号明确时跳过LLM，直接用规则引擎
        signal_clear = False
        if feed.rsi14 is not None and (feed.rsi14 < 20 or feed.rsi14 > 80):
            signal_clear = True
        if abs(feed.change_pct) > 5:
            signal_clear = True

        if use_llm:
            # ★ 决策频率优化：不是每个Agent每tick都需要LLM
            DECISION_FREQ = {
                "main_force": 1,  # 主力：每天决策
                "quant": 2,       # 量化：每2天
                "trend": 3,       # 趋势：每3天
                "hot_money": 1,   # 游资：每天（短线）
                "retail": 1,      # 散户：每天（盯盘频繁）
            }
            agents_this_tick = []
            agents_rule_fallback = []  # 信号明确时用规则引擎的Agent
            for agent in self.agents:
                if agent.agent_id == "main_force":
                    atype = "main_force"
                elif agent.agent_id.startswith("quant"):
                    atype = "quant"
                elif agent.agent_id.startswith("retail"):
                    atype = "retail"
                elif agent.agent_id.startswith("hot_money"):
                    atype = "hot_money"
                else:
                    atype = "trend"
                freq = DECISION_FREQ.get(atype, 1)
                offset = 1 if atype == "retail" else 0
                if (tick + offset) % freq == 0:
                    # 信号明确时，量化/趋势/散户/游资走规则引擎（主力仍用LLM）
                    if signal_clear and atype in ("quant", "trend", "retail", "hot_money"):
                        agents_rule_fallback.append((agent, atype))
                    else:
                        agents_this_tick.append(agent)
                else:
                    self.agent_reasonings[agent.agent_id] = "本日未调仓"

            # 规则引擎处理信号明确的Agent
            for agent, atype in agents_rule_fallback:
                agent_rng = np.random.default_rng(hash(agent.agent_id) & 0xFFFFFFFF)
                decayed_feed = apply_decay(feed, atype, self.feed_history, agent_rng)
                order = agent.decide(decayed_feed, agent.state)
                self.agent_reasonings[agent.agent_id] = "信号明确·规则决策"
                if order:
                    orders.append(order)

            # ★ LLM驱动：并发调用需要决策的Agent（含整体超时保护）
            _llm_timed_out = False
            try:
                llm_decisions = await asyncio.wait_for(
                    decide_all_agents(
                        self.llm_client, agents_this_tick, feed,
                        self.feed_history, timeout=18,
                    ),
                    timeout=25,
                )
            except asyncio.TimeoutError:
                print(f"[LLM] 整体决策超时(tick={tick})，全部回退规则引擎")
                llm_decisions = {}
                _llm_timed_out = True

            for agent in agents_this_tick:
                # 确定Agent类型
                if agent.agent_id == "main_force":
                    _atype = "main_force"
                elif agent.agent_id.startswith("quant"):
                    _atype = "quant"
                elif agent.agent_id.startswith("retail"):
                    _atype = "retail"
                elif agent.agent_id.startswith("hot_money"):
                    _atype = "hot_money"
                else:
                    _atype = "trend"

                if agent.agent_id not in llm_decisions:
                    # LLM未返回决策，回退规则引擎
                    _arng = np.random.default_rng(hash(agent.agent_id) & 0xFFFFFFFF)
                    _dfeed = apply_decay(feed, _atype, self.feed_history, _arng)
                    _order = agent.decide(_dfeed, agent.state)
                    _label = "LLM超时·规则决策" if _llm_timed_out else "LLM无响应·规则决策"
                    self.agent_reasonings[agent.agent_id] = _label
                    if _order:
                        orders.append(_order)
                    continue

                order, reasoning = llm_decisions[agent.agent_id]

                # ★ LLM返回HOLD时，给规则引擎一个机会（50%概率回退）
                if order is None and rng.random() < 0.5:
                    _arng = np.random.default_rng(hash(agent.agent_id) & 0xFFFFFFFF)
                    _dfeed = apply_decay(feed, _atype, self.feed_history, _arng)
                    _order = agent.decide(_dfeed, agent.state)
                    if _order:
                        order = _order
                        reasoning = f"{reasoning}→规则补充"

                self.agent_reasonings[agent.agent_id] = reasoning

                # 事件影响调节
                if order and event:
                    event_impact = self.event_injector.get_active_impact(_atype)
                    if ((event_impact < -0.3 and order.direction == "BUY")
                            or (event_impact > 0.3 and order.direction == "SELL")):
                        if rng.random() < abs(event_impact) * 0.5:
                            order = None

                if order:
                    orders.append(order)
        else:
            # 规则引擎fallback（无API Key时）
            for agent in self.agents:
                if agent.agent_id == "main_force":
                    atype = "main_force"
                elif agent.agent_id.startswith("quant"):
                    atype = "quant"
                elif agent.agent_id.startswith("retail"):
                    atype = "retail"
                elif agent.agent_id.startswith("hot_money"):
                    atype = "hot_money"
                else:
                    atype = "trend"

                agent_rng = np.random.default_rng(hash(agent.agent_id) & 0xFFFFFFFF)
                decayed_feed = apply_decay(feed, atype, self.feed_history, agent_rng)
                order = agent.decide(decayed_feed, agent.state)
                self.agent_reasonings[agent.agent_id] = "规则引擎决策"

                if order and event:
                    event_impact = self.event_injector.get_active_impact(atype)
                    if ((event_impact < -0.3 and order.direction == "BUY")
                            or (event_impact > 0.3 and order.direction == "SELL")):
                        if rng.random() < abs(event_impact) * 0.5:
                            order = None

                if order:
                    orders.append(order)

        # 玩家订单
        if player_order_dict and player_order_dict.get("direction"):
            player_order = Order(
                agent_id="player",
                direction=player_order_dict["direction"],
                price=player_order_dict.get("price", hist["close"]),
                volume=player_order_dict.get("volume", 1),
                order_type=player_order_dict.get("order_type", "MARKET"),
            )
            orders.append(player_order)

            self.player_profiler.record_trade(
                tick, player_order.direction, player_order.price,
                player_order.volume, {
                    "change_pct": feed.change_pct,
                    "large_order_signal": feed.large_order_signal,
                    "sentiment_score": feed.sentiment_score,
                })

        self.player_profiler.record_market_state(tick, {
            "close": feed.close, "change_pct": feed.change_pct})

        # 撮合
        result = self.engine.process_tick(orders)
        self.feed_history.append(feed)
        self.tick_results.append(result)

        # ★ 决策来源日志
        mf = next((a for a in self.agents if a.agent_id == "main_force"), None)
        mf_phase = f"{mf.phase}(day{mf.phase_tick})" if mf else "?"
        decision_log = []
        for aid, reason in sorted(self.agent_reasonings.items()):
            traded = any(t.agent_id == aid for t in result.trades)
            mark = "✓" if traded else "·"
            decision_log.append(f"{aid}={mark}{reason[:12]}")
        print(f"[Tick {tick}] 主力阶段={mf_phase} | {' '.join(decision_log)}")

        # 通知各Agent
        for agent in self.agents:
            agent_trades = [t for t in result.trades
                            if t.agent_id == agent.agent_id]
            if agent_trades:
                t = agent_trades[0]
                agent.observe(feed, t.volume, t.price, t.direction)
            else:
                agent.observe(feed, 0, 0, "")

        # 检查旁白（异步，不阻塞tick返回）
        narration_text = ""
        if self._pending_narration:
            narration_text = self._pending_narration
            self._pending_narration = ""

        should_narrate, reason = self.narrator.should_narrate(
            feed, self.feed_history[:-1])
        if should_narrate and self.llm_client:
            mf_agent = next(a for a in self.agents
                            if a.agent_id == "main_force")
            player_stats = self.get_player_stats()

            async def _gen_narration():
                try:
                    text = await self.narrator.generate_narration(
                        feed, reason,
                        mf_agent.phase,
                        player_stats["total_return_pct"] / 100,
                    )
                    self._pending_narration = text
                    self.narrations.append({
                        "tick": result.tick,
                        "reason": reason,
                        "text": text,
                    })
                except Exception:
                    pass

            asyncio.create_task(_gen_narration())

        return {
            "tick_result": self._serialize_result(result, feed),
            "player_stats": self.get_player_stats(),
            "narration": narration_text,
            "event": {
                "title": event.title,
                "description": event.description,
                "impact": event.impact_direction,
                "severity": event.severity,
            } if event else None,
            "contagion": self.sentiment_net.get_contagion_stats(),
            "done": self.engine.current_tick >= len(self.sim_window),
        }

    async def step_multi(self, n: int, player_order_dict: Optional[dict] = None) -> dict:
        """批量推进n个tick，玩家在快进期间自动HOLD。返回所有tick结果。"""
        results = []
        for i in range(n):
            order = player_order_dict if i == 0 else None
            r = await self.step(order)
            results.append(r)
            if r.get("done"):
                break
        return {
            "ticks": results,
            "count": len(results),
        }

    def get_player_stats(self) -> dict:
        pos = self.engine.agent_positions.get("player", 0)
        cash = self.engine.agent_cash.get("player", self.player_cash)
        cur_price = self.tick_results[-1].close if self.tick_results else 0
        market_val = pos * cur_price
        total = cash + market_val
        ret_pct = (total - self.player_cash) / self.player_cash * 100

        bah_ret = 0.0
        if len(self.tick_results) > 1:
            start_p = self.tick_results[0].open
            end_p = self.tick_results[-1].close
            bah_ret = (end_p - start_p) / start_p * 100

        return {
            "cash": round(cash, 2),
            "shares": pos,
            "market_value": round(market_val, 2),
            "total_value": round(total, 2),
            "total_return_pct": round(ret_pct, 2),
            "vs_buyhold_pct": round(ret_pct - bah_ret, 2),
            "initial_cash": self.player_cash,
        }

    def get_reveal_data(self) -> dict:
        """结算时揭秘主力行为全过程"""
        mf = next((a for a in self.agents if a.agent_id == "main_force"), None)
        agent_returns = {
            agent.agent_id: self._calc_agent_return(agent)
            for agent in self.agents
        }

        player_stats = self.get_player_stats()
        behavior_report = self.player_profiler.generate_report(
            player_return=player_stats["total_return_pct"],
            agent_returns=agent_returns,
            buyhold_return=(player_stats.get("vs_buyhold_pct", 0)
                            + player_stats["total_return_pct"]),
        )

        # Agent准确性验证
        agent_validation = self._compute_agent_validation(agent_returns)

        return {
            "main_force_phase_history": [
                {"tick": i, "phase": getattr(r, "mf_phase", "?")}
                for i, r in enumerate(self.tick_results)
            ] if mf else [],
            "narrations": self.narrations,
            "agent_final_returns": agent_returns,
            "agent_validation": agent_validation,
            "behavior_report": {
                "overall_grade": behavior_report.overall_grade,
                "behavioral_type": behavior_report.behavioral_type,
                "weakness_summary": behavior_report.weakness_summary,
                "advice": behavior_report.advice,
                "scores": {
                    "处置效应": behavior_report.disposition_score,
                    "损失厌恶": behavior_report.loss_aversion_score,
                    "过度自信": behavior_report.overconfidence_score,
                    "锚定效应": behavior_report.anchoring_score,
                    "羊群效应": behavior_report.herding_score,
                    "近因效应": behavior_report.recency_score,
                },
                "vs_random": behavior_report.vs_random_pct,
                "vs_buyhold": behavior_report.vs_buyhold_pct,
                "vs_best_agent": behavior_report.vs_best_agent_pct,
            },
            "contagion_final": self.sentiment_net.get_contagion_stats(),
            "events_timeline": [
                {"tick": t, "title": e.title}
                for t, e in self.event_injector.event_schedule.items()
            ],
            "equity_curve": self._build_equity_curve(),
            "player_stats": player_stats,
        }

    def _build_equity_curve(self) -> list:
        """构建权益曲线：玩家 vs 持有不动"""
        curve = []
        if not self.tick_results:
            return curve
        start_price = self.tick_results[0].open
        for i, r in enumerate(self.tick_results):
            pos = self.engine.agent_positions.get("player", 0)
            cash = self.engine.agent_cash.get("player", self.player_cash)
            player_equity = cash + pos * r.close
            buyhold_equity = self.player_cash * (r.close / start_price)
            curve.append({
                "tick": i,
                "date": r.date,
                "player": round(player_equity, 0),
                "buyhold": round(buyhold_equity, 0),
            })
        return curve

    def _calc_agent_return(self, agent) -> float:
        pos = self.engine.agent_positions.get(agent.agent_id, 0)
        cash = self.engine.agent_cash.get(agent.agent_id, 0)
        init = agent.state.initial_cash
        cur_p = self.tick_results[-1].close if self.tick_results else 0
        final = cash + pos * cur_p
        return round((final - init) / (init + 1e-6) * 100, 2)

    def _compute_agent_validation(self, agent_returns: dict) -> dict:
        """
        Agent准确性验证：
        - 各类型收益率对比
        - vs 持有不动
        - vs 随机策略（模拟）
        - 胜率统计
        """
        if not self.tick_results or len(self.tick_results) < 2:
            return {}

        start_p = self.tick_results[0].open
        end_p = self.tick_results[-1].close
        bah_ret = (end_p - start_p) / start_p * 100

        # 按类型分组
        type_returns: dict = {}
        for aid, ret in agent_returns.items():
            if aid == "main_force":
                atype = "主力"
            elif aid.startswith("quant"):
                atype = "量化"
            elif aid.startswith("trend"):
                atype = "趋势"
            elif aid.startswith("retail"):
                atype = "散户"
            elif aid.startswith("hot_money"):
                atype = "游资"
            else:
                continue
            type_returns.setdefault(atype, []).append(ret)

        # 计算每种类型平均收益
        type_avg = {k: round(np.mean(v), 2) for k, v in type_returns.items()}

        # 模拟随机策略（简单的随机买卖）
        rng = np.random.default_rng(123)
        random_returns = []
        for _ in range(100):
            cash = self.player_cash
            pos = 0
            for r in self.tick_results:
                action = rng.choice(["BUY", "SELL", "HOLD", "HOLD", "HOLD"])
                if action == "BUY" and cash > r.close * 100:
                    lots = rng.integers(1, max(2, int(cash * 0.2 / (r.close * 100 + 1))))
                    pos += lots * 100
                    cash -= lots * 100 * r.close
                elif action == "SELL" and pos >= 100:
                    lots = rng.integers(1, max(2, pos // 100))
                    pos -= lots * 100
                    cash += lots * 100 * r.close
            final = cash + pos * end_p
            random_returns.append((final - self.player_cash) / self.player_cash * 100)

        random_avg = round(float(np.mean(random_returns)), 2)

        # 判定Agent有效性 — 按类型名作key，方便前端 Object.entries 遍历
        result = {}
        for atype, avg in type_avg.items():
            beat_random = avg > random_avg
            beat_bah = avg > bah_ret
            grade = "优秀" if beat_random and beat_bah else ("合格" if beat_random or beat_bah else "待改进")
            result[atype] = {
                "avg_return": avg,
                "buyhold_return": round(bah_ret, 2),
                "random_avg": random_avg,
                "vs_buyhold": round(avg - bah_ret, 2),
                "vs_random": round(avg - random_avg, 2),
                "grade": grade,
                "summary": f"Agent均值: {avg:.1f}% | 买入持有: {bah_ret:.1f}% | 随机均值: {random_avg:.1f}%",
            }

        return result

    def _build_stock_summary(self, df) -> dict:
        closes = df["close"].values
        returns = np.diff(closes) / closes[:-1]
        return {
            "name": self.stock_info.get("name", self.symbol),
            "symbol": self.symbol,
            "annual_return": (closes[-1] - closes[0]) / closes[0],
            "daily_vol": float(np.std(returns)),
            "hurst": self.params.trend_strength,
            "main_force_ratio": self.params.main_force_ratio,
            "price_low": float(closes.min()),
            "price_high": float(closes.max()),
            "current_price": float(closes[-1]),
            "retail_lag": self.params.retail_momentum_lag,
            "panic_threshold": self.params.panic_sell_threshold,
        }

    def _serialize_result(self, result, feed) -> dict:
        # 构建Agent摘要（含LLM决策理由）
        agent_summary = []
        for agent in self.agents:
            aid = agent.agent_id
            # 判断本轮操作
            agent_trades = [t for t in result.trades if t.agent_id == aid]
            if agent_trades:
                t = agent_trades[0]
                action = t.direction
                volume = t.volume
            else:
                action = "HOLD"
                volume = 0

            # 确定类型标签
            if aid == "main_force":
                label = "主力"
                atype = "main_force"
            elif aid.startswith("quant"):
                label = f"量化{aid[-1]}"
                atype = "quant"
            elif aid.startswith("trend"):
                label = f"趋势{aid[-1]}"
                atype = "trend"
            elif aid.startswith("retail"):
                label = f"散户{aid.split('_')[1]}"
                atype = "retail"
            elif aid.startswith("hot_money"):
                label = f"游资{aid.split('_')[-1]}"
                atype = "hot_money"
            else:
                label = aid
                atype = "unknown"

            reasoning = self.agent_reasonings.get(aid, "")
            # 决策来源分类
            decision_source = "rule"  # 默认规则引擎
            if "LLM" in reasoning or "超时" in reasoning:
                decision_source = "llm_timeout"
            elif "规则" in reasoning or "信号" in reasoning:
                decision_source = "rule"
            elif reasoning and "未调仓" not in reasoning:
                decision_source = "llm"

            # 主力的reasoning做模糊处理（保持博弈性）
            if atype == "main_force" and reasoning:
                reasoning = reasoning[:8] + "..." if len(reasoning) > 8 else reasoning

            pos = self.engine.agent_positions.get(aid, 0)

            # 主力阶段信息
            phase_info = None
            if atype == "main_force":
                phase_names = {"accumulate": "吸筹", "washout": "洗盘", "pump": "拉升", "dump": "出货"}
                phase_info = phase_names.get(agent.phase, agent.phase)

            agent_summary.append({
                "id": aid,
                "label": label,
                "type": atype,
                "action": action,
                "volume": volume,
                "position": pos,
                "reasoning": reasoning,
                "decision_source": decision_source,
                "phase": phase_info,
            })

        return {
            "tick": result.tick,
            "date": result.date if self.mode == "intraday" else str(result.date)[:10],
            "hist_close": result.hist_close,
            "open": result.open,
            "high": result.high,
            "low": result.low,
            "close": result.close,
            "volume": result.volume,
            "change_pct": feed.change_pct,
            "net_pressure": result.net_pressure,
            "large_order_signal": feed.large_order_signal,
            "sentiment": feed.sentiment_score,
            "trades_count": len(result.trades),
            "ma5": feed.ma5,
            "ma10": feed.ma10,
            "ma20": feed.ma20,
            "agent_positions": {
                k: v for k, v in result.agent_positions.items()
                if k == "player"
            },
            "agent_summary": agent_summary,
            # 增强情绪指标
            "sentiment_detail": {
                "fear_ratio": self.sentiment_net.get_contagion_stats()["fear_ratio"] if self.sentiment_net else 0,
                "greed_ratio": self.sentiment_net.get_contagion_stats()["greed_ratio"] if self.sentiment_net else 0,
                "avg_fear": np.mean([a.state.fear_level for a in self.agents if a.agent_id.startswith("retail")]) if self.agents else 0,
                "avg_greed": np.mean([a.state.greed_level for a in self.agents if a.agent_id.startswith("retail")]) if self.agents else 0,
                "net_sentiment": feed.sentiment_score,
                "sentiment_impact": "恐慌蔓延" if feed.sentiment_score < -0.3 else ("贪婪膨胀" if feed.sentiment_score > 0.3 else "中性"),
            },
        }

    # ── 存档序列化 ──
    def serialize(self) -> dict:
        """序列化当前会话状态为可JSON化的dict"""
        tick_data = []
        for r in self.tick_results:
            tick_data.append({
                "tick": r.tick, "date": str(r.date),
                "open": r.open, "high": r.high, "low": r.low, "close": r.close,
                "volume": r.volume, "hist_close": r.hist_close,
                "net_pressure": r.net_pressure,
            })

        return {
            "symbol": self.symbol,
            "stock_name": self.stock_info.get("name", self.symbol),
            "sim_days": self.sim_days,
            "player_cash": self.player_cash,
            "config_raw": self.config_raw,
            "current_tick": self.engine.current_tick if self.engine else 0,
            "player_return_pct": self.get_player_stats().get("total_return_pct", 0),
            "tick_results": tick_data,
            "agent_positions": dict(self.engine.agent_positions) if self.engine else {},
            "agent_cash": dict(self.engine.agent_cash) if self.engine else {},
            "narrations": self.narrations,
            "history_bars": self.history_bars,
            "sim_window": self.sim_window,
            "pre_history": self.pre_history,
            "stock_info": self.stock_info,
            "params": {
                "alpha": self.params.alpha,
                "beta": self.params.beta,
                "daily_volatility": self.params.daily_volatility,
                "trend_strength": self.params.trend_strength,
                "main_force_ratio": self.params.main_force_ratio,
                "retail_momentum_lag": self.params.retail_momentum_lag,
                "panic_sell_threshold": self.params.panic_sell_threshold,
            } if self.params else {},
        }

    @classmethod
    def deserialize(cls, data: dict) -> "SimSession":
        """从存档数据恢复会话"""
        config = data.get("config_raw", {})
        s = cls(config)
        s.stock_info = data.get("stock_info", {})
        s.history_bars = data.get("history_bars", [])
        s.sim_window = data.get("sim_window", [])
        s.pre_history = data.get("pre_history", [])
        s.narrations = data.get("narrations", [])

        # 恢复参数
        from backend.data.calibrator import MarketParams
        p = data.get("params", {})
        if p:
            s.params = MarketParams(
                alpha=p.get("alpha", 0.85),
                beta=p.get("beta", 0.12),
                daily_volatility=p.get("daily_volatility", 0.025),
                trend_strength=p.get("trend_strength", 0.5),
                main_force_ratio=p.get("main_force_ratio", 0.3),
                retail_momentum_lag=p.get("retail_momentum_lag", 2),
                panic_sell_threshold=p.get("panic_sell_threshold", -0.05),
            )

        # 恢复引擎
        if s.sim_window:
            s.engine = MatchingEngine(s.sim_window, s.params)
            s.engine.current_tick = data.get("current_tick", 0)
            s.engine.agent_positions = data.get("agent_positions", {})
            s.engine.agent_cash = data.get("agent_cash", {})

        # 恢复tick结果
        from backend.engine.matching_engine import TickResult
        for td in data.get("tick_results", []):
            tr = TickResult(
                tick=td["tick"], date=td["date"],
                hist_close=td["hist_close"],
                open=td["open"], high=td["high"],
                low=td["low"], close=td["close"],
                volume=td["volume"], trades=[],
                agent_positions={}, agent_cash={},
                net_pressure=td.get("net_pressure", 0),
            )
            s.tick_results.append(tr)

        # 重建Agent（使用默认personality）
        rng = random.Random(42)
        ac = s.agent_cfg
        float_shares = s.stock_info.get("float_shares", 5_000_000_000)

        s.personalities = {
            k: AgentPersonality()
            for k in ["main_force", "quant_hft", "trend", "retail"]
        }

        mf_p = s.personalities["main_force"]
        mf_p.aggression = ac.get("mf_aggression", 0.5)
        mf = MainForceAgent("main_force", 150_000_000, mf_p, int(float_shares), seed=1)
        s.agents.append(mf)

        quant_count = ac.get("quant_count", 2)
        for i in range(quant_count):
            q = QuantHFTAgent(f"quant_{i}", 30_000_000, s.personalities["quant_hft"], seed=10 + i)
            s.agents.append(q)

        trend_count = ac.get("trend_count", 2)
        for i in range(trend_count):
            t = TrendFollowerAgent(f"trend_{i}", 20_000_000, s.personalities["trend"], seed=50 + i)
            s.agents.append(t)

        retail_count = ac.get("retail_count", 10)
        for i in range(retail_count):
            p = AgentPersonality()
            cash = rng.randint(30_000, 300_000)
            r = RetailCrowdAgent(f"retail_{i}", cash, p, seed=100 + i)
            s.agents.append(r)

        # 恢复组件
        s.event_injector = EventInjector(s.sim_days, seed=42)
        retail_ids = [a.agent_id for a in s.agents if a.agent_id.startswith("retail")]
        s.sentiment_net = SentimentNetwork(retail_ids, seed=42)
        s.player_profiler = PlayerProfiler()
        s.narrator = LLMNarrator(None, s.personalities)

        if s.api_key:
            s.llm_client = LLMClient(api_key=s.api_key, base_url=s.base_url, model=s.model)
            s.narrator = LLMNarrator(s.llm_client, s.personalities)

        return s

    def get_resume_info(self) -> dict:
        """恢复存档后返回的状态信息"""
        market_data = []
        for r in self.tick_results:
            date_str = str(r.date) if self.mode == "intraday" else str(r.date)[:10]
            market_data.append({
                "tick": r.tick, "date": date_str,
                "open": r.open, "high": r.high,
                "low": r.low, "close": r.close,
                "volume": r.volume,
                "change_pct": round((r.close - r.hist_close) / (r.hist_close + 1e-9) * 100, 2),
            })

        return {
            "stock_info": self.stock_info,
            "sim_days": self.sim_days,
            "current_tick": self.engine.current_tick if self.engine else 0,
            "market_data": market_data,
            "player_stats": self.get_player_stats() if self.tick_results else None,
            "narrations": self.narrations,
        }
