"""
EduTechAI — YouTube & Media Curator Agent

Finds relevant YouTube video clips with precise timestamps matching
the current learning step.

Pipeline:
1. YouTube Data API v3 search → find relevant videos
2. youtube-transcript-api → fetch transcripts
3. ChromaDB → embed transcript chunks with timestamp metadata
4. Semantic search → find the best matching timestamp range
5. Return structured YouTubeClip objects

Reads: memory.steps[step_index], memory.learning_mode
Writes: memory.steps[step_index].videos[]
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from agents.base import BaseAgent
from models.schemas import YouTubeClip
from models.shared_memory import SharedMemory

logger = logging.getLogger(__name__)


class YouTubeCuratorAgent(BaseAgent):
    """
    YouTube & Media Curator agent.

    Searches YouTube for educational videos relevant to the current step,
    fetches their transcripts, and finds precise timestamp ranges that
    match the step's content.
    """

    async def curate_videos(self, step: Any, topic: str = "", student_level: str = "general") -> list[YouTubeClip]:
        """Convenience method to curate YouTube videos for a step."""
        try:
            from services.youtube_client import get_youtube_client
            client = get_youtube_client()
            title = getattr(step, "title", str(step))
            clean_concept = re.sub(r'^(?:visual\s+)?(?:step|milestone)\s*\d+\s*[:.-]\s*', '', title, flags=re.I).strip()
            if not clean_concept or re.match(r'^(?:visual\s+)?(?:step|milestone)\s*\d+$', clean_concept, flags=re.I):
                desc = getattr(step, "description", "")
                clean_concept = desc[:80].strip() if desc else ""
            query = f"{topic} {clean_concept}".strip() if clean_concept else topic
            videos = await client.search_videos(query, topic=topic)
            return videos or []
        except Exception as e:
            self.logger.error(f"YouTube curation failed: {e}")
            return []

    def get_user_video_limit(self, user: Any | None, user_roles: list[str] | None = None) -> int:
        """Determine max YouTube clips allowed based on subscription tier, role, or owner status."""
        from config import get_settings
        settings = get_settings()

        if user_roles is None:
            user_roles = [r.name for r in (getattr(user, "roles", None) or []) if not getattr(r, "retired", False)]

        if "Ultra" in user_roles or "Admin" in user_roles or getattr(user, "is_owner", False):
            return settings.ultra_youtube_limit
        elif "Pro" in user_roles:
            return settings.pro_youtube_limit
        return settings.free_youtube_limit

    async def execute(self, memory: SharedMemory, step_index: int | None = None) -> None:
        """Find relevant YouTube clips for the given step."""
        if step_index is None:
            step_index = memory.current_step_index

        step = memory.steps[step_index] if step_index < len(memory.steps) else None
        if step is None:
            return

        self.logger.info(f"Searching YouTube for step {step_index}: '{step.title}'")

        try:
            # Import the YouTube client service
            from services.youtube_client import get_youtube_client
            client = get_youtube_client()

            # Step 1: Search YouTube for relevant videos
            # Build clean search query (Topic + main step concept, avoiding generic labels)
            clean_concept = re.sub(r'^(?:visual\s+)?(?:step|milestone)\s*\d+\s*[:.-]\s*', '', step.title, flags=re.I).strip()
            if not clean_concept or re.match(r'^(?:visual\s+)?(?:step|milestone)\s*\d+$', clean_concept, flags=re.I):
                clean_concept = (step.description or "").strip()
                if not clean_concept:
                    clean_concept = memory.topic
            search_query = f"{memory.topic} {clean_concept}".strip() if clean_concept != memory.topic else memory.topic
            videos = await client.search_videos(search_query, topic=memory.topic)

            if not videos:
                self.logger.info(f"No YouTube videos found for: {search_query}")
                step.videos = []
                return

            # Step 2: Determine User Tier Limit (prefer cached SharedMemory tier fields to avoid DB hit)
            user_roles: list[str] = []
            u: Any = None
            if memory.user_roles is not None or memory.is_owner:
                user_roles = list(memory.user_roles or [])
                u = memory
            elif memory.user_id:
                try:
                    from services.database import get_db_session
                    from models.db_models import User, Role
                    from sqlalchemy.orm import selectinload
                    from sqlalchemy import select

                    async with get_db_session() as db:
                        res = await db.execute(
                            select(User).options(selectinload(User.roles).selectinload(Role.privileges))
                            .where(User.id == memory.user_id)
                        )
                        u = res.scalar_one_or_none()
                        if u:
                            user_roles = [r.name for r in u.roles if not r.retired]
                except Exception as e:
                    self.logger.warning(f"Could not load user roles for tier determination: {e}. Defaulting to free.")

            limit = self.get_user_video_limit(u, user_roles)

            # Step 3-5: Process candidate videos concurrently with a bounded timeout per video
            async def _process_single_video(video: dict[str, Any]) -> YouTubeClip | None:
                video_id = video.get("video_id", "")
                video_title = video.get("title", "")
                channel = video.get("channel", "")
                thumbnail_url = video.get("thumbnail_url", "")
                description = video.get("description", "")
                query = f"{step.title} {step.description}"

                try:
                    # Bounded timeout for transcript retrieval + timestamping
                    return await asyncio.wait_for(
                        client.get_timestamped_clip(
                            video_id=video_id,
                            video_title=video_title,
                            channel=channel,
                            thumbnail_url=thumbnail_url,
                            query=query,
                            description=description,
                        ),
                        timeout=5.0,
                    )
                except asyncio.TimeoutError:
                    self.logger.warning(f"Video {video_id} timed out after 5.0s — using Tier 3 fallback.")
                except Exception as e:
                    self.logger.warning(f"Failed to process video {video_id}: {e} — using Tier 3 fallback.")

                snippet_preview = description[:180] + "..." if description else "Recommended video for this learning step."
                return YouTubeClip(
                    video_id=video_id,
                    title=video_title,
                    channel=channel,
                    thumbnail_url=thumbnail_url,
                    start_time=0,
                    end_time=180,
                    relevance_snippet=f"[Overview] {snippet_preview}",
                )

            target_videos = videos[:limit]
            results = await asyncio.gather(*[_process_single_video(v) for v in target_videos], return_exceptions=True)

            clips = []
            for res in results:
                if isinstance(res, Exception):
                    self.logger.warning(f"Video processor threw exception: {res}")
                elif res is not None:
                    clips.append(res)

            # In Visual mode, prioritize more clips; in Bite-Sized, take only the best one
            learning_mode_val = getattr(memory.learning_mode, "value", str(memory.learning_mode))
            if learning_mode_val == "bite_sized" and clips:
                clips = [clips[0]]

            step.videos = clips
            self.logger.info(f"Found {len(clips)} YouTube clips for step {step_index}")

        except ImportError:
            self.logger.warning("YouTubeClient not available — skipping video search.")
            if step is not None:
                step.videos = []
        except Exception as e:
            self.logger.error(f"YouTube search failed: {e}")
            if step is not None:
                step.videos = []
