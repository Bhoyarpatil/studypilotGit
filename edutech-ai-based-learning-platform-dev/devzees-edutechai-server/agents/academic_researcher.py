"""
EduTechAI — Academic Resource Agent

Searches open-access academic repositories for landmark papers, articles, and textbooks
relevant to the learning session.

Searches across three free APIs in parallel:
- OpenAlex API — Broad multidisciplinary coverage & citation metrics
- Semantic Scholar API — AI-enhanced with TLDR summaries
- arXiv API — Preprints in STEM fields

Architecture:
- Curated ONCE per session (Topic-level landmark research)
- Zero-latency retrieval across steps
- Gated: automatically skipped for middle/high school & bite-sized mode

Reads: memory.topic, memory.learning_mode, memory.student_level
Writes: memory.academic_papers[], memory.steps[step_index].papers[]
"""

from __future__ import annotations

import logging
from typing import Any

from agents.base import BaseAgent
from models.schemas import AcademicPaper, LearningMode
from models.shared_memory import SharedMemory

logger = logging.getLogger(__name__)


class AcademicResearcherAgent(BaseAgent):
    """
    Academic Resource agent.

    Searches multiple scholarly sources in parallel once per session and returns
    ranked, deduplicated landmark papers for the overarching topic.
    """

    async def curate_papers_for_session(
        self,
        topic: str = "",
        student_level: str = "general",
        learning_mode: Any = "visual",
        max_results: int = 3,
    ) -> list[AcademicPaper]:
        """
        Search landmark academic papers once for the entire topic session.

        Calibrates retrieval for educational level & mode:
        - Bite-Sized: Fetches 1-2 concise, foundational/educational resources.
        - Visual: Fetches 2-3 visual-friendly or conceptual landmark papers.
        - Deep Dive: Fetches 3-4 comprehensive landmark research papers.
        - Middle/High School: Searches for foundational or educational research overviews.
        - Returns an honest empty list if no suitable academic literature exists.
        """
        mode_val = learning_mode.value if hasattr(learning_mode, "value") else str(learning_mode)
        lvl = student_level.lower()

        if not topic or not topic.strip():
            return []

        clean_topic = topic.strip()
        self.logger.info(f"Curating session landmark papers for topic: '{clean_topic}' (level={student_level}, mode={mode_val})")

        try:
            from services.academic_client import get_academic_client
            client = get_academic_client()

            # Calibrate paper limits by mode
            if mode_val == "bite_sized":
                limit = 2
            elif mode_val == "deep_dive":
                limit = 4
            else:
                limit = max_results

            # Level-calibrated query construction
            search_query = clean_topic
            if lvl in ["middle_school", "high_school"]:
                # Prefer foundational / educational research for younger learners
                search_query = f"{clean_topic} educational foundations"

            papers = await client.search_all(search_query, max_results=limit)

            # If level-adapted query returned no results, retry with the raw clean topic
            if not papers and search_query != clean_topic:
                papers = await client.search_all(clean_topic, max_results=limit)

            papers = (papers or [])[:limit]
            self.logger.info(f"Curated {len(papers)} landmark papers for session '{clean_topic}'")
            return papers
        except ImportError:
            self.logger.warning("AcademicClient not available — skipping paper search.")
            return []
        except Exception as e:
            self.logger.error(f"Session academic paper curation failed: {e}")
            return []

    async def curate_papers(
        self,
        step: Any = None,
        topic: str = "",
        student_level: str = "general",
        learning_mode: Any = "visual",
    ) -> list[AcademicPaper]:
        """
        Convenience method to retrieve academic papers.
        If step already contains papers, returns them; otherwise curates for the session topic.
        """
        existing_papers = getattr(step, "papers", None) if step else None
        if existing_papers and isinstance(existing_papers, list):
            return existing_papers

        return await self.curate_papers_for_session(
            topic=topic,
            student_level=student_level,
            learning_mode=learning_mode,
        )

    async def execute(self, memory: SharedMemory, step_index: int | None = None) -> None:
        """
        Find relevant academic papers for the session and link to the given step.
        """
        import re

        if step_index is None:
            step_index = memory.current_step_index

        # If session already has valid cached papers (non-empty), just assign to step result
        if memory.academic_papers:
            if step_index < len(memory.steps):
                step = memory.steps[step_index]
                step.papers = memory.academic_papers
            return

        # If this step already tried, don't retry on the SAME step to avoid redundant searches
        if step_index < len(memory.steps):
            step = memory.steps[step_index]
            if getattr(step, "_academic_search_attempted", False):
                return
            step._academic_search_attempted = True

        mode_val = memory.learning_mode.value if hasattr(memory.learning_mode, "value") else str(memory.learning_mode)

        # Fetch once at session level
        papers = await self.curate_papers_for_session(
            topic=memory.topic,
            student_level=memory.student_level,
            learning_mode=memory.learning_mode,
        )

        # If topic search returned no papers, retry with the step's actual domain concept
        if not papers and step_index < len(memory.steps):
            step_obj = memory.steps[step_index]
            clean_concept = re.sub(r'^(?:visual\s+)?(?:step|milestone)\s*\d+\s*[:.-]\s*', '', step_obj.title, flags=re.I).strip()
            if not clean_concept or re.match(r'^(?:step|milestone)\s*\d+$', clean_concept, flags=re.I):
                clean_concept = (step_obj.description or "").strip()
            generic_words = {"intro", "introduction", "overview", "basics", "summary", "conclusion", "advanced"}
            if clean_concept and clean_concept.lower() not in generic_words and clean_concept.lower() != memory.topic.lower():
                self.logger.info(f"Topic search yielded 0 papers; retrying with step concept: '{clean_concept}'")
                step_papers = await self.curate_papers_for_session(
                    topic=clean_concept,
                    student_level=memory.student_level,
                    learning_mode=memory.learning_mode,
                )
                if step_papers:
                    papers = step_papers

        if papers or memory.academic_papers is None:
            memory.academic_papers = papers

        if step_index < len(memory.steps):
            step = memory.steps[step_index]
            step.papers = papers
