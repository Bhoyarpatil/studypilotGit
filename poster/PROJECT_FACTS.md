# PROJECT FACTS: StudyPilot (EduTechAI)
> **Final Year Project | B.Tech in Artificial Intelligence**  
> **Project Guide:** Dr. Sneha Bohra  
> **Status:** Codebase Verified (Strict Empirical Audit — Zero Unverified Claims)

---

## 1. Project Title & Tagline
- **Project Title:** StudyPilot (EduTechAI)
  *(Verified: `title: 'StudyPilot'` in Flutter Client `main.dart`, `EduTechAI — AI-Based Adaptive Learning Platform` across backend engine, API specs, and schemas).*
- **One-Line Subtitle / Tagline:**
  *"An Adaptive Multi-Agent Educational Workspace Featuring Autonomous Socratic Tutoring, Semantic Video Deep-Linking, and Grounded Scholarly Research."*

---

## 2. Abstract
Traditional online learning platforms present students with either static, one-size-fits-all textbooks or unstructured conversational chatbots prone to cognitive overload, hallucinated pacing, and superficial answers. **StudyPilot (EduTechAI)** resolves these challenges by introducing an adaptive educational workspace governed by an autonomous multi-agent Blackboard architecture. When a student enters any topic, an **Orchestrator** supervisor decomposes the subject into 4–7 progressive milestone steps while automatically detecting prerequisite conceptual gaps. Concurrently, a **Socratic Tutor** delivers guided pedagogical instruction using stage-calibrated real-world analogies, interactive Mermaid.js architecture diagrams, and reflective inquiry, while parallel worker agents pinpoint timestamped YouTube video explanations via ChromaDB transcript embeddings and curate peer-reviewed literature from OpenAlex, Semantic Scholar, and arXiv. Formative comprehension is verified at every milestone through dynamically generated, context-grounded quizzes connected to a real-time XP and streak gamification engine, with complete learning journeys exportable as structured Markdown and executive-grade PDF study guides.

---

## 3. System Architecture (Real Data & Execution Flow)
The system operates on an asynchronous **Supervisor–Worker Blackboard Design Pattern** coordinated via a central `SharedMemory` state machine:

```
[User / Student Workspace]
         │
         ▼  (HTTP REST & Bi-Directional WebSockets)
[Frontend Client Layer]
  • Flutter Cross-Platform Client (Riverpod State Management, SplitLearningWorkspace)
  • Streamlit Web UI (Secondary / Admin Diagnostic Workspace)
         │
         ▼  (FastAPI Async Server: JWT Cookie Auth, 33-Privilege RBAC Matrix)
[API & Orchestration Perimeter]
         │
         ▼  (Reads & Writes via Pydantic Blackboard Domain Model)
┌─────────────────────────────────────────────────────────────────────────────┐
│                       CENTRAL BLACKBOARD: SharedMemory                      │
│   (Session Identity, Unified MilestoneStep Array, Literature, Gamification)  │
└──────┬──────────────────────┬────────────────────────┬──────────────────────┘
       │                      │                        │
       ▼                      ▼                        ▼
[Orchestrator Agent]    [Socratic Tutor Agent]   [Academic Researcher Agent]
 (Supervisor Planner)    (Pedagogical Engine)     (Tri-Repo Literature)
 • Topic Decomposition   • Stage-Calibrated       • OpenAlex Works API
 • Prerequisite Warmup     Anchor Analogies       • Semantic Scholar (SciTLDR)
 • Milestone Planning    • Mermaid.js Diagrams    • arXiv STEM Preprints
       │                 • Token Stream (WS)      • Session-Level Curation
       │                      │                        │
       │                      ▼                        │
       │                [Quiz Agent]                   │
       │                 (Grounded Knowledge Check)    │
       │                 • Multiple Choice, T/F, Fill  │
       │                 • Context-Strict Generation   │
       │                      │                        │
       └──────────────┬───────┴────────────────────────┘
                      ▼
            [YouTube Curator Agent]
             (Semantic Video Deep-Linking)
             • YouTube Data API v3 Discovery
             • Subtitle Transcript Extraction
             • ChromaDB Vector Store Embeddings
             • Exact Timestamp Isolation (&t=seconds)
                      │
                      ▼
            [Synthesizer Agent]
             (Read-Only Event Serialization Layer)
             • Typed WebSocket Event Assembly
                      │
                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                           STORAGE & PERSISTENCE                             │
│  • Relational DB: SQLite / PostgreSQL via SQLAlchemy Async ORM + Alembic    │
│  • Vector Store: ChromaDB (Embedded Subtitle Transcript Chunks)             │
│  • Note on OCR: UNVERIFIED / Not Implemented in Codebase                   │
│    (System uses digital transcript extraction & scholarly APIs, not OCR)   │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │
                                      ▼
[Generated System Outputs]
  • Reactive Multi-Panel Flutter Workspace with LaTeX Math & Mermaid Visuals
  • Interactive Timestamped Video Clips & AI-Summarized Scholarly Paper Cards
  • Evaluated Quizzes with Instant Explanations & XP/Streak Gamification
  • Downloadable Multi-Step Markdown (.md) and Styled PDF (.pdf) Study Artifacts
```

---

## 4. Objectives
- **Autonomous Multi-Agent Curriculum Decomposition:** Dynamically decompose any subject into 4–7 progressive milestone steps, automatically identifying and injecting prerequisite warmup modules for advanced topics.
- **Pedagogical Socratic Instruction:** Guide comprehension through inquiry and concrete mental models using stage-calibrated analogies and auto-generated Mermaid.js conceptual architecture diagrams.
- **Semantic Multimodal Deep-Linking:** Automatically discover relevant educational videos and isolate the precise 1–2 minute timestamp segments (`&t=...`) explaining the milestone concept using ChromaDB transcript embeddings.
- **Scholarly Literature Curation with Zero Latency:** Retrieve seminal open-access preprints and peer-reviewed papers (OpenAlex, Semantic Scholar, arXiv) with AI SciTLDR summaries and 4-tier dead-link resolution.
- **Context-Grounded Formative Evaluation:** Generate dynamic 3-question comprehension checks derived exclusively from the tutor's explanation to guarantee 100% test validity and prevent hallucinated grading.
- **Enterprise-Grade Governance & Gamification:** Protect platform resources through a 33-privilege RBAC hierarchy across subscription tiers while motivating learners via real-time XP, streaks, and PDF/Markdown exports.

---

## 5. Generated Artifacts / Outputs
1. **Progressive Milestone Learning Plan:** A sequenced 4–7 step curriculum roadmap detailing prerequisites, learning objectives, and estimated completion times.
2. **Socratic Pedagogical Lessons:** Token-by-token streamed instructional narratives featuring level-calibrated anchor analogies (Middle School through Graduate) and guiding Socratic questions.
3. **Interactive Mermaid.js Architecture Diagrams:** Syntactically validated conceptual diagrams (`graph TD` / `graph LR`) dynamically rendered directly inside the Flutter workspace.
4. **Timestamp-Accurate Educational Video Clips:** Curated YouTube video players pre-seeked to exact explanation timestamps (`&t=start_seconds`) derived via semantic transcript search.
5. **Scholarly Literature Cards with AI Key Insights:** Curated open-access papers featuring AllenAI SciTLDR 1-sentence summaries, inverted-index reconstructed abstracts, and DOI/PDF action links.
6. **Formative Knowledge Check Quizzes:** 3-question adaptive assessments (Multiple Choice, True/False, Fill-in-the-Blank) with real-time scoring and explanatory answer rationales.
7. **Gamification Progression Ledger:** Live XP rewards, streak bonuses, level titles (Level 1 Curious Explorer to Level 10 Grand Sage), and celebration modals.
8. **Portable Multi-Format Study Guides:** Complete learning sessions exported as structured Markdown (`.md` with raw Mermaid blocks) and publication-styled PDF (`.pdf`) documents.

---

## 6. Core Features (Strictly Verified as Built)
- **Blackboard Multi-Agent Orchestration:** Six specialized agents (Orchestrator, Socratic Tutor, YouTube Curator, Academic Researcher, Quiz Agent, Synthesizer) coordinated around a centralized `SharedMemory` state machine without brittle point-to-point coupling.
- **Tri-Mode & Penta-Level Personalization Matrix:** Seamless adaptation across 3 learning modes (*Visual*, *Deep Dive*, *Bite-Sized*) and 5 education levels (*Middle School*, *High School*, *Undergraduate*, *Graduate*, *General Curious*).
- **Dual-Panel Responsive Flutter Workspace:** High-performance desktop and mobile interface featuring a fluid resizable divider, distraction-free fullscreen overlays, LaTeX math rendering, and embedded iframe video playback.
- **Vector-Based Video Subtitle Pinpointing:** Ingestion of subtitle transcripts into a ChromaDB vector store, applying semantic similarity search to locate the exact second markers where a concept is explained.
- **Tri-Repository Scholarly Research Engine:** Asynchronous parallel querying of OpenAlex, Semantic Scholar, and arXiv with inverted-index abstract reconstruction and 4-tier URL failover resolution.
- **Granular RBAC & Subscription Monetization:** Comprehensive 33-privilege authorization matrix governing session limits, video curation depth, follow-up conversation caps, and export capabilities across *Free*, *Pro*, *Ultra*, and *Admin* roles.

---

## 7. Project Value / Impact
- **Eliminates Passive Learning Fatigue:** Replaces superficial chatbot dumps and static textbooks with active Socratic dialogue, requiring students to reflect, deduce, and articulate conceptual answers.
- **Removes Video Navigation Friction:** Eliminates manual seeking through 45-minute lectures by mathematically isolating and jumping directly to the exact 60–120 seconds relevant to the active milestone.
- **Democratizes Scholarly Research:** Makes primary scientific literature accessible to younger students and undergraduates by pairing seminal papers with AI SciTLDR summaries and open-access links.
- **Sustains Intrinsic & Extrinsic Motivation:** Integrates immediate feedback loops, positive gamification mechanics (XP, streak multipliers, milestone celebrations), and zero-friction step navigation to maximize course completion rates.
- **Provides Permanent, Shareable Knowledge Artifacts:** Generates self-contained, offline-ready PDF study guides and Markdown summaries, empowering students to integrate their learning into Notion, Obsidian, or classroom submissions.

---

## 8. Development Phases
- **Phase 1: Multi-Agent Core & Blackboard Architecture**
  - Engineered abstract `BaseAgent` and centralized `SharedMemory` Pydantic state machine.
  - Implemented the Orchestrator, Socratic Tutor, and Quiz agents with calibrated prompt templates.
  - Built a provider-agnostic async LLM client supporting Google Gemini 3.6 Flash, Groq Cloud (Llama 3.1 8B Instant), and Ollama.
- **Phase 2: External Knowledge Integration & Persistence Engine**
  - Integrated YouTube Data API v3 and `youtube-transcript-api` with a ChromaDB vector store for semantic timestamp pinpointing.
  - Developed parallel async retrieval across OpenAlex, Semantic Scholar (SciTLDR), and arXiv with abstract reconstruction.
  - Deployed SQLAlchemy async ORM database infrastructure supporting SQLite and PostgreSQL with Alembic schema versioning.
- **Phase 3: Security, Subscription Gating & Session Export Pipeline**
  - Architected a 33-privilege Role-Based Access Control (RBAC) engine across Free, Pro, Ultra, and SuperAdmin tiers.
  - Built FastAPI dependency-injection route guards and runtime limit resolvers for sessions, videos, and follow-ups.
  - Implemented dual-format session export converting blackboard state into Markdown (`.md`) and styled PDF (`.pdf`) via `xhtml2pdf`.
- **Phase 4: Flutter Workspace Client, Real-Time Streaming & Verification**
  - Developed cross-platform Flutter client with Riverpod state management, split-screen command hub, and adaptive mobile layouts.
  - Constructed low-latency WebSocket streaming pipeline delivering token chunks, optimistic local caching, and sequenced celebrations.
  - Validated platform resilience through an end-to-end pytest suite covering all 15 mode/level permutations, deep-dive stability, and WebSocket concurrency guards.

---

## 9. Technology Stack (Exact Verified Frameworks & Versions)
- **Frontend Client Architecture:**
  - Framework: Flutter SDK (Dart SDK `^3.12.2`)
  - State Management: `flutter_riverpod: ^3.4.2`
  - Routing & Navigation: `go_router: ^17.5.0`
  - Network & Session: `dio: ^5.11.0`, `dio_cookie_manager: ^3.5.0`, `cookie_jar: ^4.0.9`
  - Real-Time Communication: `web_socket_channel: ^3.0.3`
  - Media & Visual Rendering: `youtube_player_iframe: ^6.0.2`, `webview_flutter: ^4.14.1`, `flutter_markdown: ^0.7.7+1`, `flutter_math_fork: ^0.7.4` (LaTeX), `fl_chart: ^0.70.2`
  - Code Generation: `freezed: ^3.2.5`, `json_serializable: ^6.14.1`, `build_runner: ^2.15.1`
- **Backend API & Orchestration Server:**
  - Language & Runtime: Python `>=3.12`
  - API Framework: FastAPI `>=0.115.0`
  - ASGI Server: Uvicorn `[standard] >=0.32.0`
  - WebSocket Protocol: WebSockets `>=14.0`
  - Async HTTP Client: HTTPX `>=0.27.0`
  - Schema & Config Validation: Pydantic `>=2.9.0`, Pydantic-Settings `>=2.5.0`
  - Authentication & Cryptography: PyJWT `>=2.8.0`, BCrypt `>=4.0.0`
- **AI Models & Inference Infrastructure:**
  - Primary LLM: Google Gemini (`gemini-3.6-flash`) via OpenAI-compatible endpoint
  - Fallback / Alternative LLMs: Groq Cloud SDK (`groq >=0.11.0`, model `llama-3.1-8b-instant`, fallback `openai/gpt-oss-20b`), Ollama (local)
  - Visual Diagramming Engine: Mermaid.js (`mermaid.min.js`, v11.x)
- **External Scholarly & Multimedia APIs:**
  - Video Search: YouTube Data API v3 (`google-api-python-client`)
  - Subtitle Mining: `youtube-transcript-api >=0.6.0`
  - Academic Sources: OpenAlex Works REST API, Semantic Scholar Graph API (AllenAI SciTLDR), arXiv Export Query XML API
  - OCR Status: **UNVERIFIED / Not Present in Codebase** *(The system processes digital transcripts and scholarly API metadata; no OCR library like Tesseract/EasyOCR is integrated).*
- **Databases & Vector Stores:**
  - Relational Database: SQLite (`sqlite+aiosqlite:///./data/edutechai.db`) / PostgreSQL (`asyncpg >=0.30.0`)
  - ORM & Migrations: SQLAlchemy `[asyncio] >=2.0.0`, Alembic `>=1.13.0`, aiosqlite `>=0.20.0`
  - Vector Database: ChromaDB `>=0.5.0` (Local persistent storage for subtitle embeddings)
- **Export & Document Processing:**
  - Markdown Parser: `markdown >=3.10.0`
  - PDF Generation: `xhtml2pdf >=0.2.17`
- **Alternative / Diagnostics UI:**
  - Streamlit `>=1.38.0` (`ui.py`, `home_ui.py`, `admin_ui.py`)
- **Testing & Tooling:**
  - Test Harness: Pytest `>=8.0.0`, `pytest-asyncio >=0.24.0`
  - Linting & Static Typing: Ruff `>=0.6.0`, Mypy `>=1.11.0`
