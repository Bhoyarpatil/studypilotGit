"""
EduTechAI — RBAC Database Seeder

Seeds system privileges, default roles (Free, Pro, Ultra, Admin, SuperAdmin),
maps role privileges, and assigns the Free role to any active users who lack roles.
Ensures idempotent execution on startup using async-safe table operations.
"""

from __future__ import annotations

import logging
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.privileges_config import ALL_PRIVILEGE_CODES, ET_ALL
from models.db_models import Privilege, Role, User, role_privileges, user_roles

logger = logging.getLogger(__name__)


def _privilege_name_from_code(code: str) -> str:
    clean = code[3:] if code.startswith("ET_") else code
    return clean.replace("_", " ").title()


ROLE_PRIVILEGES_MAP: dict[str, list[str]] = {
    "Free": [
        "ET_START_LEARNING_SESSION",
        "ET_INTERACT_LEARNING_SESSION",
        "ET_VIEW_LEARNING_HISTORY",
        "ET_GENERATE_QUIZ",
        "ET_SUBMIT_QUIZ",
        "ET_VIEW_SUBSCRIPTION",
        "ET_UPGRADE_SUBSCRIPTION",
        "ET_ACCESS_YOUTUBE_BASIC",
    ],
    "Pro": [
        "ET_START_LEARNING_SESSION",
        "ET_INTERACT_LEARNING_SESSION",
        "ET_VIEW_LEARNING_HISTORY",
        "ET_GENERATE_QUIZ",
        "ET_SUBMIT_QUIZ",
        "ET_VIEW_SUBSCRIPTION",
        "ET_UPGRADE_SUBSCRIPTION",
        "ET_ACCESS_YOUTUBE_BASIC",
        "ET_DOWNGRADE_SUBSCRIPTION",
        "ET_ACCESS_ADVANCED_MODES",
        "ET_ACCESS_YOUTUBE_ADVANCED",
        "ET_ACCESS_ACADEMIC_SEARCH",
        "ET_REGENERATE_STEP",
        "ET_EXPORT_MARKDOWN",
        "ET_EXPORT_HTML",
    ],
    "Ultra": [
        "ET_START_LEARNING_SESSION",
        "ET_INTERACT_LEARNING_SESSION",
        "ET_VIEW_LEARNING_HISTORY",
        "ET_GENERATE_QUIZ",
        "ET_SUBMIT_QUIZ",
        "ET_VIEW_SUBSCRIPTION",
        "ET_UPGRADE_SUBSCRIPTION",
        "ET_ACCESS_YOUTUBE_BASIC",
        "ET_DOWNGRADE_SUBSCRIPTION",
        "ET_ACCESS_ADVANCED_MODES",
        "ET_ACCESS_YOUTUBE_ADVANCED",
        "ET_ACCESS_ACADEMIC_SEARCH",
        "ET_REGENERATE_STEP",
        "ET_EXPORT_MARKDOWN",
        "ET_EXPORT_HTML",
        "ET_ACCESS_FULL_TEXT_RESEARCH",
        "ET_UNLIMITED_FOLLOW_UPS",
        "ET_EXPORT_PDF",
    ],
    "Admin": [ET_ALL],
    "SuperAdmin": [ET_ALL],
}


async def seed_rbac(db: AsyncSession) -> None:
    """
    Idempotently seed privileges, roles, role-privilege associations,
    and attach default 'Free' role to any existing users without roles.
    """
    # 1. Privileges
    existing_privs_res = await db.execute(select(Privilege.code, Privilege.id))
    existing_privs = dict(existing_privs_res.all())  # code -> id

    new_privs = []
    for code in ALL_PRIVILEGE_CODES:
        if code not in existing_privs:
            p = Privilege(name=_privilege_name_from_code(code), code=code)
            db.add(p)
            new_privs.append(code)

    if new_privs:
        await db.flush()
        # Re-query all privileges to get IDs
        existing_privs_res = await db.execute(select(Privilege.code, Privilege.id))
        existing_privs = dict(existing_privs_res.all())
        logger.info(f"Seeded {len(new_privs)} new system privileges.")

    # 2. Roles
    existing_roles_res = await db.execute(select(Role.name, Role.id))
    existing_roles = dict(existing_roles_res.all())  # name -> id

    new_roles = []
    for role_name in ROLE_PRIVILEGES_MAP:
        if role_name not in existing_roles:
            role_id = str(uuid4())
            r = Role(id=role_id, name=role_name, retired=False)
            db.add(r)
            existing_roles[role_name] = role_id
            new_roles.append(role_name)

    if new_roles:
        await db.flush()
        logger.info(f"Created system roles: {new_roles}")

    # 3. Role Privileges mapping
    existing_rp_res = await db.execute(select(role_privileges.c.role_id, role_privileges.c.privilege_id))
    existing_rp = set(existing_rp_res.all())  # set of (role_id, privilege_id) tuples

    rp_to_insert = []
    for role_name, priv_codes in ROLE_PRIVILEGES_MAP.items():
        role_id = existing_roles.get(role_name)
        if not role_id:
            continue
        for p_code in priv_codes:
            priv_id = existing_privs.get(p_code)
            if priv_id is not None and (role_id, priv_id) not in existing_rp:
                rp_to_insert.append({"role_id": role_id, "privilege_id": priv_id})
                existing_rp.add((role_id, priv_id))

    if rp_to_insert:
        await db.execute(role_privileges.insert(), rp_to_insert)
        await db.flush()
        logger.info(f"Mapped {len(rp_to_insert)} role-privilege relations.")

    # 4. Assign Free role to users with 0 roles
    free_role_id = existing_roles.get("Free")
    if free_role_id:
        users_with_roles_res = await db.execute(select(user_roles.c.user_id).distinct())
        users_with_roles = set(users_with_roles_res.scalars().all())

        all_users_res = await db.execute(select(User.id).where(User.retired == False))
        all_user_ids = all_users_res.scalars().all()

        ur_to_insert = []
        for uid in all_user_ids:
            if uid not in users_with_roles:
                ur_to_insert.append({"user_id": uid, "role_id": free_role_id})
                users_with_roles.add(uid)

        if ur_to_insert:
            await db.execute(user_roles.insert(), ur_to_insert)
            await db.flush()
            logger.info(f"Assigned default 'Free' role to {len(ur_to_insert)} users.")

    await db.commit()
    logger.info("RBAC seeding verification completed.")
