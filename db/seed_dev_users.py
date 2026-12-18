import asyncio
import os
import asyncpg
from dotenv import load_dotenv
from app.core.security import hash_password

load_dotenv()

DEV_USERS = [
    {
        "username": "dev_member",
        "email": "member@lokvirasat.dev",
        "password": "MemberPass123!",
        "full_name": "Riya Sharma",
        "home_state": "Rajasthan",
        "preferred_language": "en",
        "roles": ["registered_user"],
    },
    {
        "username": "dev_creator",
        "email": "creator_dev@lokvirasat.dev",
        "password": "CreatorPass123!",
        "full_name": "Kabir Verma",
        "home_state": "Maharashtra",
        "preferred_language": "hi",
        "roles": ["registered_user", "cultural_creator"],
    },
]


async def main():
    conn = await asyncpg.connect(os.environ["DIRECT_DATABASE_URL"])
    try:
        for u in DEV_USERS:
            pw_hash = hash_password(u["password"])
            user_id = await conn.fetchval(
                """
                INSERT INTO users (username, email, password_hash, full_name, home_state, preferred_language)
                VALUES ($1, $2, $3, $4, $5, $6)
                ON CONFLICT (username) DO UPDATE SET password_hash = EXCLUDED.password_hash
                RETURNING user_id
                """,
                u["username"],
                u["email"],
                pw_hash,
                u["full_name"],
                u["home_state"],
                u["preferred_language"],
            )
            for role_key in u["roles"]:
                await conn.execute(
                    """
                    INSERT INTO user_roles (user_id, role_id)
                    SELECT $1, role_id FROM roles WHERE role_key = $2
                    ON CONFLICT DO NOTHING
                    """,
                    user_id,
                    role_key,
                )
        print("Dev test accounts seeded on Neon.")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())