"""
EduTechAI — Quiz Agent

Dynamically generates comprehension check questions based on the
Socratic Tutor's explanation for the current step.

Reads: memory.steps[step_index].tutor_explanation, memory.student_level
Writes: memory.steps[step_index].quiz
Model: config.QUIZ_AGENT_MODEL

Runs AFTER the Socratic Tutor completes (needs the explanation as context).
"""

from __future__ import annotations

import re
from typing import Any

from agents.base import BaseAgent
from models.schemas import Quiz, QuizQuestion, QuestionType
from models.shared_memory import SharedMemory


class QuizAgent(BaseAgent):
    """
    Assessment & Quiz agent.

    Generates 2-3 comprehension check questions contextually derived
    from the Socratic Tutor's explanation for the current step.
    """

    @staticmethod
    def _is_error_explanation(text: str | None) -> bool:
        """Check if an explanation string is an error notice rather than educational content."""
        if not text:
            return True
        lower = text.lower()
        return (
            "ai provider temporarily unavailable" in lower
            or "streaming interrupted:" in lower
            or "temporarily unavailable" in lower
            or "all configured ai providers are currently unavailable" in lower
        )

    async def generate_quiz(self, step: Any, topic: str = "", student_level: str = "general", learning_mode: str = "bite_sized") -> list[Any]:
        """Convenience method to generate quiz questions for a step."""
        title = getattr(step, "title", str(step))
        desc = getattr(step, "description", "")
        raw_explanation = getattr(step, "tutor_explanation", None) or desc

        is_error = self._is_error_explanation(raw_explanation)
        if is_error:
            explanation = desc or f"Core principles, key definitions, and worked techniques for '{title}' in '{topic}'."
            prompt_instruction = (
                f"Generate 3 concept-grounded quiz questions for step '{title}' in {learning_mode} mode "
                f"based on the key concepts and learning objectives of this step."
            )
        else:
            explanation = raw_explanation
            prompt_instruction = (
                f"Generate 3 concept-grounded quiz questions for step '{title}' in {learning_mode} mode "
                f"based strictly on the provided explanation."
            )

        template = self._load_prompt_template("quiz_agent")
        system_prompt = self._format_prompt(
            template,
            topic=topic,
            step_title=title,
            learning_mode=learning_mode,
            student_level=student_level,
            explanation=explanation[:5000],
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt_instruction},
        ]

        model = self.settings.get_model_for_agent("quiz_agent")
        try:
            result = await self.llm.chat_json(
                model=model,
                messages=messages,
                temperature=0.3,
                max_tokens=1500,
            )
            quiz = self._parse_quiz(getattr(step, "index", 0), result)
            return quiz.questions or []
        except Exception as e:
            self.logger.error(f"Quiz generation failed: {e}")
            return []

    async def execute(self, memory: SharedMemory, step_index: int | None = None) -> None:
        """Generate quiz questions for the given step."""
        if step_index is None:
            step_index = memory.current_step_index

        step = memory.steps[step_index] if step_index < len(memory.steps) else None
        if step is None:
            return

        title = step.title or f"Step {step_index + 1}"
        raw_explanation = (step.tutor_explanation or step.description or title).strip()
        is_error = self._is_error_explanation(raw_explanation)

        learning_mode_str = (
            memory.learning_mode.value
            if hasattr(memory.learning_mode, "value")
            else str(memory.learning_mode)
        )

        if is_error:
            explanation = (step.description or f"Core principles, key definitions, and worked techniques for '{title}' in '{memory.topic}'.").strip()
            prompt_instruction = (
                f"Generate 3 concept-grounded quiz questions for step '{title}' in {learning_mode_str} mode "
                f"based on the key concepts and learning objectives of this step."
            )
        else:
            explanation = raw_explanation
            prompt_instruction = (
                f"Generate 3 concept-grounded quiz questions for step '{title}' in {learning_mode_str} mode "
                f"based strictly on the provided explanation."
            )

        self.logger.info(f"Generating quiz for step {step_index}: '{title}' in mode '{learning_mode_str}'")

        # Load and format the prompt
        template = self._load_prompt_template("quiz_agent")
        system_prompt = self._format_prompt(
            template,
            topic=memory.topic,
            step_title=title,
            learning_mode=learning_mode_str,
            student_level=memory.student_level,
            explanation=explanation[:5000],  # Deep dive explanations can be up to 1000 words
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt_instruction},
        ]

        model = self.settings.get_model_for_agent("quiz_agent")

        try:
            result = await self.llm.chat_json(
                model=model,
                messages=messages,
                temperature=0.3,
                max_tokens=1500,
            )
            quiz = self._parse_quiz(step_index, result)
            step.quiz = quiz.questions if quiz.questions else []
        except Exception as e:
            self.logger.error(f"Quiz generation failed: {e}")
            step.quiz = []

        self.logger.info(f"Quiz generated: {len(step.quiz)} questions for step {step_index}")

    def _parse_quiz(self, step_index: int, result: Any) -> Quiz:
        """Parse the LLM's JSON response into a Quiz object."""
        if isinstance(result, list):
            raw_questions = result
        elif isinstance(result, dict):
            raw_questions = (
                result.get("questions")
                or result.get("quiz")
                or result.get("quiz_questions")
                or result.get("items")
                or []
            )
        else:
            raw_questions = []

        questions = []

        for i, raw_q in enumerate(raw_questions):
            if not isinstance(raw_q, dict):
                continue
            try:
                q_text = str(raw_q.get("question", "")).strip()
                if not q_text:
                    continue

                q_type_str = str(raw_q.get("question_type", "multiple_choice")).strip().lower()
                try:
                    q_type = QuestionType(q_type_str)
                except ValueError:
                    q_type = QuestionType.MULTIPLE_CHOICE

                raw_c_ans = raw_q.get("correct_answer", "")
                if isinstance(raw_c_ans, bool):
                    c_ans = "True" if raw_c_ans else "False"
                else:
                    c_ans = str(raw_c_ans).strip()

                raw_options = raw_q.get("options", [])
                options = [str(opt).strip() for opt in raw_options] if isinstance(raw_options, list) else []

                # Normalization by question type
                if q_type == QuestionType.TRUE_FALSE:
                    if not options or len(options) != 2:
                        options = ["True", "False"]
                elif q_type == QuestionType.FILL_IN_BLANK:
                    options = []
                elif q_type == QuestionType.MULTIPLE_CHOICE:
                    # Ensure options have letter prefixes (A:, B:, C:, D:)
                    formatted_options = []
                    for opt_idx, opt in enumerate(options):
                        letter = chr(65 + opt_idx)
                        m = re.match(r'^[A-Da-d][\):.]\s*(.*)$', opt)
                        if m:
                            formatted_options.append(f"{letter}: {m.group(1).strip()}")
                        else:
                            formatted_options.append(f"{letter}: {opt}")
                    options = formatted_options

                # Determine correct_option cleanly
                c_opt = str(raw_q.get("correct_option", "")).strip().upper()
                if c_opt and len(c_opt) > 1:
                    m_opt = re.match(r'^([A-Da-d])[\):.]', c_opt)
                    c_opt = m_opt.group(1).upper() if m_opt else c_opt

                if not c_opt or (q_type == QuestionType.MULTIPLE_CHOICE and c_opt not in {"A", "B", "C", "D"}):
                    if q_type == QuestionType.TRUE_FALSE:
                        c_opt = "True" if c_ans.lower().startswith("t") else "False"
                    elif q_type == QuestionType.MULTIPLE_CHOICE:
                        # 1. Single letter in c_ans
                        clean_c_ans = re.sub(r'[^A-Za-z]', '', c_ans).upper()
                        if len(clean_c_ans) == 1 and clean_c_ans in "ABCD":
                            c_opt = clean_c_ans
                        # 2. Formatted like "B: text" or "B. text" or "B) text"
                        elif re.match(r'^[A-Da-d][\):.]', c_ans):
                            c_opt = c_ans[0].upper()
                        else:
                            # 3. Match against option text
                            matched = False
                            for opt_idx, opt in enumerate(options):
                                letter = chr(65 + opt_idx)
                                opt_body = opt[2:].strip() if (opt.startswith(f"{letter}:") or opt.startswith(f"{letter}.")) else opt
                                if opt.lower() == c_ans.lower() or opt_body.lower() == c_ans.lower():
                                    c_opt = letter
                                    matched = True
                                    break
                            if not matched:
                                c_opt = "A"
                    else:
                        c_opt = c_ans

                # Align c_ans with the correct option text if c_ans was just a letter
                if q_type == QuestionType.MULTIPLE_CHOICE and c_opt in {"A", "B", "C", "D"}:
                    opt_idx = ord(c_opt) - 65
                    if 0 <= opt_idx < len(options):
                        target_opt = options[opt_idx]
                        if c_ans == c_opt or len(c_ans) <= 2:
                            c_ans = target_opt

                question = QuizQuestion(
                    index=i,
                    question=q_text,
                    question_type=q_type,
                    options=options,
                    correct_answer=c_ans,
                    correct_option=c_opt,
                    explanation=str(raw_q.get("explanation", "")).strip(),
                )
                questions.append(question)
            except Exception as e:
                self.logger.warning(f"Failed to parse question {i}: {e}")
                continue

        return Quiz(step_index=step_index, questions=questions)
