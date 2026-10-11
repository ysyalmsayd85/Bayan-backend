import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from infrastructure.adapters.sqlalchemy_rbac_repo import SqlalchemyRoleRepo
from infrastructure.adapters.sqlalchemy_user_account_repo import SqlalchemyUserAccountRepo
from infrastructure.database.engine import get_async_session_factory, init_db_engine
from infrastructure.env_helpers import to_async_dsn
from infrastructure.web_admin_seeder import ensure_super_admin_emails

EMAIL = os.environ["QA_ADMIN_EMAIL"]


async def main() -> None:
    dsn = os.environ.get("DATABASE_URL")
    init_db_engine(to_async_dsn(dsn))
    sf = get_async_session_factory()
    user_repo = SqlalchemyUserAccountRepo(session_factory=sf)
    role_repo = SqlalchemyRoleRepo(session_factory=sf)
    await ensure_super_admin_emails(
        user_repo=user_repo,
        role_repo=role_repo,
        super_admin_emails=[EMAIL],
    )
    users = await user_repo.get_by_email(EMAIL)
    print("EMAIL:", EMAIL)
    print("get_by_email result:", users)
    if isinstance(users, Exception) or getattr(users, "is_err", lambda: False)():
        print("raw:", users)
    roles = await role_repo.get_user_role_slugs(users.value.id if hasattr(users, "value") else users.id)
    print("roles:", roles)


asyncio.run(main())
