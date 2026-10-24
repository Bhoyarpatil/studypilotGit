"""
EduTechAI — Regression Tests for Topic-Aware YouTube Fallback

Covers:
1. Computer Networks returns only appropriately categorized fallback videos.
2. English alphabet learning does not receive Computer Networks fallback videos.
3. Python programming does not receive unrelated fallback videos.
4. Missing relevant fallback returns an empty list without fabricated metadata.
5. Normal YouTube Data API search behavior preserved.
6. API quota exhaustion does not crash the learning journey (WebSocket / Agent execution).
7. Caching distinguishes different topics and does not cross-pollute across sessions.
8. Transcript timeout and concurrency behavior remain intact.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from agents.youtube_curator import YouTubeCuratorAgent
from models.schemas import LearningMode, MilestoneStep, StepStatus, YouTubeClip
from models.shared_memory import SharedMemory
from services.youtube_client import (
    CURATED_FALLBACK_CATALOG,
    YouTubeClient,
    find_fallback_category,
)


@pytest.fixture(autouse=True)
def reset_youtube_client_cache():
    """Ensure clean cache before and after every test."""
    YouTubeClient.clear_cache()
    yield
    YouTubeClient.clear_cache()


# ═══════════════════════════════════════════════════════════════════
# 1. Topic-Aware Fallback Matching Tests
# ═══════════════════════════════════════════════════════════════════


def test_find_fallback_category_matching():
    """Verify topic matching correctly maps known topics and rejects unknown ones."""
    # Computer Networks matches
    assert find_fallback_category(topic="Computer Networks", query="OSI Model") == "computer_networks"
    assert find_fallback_category(topic="Networking Basics", query="Routers") == "computer_networks"
    assert find_fallback_category(topic=None, query="Introduction to Computer Networks") == "computer_networks"

    # Python programming matches
    assert find_fallback_category(topic="Python Programming", query="Variables") == "python_programming"
    assert find_fallback_category(topic="Python Basics", query="Control flow") == "python_programming"
    assert find_fallback_category(topic=None, query="Learn Python for Beginners") == "python_programming"

    # Unrelated topics do NOT match
    assert find_fallback_category(topic="English Alphabet", query="Phonics ABC") is None
    assert find_fallback_category(topic="English alphabet learning", query="Letter A") is None
    assert find_fallback_category(topic="Ancient Roman History", query="Julius Caesar") is None
    assert find_fallback_category(topic=None, query="English alphabet for toddlers") is None

    # Word boundary precision: words containing substring 'lan' like 'plan' or 'language' do NOT falsely match
    assert find_fallback_category(topic="Lesson Planning", query="My study plan") is None
    assert find_fallback_category(topic="English Language", query="Grammar and verbs") is None


def test_computer_networks_fallback_returns_only_categorized_videos():
    """Computer Networks returns only appropriately categorized fallback videos with genuine metadata."""
    client = YouTubeClient()
    videos = client._fallback_videos(query="Computer Networks OSI Model", max_results=5, topic="Computer Networks")

    assert len(videos) > 0
    assert len(videos) <= 5

    known_cn_ids = {v["video_id"] for v in CURATED_FALLBACK_CATALOG["computer_networks"]["videos"]}

    for vid in videos:
        # Must be from the curated Computer Networks catalog
        assert vid["video_id"] in known_cn_ids
        # Must NOT fabricate user query into title or description
        assert "Computer Networks OSI Model — Fundamental Architecture & Overview" not in vid["title"]
        assert "{" not in vid["title"] and "}" not in vid["title"]
        # Must have genuine title, channel, description, and thumbnail
        assert vid["title"]
        assert vid["channel"] in ["CrashCourse", "CertBros", "PowerCert Animated Videos", "CIRA", "Aaron"]
        assert vid["thumbnail_url"].startswith("https://img.youtube.com/vi/")
        assert vid["video_id"] in vid["thumbnail_url"]


def test_english_alphabet_does_not_receive_computer_networks_fallback():
    """English alphabet learning does not receive Computer Networks fallback videos."""
    client = YouTubeClient()
    # Direct fallback call
    videos = client._fallback_videos(query="English alphabet letter A", topic="English alphabet")
    assert videos == []

    # Fallback with learning phrase
    videos_learning = client._fallback_videos(
        query="English alphabet phonics",
        topic="English alphabet learning",
    )
    assert videos_learning == []

    # Ensure no Computer Networks video IDs are present
    cn_ids = {"3QhU9jd03a0", "LANW3m7UgWs", "uwoD5YsGACg", "2ZUxoi7YNgs", "7_LPdttKXPc"}
    returned_ids = {v.get("video_id") for v in videos}
    assert returned_ids.isdisjoint(cn_ids)


def test_python_programming_does_not_receive_unrelated_fallback():
    """Python programming receives only Python fallback videos, not Computer Networks or unrelated videos."""
    client = YouTubeClient()
    videos = client._fallback_videos(query="Python programming syntax", topic="Python programming")

    assert len(videos) > 0
    cn_ids = {"3QhU9jd03a0", "LANW3m7UgWs", "uwoD5YsGACg", "2ZUxoi7YNgs", "7_LPdttKXPc"}

    for vid in videos:
        # None of the returned videos are Computer Networks videos
        assert vid["video_id"] not in cn_ids
        # All returned videos have Python-related titles and channels
        assert "python" in vid["title"].lower() or "python" in vid.get("category", "").lower()
        # No query string fabricated into metadata
        assert "Python programming syntax —" not in vid["title"]


def test_missing_relevant_fallback_returns_empty_list_without_fabrication():
    """Unregistered topics return an empty list gracefully with no fabricated metadata."""
    client = YouTubeClient()
    for topic in ["Quantum Gardening", "Baking Sourdough", "Ancient Egyptian Hieroglyphs"]:
        res = client._fallback_videos(query=f"{topic} overview", topic=topic)
        assert res == []


# ═══════════════════════════════════════════════════════════════════
# 2. YouTube Client API & Quota Behavior Tests
# ═══════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_normal_youtube_api_search_behavior_preserved():
    """Preserve normal YouTube Data API search behavior when API returns results."""
    client = YouTubeClient()
    client._api_key = "valid_test_api_key"

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "items": [
            {
                "id": {"videoId": "test_vid_123"},
                "snippet": {
                    "title": "Real API Result Video",
                    "channelTitle": "Real Educator",
                    "thumbnails": {"medium": {"url": "https://img.youtube.com/vi/test_vid_123/mqdefault.jpg"}},
                    "description": "Real description from YouTube API.",
                },
            }
        ]
    }
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_response):
        results = await client.search_videos("Custom query string", topic="Custom Topic")

    assert len(results) == 1
    assert results[0]["video_id"] == "test_vid_123"
    assert results[0]["title"] == "Real API Result Video"
    assert results[0]["channel"] == "Real Educator"


@pytest.mark.asyncio
async def test_api_quota_429_activates_topic_aware_fallback():
    """HTTP 429 quota exhaustion activates fallback for matching topic and empty list for unmatching topic."""
    client = YouTubeClient()
    client._api_key = "valid_key"

    mock_response = MagicMock()
    mock_response.status_code = 429
    mock_response.text = '{"error": {"code": 429, "message": "Quota exceeded"}}'
    http_error = httpx.HTTPStatusError(
        "Quota Exceeded",
        request=MagicMock(),
        response=mock_response,
    )

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock, side_effect=http_error):
        # A. Computer Networks topic -> receives verified fallback
        cn_results = await client.search_videos("Computer Networks Basics", topic="Computer Networks")
        assert len(cn_results) > 0
        assert any(v["video_id"] == "3QhU9jd03a0" for v in cn_results)

        # B. English Alphabet topic -> receives empty list gracefully
        alpha_results = await client.search_videos("English Alphabet phonics", topic="English alphabet")
        assert alpha_results == []


# ═══════════════════════════════════════════════════════════════════
# 3. Caching Isolation Tests
# ═══════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_caching_distinguishes_different_topics_and_sessions():
    """Caching distinguishes different topics and does not reuse stale videos across unrelated sessions."""
    client = YouTubeClient()
    client._api_key = "dummy_quota_exhausted"

    # 1. Query for Computer Networks
    cn_res = await client.search_videos("Computer Networks OSI", topic="Computer Networks")
    assert len(cn_res) > 0

    # 2. Query for English Alphabet (must NOT return cached Computer Networks videos!)
    alpha_res = await client.search_videos("English Alphabet ABC", topic="English alphabet")
    assert alpha_res == []

    # 3. Query for Python Programming (must NOT return Computer Networks videos)
    py_res = await client.search_videos("Python Programming loops", topic="Python programming")
    assert len(py_res) > 0
    assert not any(v["video_id"] == "3QhU9jd03a0" for v in py_res)

    # 4. Verify cache keys are distinct
    cache_keys = list(YouTubeClient._search_cache.keys())
    assert any("computer networks::" in k for k in cache_keys)
    assert any("english alphabet::" in k for k in cache_keys)
    assert any("python programming::" in k for k in cache_keys)


# ═══════════════════════════════════════════════════════════════════
# 4. Agent Learning Journey & Error Resilience Tests
# ═══════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_curator_agent_quota_exhaustion_does_not_crash_unsupported_topic():
    """When API quota is exhausted and topic has no fallback, learning journey continues with empty videos."""
    agent = YouTubeCuratorAgent()

    memory = SharedMemory(
        topic="English alphabet",
        learning_mode=LearningMode.VISUAL,
        steps=[
            MilestoneStep(
                index=0,
                title="Step 1: Introduction to Letters A to E",
                description="Recognize uppercase and lowercase letters A through E.",
                status=StepStatus.PENDING,
            )
        ],
    )

    # Simulate YouTubeClient returning empty list due to quota exhaustion & unknown topic
    with patch("services.youtube_client.YouTubeClient.search_videos", new_callable=AsyncMock, return_value=[]):
        await agent.execute(memory, step_index=0)

    # Learning step videos must be empty list, NOT crash, NOT fabricate
    assert memory.steps[0].videos == []


@pytest.mark.asyncio
async def test_curator_agent_quota_exhaustion_populates_curated_fallback_for_networks():
    """When API quota is exhausted and topic is Computer Networks, curator populates curated clips."""
    agent = YouTubeCuratorAgent()

    memory = SharedMemory(
        topic="Computer Networks",
        learning_mode=LearningMode.VISUAL,
        steps=[
            MilestoneStep(
                index=0,
                title="Step 1: OSI Reference Model",
                description="Understand the 7 layers of the OSI model.",
                status=StepStatus.PENDING,
            )
        ],
    )

    # Mock get_timestamped_clip to return a verified clip quickly
    async def mock_clip(*args, **kwargs):
        return YouTubeClip(
            video_id=kwargs.get("video_id", "3QhU9jd03a0"),
            title=kwargs.get("video_title", "Computer Networks: Crash Course Computer Science #28"),
            channel=kwargs.get("channel", "CrashCourse"),
            thumbnail_url=kwargs.get("thumbnail_url", "https://img.youtube.com/vi/3QhU9jd03a0/mqdefault.jpg"),
            start_time=0,
            end_time=120,
            relevance_snippet="Crash course on networks",
        )

    with patch("services.youtube_client.YouTubeClient.get_timestamped_clip", side_effect=mock_clip):
        from services.youtube_client import CURATED_FALLBACK_CATALOG
        fallback_videos = CURATED_FALLBACK_CATALOG["computer_networks"]["videos"]
        with patch("services.youtube_client.YouTubeClient.search_videos", new_callable=AsyncMock, return_value=fallback_videos):
            await agent.execute(memory, step_index=0)

    assert len(memory.steps[0].videos) > 0
    first_clip = memory.steps[0].videos[0]
    assert first_clip.channel in ["CrashCourse", "CertBros", "PowerCert Animated Videos", "CIRA", "Aaron"]
    assert "Computer Networks" in first_clip.title or "OSI" in first_clip.title or "TCP" in first_clip.title


@pytest.mark.asyncio
async def test_transcript_timeout_falls_back_to_tier3_clip():
    """When transcript extraction times out (> 5.0s), Tier 3 clip is returned gracefully without crashing."""
    agent = YouTubeCuratorAgent()

    memory = SharedMemory(
        topic="Computer Networks",
        learning_mode=LearningMode.VISUAL,
        steps=[
            MilestoneStep(
                index=0,
                title="Step 1: Network Protocols",
                description="Core transport and routing protocols.",
                status=StepStatus.PENDING,
            )
        ],
    )

    # Force get_timestamped_clip to simulate a timeout
    async def timeout_clip(*args, **kwargs):
        raise asyncio.TimeoutError()

    fake_videos = [
        {
            "video_id": "3QhU9jd03a0",
            "title": "Computer Networks: Crash Course Computer Science #28",
            "channel": "CrashCourse",
            "thumbnail_url": "https://img.youtube.com/vi/3QhU9jd03a0/mqdefault.jpg",
            "description": "An introduction to computer networks.",
        }
    ]

    with patch("services.youtube_client.YouTubeClient.search_videos", new_callable=AsyncMock, return_value=fake_videos), \
         patch("services.youtube_client.YouTubeClient.get_timestamped_clip", side_effect=timeout_clip):
        await agent.execute(memory, step_index=0)

    assert len(memory.steps[0].videos) == 1
    clip = memory.steps[0].videos[0]
    assert clip.video_id == "3QhU9jd03a0"
    assert clip.title == "Computer Networks: Crash Course Computer Science #28"
    assert clip.channel == "CrashCourse"
    assert clip.start_time == 0
    assert clip.end_time == 180
    assert "[Overview]" in clip.relevance_snippet


@pytest.mark.asyncio
async def test_concurrency_gathering_handles_individual_video_failure():
    """Concurrent processing gathers all clips and tolerates individual video exceptions."""
    agent = YouTubeCuratorAgent()

    memory = SharedMemory(
        topic="Computer Networks",
        learning_mode=LearningMode.VISUAL,
        steps=[
            MilestoneStep(
                index=0,
                title="Step 1: Network Overview",
                description="Fundamentals of networks.",
                status=StepStatus.PENDING,
            )
        ],
    )

    fake_videos = [
        {
            "video_id": "vid_1",
            "title": "Video One",
            "channel": "Channel 1",
            "thumbnail_url": "https://img.youtube.com/vi/vid_1/mqdefault.jpg",
            "description": "Desc 1",
        },
        {
            "video_id": "vid_2",
            "title": "Video Two",
            "channel": "Channel 2",
            "thumbnail_url": "https://img.youtube.com/vi/vid_2/mqdefault.jpg",
            "description": "Desc 2",
        },
    ]

    call_count = 0

    async def flaky_clip(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if kwargs.get("video_id") == "vid_1":
            raise RuntimeError("Temporary transcript network failure")
        return YouTubeClip(
            video_id=kwargs.get("video_id", "vid_2"),
            title=kwargs.get("video_title", "Video Two"),
            channel=kwargs.get("channel", "Channel 2"),
            thumbnail_url=kwargs.get("thumbnail_url", ""),
            start_time=10,
            end_time=80,
            relevance_snippet="Segment",
        )

    with patch("services.youtube_client.YouTubeClient.search_videos", new_callable=AsyncMock, return_value=fake_videos), \
         patch("services.youtube_client.YouTubeClient.get_timestamped_clip", side_effect=flaky_clip), \
         patch.object(agent, "get_user_video_limit", return_value=2):
        await agent.execute(memory, step_index=0)

    # 2 clips should be returned: vid_1 falls back to Tier 3 clip, vid_2 gets timestamped clip
    assert len(memory.steps[0].videos) == 2
    assert memory.steps[0].videos[0].video_id == "vid_1"
    assert memory.steps[0].videos[0].start_time == 0
    assert memory.steps[0].videos[1].video_id == "vid_2"
    assert memory.steps[0].videos[1].start_time == 10


@pytest.mark.asyncio
async def test_pointer_lesson_query_construction_and_fallback():
    """Verify pointer steps in Visual mode build concept-rich queries and find C programming videos."""
    agent = YouTubeCuratorAgent()

    memory = SharedMemory(
        session_id="test-visual-pointer-session",
        user_id="user-pointer-1",
        topic="Pointers in C",
        learning_mode=LearningMode.VISUAL,
        student_level="undergraduate",
        steps=[
            MilestoneStep(
                index=0,
                title="Visual Step 1: Memory Addresses and Pointer Variables",
                description="Understand how variables are mapped to memory addresses in hexadecimal.",
            ),
            MilestoneStep(
                index=1,
                title="Visual Step 2: Pointer Syntax and Dereferencing",
                description="Using * operator to read and write memory values.",
            ),
        ],
    )

    searched_queries = []

    async def fake_search(query, max_results=None, topic=None):
        searched_queries.append(query)
        client = YouTubeClient()
        return client._fallback_videos(query=query, max_results=max_results, topic=topic)

    with patch("services.youtube_client.YouTubeClient.search_videos", side_effect=fake_search), \
         patch.object(agent, "get_user_video_limit", return_value=3):
        # Execute for Step 0
        await agent.execute(memory, step_index=0)
        # Execute for Step 1
        await agent.execute(memory, step_index=1)

    # 1. Verify search query does NOT truncate to "Visual Step 1"
    assert "Memory Addresses and Pointer Variables" in searched_queries[0]
    assert "Visual Step 1" not in searched_queries[0]
    assert searched_queries[0] == "Pointers in C Memory Addresses and Pointer Variables"

    assert "Pointer Syntax and Dereferencing" in searched_queries[1]
    assert "Visual Step 2" not in searched_queries[1]
    assert searched_queries[1] == "Pointers in C Pointer Syntax and Dereferencing"

    # 2. Verify videos were curated for both pointer steps
    assert len(memory.steps[0].videos) > 0
    assert len(memory.steps[1].videos) > 0

    # 3. Verify step 0 top video is relevant to memory addresses / pointers
    top_video_step0 = memory.steps[0].videos[0]
    assert any(term in top_video_step0.title.lower() for term in ["memory address", "introduction to pointers", "pointers in c"])

    # 4. Verify step 1 top video is relevant to dereferencing
    top_video_step1 = memory.steps[1].videos[0]
    assert any(term in top_video_step1.title.lower() for term in ["dereferencing", "pointer syntax", "pointers in c"])
