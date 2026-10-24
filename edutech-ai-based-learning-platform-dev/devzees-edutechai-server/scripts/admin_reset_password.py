import asyncio
import getpass
import sys
import os

# Add parent directory to path so imports work
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import select
from services.database import get_db_session
from services.user_service import UserService
from models.db_models import User

async def reset_password(email: str):
    new_password = getpass.getpass(prompt=f"Enter new password for {email}: ")
    if not new_password:
        print("Password cannot be empty.")
        return

    confirm_password = getpass.getpass(prompt="Confirm new password: ")
    if new_password != confirm_password:
        print("Passwords do not match.")
        return

    # Require explicit confirmation
    confirm = input(f"Are you sure you want to reset the password for exact account '{email}'? (y/n): ")
    if confirm.lower() != 'y':
        print("Operation cancelled.")
        return

    async with get_db_session() as db:
        stmt = select(User).where(User.email == email)
        res = await db.execute(stmt)
        user = res.scalar_one_or_none()
        
        if not user:
            print(f"Error: User with email '{email}' not found.")
            return

        if user.retired:
            print(f"Warning: User '{email}' is retired.")

        # Hash new password using project's existing utility
        hashed = UserService.hash_password(new_password)
        user.password_hash = hashed
        
        await db.commit()
        print(f"Success: Password for '{email}' has been securely reset.")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python scripts/admin_reset_password.py <email>")
        sys.exit(1)
        
    email = sys.argv[1]
    asyncio.run(reset_password(email))
