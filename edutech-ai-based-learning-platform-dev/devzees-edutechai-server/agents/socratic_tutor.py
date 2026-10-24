"""
EduTechAI — Socratic Tutor Agent

The teaching voice of the system. Generates warm, engaging explanations
using the Socratic method — guiding students to discover understanding
through questions and analogies rather than giving direct answers.

Reads: memory.steps[step_index], memory.learning_mode, memory.student_level, memory.conversation_history
Writes: memory.step_results[step_index].explanation, .socratic_questions
Model: config.SOCRATIC_TUTOR_MODEL

Supports token-by-token streaming via Groq streaming API for real-time UI rendering.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any, AsyncGenerator

from agents.base import BaseAgent
from models.schemas import StepStatus
from models.shared_memory import SharedMemory


class SocraticTutorAgent(BaseAgent):
    """
    Socratic teaching agent.

    For each milestone step, generates:
    - A clear, age-appropriate explanation with analogies
    - 1-2 guiding Socratic questions
    - Adapts style based on learning mode and student level
    """

    async def explain_step_with_questions(
        self,
        step: Any,
        topic: str = "",
        learning_mode: Any = "visual",
        student_level: str = "general",
    ) -> tuple[str, list[str]]:
        """Generate explanation AND 2 suggested Socratic questions."""
        from models.schemas import LearningMode

        mode_val = learning_mode.value if hasattr(learning_mode, "value") else str(learning_mode)
        mode_enum = LearningMode(mode_val) if mode_val in [m.value for m in LearningMode] else LearningMode.VISUAL

        title = getattr(step, "title", str(step))
        desc = getattr(step, "description", "")
        is_pre = str(getattr(step, "is_prerequisite", False))

        step_idx = getattr(step, "index", 0)
        is_first = (step_idx == 0)
        step_num = step_idx + 1

        template = self._load_prompt_template("socratic_tutor")
        system_prompt = self._format_prompt(
            template,
            topic=topic,
            step_title=title,
            step_description=desc,
            step_number=step_num,
            total_steps=max(step_num, 1),
            student_level=student_level,
            learning_mode=mode_enum.value,
            is_first_step=str(is_first),
            is_prerequisite=is_pre,
        )

        user_prompt = self._build_step_user_prompt(
            title=title,
            desc=desc,
            learning_mode=mode_enum.value,
            student_level=student_level,
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        model = self.settings.get_model_for_agent("socratic_tutor")
        try:
            response = await self.llm.chat(
                model=model,
                messages=messages,
                temperature=0.7,
                max_tokens=2048,
            )
            return self._parse_response(response)
        except Exception as e:
            self.logger.error(f"Socratic Tutor LLM call failed: {e}")
            return self._build_fallback_explanation_and_questions(
                title=title,
                desc=desc,
                topic=topic,
                learning_mode=mode_enum.value,
            )

    def _build_step_user_prompt(
        self,
        title: str,
        desc: str,
        learning_mode: str,
        student_level: str = "general",
    ) -> str:
        """Reinforce domain-, mode-, and level-specific requirements in the user turn."""
        base_prompt = f"Please explain this step: {title} — {desc}"
        mode_str = (learning_mode or "").lower()
        level_str = (student_level or "general").lower()

        # Level directive
        level_directives = {
            "middle_school": "EXPLICIT LEVEL REQUIREMENT: Tailor for a Middle School learner. Use simple everyday language, simple vocabulary, everyday analogies, concrete relatable examples, and small steps. Avoid advanced jargon unless explicitly defined.",
            "high_school": "EXPLICIT LEVEL REQUIREMENT: Tailor for a High School student. Use clear conceptual explanations, standard terminology, and step-by-step worked examples without assuming collegiate math.",
            "undergraduate": "EXPLICIT LEVEL REQUIREMENT: Tailor for an Undergraduate university student. Use formal academic vocabulary, formal definitions, academic rigor, algorithmic/system mechanics, and real-world engineering depth.",
            "graduate": "EXPLICIT LEVEL REQUIREMENT: Tailor for a Graduate-level researcher. Provide advanced theoretical rigor, theoretical depth, formal definitions, boundary conditions, edge cases, research context, and critical analysis.",
            "general": "EXPLICIT LEVEL REQUIREMENT: Tailor for a General Curiosity learner. Use an accessible, engaging exploratory tone with intuitive mental models, explaining unfamiliar terms clearly.",
        }
        level_note = level_directives.get(level_str, level_directives["general"])

        if "visual" in mode_str:
            return (
                f"{base_prompt}\n\n"
                f"{level_note}\n\n"
                "MANDATORY REQUIREMENT FOR VISUAL MODE:\n"
                "- You MUST include a clear, valid ```mermaid\n...\n``` diagram illustrating THIS SPECIFIC STEP's actual subject matter (e.g., factor trees or divisibility tests for math; node and pointer links for data structures; candidate elimination for algorithms; protocol handshakes for networks).\n"
                "- Mermaid Syntax Rule: Always enclose node labels in double quotes (e.g. A[\"VFD Controller\"] --> B[\"Inverter (PWM)\"]) so parentheses, colons, or commas never break Mermaid.js parsing.\n"
                "- For pointers and memory concepts: Explicitly diagram variables with their memory addresses (e.g., 0x7ffd), stored values, pointer variables (`ptr` storing `0x7ffd`), and directed arrows showing dereferencing (`*ptr`) pointing directly to the target memory cell.\n"
                "- For sequential steps: The diagram must represent the specific concept of THIS step (e.g., memory layout vs dereferencing vs pointer arithmetic), never repeating a previous step's diagram.\n"
                "- STRICT PROHIBITION: NEVER generate generic software architecture boxes (Client/Input, Engine, Core, System, Request/Response) or meta-learning flows (Topic -> Core Mechanism -> Mastery) unless the topic is literally client-server software architecture.\n"
                "- Provide a concrete walkthrough explaining the diagram's nodes and transitions before the Socratic Questions."
            )
        elif "deep_dive" in mode_str or "deep dive" in mode_str:
            return (
                f"{base_prompt}\n\n"
                f"{level_note}\n\n"
                "MANDATORY REQUIREMENT FOR DEEP DIVE MODE:\n"
                "- Provide a rigorous, in-depth explanation grounded directly in this topic's domain.\n"
                "- If Mathematics or Quantitative: explain formal definitions, essential properties, concrete worked calculations, examples vs. non-examples, and common student misconceptions. DO NOT invent arbitrary Big-O complexity or software lifecycle phases (Phase 1: Initialization, Phase 2: Execution, Phase 3: Verification).\n"
                "- If Computer Science or Algorithms: include annotated code/pseudocode, memory/pointer mechanics, and derive formal Big-O time and space complexity specific to the algorithm.\n"
                "- Include a topic-specific ```mermaid\n...\n``` diagram illustrating the internal mechanics for this step before the Socratic Questions.\n"
                "- Always quote node labels in double quotes (e.g. A[\"Module\"] --> B[\"Component (Active)\"]) to guarantee valid Mermaid syntax."
            )
        elif "bite_sized" in mode_str or "bite sized" in mode_str:
            return (
                f"{base_prompt}\n\n"
                f"{level_note}\n\n"
                "MANDATORY REQUIREMENT FOR BITE-SIZED MODE: Keep the explanation concise, focused, and simple (2-3 short paragraphs or bullet points). "
                "Do NOT include any Mermaid diagrams or lengthy proofs."
            )
        return f"{base_prompt}\n\n{level_note}"

    def _build_fallback_explanation_and_questions(
        self,
        title: str,
        desc: str,
        topic: str,
        learning_mode: str,
    ) -> tuple[str, list[str]]:
        """
        Produce a clear, honest status explanation when LLM call fails or quota is exhausted.
        Does NOT emit generic software templates, fake diagrams, or fabricated complexity claims.
        """
        clean_title = re.sub(r'["`\[\]\(\)\{\}]', '', title).strip() or "Concept"
        clean_topic = re.sub(r'["`\[\]\(\)\{\}]', '', topic).strip() or "Topic"

        explanation = (
            f"### ⚠️ AI Provider Temporarily Unavailable\n\n"
            f"StudyPilot could not reach the AI learning engine to generate an in-depth lesson for **{clean_title}** within **{clean_topic}**.\n\n"
            f"**Step Objective:** {desc}\n\n"
            f"The upstream AI provider is currently experiencing high demand or rate limits. "
            f"Please click **Regenerate Step** to retry generating this lesson."
        )
        questions: list[str] = []
        return explanation, questions

    def _generate_fallback_followup(
        self,
        question: str,
        step_title: str,
        topic: str,
        explanation: str = "",
    ) -> str:
        """
        Generate a pedagogically rich, structured Socratic explanation for student follow-up questions
        when external LLM quota is exhausted or offline mode is active.
        """
        q_lower = (question or "").lower()
        topic_lower = (topic or "").lower()
        title_lower = (step_title or "").lower()

        # 1. Computer Networks / Networking concepts
        if any(w in q_lower for w in ["network", "simple language", "analogy", "example", "how it works", "internet"]) and ("network" in topic_lower or "network" in title_lower or "network" in q_lower):
            return (
                "### 🌐 Understanding Computer Networks with a Simple Analogy\n\n"
                "Think of a **computer network** like a bustling **city postal & delivery system**:\n\n"
                "1. **The Devices (Computers/Phones):** These are like houses with unique addresses (**IP Addresses**).\n"
                "2. **The Data (Messages/Websites):** When you send an email or stream video, the data is sliced into small envelopes called **packets**.\n"
                "3. **The Routers & Switches:** These act like mail sorting facilities and traffic officers. They look at the destination IP address on each packet and forward it across the fastest available route.\n"
                "4. **Protocols (like TCP/IP):** These are the postal rules ensuring that if a packet gets lost in transit, it is automatically requested again and reassembled in the correct order.\n\n"
                "**Real-World Example:**\n"
                "When you type `google.com` in your browser, your computer asks a Domain Name System (DNS — like a phonebook) for Google's numeric IP address, sends request packets across fiber cables and routers across the globe, and Google's server sends back webpage packets in less than a second!\n\n"
                "*(Delivered via StudyPilot Socratic Engine — Offline Educational Mode)*\n\n"
                "**Socratic Question:**\n"
                "Why do you think networks split data into thousands of tiny packets rather than sending one massive block of data all at once?"
            )

        # 2. OSI Model / Network Layers
        if any(w in q_lower for w in ["osi", "layer", "layers", "model"]):
            return (
                "### 🧱 The OSI Model: 7 Layers of Communication\n\n"
                "The **OSI (Open Systems Interconnection) model** organizes complex network communication into 7 distinct, collaborative layers:\n\n"
                "- **Layer 7 — Application:** What the user sees (HTTP, HTTPS, DNS, FTP).\n"
                "- **Layer 6 — Presentation:** Data formatting and encryption (SSL/TLS, JPEG, ASCII).\n"
                "- **Layer 5 — Session:** Manages connections and conversations between apps.\n"
                "- **Layer 4 — Transport:** Reliable end-to-end delivery (TCP for reliability, UDP for speed).\n"
                "- **Layer 3 — Network:** Routing packets between different networks using logical IP addresses.\n"
                "- **Layer 2 — Data Link:** Framing data and physical device delivery using MAC addresses (Switches).\n"
                "- **Layer 1 — Physical:** Raw electrical, optical, or radio pulses traveling over cables or Wi-Fi.\n\n"
                "**Analogy:**\n"
                "Imagine sending an executive letter: You draft the text (Application), translate/sign it (Presentation), seal the envelope (Session/Transport), address the house and city (Network/Data Link), and hand it to a postal courier vehicle on the road (Physical).\n\n"
                "*(Delivered via StudyPilot Socratic Engine — Offline Educational Mode)*\n\n"
                "**Socratic Question:**\n"
                "If an email fails to send because a Wi-Fi cable was physically unplugged, which layer experienced the failure?"
            )

        # 3. TCP vs UDP
        if any(w in q_lower for w in ["tcp", "udp", "handshake", "packet", "reliable"]):
            return (
                "### ⚖️ TCP vs. UDP: Choosing the Right Transport Protocol\n\n"
                "Both **TCP** and **UDP** operate at the Transport Layer (Layer 4), but with contrasting priorities:\n\n"
                "- **TCP (Transmission Control Protocol):** Connection-oriented and guaranteed. It performs a **Three-Way Handshake** (`SYN`, `SYN-ACK`, `ACK`), tracks every packet sequence number, and retransmits lost packets.\n"
                "- **UDP (User Datagram Protocol):** Connectionless and fast ('fire and forget'). It sends packets without establishing a connection or confirming delivery.\n\n"
                "**Analogy:**\n"
                "TCP is like sending a **certified registered letter** where the recipient must sign for it. UDP is like a **live loudspeaker broadcast**; listeners who miss a second don't stop the announcer from speaking.\n\n"
                "*(Delivered via StudyPilot Socratic Engine — Offline Educational Mode)*\n\n"
                "**Socratic Question:**\n"
                "Why do online multiplayer gaming and live video streaming prefer UDP over TCP, even if a few packets get dropped?"
            )

        # 4. IP Addresses & Routing / DNS
        if any(w in q_lower for w in ["ip", "dns", "router", "routing", "switch", "mac"]):
            return (
                "### 🧭 IP Addresses, Routers, and DNS in Action\n\n"
                "Every connected device requires an identifier, and networks require directional routing:\n\n"
                "- **IP Address (Logical Address):** Identifies where a device is on the global internet (e.g., IPv4 `192.168.1.1` or IPv6).\n"
                "- **MAC Address (Physical Address):** Burned into the network card hardware, used for local hops on the same LAN.\n"
                "- **DNS (Domain Name System):** The internet's address book. Translates human-readable names (`github.com`) into computer-routable IP addresses (`140.82.121.4`).\n"
                "- **Routers vs. Switches:** Switches direct traffic inside your home/office (LAN) using MAC addresses; routers connect your LAN to external networks using IP routing tables.\n\n"
                "*(Delivered via StudyPilot Socratic Engine — Offline Educational Mode)*\n\n"
                "**Socratic Question:**\n"
                "What would happen to the internet if every user had to memorize and type numeric IP addresses instead of domain names?"
            )

        # 5. Programming / Python concepts
        if any(w in q_lower for w in ["python", "variable", "function", "loop", "class", "programming", "code"]):
            return (
                f"### 🐍 Core Programming Principles in {topic}\n\n"
                f"Regarding your question about **{question}**:\n\n"
                "- **Variables:** Named containers in memory storing values (e.g., numbers, text, collections).\n"
                "- **Functions:** Reusable blocks of code that take inputs, perform operations, and return results.\n"
                "- **Control Flow (If/Else, Loops):** Guides decision-making and repetitive tasks efficiently.\n\n"
                "**Analogy:**\n"
                "Writing a program is like crafting a cooking recipe: variables are your ingredients, functions are specific cooking steps (like 'knead' or 'bake'), and loops repeat an action until the timer goes off.\n\n"
                "*(Delivered via StudyPilot Socratic Engine — Offline Educational Mode)*\n\n"
                "**Socratic Question:**\n"
                f"How might you use a function to simplify the operations in {step_title}?"
            )

        # 6. General / Contextual Educational Fallback
        return (
            f"I am unable to answer your question about **{question}** right now because the AI service is temporarily unavailable or experiencing high demand. "
            f"Please try asking your question again in a moment."
        )

    async def answer_followup(
        self,
        question: str,
        step_title: str,
        step_description: str,
        explanation: str,
        topic: str,
        student_level: str,
        chat_history: list[dict[str, str]] | None = None,
    ) -> str:
        """Answer a student's follow-up question about the current step."""
        system_prompt = (
            f"You are the Socratic Tutor Agent teaching a {student_level} level student about '{topic}'.\n"
            f"Current Step: '{step_title}' — {step_description}\n"
            f"Previous Explanation given: {explanation[:1500]}\n\n"
            f"Rule: Answer the student's question clearly with a supportive, Socratic tone using analogies. "
            f"End with a short guiding question to check their understanding."
        )

        messages = [{"role": "system", "content": system_prompt}]

        if chat_history:
            for turn in chat_history[-6:]:
                messages.append({
                    "role": "user" if turn.get("role") == "user" else "assistant",
                    "content": turn.get("text", ""),
                })

        messages.append({"role": "user", "content": question})

        model = self.settings.get_model_for_agent("socratic_tutor")
        try:
            return await self.llm.chat(
                model=model,
                messages=messages,
                temperature=0.7,
                max_tokens=2048,
            )
        except Exception as e:
            self.logger.warning(f"Follow-up LLM unavailable or quota exhausted ({e}) — activating Socratic educational fallback.")
            return self._generate_fallback_followup(
                question=question,
                step_title=step_title,
                topic=topic,
                explanation=explanation,
            )

    async def stream_followup(
        self,
        question: str,
        memory: SharedMemory,
        step_index: int | None = None,
    ) -> AsyncGenerator[str, None]:
        """
        Stream an answer to the student's follow-up question for real-time UI chat bubbles.
        """
        if step_index is None:
            step_index = memory.current_step_index

        step = memory.steps[step_index] if (memory.steps and step_index < len(memory.steps)) else None
        step_title = step.title if step else memory.topic
        step_description = step.description if step else ""
        explanation = step.tutor_explanation if step and step.tutor_explanation else ""

        system_prompt = (
            f"You are the Socratic Tutor Agent teaching a {memory.student_level} level student about '{memory.topic}'.\n"
            f"Current Step: '{step_title}' — {step_description}\n"
            f"Previous Explanation given: {explanation[:1500]}\n\n"
            f"Rule: Answer the student's question clearly with a supportive, engaging Socratic tone using analogies. "
            f"End with a short guiding question to check their understanding."
        )

        messages = [{"role": "system", "content": system_prompt}]

        relevant_history = [
            turn for turn in memory.conversation_history 
            if turn.step_index is None or turn.step_index <= step_index
        ]
        for turn in relevant_history[-6:]:
            messages.append({
                "role": "user" if turn.role == "student" else "assistant",
                "content": turn.content,
            })

        # Ensure the current question is at the end of messages
        if not messages or messages[-1].get("content") != question:
            messages.append({"role": "user", "content": question})

        model = self.settings.get_model_for_agent("socratic_tutor")
        full_answer = ""

        try:
            async for chunk in self.llm.chat_stream(
                model=model,
                messages=messages,
                temperature=0.7,
                max_tokens=2048,
            ):
                full_answer += chunk
                yield chunk
        except Exception as e:
            self.logger.warning(f"Follow-up streaming LLM unavailable or quota exhausted ({e}) — activating Socratic educational fallback.")
            if not full_answer.strip():
                fallback_answer = self._generate_fallback_followup(
                    question=question,
                    step_title=step_title,
                    topic=memory.topic,
                    explanation=explanation,
                )
                words = fallback_answer.split(" ")
                for i in range(0, len(words), 4):
                    chunk = " ".join(words[i:i+4]) + " "
                    full_answer += chunk
                    yield chunk
                    await asyncio.sleep(0.02)
            else:
                yield f"\n\n*(Delivered via StudyPilot Socratic Engine — Offline Mode)*"

        # Record tutor response in conversation history
        if full_answer:
            memory.add_conversation_turn("tutor", full_answer.strip(), step_index=step_index)

    async def execute(self, memory: SharedMemory, step_index: int | None = None) -> None:
        """
        Generate the Socratic explanation for a given step and write it to SharedMemory.
        """
        if step_index is None:
            step_index = memory.current_step_index

        step = memory.steps[step_index] if step_index < len(memory.steps) else None
        if step is None:
            self.logger.error(f"Step {step_index} not found in memory.")
            return

        self.logger.info(f"Teaching step {step_index}: '{step.title}'")

        # Mark step as in progress
        step.status = StepStatus.IN_PROGRESS

        # Load and format the prompt
        is_first_step = (step_index == 0)
        total_steps = len(memory.steps)
        step_number = step_index + 1

        template = self._load_prompt_template("socratic_tutor")
        system_prompt = self._format_prompt(
            template,
            topic=memory.topic,
            step_title=step.title,
            step_description=step.description,
            step_number=step_number,
            total_steps=total_steps,
            student_level=memory.student_level,
            learning_mode=memory.learning_mode.value,
            is_first_step=str(is_first_step),
            is_prerequisite=str(step.is_prerequisite),
        )

        # Build messages
        messages = [
            {"role": "system", "content": system_prompt},
        ]

        # Add recent conversation for context continuity
        relevant_history = [
            turn for turn in memory.conversation_history 
            if turn.step_index is None or turn.step_index <= step_index
        ]
        for turn in relevant_history[-6:]:
            messages.append({
                "role": "user" if turn.role == "student" else "assistant",
                "content": turn.content,
            })

        user_prompt = self._build_step_user_prompt(
            title=step.title,
            desc=step.description,
            learning_mode=memory.learning_mode.value,
            student_level=memory.student_level,
        )
        messages.append({
            "role": "user",
            "content": user_prompt,
        })

        # Call LLM (non-streaming for SharedMemory write)
        model = self.settings.get_model_for_agent("socratic_tutor")
        try:
            response = await self.llm.chat(
                model=model,
                messages=messages,
                temperature=0.7,  # Slightly creative for engaging explanations
                max_tokens=4096,
            )
        except Exception as e:
            self.logger.error(f"Socratic Tutor LLM call failed: {e}")
            fallback_exp, fallback_q = self._build_fallback_explanation_and_questions(
                title=step.title,
                desc=step.description,
                topic=memory.topic,
                learning_mode=memory.learning_mode.value,
            )
            step.tutor_explanation = fallback_exp
            step.socratic_questions = fallback_q
            step.status = StepStatus.PENDING
            return

        is_complete, reason = self._validate_response_completeness(
            response, learning_mode=memory.learning_mode.value
        )
        if not is_complete:
            self.logger.warning(
                f"Socratic Tutor response incomplete ({reason}) — attempting ONE retry with max_tokens=4096..."
            )
            try:
                retry_response = await self.llm.chat(
                    model=model,
                    messages=messages,
                    temperature=0.7,
                    max_tokens=4096,
                )
                is_retry_complete, retry_reason = self._validate_response_completeness(
                    retry_response, learning_mode=memory.learning_mode.value
                )
                if is_retry_complete:
                    self.logger.info(f"Socratic Tutor retry succeeded for step {step_index}.")
                    response = retry_response
                    is_complete = True
                else:
                    self.logger.error(f"Socratic Tutor retry response also incomplete ({retry_reason}).")
            except Exception as retry_err:
                self.logger.error(f"Socratic Tutor retry call failed: {retry_err}")

        if not is_complete:
            self.logger.error(
                f"Socratic Tutor response could not be completed ({reason}) — using fallback status explanation."
            )
            fallback_exp, fallback_q = self._build_fallback_explanation_and_questions(
                title=step.title,
                desc=step.description,
                topic=memory.topic,
                learning_mode=memory.learning_mode.value,
            )
            step.tutor_explanation = fallback_exp
            step.socratic_questions = fallback_q
            step.status = StepStatus.PENDING
            return

        # Parse the response — split explanation from Socratic questions
        explanation, questions = self._parse_response(response)

        step.tutor_explanation = explanation
        step.socratic_questions = questions
        step.status = StepStatus.IN_PROGRESS

        self.logger.info(
            f"Step {step_index} explained ({len(explanation)} chars, "
            f"{len(questions)} Socratic questions)"
        )

    def _validate_response_completeness(
        self,
        response: str,
        learning_mode: str = "",
    ) -> tuple[bool, str]:
        """
        Validate whether the Socratic Tutor response is complete.

        A complete response MUST:
        1. Not have stopped due to token exhaustion (finish_reason='length') or provider error.
        2. Have substantive content (> 50 chars).
        3. Have balanced markdown code fences (even number of ```).
        4. If a Mermaid block is present:
           - The block must be closed with a closing ``` fence.
           - Must have a recognized diagram type (graph, flowchart, sequenceDiagram, etc.).
           - Must NOT end mid-node or mid-string (e.g. A[" without closing quote/bracket).
           - Lines must have balanced quotes.
        5. Must have the Socratic Questions section delimiter with at least 1 valid question.
        """
        # 1. Check LLM finish reason
        last_finish = getattr(self.llm, "last_finish_reason", None)
        if last_finish == "length":
            return False, "LLM output terminated prematurely due to token limit (finish_reason='length')."
        if last_finish == "error":
            return False, "LLM output terminated due to provider error."

        # 2. Check substantive content length
        if not response or len(response.strip()) < 50:
            return False, "Response is empty or too short."

        # If it's already an explicit system fallback notice, don't flag as malformed
        if "AI Provider Temporarily Unavailable" in response:
            return True, "Fallback"

        # 3. Check balanced code fences
        fence_count = response.count("```")
        if fence_count % 2 != 0:
            return False, f"Unbalanced markdown code fences ({fence_count} fences found; odd count indicates unclosed fence)."

        # 4. Check Mermaid blocks
        if "```mermaid" in response:
            # Check for unclosed mermaid fence
            last_mermaid_idx = response.rfind("```mermaid")
            subsequent_closing = response.find("```", last_mermaid_idx + len("```mermaid"))
            if subsequent_closing == -1:
                return False, "Unclosed ```mermaid code block (missing closing ``` fence)."

            mermaid_blocks = re.findall(r"```mermaid\s*([\s\S]*?)```", response)
            valid_diagram_types = (
                "graph", "flowchart", "sequencediagram", "classdiagram",
                "statediagram", "erdiagram", "gantt", "pie", "gitgraph",
                "mindmap", "timeline", "c4context", "sankey-beta"
            )
            for block in mermaid_blocks:
                lines = [ln.strip() for ln in block.strip().splitlines() if ln.strip()]
                if not lines:
                    return False, "Empty mermaid diagram block."
                header = lines[0].lower()
                if not any(header.startswith(dt) for dt in valid_diagram_types):
                    return False, f"Mermaid block lacks valid diagram keyword: '{lines[0]}'."

                for line in lines[1:]:
                    if not line or line.startswith("%%"):
                        continue
                    # Check for truncated node syntax like A[" or [" without closing "]
                    if re.search(r'\[\s*"[^"]*$', line) or line.endswith('["'):
                        return False, f"Incomplete Mermaid node definition in line: '{line}'."
                    if line.count('"') % 2 != 0:
                        return False, f"Unbalanced quotes in Mermaid line: '{line}'."

        # 5. Check Socratic Questions section
        delimiter_regex = re.compile(
            r"(?i)(?:\r?\n|\A)\s*(?:#{1,4}\s*)?\*{0,2}(?:socratic\s+questions?|guiding\s+questions?)\*{0,2}:?\s*(?:\r?\n|\Z)"
        )
        has_delimiter = bool(delimiter_regex.search(response))
        if not has_delimiter:
            delimiter_variants = [
                "**Socratic Questions:**",
                "**Socratic Questions**:",
                "Socratic Questions:",
                "**Questions:**",
                "**Guiding Questions:**",
            ]
            has_delimiter = any(d in response for d in delimiter_variants)

        if not has_delimiter:
            return False, "Missing required Socratic Questions section (stream truncated before completion)."

        # Check if questions content actually exists after delimiter
        questions_part = ""
        m = delimiter_regex.search(response)
        if m:
            questions_part = response[m.end():].strip()
        else:
            for d in ["**Socratic Questions:**", "**Socratic Questions**:", "Socratic Questions:", "**Questions:**", "**Guiding Questions:**"]:
                if d in response:
                    questions_part = response.split(d, 1)[1].strip()
                    break

        if not questions_part or len(questions_part) < 5:
            return False, "Socratic Questions section is empty (stream ended right at delimiter)."

        return True, "Complete"

    async def stream_explanation(
        self,
        memory: SharedMemory,
        step_index: int | None = None,
    ) -> AsyncGenerator[str, None]:
        """
        Stream the explanation token-by-token for real-time UI rendering.

        This is used by the WebSocket handler. The full explanation is also
        written to SharedMemory after streaming completes.

        Yields:
            Individual text chunks as they arrive from the model.
        """
        if step_index is None:
            step_index = memory.current_step_index

        step = memory.steps[step_index] if step_index < len(memory.steps) else None
        if step is None:
            yield "Step not found."
            return

        # Build the same prompt as execute()
        is_first_step = (step_index == 0)
        total_steps = len(memory.steps)
        step_number = step_index + 1

        template = self._load_prompt_template("socratic_tutor")
        system_prompt = self._format_prompt(
            template,
            topic=memory.topic,
            step_title=step.title,
            step_description=step.description,
            step_number=step_number,
            total_steps=total_steps,
            student_level=memory.student_level,
            learning_mode=memory.learning_mode.value,
            is_first_step=str(is_first_step),
            is_prerequisite=str(step.is_prerequisite),
        )

        messages = [
            {"role": "system", "content": system_prompt},
        ]
        relevant_history = [
            turn for turn in memory.conversation_history 
            if turn.step_index is None or turn.step_index <= step_index
        ]
        for turn in relevant_history[-6:]:
            messages.append({
                "role": "user" if turn.role == "student" else "assistant",
                "content": turn.content,
            })
        user_prompt = self._build_step_user_prompt(
            title=step.title,
            desc=step.description,
            learning_mode=memory.learning_mode.value,
            student_level=memory.student_level,
        )
        messages.append({
            "role": "user",
            "content": user_prompt,
        })

        model = self.settings.get_model_for_agent("socratic_tutor")
        full_response = ""

        # Delimiter pattern to detect start of Socratic questions section during streaming
        delimiter_pattern = re.compile(
            r"(?i)(?:\r?\n|\A)\s*(?:#{1,4}\s*)?\*{0,2}(?:socratic\s+questions?|guiding\s+questions?)\*{0,2}:?"
        )
        stream_halted = False

        try:
            async for chunk in self.llm.chat_stream(
                model=model,
                messages=messages,
                temperature=0.7,
                max_tokens=4096,
            ):
                full_response += chunk
                if not stream_halted:
                    match = delimiter_pattern.search(full_response)
                    if match:
                        stream_halted = True
                        # Do not yield the delimiter or anything after it to the explanation bubble
                    else:
                        yield chunk
        except Exception as e:
            self.logger.error(f"Streaming failed: {e}")
            yield f"\n\n(Streaming interrupted: {e})"
            if not full_response.strip():
                fallback_exp, fallback_q = self._build_fallback_explanation_and_questions(
                    title=step.title,
                    desc=step.description,
                    topic=memory.topic,
                    learning_mode=memory.learning_mode.value,
                )
                yield f"\n\n{fallback_exp}"
                full_response = fallback_exp

        # Validate response completeness
        is_complete, reason = self._validate_response_completeness(
            full_response, learning_mode=memory.learning_mode.value
        )
        if not is_complete:
            self.logger.warning(
                f"Streamed Socratic Tutor response incomplete ({reason}) — attempting ONE recovery call with max_tokens=4096..."
            )
            try:
                recovery_response = await self.llm.chat(
                    model=model,
                    messages=messages,
                    temperature=0.7,
                    max_tokens=4096,
                )
                is_rec_complete, rec_reason = self._validate_response_completeness(
                    recovery_response, learning_mode=memory.learning_mode.value
                )
                if is_rec_complete:
                    self.logger.info(f"Socratic Tutor recovery call succeeded for step {step_index}.")
                    full_response = recovery_response
                    is_complete = True
                else:
                    self.logger.error(f"Socratic Tutor recovery call also incomplete ({rec_reason}).")
            except Exception as rec_err:
                self.logger.error(f"Socratic Tutor recovery call failed: {rec_err}")

        if not is_complete:
            self.logger.error(
                f"Socratic Tutor streamed response incomplete ({reason}) — falling back to safe status."
            )
            # If the stream was interrupted inside an open code fence, close it first
            if full_response.count("```") % 2 != 0:
                yield '\n```\n'
            fallback_exp, fallback_q = self._build_fallback_explanation_and_questions(
                title=step.title,
                desc=step.description,
                topic=memory.topic,
                learning_mode=memory.learning_mode.value,
            )
            step.tutor_explanation = fallback_exp
            step.socratic_questions = fallback_q
            step.status = StepStatus.PENDING
            yield f"\n\n{fallback_exp}"
            return

        # After streaming completes, write the full response to SharedMemory
        explanation, questions = self._parse_response(full_response)
        if not explanation.strip():
            fallback_exp, fallback_q = self._build_fallback_explanation_and_questions(
                title=step.title,
                desc=step.description,
                topic=memory.topic,
                learning_mode=memory.learning_mode.value,
            )
            explanation = fallback_exp
            if not questions:
                questions = fallback_q
            step.status = StepStatus.PENDING
        step.tutor_explanation = explanation
        step.socratic_questions = questions or []

    def _parse_response(self, response: str) -> tuple[str, list[str]]:
        """
        Split the tutor's response into explanation and Socratic questions.

        The prompt instructs the tutor to use "**Socratic Questions:**" as a delimiter.
        Uses robust regex to catch variations in markdown headers or formatting.
        """
        # Strip any <think>...</think> reasoning blocks
        cleaned_response = re.sub(r"<think>.*?</think>", "", response, flags=re.DOTALL).strip()
        if not cleaned_response:
            cleaned_response = response

        # If response represents an AI provider unavailable notice or streaming error, do not fabricate questions
        if "AI Provider Temporarily Unavailable" in cleaned_response or "(Streaming interrupted:" in cleaned_response:
            return cleaned_response, []

        # Robust regex pattern matching any heading/delimiter variation of Socratic questions:
        # e.g.: **Socratic Questions:**, ### Socratic Questions:, ## **Socratic Questions**,
        # **Guiding Questions:**, Socratic Questions:, etc.
        delimiter_regex = re.compile(
            r"(?i)(?:\r?\n|\A)\s*(?:#{1,4}\s*)?\*{0,2}(?:socratic\s+questions?|guiding\s+questions?)\*{0,2}:?\s*(?:\r?\n|\Z)",
        )

        explanation = cleaned_response
        questions_text = ""
        questions = []

        match = delimiter_regex.search(cleaned_response)
        if match:
            explanation = cleaned_response[:match.start()].strip()
            questions_text = cleaned_response[match.end():].strip()
        else:
            # Fallback check for exact string variants
            delimiter_variants = [
                "**Socratic Questions:**",
                "**Socratic Questions**:",
                "Socratic Questions:",
                "**Questions:**",
                "**Guiding Questions:**",
            ]
            for delimiter in delimiter_variants:
                if delimiter in cleaned_response:
                    parts = cleaned_response.split(delimiter, 1)
                    explanation = parts[0].strip()
                    questions_text = parts[1].strip()
                    break

        if questions_text:
            # Parse numbered or bulleted questions
            for line in questions_text.split("\n"):
                line = line.strip()
                if not line:
                    continue
                # Match numbered (1., 1), bullet (- , * , •)
                m = re.match(r"^(?:\d+[\.\)]|[-*•])\s*(.+)$", line)
                if m:
                    q = m.group(1).strip().strip('"\'*')
                    if q:
                        questions.append(q)
                elif line.endswith("?") and len(line) > 10 and not line.lower().startswith("generate"):
                    # Standalone unbulleted question line
                    questions.append(line.strip('"\'*'))

        # Ensure exactly two questions: cap at 2 and pad with fallback if fewer
        fallback_questions = [
            "What part of this explanation was most surprising to you?",
            "Can you think of a real-world example of this concept?",
        ]

        if not questions:
            questions = fallback_questions
        elif len(questions) == 1:
            questions = [questions[0], fallback_questions[1]]
        else:
            questions = questions[:2]

        if "```mermaid" in explanation:
            try:
                from services.export_service import _sanitize_mermaid_syntax
                explanation = _sanitize_mermaid_syntax(explanation)
            except Exception as e:
                self.logger.warning(f"Mermaid explanation sanitization error: {e}")

        return explanation, questions
