import pytest
import asyncio
from unittest.mock import patch, MagicMock, AsyncMock
from httpx import Response, HTTPStatusError, Request

from models.schemas import AcademicPaper, LearningMode, MilestoneStep
from models.shared_memory import SharedMemory
from agents.academic_researcher import AcademicResearcherAgent
from services.academic_client import AcademicClient

@pytest.mark.asyncio
async def test_academic_empty_cache_does_not_prevent_retries():
    # Fix 1: Ensure an empty result [] doesn't stop future searches, but also
    # doesn't repeat within the same step.
    memory = SharedMemory(
        topic="Linked Lists",
        learning_mode=LearningMode.DEEP_DIVE,
        student_level="university"
    )
    memory.steps = [
        MilestoneStep(title="Step 1", description="Intro", index=0),
        MilestoneStep(title="Step 2", description="Advanced", index=1)
    ]
    agent = AcademicResearcherAgent()

    # Mock curate_papers_for_session to return empty first, then a paper
    with patch.object(agent, 'curate_papers_for_session', new_callable=AsyncMock) as mock_curate:
        # First attempt returns empty
        mock_curate.return_value = []
        
        # Step 0
        memory.current_step_index = 0
        await agent.execute(memory, 0)
        
        assert memory.academic_papers == []
        assert memory.steps[0].papers == []
        assert mock_curate.call_count == 1
        
        # If we run execute again on step 0, it should NOT retry (prevents unnecessary searches)
        await agent.execute(memory, 0)
        assert mock_curate.call_count == 1 # still 1
        
        # Step 1
        # Now mock returns a valid paper
        mock_curate.return_value = [AcademicPaper(title="Valid Paper", authors=[], year=2024, abstract="", pdf_url="", source="openalex", relevance_score=0.9, doi="", url="")]
        
        memory.current_step_index = 1
        await agent.execute(memory, 1)
        
        assert mock_curate.call_count == 2
        assert len(memory.academic_papers) == 1
        assert memory.academic_papers[0].title == "Valid Paper"
        assert len(memory.steps[1].papers) == 1
        
        # Future steps should just use cache, not search again
        memory.steps.append(MilestoneStep(title="Step 3", description="More", index=2))
        memory.current_step_index = 2
        await agent.execute(memory, 2)
        assert mock_curate.call_count == 2 # no new calls
        assert len(memory.steps[2].papers) == 1

@pytest.mark.asyncio
async def test_academic_client_backoff_429():
    # Fix 2: 429 backoff handling
    client = AcademicClient()
    
    # Mock httpx.AsyncClient.get
    request = Request("GET", "https://api.semanticscholar.org/graph/v1/paper/search")
    
    response_429 = Response(429, request=request, headers={"Retry-After": "1"})
    response_200 = Response(200, request=request, json={"data": [{"title": "Success Paper", "authors": []}]})
    response_500 = Response(500, request=request)
    
    # Test 1: Successful recovery after one 429
    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.side_effect = [response_429, response_200]
        
        papers = await client._search_semantic_scholar("test", 1)
        assert len(papers) == 1
        assert papers[0].title == "Success Paper"
        assert mock_get.call_count == 2

    # Test 2: Exhausted retries (fails after 3 attempts: 1 initial + 2 retries)
    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.side_effect = [response_429, response_429, response_429]
        
        try:
            await client._search_semantic_scholar("test", 1)
            assert False, "Should raise exception"
        except HTTPStatusError as e:
            assert e.response.status_code == 429
        assert mock_get.call_count == 3

    # Test 3: Unaffected handling of other errors (e.g. 500)
    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.side_effect = [response_500]
        
        try:
            await client._search_semantic_scholar("test", 1)
            assert False, "Should raise exception"
        except HTTPStatusError as e:
            assert e.response.status_code == 500
        assert mock_get.call_count == 1

def test_academic_query_cleaning():
    # Fix 3: Query cleaning
    queries = [
        ("I want to learn about Linked Lists", "Linked Lists"),
        ("teach me about quantum computing", "quantum computing"),
        ("Explain to me the theory of relativity!", "the theory of relativity"),
        ("What is machine learning?", "machine learning"),
        ("tell me about   neural networks  ", "neural networks"),
        ("C++", "C++"), # Concise technical topic, untouched
        ("React.js hooks", "React.js hooks"),
        ("how to reverse a binary tree", "reverse a binary tree"),
        ("describe  bubble sort ", "bubble sort")
    ]
    
    for original, expected in queries:
        cleaned = AcademicClient._clean_query(original)
        assert cleaned == expected, f"Expected '{expected}' for '{original}', got '{cleaned}'"

@pytest.mark.asyncio
async def test_search_all_fallback():
    # Fix 3 Integration: Verify fallback is called
    client = AcademicClient()
    
    with patch.object(client, '_execute_search_all', new_callable=AsyncMock) as mock_exec:
        # First call returns empty, second call returns paper
        mock_exec.side_effect = [
            [],
            [AcademicPaper(title="Fallback Found", authors=[], year=2024, abstract="", pdf_url="", source="", relevance_score=0, doi="", url="")]
        ]
        
        results = await client.search_all("tell me about linked lists", 1)
        assert len(results) == 1
        assert results[0].title == "Fallback Found"
        assert mock_exec.call_count == 2
        # First call with original query
        assert mock_exec.call_args_list[0][0][0] == "tell me about linked lists"
        # Second call with cleaned query
        assert mock_exec.call_args_list[1][0][0] == "linked lists"
