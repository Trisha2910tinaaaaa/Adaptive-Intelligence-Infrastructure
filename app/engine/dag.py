"""Dependency-aware workflow DAG (NetworkX) with topological execution levels."""
from __future__ import annotations

import networkx as nx

from .types import SubtaskSpec


class WorkflowDAG:
    def __init__(self, specs: list[SubtaskSpec]):
        self.graph = nx.DiGraph()
        for spec in specs:
            self.graph.add_node(spec.key)
        for spec in specs:
            for dep in spec.depends_on:
                if dep not in self.graph:
                    raise ValueError(f"Subtask {spec.key} depends on unknown node {dep}")
                self.graph.add_edge(dep, spec.key)
        if not nx.is_directed_acyclic_graph(self.graph):
            raise ValueError("Workflow contains a cycle")

    def levels(self) -> list[list[str]]:
        """Nodes grouped so every node's dependencies are in an earlier level (parallelisable groups)."""
        return [sorted(level) for level in nx.topological_generations(self.graph)]

    def descendants(self, key: str) -> set[str]:
        return nx.descendants(self.graph, key)

    def to_dict(self) -> dict:
        return {"nodes": list(self.graph.nodes), "edges": [list(e) for e in self.graph.edges],
                "levels": self.levels()}
