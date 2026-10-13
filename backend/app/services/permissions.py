"""HR permission lookup (internal scope)."""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Permission, UserPermission
from app.models.enums import PermissionScope

Action = Literal["read", "write", "create", "delete"]


@dataclass(frozen=True)
class PermissionFlags:
    read: bool = False
    write: bool = False
    create: bool = False
    delete: bool = False

    def allows(self, action: Action) -> bool:
        return getattr(self, action)


class PermissionService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def load(self, user_id: str) -> dict[str, PermissionFlags]:
        rows = await self.db.execute(
            select(Permission.permission_name, UserPermission.read, UserPermission.write,
                   UserPermission.create, UserPermission.delete)
            .join(UserPermission, UserPermission.permission_id == Permission.id)
            .where(UserPermission.user_id == user_id, Permission.scope == PermissionScope.INTERNAL)
        )
        return {name: PermissionFlags(r, w, c, d) for name, r, w, c, d in rows.all()}
