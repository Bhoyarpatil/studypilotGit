import asyncio
import os
import sys
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, ".")

from models.schemas import MilestoneStep, StepStatus, LearningMode
from models.shared_memory import SharedMemory
from agents.socratic_tutor import SocraticTutorAgent

async def test_live_tutor():
    print("=== LIVE SOCRATIC TUTOR STREAM VERIFICATION ===")
    tutor = SocraticTutorAgent()
    
    memory = SharedMemory(
        session_id="live-diag-001",
        user_id="diag-user",
        topic="Topological & Structural Taxonomy (N = 2)",
        learning_mode=LearningMode.VISUAL,
        student_level="intermediate",
        steps=[
            MilestoneStep(
                index=0,
                title="Topological & Structural Taxonomy (N = 2)",
                description="Explore topological structures, taxonomy hierarchies, and graph taxonomies for N = 2.",
                status=StepStatus.PENDING,
            )
        ]
    )
    
    print("Executing stream_explanation on topic:", memory.topic)
    chunks = []
    async for chunk in tutor.stream_explanation(memory=memory, step_index=0):
        chunks.append(chunk)
    
    full_output = "".join(chunks)
    diag = tutor.llm.last_stream_result
    
    print("\n--- RESULTS ---")
    print(f"Provider: {diag.provider if diag else 'N/A'}")
    print(f"Model: {diag.model if diag else 'N/A'}")
    print(f"Finish Reason: {diag.finish_reason if diag else 'N/A'}")
    print(f"Stream Ended Normally: {diag.completed_normally if diag else 'N/A'}")
    print(f"Chunk Count: {diag.chunk_count if diag else len(chunks)}")
    print(f"Visible Output Length: {len(full_output)} characters")
    
    step = memory.steps[0]
    print(f"Step Status: {step.status}")
    print(f"Persisted Explanation Length: {len(step.tutor_explanation or '')}")
    print(f"Questions Generated: {len(step.socratic_questions)}")
    
    # Check if mermaid block exists and if it is closed
    explanation = step.tutor_explanation or ""
    if "```mermaid" in explanation:
        mermaid_blocks = explanation.count("```mermaid")
        total_fences = explanation.count("```")
        print(f"Mermaid blocks: {mermaid_blocks}, Total markdown fences: {total_fences} (Balanced: {total_fences % 2 == 0})")
        # Check no truncated node
        if 'A["\n' in explanation or '["\n' in explanation:
            print("WARNING: Truncated node detected!")
        else:
            print("Mermaid diagram nodes: Fully closed and formatted!")
    else:
        print("No Mermaid diagram in this output.")
        
    print("=== LIVE VERIFICATION FINISHED ===")

if __name__ == "__main__":
    asyncio.run(test_live_tutor())
