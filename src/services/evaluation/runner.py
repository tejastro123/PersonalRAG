import time
import uuid
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.evaluation.datasets import EvaluationDataset, EvaluationSample, dataset_manager
from src.services.evaluation.metrics import EvaluationMetrics, EvaluationResult, RetrievalMetrics, GenerationMetrics

logger = structlog.get_logger(__name__)


class EvaluationRunner:
    async def run_retrieval_eval(
        self,
        db: AsyncSession,
        workspace_id: str,
        dataset_name: str,
    ) -> EvaluationResult:
        dataset = dataset_manager.get(dataset_name)
        if not dataset:
            raise ValueError(f"Dataset not found: {dataset_name}")

        from src.services.retrieval import retriever

        recalls_1 = []
        recalls_5 = []
        recalls_10 = []
        precisions_5 = []
        mrrs = []
        ndcgs_5 = []
        ndcgs_10 = []

        for sample in dataset.samples:
            results = await retriever.retrieve(db, workspace_id, sample.question, top_k=10)
            retrieved_ids = [str(r.chunk_id) for r in results]
            relevant_ids = sample.expected_evidence

            metrics = EvaluationMetrics()
            recalls_1.append(metrics.compute_recall(retrieved_ids, relevant_ids, 1))
            recalls_5.append(metrics.compute_recall(retrieved_ids, relevant_ids, 5))
            recalls_10.append(metrics.compute_recall(retrieved_ids, relevant_ids, 10))
            precisions_5.append(metrics.compute_precision(retrieved_ids, relevant_ids, 5))
            mrrs.append(metrics.compute_mrr(retrieved_ids, relevant_ids))
            ndcgs_5.append(metrics.compute_ndcg(retrieved_ids, relevant_ids, 5))
            ndcgs_10.append(metrics.compute_ndcg(retrieved_ids, relevant_ids, 10))

        n = len(dataset.samples) or 1

        result = EvaluationResult(
            evaluation_id=str(uuid.uuid4()),
            dataset_name=dataset_name,
            retrieval=RetrievalMetrics(
                recall_at_1=sum(recalls_1) / n,
                recall_at_5=sum(recalls_5) / n,
                recall_at_10=sum(recalls_10) / n,
                precision_at_5=sum(precisions_5) / n,
                mrr=sum(mrrs) / n,
                ndcg_at_5=sum(ndcgs_5) / n,
                ndcg_at_10=sum(ndcgs_10) / n,
            ),
            total_samples=len(dataset.samples),
            timestamp=datetime.utcnow().isoformat(),
        )

        logger.info(
            "retrieval_eval_complete",
            dataset=dataset_name,
            recall_at_5=result.retrieval.recall_at_5,
        )

        return result

    async def run_generation_eval(
        self,
        db: AsyncSession,
        workspace_id: str,
        user_id: str,
        dataset_name: str,
    ) -> EvaluationResult:
        dataset = dataset_manager.get(dataset_name)
        if not dataset:
            raise ValueError(f"Dataset not found: {dataset_name}")

        from src.services.chat import chat_service

        results = []
        for sample in dataset.samples:
            response_text, _, _, citations = await chat_service.chat(
                db, workspace_id, user_id, sample.question
            )
            results.append({
                "response": response_text,
                "citations": citations,
                "expected": sample.expected_answer,
            })

        result = EvaluationResult(
            evaluation_id=str(uuid.uuid4()),
            dataset_name=dataset_name,
            generation=GenerationMetrics(
                factuality=0.0,
                groundedness=0.0,
                citation_correctness=0.0,
                completeness=0.0,
                instruction_following=0.0,
            ),
            total_samples=len(dataset.samples),
            timestamp=datetime.utcnow().isoformat(),
        )

        logger.info("generation_eval_complete", dataset=dataset_name)
        return result

    async def run_full_eval(
        self,
        db: AsyncSession,
        workspace_id: str,
        user_id: str,
        dataset_name: str,
    ) -> dict:
        retrieval_result = await self.run_retrieval_eval(db, workspace_id, dataset_name)
        generation_result = await self.run_generation_eval(db, workspace_id, user_id, dataset_name)

        return {
            "retrieval": retrieval_result.to_dict(),
            "generation": generation_result.to_dict(),
        }


evaluation_runner = EvaluationRunner()
