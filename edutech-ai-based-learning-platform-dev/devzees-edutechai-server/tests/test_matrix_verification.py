import pytest
from unittest.mock import MagicMock
from models.db_models import User, Subscription, Role, Privilege
from config import get_settings
from app.privileges_config import (
    ET_ACCESS_ADVANCED_MODES,
    ET_REGENERATE_STEP,
    ET_ACCESS_ACADEMIC_SEARCH,
    ET_ACCESS_FULL_TEXT_RESEARCH,
    ET_EXPORT_MARKDOWN,
    ET_EXPORT_PDF,
    ET_UNLIMITED_FOLLOW_UPS,
    ET_INTERACT_LEARNING_SESSION,
    ALL_PRIVILEGE_CODES,
)
from services.rbac_seeder import ROLE_PRIVILEGES_MAP
from app.dependencies import has_privilege, is_owner
from agents.youtube_curator import YouTubeCuratorAgent

settings = get_settings()


def create_mock_user(email: str, role_name: str, tier: str = "free") -> User:
    from datetime import datetime, timezone
    user = User(
        id=f"test-{role_name.lower()}-id",
        email=email,
        first_name="Test",
        last_name=role_name,
        password_hash="mock_hash",
        created_at=datetime.now(timezone.utc),
    )
    # mock role and privileges
    role = Role(id=f"role-{role_name.lower()}", name=role_name)
    priv_codes = ROLE_PRIVILEGES_MAP.get(role_name, [])
    role.privileges = [
        Privilege(id=idx + 1, name=code, code=code)
        for idx, code in enumerate(priv_codes)
    ]
    user.roles = [role]

    from datetime import datetime, timezone
    sub = Subscription(
        id=100 + hash(role_name) % 1000,
        user_id=user.id,
        tier=tier,
        status="active",
        billing_cycle="monthly",
        price_amount=0.0,
        current_period_start=datetime.now(timezone.utc),
        gateway_provider="sandbox",
        cancel_at_period_end=False,
        auto_renew=True,
    )
    user.subscription = sub
    return user


class TestAuthorizationMatrix:
    @pytest.fixture
    def users(self):
        return {
            "OWNER": create_mock_user(settings.owner_email, "Free", "free"),
            "FREE": create_mock_user("free_student@example.com", "Free", "free"),
            "PRO": create_mock_user("pro_student@example.com", "Pro", "pro"),
            "ULTRA": create_mock_user("ultra_student@example.com", "Ultra", "ultra"),
        }

    def test_owner_identification(self, users):
        assert is_owner(users["OWNER"]) is True
        assert users["OWNER"].is_owner is True

        assert is_owner(users["FREE"]) is False
        assert users["FREE"].is_owner is False

        assert is_owner(users["PRO"]) is False
        assert users["PRO"].is_owner is False

        assert is_owner(users["ULTRA"]) is False
        assert users["ULTRA"].is_owner is False

    def test_advanced_modes_privilege(self, users):
        # Visual, Deep Dive require ET_ACCESS_ADVANCED_MODES
        # Bite-Sized is basic, available to all
        assert has_privilege(users["OWNER"], ET_ACCESS_ADVANCED_MODES) is True
        assert has_privilege(users["FREE"], ET_ACCESS_ADVANCED_MODES) is False
        assert has_privilege(users["PRO"], ET_ACCESS_ADVANCED_MODES) is True
        assert has_privilege(users["ULTRA"], ET_ACCESS_ADVANCED_MODES) is True

    def test_regeneration_privilege(self, users):
        # Regenerate step requires ET_REGENERATE_STEP
        assert has_privilege(users["OWNER"], ET_REGENERATE_STEP) is True
        assert has_privilege(users["FREE"], ET_REGENERATE_STEP) is False
        assert has_privilege(users["PRO"], ET_REGENERATE_STEP) is True
        assert has_privilege(users["ULTRA"], ET_REGENERATE_STEP) is True

    def test_academic_search_privilege(self, users):
        # Academic paper search endpoint requires ET_ACCESS_ACADEMIC_SEARCH
        assert has_privilege(users["OWNER"], ET_ACCESS_ACADEMIC_SEARCH) is True
        assert has_privilege(users["FREE"], ET_ACCESS_ACADEMIC_SEARCH) is False
        assert has_privilege(users["PRO"], ET_ACCESS_ACADEMIC_SEARCH) is True
        assert has_privilege(users["ULTRA"], ET_ACCESS_ACADEMIC_SEARCH) is True

    def test_full_text_research_privilege(self, users):
        # Deep research requires ET_ACCESS_FULL_TEXT_RESEARCH (Ultra-only normally)
        assert has_privilege(users["OWNER"], ET_ACCESS_FULL_TEXT_RESEARCH) is True
        assert has_privilege(users["FREE"], ET_ACCESS_FULL_TEXT_RESEARCH) is False
        assert has_privilege(users["PRO"], ET_ACCESS_FULL_TEXT_RESEARCH) is False
        assert has_privilege(users["ULTRA"], ET_ACCESS_FULL_TEXT_RESEARCH) is True

    def test_unlimited_followups_privilege(self, users):
        # Unlimited chat followups requires ET_UNLIMITED_FOLLOW_UPS (Ultra-only normally)
        assert has_privilege(users["OWNER"], ET_UNLIMITED_FOLLOW_UPS) is True
        assert has_privilege(users["FREE"], ET_UNLIMITED_FOLLOW_UPS) is False
        assert has_privilege(users["PRO"], ET_UNLIMITED_FOLLOW_UPS) is False
        assert has_privilege(users["ULTRA"], ET_UNLIMITED_FOLLOW_UPS) is True

    def test_export_sessions_privilege(self, users):
        # Exporting markdown/pdf
        assert has_privilege(users["OWNER"], ET_EXPORT_MARKDOWN) is True
        assert has_privilege(users["OWNER"], ET_EXPORT_PDF) is True

        assert has_privilege(users["FREE"], ET_EXPORT_MARKDOWN) is False
        assert has_privilege(users["FREE"], ET_EXPORT_PDF) is False

        assert has_privilege(users["PRO"], ET_EXPORT_MARKDOWN) is True
        assert has_privilege(users["PRO"], ET_EXPORT_PDF) is False  # Pro has markdown, not PDF

        assert has_privilege(users["ULTRA"], ET_EXPORT_MARKDOWN) is True
        assert has_privilege(users["ULTRA"], ET_EXPORT_PDF) is True  # Ultra has PDF

    def test_learning_interaction_privilege(self, users):
        # Basic learning interaction: quiz, follow-up chat, roadmap
        for role, user in users.items():
            assert has_privilege(user, ET_INTERACT_LEARNING_SESSION) is True, f"{role} should have basic interaction"

    def test_youtube_video_limits(self, users):
        agent = YouTubeCuratorAgent()
        owner_limit = agent.get_user_video_limit(users["OWNER"])
        free_limit = agent.get_user_video_limit(users["FREE"])
        pro_limit = agent.get_user_video_limit(users["PRO"])
        ultra_limit = agent.get_user_video_limit(users["ULTRA"])

        assert owner_limit == settings.ultra_youtube_limit  # 5 clips
        assert free_limit == settings.free_youtube_limit    # 1 clip
        assert pro_limit == settings.pro_youtube_limit      # 3 clips
        assert ultra_limit == settings.ultra_youtube_limit  # 5 clips

    def test_xp_multipliers(self, users):
        def compute_multiplier(user: User) -> float:
            if getattr(user, "is_owner", False):
                return 2.0
            tier = (user.subscription.tier if user.subscription else "free").lower()
            if tier == "ultra":
                return 2.0
            elif tier == "pro":
                return 1.5
            return 1.0

        assert compute_multiplier(users["OWNER"]) == 2.0
        assert compute_multiplier(users["FREE"]) == 1.0
        assert compute_multiplier(users["PRO"]) == 1.5
        assert compute_multiplier(users["ULTRA"]) == 2.0

    def test_current_profile_response(self, users):
        from services.auth_service import AuthService

        owner_profile = AuthService.get_user_current_profile(users["OWNER"])
        free_profile = AuthService.get_user_current_profile(users["FREE"])
        pro_profile = AuthService.get_user_current_profile(users["PRO"])
        ultra_profile = AuthService.get_user_current_profile(users["ULTRA"])

        # Owner has "Owner" role and all privilege codes, while subscription remains free
        assert "Owner" in owner_profile.roles
        assert "Free" in owner_profile.roles
        assert owner_profile.subscription.tier == "free"
        assert set(ALL_PRIVILEGE_CODES).issubset(set(owner_profile.privilege_codes))

        # Free profile
        assert "Owner" not in free_profile.roles
        assert free_profile.roles == ["Free"]
        assert free_profile.subscription.tier == "free"
        assert ET_ACCESS_ADVANCED_MODES not in free_profile.privilege_codes

        # Pro profile
        assert "Owner" not in pro_profile.roles
        assert pro_profile.roles == ["Pro"]
        assert pro_profile.subscription.tier == "pro"
        assert ET_ACCESS_ADVANCED_MODES in pro_profile.privilege_codes
        assert ET_ACCESS_FULL_TEXT_RESEARCH not in pro_profile.privilege_codes

        # Ultra profile
        assert "Owner" not in ultra_profile.roles
        assert ultra_profile.roles == ["Ultra"]
        assert ultra_profile.subscription.tier == "ultra"
        assert ET_ACCESS_ADVANCED_MODES in ultra_profile.privilege_codes
        assert ET_ACCESS_FULL_TEXT_RESEARCH in ultra_profile.privilege_codes

