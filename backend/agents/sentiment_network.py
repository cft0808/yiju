"""
散户情绪传染网络。
基于SIS传染模型 + 小世界网络拓扑，让恐慌/贪婪在散户间传播。
核心创新：情绪不是全局变量，而是沿网络边传播的局部状态。
"""
import numpy as np
from typing import Dict, List, Tuple

from backend.agents.base import PrivateState


class SentimentNetwork:
    """
    小世界网络上的情绪传染模型。

    每个散户节点有两个情绪状态：
    - fear_infected:  是否处于恐慌传染状态
    - greed_infected: 是否处于贪婪传染状态

    传染规则（每tick执行）：
    - 恐慌传染率 β_fear  = 基础率 × (当日跌幅/3%)²
    - 贪婪传染率 β_greed = 基础率 × (当日涨幅/3%)²
    - 自然恢复率 γ = 0.15（每天15%概率自行冷静）
    - 传染只沿网络边发生，不是全局广播
    """

    def __init__(self, agent_ids: List[str], seed: int = 42):
        self._rng = np.random.default_rng(seed)
        self.agent_ids = agent_ids
        self.n = len(agent_ids)

        # 构建 Watts-Strogatz 小世界网络（k=4近邻，p=0.3重连概率）
        self.adjacency = self._build_small_world(k=4, p=0.3)

        # 传染状态
        self.fear_infected: Dict[str, bool] = {a: False for a in agent_ids}
        self.greed_infected: Dict[str, bool] = {a: False for a in agent_ids}

        # 传染参数
        self.base_beta = 0.25   # 基础传染率
        self.gamma = 0.15       # 自然恢复率

    def _build_small_world(self, k: int = 4, p: float = 0.3) -> Dict[str, List[str]]:
        """Watts-Strogatz 小世界网络生成"""
        adj: Dict[str, List[str]] = {a: [] for a in self.agent_ids}
        ids = self.agent_ids

        # 先构建环形邻居
        for i, a in enumerate(ids):
            for j in range(1, k // 2 + 1):
                neighbor = ids[(i + j) % self.n]
                if neighbor not in adj[a]:
                    adj[a].append(neighbor)
                    adj[neighbor].append(a)

        # 以概率p重连
        for i, a in enumerate(ids):
            for j in range(len(adj[a])):
                if self._rng.random() < p:
                    candidates = [x for x in ids if x != a and x not in adj[a]]
                    if candidates:
                        new_neighbor = self._rng.choice(candidates)
                        old_neighbor = adj[a][j]
                        adj[a][j] = new_neighbor
                        if a in adj[old_neighbor]:
                            adj[old_neighbor].remove(a)
                        adj[new_neighbor].append(a)

        return adj

    def propagate(self, change_pct: float,
                  agent_states: Dict[str, PrivateState]) -> Dict[str, Tuple[float, float]]:
        """
        每tick调用一次，执行一轮情绪传染。
        返回: {agent_id: (fear_boost, greed_boost)} 用于叠加到Agent心理状态。
        """
        fear_beta = self.base_beta * (max(0, -change_pct) / 3.0) ** 2
        greed_beta = self.base_beta * (max(0, change_pct) / 3.0) ** 2

        new_fear = dict(self.fear_infected)
        new_greed = dict(self.greed_infected)

        for agent_id in self.agent_ids:
            state = agent_states.get(agent_id)

            # 自然恢复
            if self.fear_infected[agent_id] and self._rng.random() < self.gamma:
                new_fear[agent_id] = False
            if self.greed_infected[agent_id] and self._rng.random() < self.gamma:
                new_greed[agent_id] = False

            # 自身亏损触发恐慌（内生感染）
            if state and state.unrealized_pnl < -0.05:
                if self._rng.random() < 0.3:
                    new_fear[agent_id] = True

            # 自身浮盈触发贪婪（内生感染）
            if state and state.unrealized_pnl > 0.08:
                if self._rng.random() < 0.2:
                    new_greed[agent_id] = True

            # 邻居传染
            neighbors = self.adjacency.get(agent_id, [])
            infected_fear_neighbors = sum(
                1 for n in neighbors if self.fear_infected.get(n, False))
            infected_greed_neighbors = sum(
                1 for n in neighbors if self.greed_infected.get(n, False))

            if not self.fear_infected[agent_id] and len(neighbors) > 0:
                p_infect = fear_beta * infected_fear_neighbors / len(neighbors)
                if self._rng.random() < p_infect:
                    new_fear[agent_id] = True

            if not self.greed_infected[agent_id] and len(neighbors) > 0:
                p_infect = greed_beta * infected_greed_neighbors / len(neighbors)
                if self._rng.random() < p_infect:
                    new_greed[agent_id] = True

        self.fear_infected = new_fear
        self.greed_infected = new_greed

        # 输出每个Agent的情绪加成
        boosts: Dict[str, Tuple[float, float]] = {}
        for agent_id in self.agent_ids:
            fear_boost = 0.25 if self.fear_infected[agent_id] else 0.0
            greed_boost = 0.20 if self.greed_infected[agent_id] else 0.0
            boosts[agent_id] = (fear_boost, greed_boost)

        return boosts

    def get_contagion_stats(self) -> dict:
        """返回当前传染状态摘要，供前端可视化"""
        n = max(1, self.n)
        return {
            "fear_ratio": sum(self.fear_infected.values()) / n,
            "greed_ratio": sum(self.greed_infected.values()) / n,
            "network_edges": sum(len(v) for v in self.adjacency.values()) // 2,
        }
