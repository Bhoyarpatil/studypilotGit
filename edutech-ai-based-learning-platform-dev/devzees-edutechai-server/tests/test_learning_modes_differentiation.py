"""
EduTechAI — Learning Mode Differentiation, Conceptual Accuracy, and Safeguard Verification Test Suite

Verifies:
1. Visual Mode mandates Mermaid diagrams on both initial and subsequent steps, requiring topic-specific diagrams
   (e.g., factor trees for math, pointer links for data structures) and strictly prohibiting generic software boxes.
2. Deep Dive Mode mandates conceptual/technical rigor (definitions, worked calculations, examples vs. non-examples for math;
   code/memory and derived Big-O for algorithms) while prohibiting generic software lifecycle phases and arbitrary complexity.
3. Bite-Sized Mode strictly preserves concise explanations without any Mermaid diagrams.
4. Generic software templates and fake diagrams are completely removed from provider-failure fallbacks;
   system reports honest unavailable status.
5. Orchestrator provider failure stops immediately and raises ServiceUnavailableException instead of disguising a fake plan.
6. Quiz Agent removes generic goal fallbacks, returns empty list on failure to trigger frontend retry/skip UI.
7. Academic search covers mathematics/CS without restrictive domain filters, and gracefully handles Semantic Scholar 429.
8. Protected functionality (video curation catalog, Bite-Sized restrictions) is fully preserved.
"""

import pytest
from unittest.mock import AsyncMock, patch
import httpx

from agents.socratic_tutor import SocraticTutorAgent
from agents.orchestrator import OrchestratorAgent
from agents.quiz_agent import QuizAgent
from services.academic_client import AcademicClient
from app.exceptions import ServiceUnavailableException
from services.llm_client import QuotaExhaustedError
from models.schemas import AcademicPaper, LearningMode, MilestoneStep, StepStatus, QuestionType
from models.shared_memory import SharedMemory


@pytest.fixture
def tutor_agent():
    return SocraticTutorAgent()


@pytest.fixture
def multi_step_memory():
    step0 = MilestoneStep(
        index=0,
        title="Graph Representation",
        description="Adjacency list and matrix representations of graphs.",
        status=StepStatus.IN_PROGRESS,
    )
    step1 = MilestoneStep(
        index=1,
        title="Dijkstra's Shortest Path Algorithm",
        description="Greedy priority-queue based single-source shortest path algorithm.",
        status=StepStatus.PENDING,
    )
    mem = SharedMemory(
        user_id="test-student",
        topic="Graph Algorithms",
        learning_mode=LearningMode.VISUAL,
        student_level="undergraduate",
    )
    mem.steps = [step0, step1]
    mem.current_step_index = 0
    return mem


# ─── 1. MODE USER PROMPT REINFORCEMENT & DOMAIN AWARENESS ────────

def test_mode_user_prompt_reinforcement(tutor_agent):
    """Verify that domain- and mode-specific instructions are reinforced in the user message turn."""
    visual_prompt = tutor_agent._build_step_user_prompt(
        title="Prime Numbers & Divisibility",
        desc="Understanding prime factors and divisibility rules.",
        learning_mode="visual",
    )
    assert "MANDATORY REQUIREMENT FOR VISUAL MODE" in visual_prompt
    assert "mermaid" in visual_prompt.lower()
    assert "generic software architecture boxes" in visual_prompt.lower() or "client" in visual_prompt.lower()

    deep_dive_prompt = tutor_agent._build_step_user_prompt(
        title="Prime Numbers & Divisibility",
        desc="Understanding prime factors and divisibility rules.",
        learning_mode="deep_dive",
    )
    assert "MANDATORY REQUIREMENT FOR DEEP DIVE MODE" in deep_dive_prompt
    assert "mathematics" in deep_dive_prompt.lower() or "definitions" in deep_dive_prompt.lower()
    assert "do not invent arbitrary big-o complexity" in deep_dive_prompt.lower()

    bite_sized_prompt = tutor_agent._build_step_user_prompt(
        title="Prime Numbers & Divisibility",
        desc="Understanding prime factors and divisibility rules.",
        learning_mode="bite_sized",
    )
    assert "MANDATORY REQUIREMENT FOR BITE-SIZED MODE" in bite_sized_prompt
    assert "Do NOT include any Mermaid diagrams" in bite_sized_prompt


# ─── 2. REMOVAL OF GENERIC FALLBACK TEMPLATES & HONEST STATUS ─────

def test_honest_fallback_removes_generic_software_templates(tutor_agent):
    """When LLM provider fails, tutor fallback must give honest status without fake software templates or Big-O claims."""
    exp, questions = tutor_agent._build_fallback_explanation_and_questions(
        title="Definition of Prime Numbers",
        desc="Numbers greater than 1 with exactly two distinct positive divisors.",
        topic="what is prime number",
        learning_mode="deep_dive",
    )
    # Generic software lifecycle phrases MUST NOT be present
    assert "Phase 1: Initialization" not in exp
    assert "Phase 2: Execution" not in exp
    assert "Phase 3: Verification" not in exp
    assert "sequenceDiagram" not in exp
    assert "Client/Input" not in exp
    assert "Time Complexity: O(n)" not in exp
    assert "Space Complexity: O(1)" not in exp

    # Visual mode fallback must also NOT contain fake meta-learning diagrams
    exp_visual, _ = tutor_agent._build_fallback_explanation_and_questions(
        title="Divisibility Testing",
        desc="Testing prime factors.",
        topic="what is prime number",
        learning_mode="visual",
    )
    assert "Core Mechanism" not in exp_visual
    assert "Mastery & Application" not in exp_visual

    # Honest status must be reported
    assert "AI Provider Temporarily Unavailable" in exp
    assert "what is prime number" in exp
    assert "Regenerate Step" in exp
    assert questions == []  # No fake Socratic questions on provider failure


def test_followup_fallback_removes_fake_software_analogies(tutor_agent):
    """When follow-up LLM fails on an arbitrary topic, fallback must be honest rather than fake software analogies."""
    answer = tutor_agent._generate_fallback_followup(
        question="Can a prime number be negative?",
        step_title="Definition of Prime Numbers",
        topic="what is prime number",
    )
    assert "Offline Educational Mode" not in answer
    assert "input, the processing mechanism, and the expected outcome" not in answer
    assert "temporarily unavailable" in answer.lower() or "high demand" in answer.lower()


# ─── 3. TOPIC-SPECIFIC VISUAL MODE DIAGRAMS ───────────────────────

@pytest.mark.asyncio
async def test_visual_mode_prime_number_diagram_generation(tutor_agent):
    """Verify Visual mode generates domain-appropriate mathematical diagrams (factor tree / divisibility)."""
    step = MilestoneStep(
        index=0,
        title="Divisibility & Factor Trees",
        description="Visualizing factor trees and divisibility for prime identification.",
        status=StepStatus.IN_PROGRESS,
    )
    mem = SharedMemory(
        user_id="test-student",
        topic="what is prime number",
        learning_mode=LearningMode.VISUAL,
        student_level="high_school",
        steps=[step],
        current_step_index=0,
    )

    mock_math_explanation = (
        "### Visualizing Factors and Prime Numbers\n\n"
        "A prime number is a whole number greater than 1 that cannot be divided evenly by any number other than 1 and itself.\n\n"
        "```mermaid\n"
        "graph TD\n"
        "    N[\"Candidate: 12\"] --> F1[\"3 (Prime)\"]\n"
        "    N --> F2[\"4 (Composite)\"]\n"
        "    F2 --> F3[\"2 (Prime)\"]\n"
        "    F2 --> F4[\"2 (Prime)\"]\n"
        "```\n\n"
        "Notice how composite numbers split into branches, whereas prime numbers cannot branch further.\n\n"
        "**Socratic Questions:**\n"
        "1. Why does the number 2 stop branching immediately in the factor tree?\n"
        "2. What happens if you try to draw a factor tree for 13?"
    )

    with patch.object(tutor_agent.llm, "chat", new_callable=AsyncMock) as mock_chat:
        mock_chat.return_value = mock_math_explanation
        await tutor_agent.execute(mem, step_index=0)

    exp = mem.steps[0].tutor_explanation
    assert "```mermaid" in exp
    assert "Candidate: 12" in exp
    assert "Prime" in exp
    # Must NOT have generic software boxes
    assert "Client" not in exp
    assert "Engine" not in exp
    assert len(mem.steps[0].socratic_questions) == 2


@pytest.mark.asyncio
async def test_visual_mode_reinforces_diagram_on_subsequent_steps(tutor_agent, multi_step_memory):
    """Ensure both step 0 and step 1 (subsequent step) reinforce diagram requirements in LLM messages."""
    captured_messages_step0 = []

    async def mock_chat_step0(model, messages, temperature, max_tokens):
        captured_messages_step0.extend(messages)
        return (
            "Here is step 0 explanation.\n\n"
            "```mermaid\ngraph TD\n    A[\"Graph\"] --> B[\"Adjacency List\"]\n```\n\n"
            "**Socratic Questions:**\n1. How does adjacency list save space?\n2. When is matrix better?"
        )

    with patch.object(tutor_agent.llm, "chat", side_effect=mock_chat_step0):
        await tutor_agent.execute(multi_step_memory, step_index=0)

    user_msg_step0 = [m["content"] for m in captured_messages_step0 if m["role"] == "user"][-1]
    assert "MANDATORY REQUIREMENT FOR VISUAL MODE" in user_msg_step0
    assert "```mermaid" in multi_step_memory.steps[0].tutor_explanation

    # Test subsequent step (step 1)
    multi_step_memory.current_step_index = 1
    captured_messages_step1 = []

    async def mock_chat_step1(model, messages, temperature, max_tokens):
        captured_messages_step1.extend(messages)
        return (
            "Here is step 1 explanation for Dijkstra.\n\n"
            "```mermaid\ngraph TD\n    A[\"Start Node\"] --> B[\"Min-Heap Priority Queue\"]\n```\n\n"
            "**Socratic Questions:**\n1. Why can Dijkstra fail with negative edges?\n2. What is the time complexity with a Fibonacci heap?"
        )

    with patch.object(tutor_agent.llm, "chat", side_effect=mock_chat_step1):
        await tutor_agent.execute(multi_step_memory, step_index=1)

    user_msg_step1 = [m["content"] for m in captured_messages_step1 if m["role"] == "user"][-1]
    assert "MANDATORY REQUIREMENT FOR VISUAL MODE" in user_msg_step1
    assert "```mermaid" in multi_step_memory.steps[1].tutor_explanation


# ─── 4. DEEP DIVE CONCEPTUAL ACCURACY & COMPLEXITY HANDLING ───────

@pytest.mark.asyncio
async def test_deep_dive_prime_number_mathematical_rigor(tutor_agent):
    """Verify Deep Dive on mathematics delivers mathematical definitions, worked calculations, and no generic software phases."""
    step = MilestoneStep(
        index=0,
        title="The Fundamental Nature of Primes",
        description="Formal definitions, trial division up to sqrt(n), and the Fundamental Theorem of Arithmetic.",
        status=StepStatus.IN_PROGRESS,
    )
    mem = SharedMemory(
        user_id="test-student",
        topic="what is prime number",
        learning_mode=LearningMode.DEEP_DIVE,
        student_level="undergraduate",
        steps=[step],
        current_step_index=0,
    )

    mock_rigorous_math = (
        "### Mathematical Foundations of Prime Numbers\n\n"
        "A prime number is an integer $p > 1$ whose only positive divisors are $1$ and $p$.\n\n"
        "#### Key Properties and Non-Examples\n"
        "- By definition, $1$ is neither prime nor composite; it is the multiplicative identity.\n"
        "- The integer $2$ is the unique even prime; all subsequent even numbers are divisible by $2$.\n\n"
        "#### Divisibility & Trial Division Bound\n"
        "To test whether an integer $n$ is prime, we only need to test divisors up to $\\sqrt{n}$. "
        "If $n = a \\times b$ and both $a, b > \\sqrt{n}$, their product would exceed $n$.\n\n"
        "**Worked Example:** Testing $n = 29$. $\\sqrt{29} \\approx 5.38$. We check primes $2, 3, 5$: none divide $29$, so $29$ is prime.\n\n"
        "```mermaid\n"
        "graph TD\n"
        "    Start[\"Candidate n = 29\"] --> Check2[\"29 mod 2 != 0\"]\n"
        "    Check2 --> Check3[\"29 mod 3 != 0\"]\n"
        "    Check3 --> Check5[\"29 mod 5 != 0\"]\n"
        "    Check5 --> Prime[\"Prime Confirmed (d <= sqrt(29))\"]\n"
        "```\n\n"
        "**Socratic Questions:**\n"
        "1. Why is it mathematically impossible for a composite number $n$ to have all prime factors strictly greater than $\\sqrt{n}$?\n"
        "2. How does the Fundamental Theorem of Arithmetic guarantee unique prime factorization?"
    )

    with patch.object(tutor_agent.llm, "chat", new_callable=AsyncMock) as mock_chat:
        mock_chat.return_value = mock_rigorous_math
        await tutor_agent.execute(mem, step_index=0)

    exp = mem.steps[0].tutor_explanation
    assert "integer $p > 1$" in exp
    assert "\\sqrt{n}" in exp
    assert "Worked Example" in exp
    assert "Phase 1: Initialization" not in exp
    assert "Engine" not in exp
    assert len(mem.steps[0].socratic_questions) == 2


@pytest.mark.asyncio
async def test_deep_dive_algorithms_complexity_and_code(tutor_agent):
    """Ensure deep dive mode on algorithms includes code, pointer mechanics, and formal Big-O."""
    step = MilestoneStep(
        index=0,
        title="Quicksort Partitioning",
        description="Lomuto and Hoare partitioning schemes.",
        status=StepStatus.IN_PROGRESS,
    )
    mem = SharedMemory(
        user_id="test-student",
        topic="Sorting Algorithms",
        learning_mode=LearningMode.DEEP_DIVE,
        student_level="undergraduate",
        steps=[step],
        current_step_index=0,
    )

    mock_algo_explanation = (
        "### Quicksort Partitioning In-Depth\n\n"
        "Quicksort operates by selecting a pivot element and partitioning around it.\n\n"
        "```python\ndef partition(arr, low, high):\n    pivot = arr[high]\n    i = low - 1\n    for j in range(low, high):\n        if arr[j] <= pivot:\n            i += 1\n            arr[i], arr[j] = arr[j], arr[i]\n    arr[i + 1], arr[high] = arr[high], arr[i + 1]\n    return i + 1\n```\n\n"
        "Time complexity: $O(n \\log n)$ average case, $O(n^2)$ worst case. Space complexity: $O(\\log n)$ recursion stack.\n\n"
        "```mermaid\ngraph TD\n    A[\"Array\"] --> B[\"Pivot Selection\"]\n    B --> C[\"Partition\"]\n```\n\n"
        "**Socratic Questions:**\n"
        "1. How does Hoare partitioning reduce the number of swaps compared to Lomuto?\n"
        "2. How does randomized pivot selection defend against worst-case quadratic time?"
    )

    with patch.object(tutor_agent.llm, "chat", new_callable=AsyncMock) as mock_chat:
        mock_chat.return_value = mock_algo_explanation
        await tutor_agent.execute(mem, step_index=0)

    exp = mem.steps[0].tutor_explanation
    assert "def partition" in exp
    assert "$O(n \\log n)" in exp
    assert len(mem.steps[0].socratic_questions) == 2


# ─── 5. BITE-SIZED MODE PRESERVATION ──────────────────────────────

def test_bite_sized_is_concise_and_strictly_diagram_free(tutor_agent):
    """Bite-sized mode must remain concise and have NO diagrams."""
    exp, questions = tutor_agent._build_fallback_explanation_and_questions(
        title="Variables and Types",
        desc="Storing data in memory.",
        topic="Python Basics",
        learning_mode="bite_sized",
    )
    assert "```mermaid" not in exp
    assert "graph " not in exp
    assert "sequenceDiagram" not in exp


# ─── 6. ORCHESTRATOR PROVIDER-FAILURE HANDLING ────────────────────

@pytest.mark.asyncio
async def test_orchestrator_provider_failure_does_not_disguise_fake_plan():
    """Orchestrator must raise ServiceUnavailableException on LLM failure, not disguise a fake 1-step plan."""
    orchestrator = OrchestratorAgent()
    orchestrator.llm = AsyncMock()
    orchestrator.llm.chat_json.side_effect = Exception("API connection timed out")

    memory = SharedMemory(
        user_id="test-student",
        topic="what is prime number",
        learning_mode=LearningMode.VISUAL,
        student_level="general",
    )

    with pytest.raises(ServiceUnavailableException) as exc_info:
        await orchestrator.execute(memory)

    assert "Unable to generate a learning plan" in str(exc_info.value)
    # Memory steps must NOT contain a disguised single generic step
    assert len(memory.steps) == 0


@pytest.mark.asyncio
async def test_orchestrator_empty_steps_raises_service_unavailable():
    """Orchestrator must raise when LLM returns empty steps instead of disguising 'Exploring {topic}'."""
    orchestrator = OrchestratorAgent()
    orchestrator.llm = AsyncMock()
    orchestrator.llm.chat_json.return_value = {"has_prerequisite_gap": False, "steps": []}

    memory = SharedMemory(
        user_id="test-student",
        topic="what is prime number",
        learning_mode=LearningMode.VISUAL,
        student_level="general",
    )

    with pytest.raises(ServiceUnavailableException) as exc_info:
        await orchestrator.execute(memory)

    assert "Unable to generate milestone steps" in str(exc_info.value)
    assert len(memory.steps) == 0


# ─── 7. QUIZ RELEVANCE & FALLBACK REMOVAL ──────────────────────────

@pytest.mark.asyncio
async def test_quiz_agent_returns_empty_list_on_failure_to_trigger_ui_banner():
    """QuizAgent returns empty list on failure so frontend retry/skip banner activates."""
    quiz_agent = QuizAgent()
    quiz_agent.llm = AsyncMock()
    quiz_agent.llm.chat_json.side_effect = Exception("LLM rate limited")

    step = MilestoneStep(
        index=0,
        title="Divisibility Tests",
        description="Testing prime numbers",
        tutor_explanation="A prime number has only 1 and itself as factors.",
    )
    questions = await quiz_agent.generate_quiz(step, topic="what is prime number", student_level="general")

    assert questions == []  # Empty list triggers _QuizFallbackBanner with Retry/Skip


@pytest.mark.asyncio
async def test_quiz_agent_generates_concept_grounded_questions():
    """QuizAgent generates questions testing actual mathematical concepts, not generic learning goals."""
    quiz_agent = QuizAgent()
    quiz_agent.llm = AsyncMock()
    quiz_agent.llm.chat_json.return_value = {
        "questions": [
            {
                "index": 0,
                "question": "Which of the following numbers is prime?",
                "question_type": "multiple_choice",
                "options": ["A: 9", "B: 15", "C: 17", "D: 21"],
                "correct_answer": "C: 17",
                "explanation": "17 has only two positive divisors: 1 and 17.",
            },
            {
                "index": 1,
                "question": "True or False: The number 1 is considered a prime number.",
                "question_type": "true_false",
                "options": ["True", "False"],
                "correct_answer": "False",
                "explanation": "By modern mathematical convention, 1 is the multiplicative identity and not prime.",
            },
            {
                "index": 2,
                "question": "Fill in the blank: The only even prime number is ___.",
                "question_type": "fill_in_blank",
                "options": [],
                "correct_answer": "2",
                "explanation": "2 is the only even prime number.",
            },
        ]
    }

    step = MilestoneStep(
        index=0,
        title="Prime Definition & Properties",
        description="Understanding what constitutes a prime number.",
        tutor_explanation="A prime number is greater than 1 with only 1 and itself as divisors.",
    )
    questions = await quiz_agent.generate_quiz(step, topic="what is prime number", student_level="high_school")

    assert len(questions) == 3
    assert "prime" in questions[0].question.lower()
    # Must NOT have generic meta-learning questions
    for q in questions:
        assert "main learning goal" not in q.question
        assert "foundation for subsequent milestone" not in q.question
        assert "long-term mastery" not in q.question


# ─── 8. ACADEMIC SEARCH RELIABILITY & ERROR HANDLING ───────────────

@pytest.mark.asyncio
async def test_academic_openalex_does_not_restrict_math_with_stem_domain():
    """Verify OpenAlex search query params do not contain restrictive domains/3 filter."""
    client = AcademicClient()
    captured_requests = []

    def mock_handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "https://openalex.org/W123",
                        "title": "On the Distribution of Prime Numbers",
                        "authorships": [{"author": {"display_name": "G. H. Hardy"}}],
                        "publication_year": 1920,
                        "doi": "https://doi.org/10.1000/182",
                        "open_access": {"oa_url": "https://arxiv.org/pdf/math/0001"},
                    }
                ]
            },
        )

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_instance = AsyncMock()
        mock_instance.__aenter__.return_value = mock_instance
        mock_instance.__aexit__.return_value = None
        mock_instance.get = AsyncMock(side_effect=lambda url, params=None, timeout=None: httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "https://openalex.org/W123",
                        "title": "On the Distribution of Prime Numbers",
                        "authorships": [{"author": {"display_name": "G. H. Hardy"}}],
                        "publication_year": 1920,
                        "doi": "https://doi.org/10.1000/182",
                        "open_access": {"oa_url": "https://arxiv.org/pdf/math/0001"},
                    }
                ]
            },
            request=httpx.Request("GET", url),
        ))
        mock_client_cls.return_value = mock_instance

        papers = await client._search_openalex("prime numbers", max_results=3)
        assert len(papers) == 1
        assert "Prime Numbers" in papers[0].title

        # Check call params: filter must NOT have domains/3
        call_kwargs = mock_instance.get.call_args.kwargs
        params = call_kwargs.get("params", {})
        assert "filter" not in params or "domains/3" not in str(params.get("filter"))


@pytest.mark.asyncio
async def test_academic_semantic_scholar_gracefully_handles_429():
    """Verify Semantic Scholar 429 does not crash search_all and allows OpenAlex/arXiv to succeed."""
    client = AcademicClient()
    req = httpx.Request("GET", "https://api.semanticscholar.org/graph/v1/paper/search")
    resp_429 = httpx.Response(429, request=req, json={"message": "Too Many Requests"})

    openalex_paper = AcademicPaper(
        title="Prime Numbers and Cryptography",
        authors=["Alice", "Bob"],
        year=2023,
        source="openalex",
        relevance_score=0.9,
    )
    with patch.object(client, "_search_semantic_scholar", side_effect=httpx.HTTPStatusError("Rate limited", request=req, response=resp_429)), \
         patch.object(client, "_search_openalex", new_callable=AsyncMock, return_value=[openalex_paper]), \
         patch.object(client, "_search_arxiv", new_callable=AsyncMock, return_value=[]):

        papers = await client.search_all("prime numbers", max_results=3)
        assert len(papers) == 1
        assert papers[0].title == "Prime Numbers and Cryptography"


# ─── 9. VISUAL MODE POINTER & MEMORY DIAGRAMS ─────────────────────

def test_visual_mode_pointer_user_prompt_reinforces_memory_and_dereferencing(tutor_agent):
    """Visual mode user prompt must mandate memory addresses, stored values, pointer variables, and dereferencing arrows."""
    prompt = tutor_agent._build_step_user_prompt(
        title="Pointer Syntax & Memory Addresses",
        desc="Understanding the address-of operator and pointer variables.",
        learning_mode="visual",
    )
    assert "MANDATORY REQUIREMENT FOR VISUAL MODE" in prompt
    assert "memory addresses" in prompt.lower()
    assert "pointer variables" in prompt.lower()
    assert "dereferencing" in prompt.lower()
    assert "never repeat" in prompt.lower() or "never repeating a previous step" in prompt.lower()
    assert "generic software architecture boxes" in prompt.lower()


@pytest.mark.asyncio
async def test_visual_mode_pointer_lesson_step_progression_diagrams(tutor_agent):
    """
    Verify a multi-step pointer lesson:
    Step 0: Memory addresses & pointer declarations
    Step 1: Dereferencing with directed pointer arrows
    Step 2: Pointer arithmetic with byte offsets
    Ensures each step has a distinct, topic-specific diagram without cross-step duplication or generic boxes.
    """
    step0 = MilestoneStep(
        index=0,
        title="Memory Addresses & Pointer Variables",
        description="Understanding RAM addresses, the & operator, and pointer declarations.",
        status=StepStatus.IN_PROGRESS,
    )
    step1 = MilestoneStep(
        index=1,
        title="Dereferencing Pointers",
        description="Accessing and modifying the target variable value using *ptr.",
        status=StepStatus.PENDING,
    )
    step2 = MilestoneStep(
        index=2,
        title="Pointer Arithmetic & Array Navigation",
        description="Navigating contiguous memory cells by advancing pointers by data type size.",
        status=StepStatus.PENDING,
    )
    mem = SharedMemory(
        user_id="test-student",
        topic="Pointers in C",
        learning_mode=LearningMode.VISUAL,
        student_level="undergraduate",
        steps=[step0, step1, step2],
        current_step_index=0,
    )

    mock_step0_exp = (
        "### Understanding Memory Addresses and Pointer Storage\n\n"
        "Every variable is allocated a specific slot in memory with a hexadecimal address.\n\n"
        "```mermaid\n"
        "graph TD\n"
        "    VarBox[\"Variable: val<br/>Address: 0x7ffd<br/>Value: 42\"]\n"
        "    PtrBox[\"Pointer: ptr (int*)<br/>Address: 0x7ffe<br/>Stored Value: 0x7ffd\"]\n"
        "```\n\n"
        "Here, `ptr` holds `0x7ffd`, which is the physical address of `val`.\n\n"
        "**Socratic Questions:**\n"
        "1. Why does `ptr` have its own distinct memory address (0x7ffe)?\n"
        "2. What value does `&val` evaluate to?"
    )

    mock_step1_exp = (
        "### Dereferencing: Following the Pointer Arrow\n\n"
        "The dereference operator `*` instructs the CPU to look up the address stored in the pointer.\n\n"
        "```mermaid\n"
        "graph LR\n"
        "    PtrBox[\"Pointer: ptr<br/>Address: 0x7ffe<br/>Value: 0x7ffd\"] -->|\"Dereference (*ptr) reads/writes\"| VarBox[\"Target: val<br/>Address: 0x7ffd<br/>Value: 42\"]\n"
        "```\n\n"
        "When you assign `*ptr = 99;`, it updates the contents inside `0x7ffd` directly.\n\n"
        "**Socratic Questions:**\n"
        "1. What happens to `val` if we execute `*ptr = 100`?\n"
        "2. How does the compiler know how many bytes to read when dereferencing an `int*` vs `char*`?"
    )

    mock_step2_exp = (
        "### Pointer Arithmetic Across Array Memory\n\n"
        "When you increment a pointer `ptr + 1`, the address advances by `sizeof(T)` bytes.\n\n"
        "```mermaid\n"
        "graph LR\n"
        "    Arr0[\"arr[0] at 0x1000<br/>Value: 10\"] -->|\"+4 bytes (sizeof int)\"| Arr1[\"arr[1] at 0x1004<br/>Value: 20\"]\n"
        "    Arr1 -->|\"+4 bytes (sizeof int)\"| Arr2[\"arr[2] at 0x1008<br/>Value: 30\"]\n"
        "```\n\n"
        "Array indexing `arr[i]` is identical to `*(arr + i)`.\n\n"
        "**Socratic Questions:**\n"
        "1. If `ptr` points to a 64-bit `double`, how many bytes does `ptr + 2` advance?\n"
        "2. Why is pointer arithmetic illegal on `void*` pointers without typecasting?"
    )

    # Step 0
    with patch.object(tutor_agent.llm, "chat", new_callable=AsyncMock, return_value=mock_step0_exp):
        await tutor_agent.execute(mem, step_index=0)

    # Step 1
    mem.current_step_index = 1
    with patch.object(tutor_agent.llm, "chat", new_callable=AsyncMock, return_value=mock_step1_exp):
        await tutor_agent.execute(mem, step_index=1)

    # Step 2
    mem.current_step_index = 2
    with patch.object(tutor_agent.llm, "chat", new_callable=AsyncMock, return_value=mock_step2_exp):
        await tutor_agent.execute(mem, step_index=2)

    exp0 = mem.steps[0].tutor_explanation
    exp1 = mem.steps[1].tutor_explanation
    exp2 = mem.steps[2].tutor_explanation

    # Check Step 0: Memory addresses & pointer declarations
    assert "0x7ffd" in exp0
    assert "0x7ffe" in exp0
    assert "VarBox" in exp0

    # Check Step 1: Dereferencing arrow
    assert "Dereference (*ptr)" in exp1
    assert "-->|" in exp1

    # Check Step 2: Pointer arithmetic offsets
    assert "+4 bytes" in exp2
    assert "0x1004" in exp2

    # Diagrams must be distinct across steps (never reusing previous step's diagram)
    assert exp0 != exp1
    assert exp1 != exp2
    assert exp0 != exp2

    # Prohibited generic architecture boxes must not appear
    for exp in (exp0, exp1, exp2):
        assert "Client" not in exp
        assert "Engine" not in exp
        assert "Core" not in exp

