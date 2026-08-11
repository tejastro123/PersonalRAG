import pytest

from src.services.intelligence.proactive import ProactiveEngine, ProactiveSuggestion
from src.services.intelligence.planning import PlanningService, Plan, PlannedStep
from src.services.intelligence.long_term import LongTermReasoner, SessionSummary, LongTermContext
from src.services.intelligence.autonomous import AutonomousTaskRunner, AutonomousTask
from src.services.intelligence.workflow import WorkflowLearner, WorkflowPattern
from src.services.intelligence.cross_source import CrossSourceReasoner, CrossSourceResult, SourceInfo


class TestProactiveEngine:
    def test_parse_suggestion_positive(self):
        engine = ProactiveEngine()
        response = '{"should_suggest": true, "suggestion": "Review your meeting notes", "reasoning": "You have a meeting tomorrow", "priority": "high", "action_type": "remind"}'
        suggestions = engine._parse_suggestions(response)
        assert len(suggestions) == 1
        assert suggestions[0].should_suggest is True
        assert suggestions[0].priority == "high"

    def test_parse_suggestion_negative(self):
        engine = ProactiveEngine()
        response = '{"should_suggest": false}'
        suggestions = engine._parse_suggestions(response)
        assert len(suggestions) == 0

    def test_parse_invalid_json(self):
        engine = ProactiveEngine()
        suggestions = engine._parse_suggestions("No JSON here")
        assert len(suggestions) == 0


class TestPlanningService:
    def test_parse_plan_valid(self):
        service = PlanningService()
        response = '''
        {
            "plan_name": "Launch Project",
            "reasoning": "Break into phases",
            "steps": [
                {"step_number": 1, "title": "Research", "description": "Do research", "estimated_effort": "medium", "priority": "high", "depends_on": [], "due_offset_days": 0},
                {"step_number": 2, "title": "Build", "description": "Build it", "estimated_effort": "high", "priority": "high", "depends_on": [1], "due_offset_days": 7}
            ]
        }
        '''
        plan = service._parse_plan(response, "Launch Project")
        assert plan.plan_name == "Launch Project"
        assert len(plan.steps) == 2
        assert plan.steps[1].depends_on == [1]

    def test_parse_plan_invalid(self):
        service = PlanningService()
        plan = service._parse_plan("Not JSON", "Fallback")
        assert plan.plan_name == "Plan for: Fallback"
        assert plan.steps == []

    def test_plan_to_dict(self):
        plan = Plan(
            plan_name="Test Plan",
            reasoning="Test",
            steps=[PlannedStep(step_number=1, title="Step 1", description="Do it", estimated_effort="low", priority="high")],
        )
        d = plan.to_dict()
        assert d["plan_name"] == "Test Plan"
        assert len(d["steps"]) == 1


class TestLongTermReasoner:
    def test_parse_summary_valid(self):
        reasoner = LongTermReasoner()
        response = '{"summary": "Discussed project setup", "key_topics": ["python", "docker"], "action_items": ["install docker"], "open_questions": ["which version?"], "goals_mentioned": ["deploy app"]}'
        parsed = reasoner._parse_summary(response)
        assert parsed["summary"] == "Discussed project setup"
        assert "python" in parsed["key_topics"]

    def test_extract_themes(self):
        reasoner = LongTermReasoner()
        themes = reasoner._extract_themes(["python", "python", "docker", "python", "docker", "kubernetes"])
        assert "python" in themes

    def test_build_context_text(self):
        reasoner = LongTermReasoner()
        context = reasoner._build_context_text(
            summaries=[],
            themes=["python", "ml"],
            goals=["Build a classifier"],
            questions=["Which framework?"],
        )
        assert "python" in context
        assert "classifier" in context


class TestAutonomousTaskRunner:
    def test_known_task_types(self):
        runner = AutonomousTaskRunner()
        assert "memory_cleanup" in runner.AUTONOMOUS_TRIGGERS

    def test_autonomous_task_dataclass(self):
        task = AutonomousTask(
            task_type="memory_cleanup",
            description="Clean memories",
            trigger="schedule",
            priority="low",
        )
        assert task.task_type == "memory_cleanup"


class TestWorkflowLearner:
    def test_pattern_dataclass(self):
        pattern = WorkflowPattern(
            pattern_type="frequent_query",
            description="User asks about python",
            frequency=5,
            confidence=0.8,
            example="python query",
        )
        assert pattern.pattern_type == "frequent_query"
        assert pattern.confidence == 0.8


class TestCrossSourceReasoner:
    def test_format_sources(self):
        reasoner = CrossSourceReasoner()
        sources = [
            SourceInfo(source_type="knowledge_base", source_name="Doc1", content="Content 1", confidence=0.9),
            SourceInfo(source_type="memory", source_name="Memory1", content="Content 2", confidence=0.7),
        ]
        formatted = reasoner._format_sources(sources)
        assert "Doc1" in formatted
        assert "Memory1" in formatted

    def test_parse_response_valid(self):
        reasoner = CrossSourceReasoner()
        response = '''
        {
            "synthesized_answer": "Combined answer",
            "source_contributions": [{"source": "doc1", "contribution": "main fact"}],
            "conflicts": [],
            "confidence": "high",
            "gaps": ["missing detail"]
        }
        '''
        result = reasoner._parse_response(response)
        assert result.synthesized_answer == "Combined answer"
        assert result.confidence == "high"

    def test_parse_response_invalid(self):
        reasoner = CrossSourceReasoner()
        result = reasoner._parse_response("Not JSON")
        assert result.synthesized_answer == "Not JSON"
