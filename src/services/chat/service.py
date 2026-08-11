import uuid
from typing import AsyncIterator, Sequence

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.conversation import Conversation, Message, MessageRole
from src.schemas.chat import Citation
from src.services.llm import llm_service
from src.services.retrieval.advanced_retriever import advanced_retriever

logger = structlog.get_logger(__name__)

SYSTEM_PROMPT = """You are PersonalRAG, a personal AI assistant with access to the user's knowledge base.

## Rules
1. Base your answers ONLY on the provided context
2. Cite sources using [Document: chunk_id] format
3. If context is insufficient, say "I don't have enough information to answer this."
4. Be concise and direct
5. Never make up information not in the context
6. When multiple perspectives exist, present them fairly
7. Use the user's memory to personalize responses when relevant

## User Memories
{memories}

## Retrieved Context
{context}

## Retrieval Trace
These are the queries used to find the context above:
{retrieval_trace}"""


class ChatService:
    async def chat(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        message: str,
        conversation_id: uuid.UUID | None = None,
        enable_advanced_rag: bool = True,
    ) -> tuple[str, uuid.UUID, uuid.UUID, list[Citation]]:
        if conversation_id is None:
            conversation = Conversation(
                workspace_id=workspace_id,
                user_id=user_id,
                title=message[:50] + ("..." if len(message) > 50 else ""),
            )
            db.add(conversation)
            await db.flush()
            conversation_id = conversation.id

        user_msg = Message(
            conversation_id=conversation_id,
            role=MessageRole.USER,
            content=message,
        )
        db.add(user_msg)
        await db.flush()

        if enable_advanced_rag:
            retrieval_ctx = await advanced_retriever.retrieve(
                db, workspace_id, message
            )
            results = retrieval_ctx.results
            trace = retrieval_ctx.trace
        else:
            from src.services.retrieval import retriever as hybrid_retriever
            base_results = await hybrid_retriever.retrieve(db, workspace_id, message)
            results = [
                type('Result', (), {
                    'chunk_id': r.chunk_id,
                    'document_id': r.document_id,
                    'document_title': r.document_title,
                    'content': r.content,
                    'compressed_content': None,
                    'score': r.score,
                    'metadata': r.metadata,
                })()
                for r in base_results
            ]
            trace = []

        memories = await self._get_relevant_memories(db, workspace_id, user_id, message)
        context = self._build_context(results)
        retrieval_trace_str = self._build_trace(trace)
        memory_str = self._build_memory_context(memories)
        history = await self._get_history(db, conversation_id)

        prompt = SYSTEM_PROMPT.format(
            context=context,
            retrieval_trace=retrieval_trace_str,
            memories=memory_str,
        )

        response_text = await llm_service.generate(
            system_prompt=prompt,
            messages=history,
        )

        citations = self._build_citations(results)

        assistant_msg = Message(
            conversation_id=conversation_id,
            role=MessageRole.ASSISTANT,
            content=response_text,
            citations=[c.model_dump() for c in citations],
        )
        db.add(assistant_msg)
        await db.flush()

        from src.services.memory import memory_service
        await memory_service.extract_and_store(
            db, workspace_id, user_id, message, response_text
        )

        logger.info(
            "chat_response",
            conversation_id=str(conversation_id),
            message_id=str(assistant_msg.id),
            citations_count=len(citations),
            memories_used=len(memories),
            advanced_rag=enable_advanced_rag,
        )

        return response_text, conversation_id, assistant_msg.id, citations

    async def chat_stream(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        message: str,
        conversation_id: uuid.UUID | None = None,
        enable_advanced_rag: bool = True,
    ) -> AsyncIterator[str]:
        if conversation_id is None:
            conversation = Conversation(
                workspace_id=workspace_id,
                user_id=user_id,
                title=message[:50] + ("..." if len(message) > 50 else ""),
            )
            db.add(conversation)
            await db.flush()
            conversation_id = conversation.id

        user_msg = Message(
            conversation_id=conversation_id,
            role=MessageRole.USER,
            content=message,
        )
        db.add(user_msg)
        await db.flush()

        if enable_advanced_rag:
            retrieval_ctx = await advanced_retriever.retrieve(db, workspace_id, message)
            results = retrieval_ctx.results
            trace = retrieval_ctx.trace
        else:
            from src.services.retrieval import retriever as hybrid_retriever
            base_results = await hybrid_retriever.retrieve(db, workspace_id, message)
            results = [
                type('Result', (), {
                    'chunk_id': r.chunk_id,
                    'document_id': r.document_id,
                    'document_title': r.document_title,
                    'content': r.content,
                    'compressed_content': None,
                    'score': r.score,
                    'metadata': r.metadata,
                })()
                for r in base_results
            ]
            trace = []

        context = self._build_context(results)
        retrieval_trace_str = self._build_trace(trace)
        history = await self._get_history(db, conversation_id)

        prompt = SYSTEM_PROMPT.format(
            context=context, retrieval_trace=retrieval_trace_str, memories=""
        )

        full_response = ""
        async for chunk in llm_service.generate_stream(
            system_prompt=prompt,
            messages=history,
        ):
            full_response += chunk
            yield chunk

        assistant_msg = Message(
            conversation_id=conversation_id,
            role=MessageRole.ASSISTANT,
            content=full_response,
            citations=[c.model_dump() for c in self._build_citations(results)],
        )
        db.add(assistant_msg)
        await db.flush()

        from src.services.memory import memory_service
        await memory_service.extract_and_store(
            db, workspace_id, user_id, message, full_response
        )

    def _build_context(self, results) -> str:
        if not results:
            return "No relevant documents found in the knowledge base."

        parts = []
        for i, r in enumerate(results, 1):
            content = r.compressed_content if r.compressed_content else r.content
            parts.append(
                f"[Source {i}: {r.document_title or 'Unknown'}] "
                f"(chunk: {r.chunk_id.hex[:8]}, score: {r.score:.3f})\n"
                f"{content}"
            )
        return "\n\n---\n\n".join(parts)

    def _build_trace(self, trace) -> str:
        if not trace:
            return "No query transformations applied."

        lines = []
        for step in trace:
            lines.append(f"- {step.name}: '{step.query[:50]}' → {step.results_count} results")
        return "\n".join(lines)

    def _build_citations(self, results) -> list[Citation]:
        return [
            Citation(
                document_id=r.document_id,
                chunk_id=r.chunk_id,
                text=(r.compressed_content or r.content)[:200],
                score=r.score,
            )
            for r in results
        ]

    async def _get_relevant_memories(
        self, db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, message: str
    ) -> list:
        from src.services.memory import memory_service
        return await memory_service.retrieve_relevant(db, workspace_id, user_id, message)

    def _build_memory_context(self, memories: list) -> str:
        if not memories:
            return "No relevant memories found."

        parts = []
        for mem in memories:
            type_label = mem.memory_type.value.capitalize()
            parts.append(f"- [{type_label}] {mem.content}")
        return "\n".join(parts)

    async def _get_history(
        self, db: AsyncSession, conversation_id: uuid.UUID, limit: int = 10
    ) -> list[dict]:
        result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
        messages = result.scalars().all()
        return [
            {"role": msg.role.value, "content": msg.content}
            for msg in reversed(list(messages))
        ]


chat_service = ChatService()
