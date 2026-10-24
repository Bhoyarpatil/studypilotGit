import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from config import get_settings
from services.database import get_db_session
from models.db_models import User
from sqlalchemy import select

async def check():
    settings = get_settings()
    print("Runtime Database URL:", settings.database_url)
    async with get_db_session() as db:
        res = await db.execute(select(User.id, User.retired, User.email).where(User.email == 'bhoyaraniket009@gmail.com'))
        user = res.first()
        if user:
            print(f"Found User: id={user.id}, email={user.email}, retired={user.retired}")
        else:
            print("User not found in this DB.")

if __name__ == "__main__":
    asyncio.run(check())
