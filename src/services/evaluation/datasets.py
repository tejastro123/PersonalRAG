import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


@dataclass
class EvaluationSample:
    question: str
    expected_answer: str
    expected_evidence: list[str] = field(default_factory=list)
    required_citations: list[str] = field(default_factory=list)
    difficulty: str = "medium"
    category: str = "general"
    metadata: dict = field(default_factory=dict)


@dataclass
class EvaluationDataset:
    name: str
    description: str
    samples: list[EvaluationSample]
    version: str = "1.0"
    created_at: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "sample_count": len(self.samples),
            "created_at": self.created_at,
        }


SAMPLE_DATASETS: dict[str, EvaluationDataset] = {
    "retrieval_basic": EvaluationDataset(
        name="retrieval_basic",
        description="Basic retrieval evaluation with known answers",
        samples=[
            EvaluationSample(
                question="What is the main topic of document X?",
                expected_answer="The main topic is...",
                expected_evidence=["doc_x"],
                difficulty="easy",
                category="retrieval",
            ),
        ],
    ),
    "generation_factual": EvaluationDataset(
        name="generation_factual",
        description="Factual generation evaluation",
        samples=[
            EvaluationSample(
                question="Summarize the key findings from the research",
                expected_answer="The key findings are...",
                expected_evidence=["research_doc"],
                required_citations=["research_doc"],
                difficulty="medium",
                category="generation",
            ),
        ],
    ),
    "agent_tool_use": EvaluationDataset(
        name="agent_tool_use",
        description="Agent tool selection and execution",
        samples=[
            EvaluationSample(
                question="Find all documents about project Alpha",
                expected_answer="Found 5 documents about project Alpha",
                expected_evidence=["search_knowledge"],
                difficulty="easy",
                category="agent",
            ),
        ],
    ),
}


class DatasetManager:
    def __init__(self):
        self._datasets: dict[str, EvaluationDataset] = dict(SAMPLE_DATASETS)

    def register(self, dataset: EvaluationDataset):
        self._datasets[dataset.name] = dataset
        logger.info("dataset_registered", name=dataset.name, samples=len(dataset.samples))

    def get(self, name: str) -> EvaluationDataset | None:
        return self._datasets.get(name)

    def list_datasets(self) -> list[dict]:
        return [ds.to_dict() for ds in self._datasets.values()]

    def create_from_dict(self, name: str, data: dict) -> EvaluationDataset:
        samples = [
            EvaluationSample(
                question=s["question"],
                expected_answer=s.get("expected_answer", ""),
                expected_evidence=s.get("expected_evidence", []),
                required_citations=s.get("required_citations", []),
                difficulty=s.get("difficulty", "medium"),
                category=s.get("category", "general"),
                metadata=s.get("metadata", {}),
            )
            for s in data.get("samples", [])
        ]

        dataset = EvaluationDataset(
            name=name,
            description=data.get("description", ""),
            samples=samples,
            version=data.get("version", "1.0"),
            created_at=datetime.utcnow().isoformat(),
        )

        self.register(dataset)
        return dataset


dataset_manager = DatasetManager()
