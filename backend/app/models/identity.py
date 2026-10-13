"""HR users and permissions."""

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.enums import PermissionScope, pg_enum


class User(Base):
    __tablename__ = "users"
    id_prefix = "usr"

    user_name: Mapped[str] = mapped_column(String(50), unique=True)
    email: Mapped[str] = mapped_column(String(50), unique=True)
    # Argon2 hash. Base plan said string(50); a hash needs ~100 chars.
    password: Mapped[str] = mapped_column(String(255))


class Permission(Base):
    __tablename__ = "permissions"
    __table_args__ = (UniqueConstraint("permission_name", "scope"),)
    id_prefix = "perm"

    permission_name: Mapped[str] = mapped_column(String(100))
    scope: Mapped[PermissionScope] = mapped_column(pg_enum(PermissionScope, "permission_scope"))


class UserPermission(Base):
    __tablename__ = "user_permissions"
    __table_args__ = (UniqueConstraint("user_id", "permission_id"),)
    id_prefix = "uperm"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    permission_id: Mapped[str] = mapped_column(ForeignKey("permissions.id", ondelete="CASCADE"))
    read: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    write: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    create: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    delete: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
