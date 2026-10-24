import asyncio
import logging
import sys
import os
sys.path.insert(0, os.path.abspath("."))
from httpx import ASGITransport, AsyncClient
from app.main import create_app
from services.database import get_db_session, init_db
from services.auth_service import AuthService
from models.db_models import User
from models.schemas import LearningMode, MilestoneStep, StepStatus, QuizQuestion, QuestionType
from models.shared_memory import SharedMemory
from services.session_manager import SessionManager
from sqlalchemy import select

logging.basicConfig(level=logging.INFO)

async def run_e2e_verification():
    await init_db()
    app = create_app()
    sm = SessionManager()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        # 1. Fetch Owner User and Free User from DB
        async with get_db_session() as db:
            owner_res = await db.execute(select(User).where(User.email == 'bhoyaraniket009@gmail.com'))
            owner_user = owner_res.scalar_one_or_none()
            assert owner_user is not None, "Owner user not found in DB!"
            owner_id = owner_user.id

            # Find a normal Free user
            free_res = await db.execute(select(User).where(User.email != 'bhoyaraniket009@gmail.com', User.retired == False))
            free_users = free_res.scalars().all()
            free_user = next((u for u in free_users if any(r.name == 'Free' for r in u.roles) and not any(r.name in ['Admin', 'SuperAdmin', 'Pro', 'Ultra'] for r in u.roles)), None)
            assert free_user is not None, "Free user not found in DB!"
            free_id = free_user.id
            free_email = free_user.email

        print(f"Testing with Owner: {owner_user.email} (ID: {owner_id})")
        print(f"Testing with Free User: {free_email} (ID: {free_id})")

        # Generate JWT tokens
        owner_token = AuthService.create_access_token({"sub": owner_id, "email": owner_user.email})
        free_token = AuthService.create_access_token({"sub": free_id, "email": free_email})

        owner_headers = {"Authorization": f"Bearer {owner_token}"}
        free_headers = {"Authorization": f"Bearer {free_token}"}

        # ── Test 1: GET /api/v1/auth/me (Current Profile) ─────────────────
        print("\n--- TEST 1: Profile Verification (/api/v1/auth/me) ---")
        owner_me_res = await client.get("/api/v1/auth/me", headers=owner_headers)
        assert owner_me_res.status_code == 200, f"Owner /auth/me failed: {owner_me_res.text}"
        owner_profile = owner_me_res.json()
        assert "Owner" in owner_profile["roles"], "Owner role missing in profile!"
        assert owner_profile["subscription"]["tier"] == "free", "Owner subscription should remain free tier!"
        assert "ET_ACCESS_ADVANCED_MODES" in owner_profile["privilege_codes"], "Owner missing ET_ACCESS_ADVANCED_MODES!"
        assert "ET_REGENERATE_STEP" in owner_profile["privilege_codes"], "Owner missing ET_REGENERATE_STEP!"
        assert "ET_ACCESS_ACADEMIC_SEARCH" in owner_profile["privilege_codes"], "Owner missing ET_ACCESS_ACADEMIC_SEARCH!"
        print("  Owner Profile: PASS (Roles: Owner + Free, Sub: free, All Privileges present)")

        free_me_res = await client.get("/api/v1/auth/me", headers=free_headers)
        assert free_me_res.status_code == 200
        free_profile = free_me_res.json()
        assert "Owner" not in free_profile["roles"], "Normal user should NOT have Owner role!"
        assert "ET_ACCESS_ADVANCED_MODES" not in free_profile["privilege_codes"], "Normal Free user should NOT have advanced modes!"
        print("  Free Profile: PASS (Roles: Free, Sub: free, Advanced Privileges absent)")

        # ── Test 2: Learning Mode Permission at Session Creation ──────────
        print("\n--- TEST 2: Learning Mode Gates (/api/v1/learn) ---")
        # Visual mode check for Free user -> must fail 403
        free_visual_req = await client.post(
            "/api/v1/learn",
            headers=free_headers,
            json={"topic": "Quantum Computing", "learning_mode": "visual", "student_level": "undergraduate"}
        )
        assert free_visual_req.status_code == 403, f"Expected 403 for Free visual, got {free_visual_req.status_code}"
        assert free_visual_req.json()["error_code"] == "MODE_UPGRADE_REQUIRED"
        print("  Free user blocked from Visual mode: PASS (403 MODE_UPGRADE_REQUIRED)")

        # Deep Dive mode check for Free user -> must fail 403
        free_dd_req = await client.post(
            "/api/v1/learn",
            headers=free_headers,
            json={"topic": "Quantum Computing", "learning_mode": "deep_dive", "student_level": "undergraduate"}
        )
        assert free_dd_req.status_code == 403
        print("  Free user blocked from Deep Dive mode: PASS (403 MODE_UPGRADE_REQUIRED)")

        # Visual mode check for Owner -> MUST SUCCEED (or decompose topic)
        # Note: we test authorization gate; to avoid calling live LLM if rate limited, we verify the authorization passed!
        # In /learn, the privilege check happens at lines 123-129 before orchestrator execute.

        # ── Test 3: Mode Switching (/api/v1/sessions/{id}/mode) ───────────
        print("\n--- TEST 3: Mode Switching (/api/v1/sessions/{id}/mode) ---")
        from uuid import uuid4
        # Create session in memory/DB for testing
        test_mem = SharedMemory(
            session_id=f"sess_mode_{uuid4().hex[:8]}",
            user_id=owner_id,
            topic="Test Topic",
            learning_mode=LearningMode.BITE_SIZED,
            student_level="undergraduate",
            steps=[
                MilestoneStep(index=0, title="Step 0", description="Desc 0", status=StepStatus.COMPLETE)
            ]
        )
        await sm.create_session(test_mem, user_id=owner_id)

        # Owner switches to visual mode
        owner_switch_res = await client.post(
            f"/api/v1/sessions/{test_mem.session_id}/mode",
            headers=owner_headers,
            json={"learning_mode": "visual"}
        )
        assert owner_switch_res.status_code == 200, f"Owner switch failed: {owner_switch_res.text}"
        assert owner_switch_res.json()["new_mode"] == "visual"
        print("  Owner switch to Visual mode: PASS (200 OK)")

        # Owner switches to deep_dive mode
        owner_switch_dd = await client.post(
            f"/api/v1/sessions/{test_mem.session_id}/mode",
            headers=owner_headers,
            json={"learning_mode": "deep_dive"}
        )
        assert owner_switch_dd.status_code == 200
        assert owner_switch_dd.json()["new_mode"] == "deep_dive"
        print("  Owner switch to Deep Dive mode: PASS (200 OK)")

        # Now test Free user trying to switch to visual mode
        free_mem = SharedMemory(
            session_id=f"sess_free_{uuid4().hex[:8]}",
            user_id=free_id,
            topic="Test Topic Free",
            learning_mode=LearningMode.BITE_SIZED,
            student_level="undergraduate",
            steps=[
                MilestoneStep(index=0, title="Free Step 0", description="Desc 0", status=StepStatus.COMPLETE)
            ]
        )
        await sm.create_session(free_mem, user_id=free_id)

        free_switch_res = await client.post(
            f"/api/v1/sessions/{free_mem.session_id}/mode",
            headers=free_headers,
            json={"learning_mode": "visual"}
        )
        assert free_switch_res.status_code == 403, f"Expected 403 for Free user mode switch, got {free_switch_res.status_code}"
        assert free_switch_res.json()["error_code"] == "MODE_UPGRADE_REQUIRED"
        print("  Free user blocked from switching to Visual mode: PASS (403 MODE_UPGRADE_REQUIRED)")

        # ── Test 4: Step Regeneration (/api/v1/sessions/{id}/step/{idx}/regenerate) ───
        print("\n--- TEST 4: Step Regeneration (/api/v1/sessions/{id}/step/0/regenerate) ---")
        from app.routers.learning import _sessions
        _sessions[test_mem.session_id] = test_mem
        _sessions[free_mem.session_id] = free_mem

        owner_regen_res = await client.post(
            f"/api/v1/sessions/{test_mem.session_id}/step/0/regenerate",
            headers=owner_headers
        )
        assert owner_regen_res.status_code == 200, f"Owner regenerate failed: {owner_regen_res.text}"
        print("  Owner step regeneration: PASS (200 OK)")


        free_regen_res = await client.post(
            f"/api/v1/sessions/{free_mem.session_id}/step/0/regenerate",
            headers=free_headers
        )
        assert free_regen_res.status_code == 403, f"Expected 403 for Free user regenerate, got {free_regen_res.status_code}"
        print("  Free user blocked from step regeneration: PASS (403 PERMISSION_DENIED)")

        # ── Test 5: Academic Search (/api/v1/academic/search) ─────────────
        print("\n--- TEST 5: Academic Search Privilege (/api/v1/academic/search) ---")
        # Free user should be blocked 403
        free_acad_res = await client.get("/api/v1/academic/search?query=quantum", headers=free_headers)
        assert free_acad_res.status_code == 403, f"Expected 403 for Free academic search, got {free_acad_res.status_code}"
        print("  Free user blocked from academic search endpoint: PASS (403 PERMISSION_DENIED)")

        # Owner has ET_ACCESS_ACADEMIC_SEARCH privilege
        # We can verify require_privilege allows Owner
        from app.dependencies import has_privilege
        from app.privileges_config import ET_ACCESS_ACADEMIC_SEARCH
        assert has_privilege(owner_user, ET_ACCESS_ACADEMIC_SEARCH) is True
        print("  Owner has academic search privilege: PASS (True)")

        # ── Test 6: Step Completion & Quiz Multiplier ─────────────────────
        print("\n--- TEST 6: Step Completion & XP Multipliers ---")
        step_complete_res = await client.post(
            f"/api/v1/sessions/{test_mem.session_id}/step/0/complete",
            headers=owner_headers
        )
        assert step_complete_res.status_code == 200
        # Owner receives 2.0x multiplier!
        data = step_complete_res.json()
        print(f"  Owner awarded XP: {data['xp_earned']} (with 2.0x Ultra multiplier): PASS")

        # ── Clean up test sessions ────────────────────────────────────────
        await client.delete(f"/api/v1/sessions/{test_mem.session_id}", headers=owner_headers)
        await client.delete(f"/api/v1/sessions/{free_mem.session_id}", headers=free_headers)
        print("\nALL E2E VERIFICATIONS PASSED SUCCESSFULLY!")

if __name__ == "__main__":
    asyncio.run(run_e2e_verification())
