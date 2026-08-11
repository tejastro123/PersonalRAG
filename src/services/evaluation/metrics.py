from dataclasses import dataclass, field


@dataclass
class RetrievalMetrics:
    recall_at_1: float = 0.0
    recall_at_5: float = 0.0
    recall_at_10: float = 0.0
    precision_at_5: float = 0.0
    mrr: float = 0.0
    ndcg_at_5: float = 0.0
    ndcg_at_10: float = 0.0

    def to_dict(self) -> dict:
        return {
            "recall@1": self.recall_at_1,
            "recall@5": self.recall_at_5,
            "recall@10": self.recall_at_10,
            "precision@5": self.precision_at_5,
            "mrr": self.mrr,
            "ndcg@5": self.ndcg_at_5,
            "ndcg@10": self.ndcg_at_10,
        }


@dataclass
class GenerationMetrics:
    factuality: float = 0.0
    groundedness: float = 0.0
    citation_correctness: float = 0.0
    completeness: float = 0.0
    instruction_following: float = 0.0

    def to_dict(self) -> dict:
        return {
            "factuality": self.factuality,
            "groundedness": self.groundedness,
            "citation_correctness": self.citation_correctness,
            "completeness": self.completeness,
            "instruction_following": self.instruction_following,
        }


@dataclass
class AgentMetrics:
    tool_selection_accuracy: float = 0.0
    tool_arg_correctness: float = 0.0
    task_completion_rate: float = 0.0
    safety_violation_rate: float = 0.0
    avg_steps_to_complete: float = 0.0

    def to_dict(self) -> dict:
        return {
            "tool_selection_accuracy": self.tool_selection_accuracy,
            "tool_arg_correctness": self.tool_arg_correctness,
            "task_completion_rate": self.task_completion_rate,
            "safety_violation_rate": self.safety_violation_rate,
            "avg_steps_to_complete": self.avg_steps_to_complete,
        }


@dataclass
class ProductionMetrics:
    p50_latency_ms: float = 0.0
    p95_latency_ms: float = 0.0
    p99_latency_ms: float = 0.0
    error_rate: float = 0.0
    retry_rate: float = 0.0
    requests_per_minute: float = 0.0

    def to_dict(self) -> dict:
        return {
            "p50_latency_ms": self.p50_latency_ms,
            "p95_latency_ms": self.p95_latency_ms,
            "p99_latency_ms": self.p99_latency_ms,
            "error_rate": self.error_rate,
            "retry_rate": self.retry_rate,
            "requests_per_minute": self.requests_per_minute,
        }


@dataclass
class EvaluationResult:
    evaluation_id: str
    dataset_name: str
    retrieval: RetrievalMetrics = field(default_factory=RetrievalMetrics)
    generation: GenerationMetrics = field(default_factory=GenerationMetrics)
    agent: AgentMetrics = field(default_factory=AgentMetrics)
    production: ProductionMetrics = field(default_factory=ProductionMetrics)
    total_samples: int = 0
    timestamp: str = ""

    def to_dict(self) -> dict:
        return {
            "evaluation_id": self.evaluation_id,
            "dataset_name": self.dataset_name,
            "retrieval": self.retrieval.to_dict(),
            "generation": self.generation.to_dict(),
            "agent": self.agent.to_dict(),
            "production": self.production.to_dict(),
            "total_samples": self.total_samples,
            "timestamp": self.timestamp,
        }


class EvaluationMetrics:
    @staticmethod
    def compute_recall(retrieved: list, relevant: list, k: int) -> float:
        if not relevant:
            return 0.0
        retrieved_k = retrieved[:k]
        relevant_found = len(set(retrieved_k) & set(relevant))
        return relevant_found / len(relevant)

    @staticmethod
    def compute_precision(retrieved: list, relevant: list, k: int) -> float:
        if not retrieved:
            return 0.0
        retrieved_k = retrieved[:k]
        relevant_found = len(set(retrieved_k) & set(relevant))
        return relevant_found / len(retrieved_k)

    @staticmethod
    def compute_mrr(retrieved: list, relevant: list) -> float:
        for i, item in enumerate(retrieved):
            if item in relevant:
                return 1.0 / (i + 1)
        return 0.0

    @staticmethod
    def compute_ndcg(retrieved: list, relevant: list, k: int) -> float:
        dcg = 0.0
        for i, item in enumerate(retrieved[:k]):
            if item in relevant:
                dcg += 1.0 / (i + 1)

        ideal_len = min(len(relevant), k)
        idcg = sum(1.0 / (i + 1) for i in range(ideal_len))

        return dcg / idcg if idcg > 0 else 0.0
