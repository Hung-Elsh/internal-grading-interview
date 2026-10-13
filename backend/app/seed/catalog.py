"""Seed stages for roles, questions, role question stacks, HR users and permissions."""

import json
from pathlib import Path
from typing import Any

from app.core.security import hash_password
from app.core.text import slugify
from app.models import Permission, PositionRole, Question, RoleQuestion, User, UserPermission
from app.models.enums import PermissionScope
from app.seed.context import SeedContext, Upserter
from app.seed.pack import parse_questions_md

PERMISSION_FLAGS = {"r": "read", "w": "write", "c": "create", "d": "delete"}


async def seed_pack_questions(ctx: SeedContext, questions_md: Path) -> None:
    """Roles + shared questions from questions.md; every role gets all questions in order."""
    source = "questions.md"
    role_names, questions = parse_questions_md(questions_md.read_text(encoding="utf-8"))
    roles = await Upserter.load(ctx.session, PositionRole)
    question_rows = await Upserter.load(ctx.session, Question)
    for name in role_names:
        roles.put(slugify(name), {"role_name": name})
        ctx.report.imported(f"{source} (roles)")
    for question in questions:
        values = {"code": question.id, "question_text": question.question_text, "rubric": question.rubric}
        question_rows.put(question.id, values)
        ctx.report.imported(f"{source} (questions)")
    await ctx.refresh_lookups()

    stacks = await Upserter.load(ctx.session, RoleQuestion)
    for name in role_names:
        role_id = ctx.role_ids[name]
        for position, question in enumerate(questions, start=1):
            values = {"role_id": role_id, "question_id": question.id, "position": position}
            stacks.put(f"{role_id}:{question.id}", values)


async def seed_extra_questions(ctx: SeedContext, path: Path) -> None:
    """Role-specific questions from seed/data/questions.json."""
    if not path.exists():
        return
    source = "seed/data/questions.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    questions = await Upserter.load(ctx.session, Question)
    stacks = await Upserter.load(ctx.session, RoleQuestion)
    for item in data.get("questions", []):
        try:
            if set(item["rubric"]) != {"1", "2", "3", "4"}:
                raise ValueError("rubric must define levels 1-4")
            placements = [(ctx.resolve_role(p["role"]), int(p["position"])) for p in item["roles"]]
        except (KeyError, ValueError, TypeError) as exc:
            ctx.report.reject(source, str(item.get("id")), str(exc))
            continue
        values = {"code": item["id"], "question_text": item["question_text"], "rubric": item["rubric"]}
        questions.put(item["id"], values)
        for role_id, position in placements:
            values = {"role_id": role_id, "question_id": item["id"], "position": position}
            stacks.put(f"{role_id}:{item['id']}", values)
        ctx.report.imported(source)
    await ctx.refresh_lookups()


async def seed_users(ctx: SeedContext, path: Path) -> None:
    """HR users + permissions from seed/data/users.json (DEV ONLY passwords)."""
    source = "seed/data/users.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    perm_ids = await _seed_permissions(ctx, data.get("permissions", []))
    users = await Upserter.load(ctx.session, User)
    grants = await Upserter.load(ctx.session, UserPermission)
    for item in data.get("users", []):
        try:
            unknown = set(item.get("permissions", {})) - set(perm_ids)
            if unknown:
                raise ValueError(f"unknown permissions {sorted(unknown)}")
            values = {"user_name": item["user_name"], "email": item["email"]}
            users.put(item["id"], values, insert_only={"password": hash_password(item["password"])})
        except (KeyError, ValueError) as exc:
            ctx.report.reject(source, str(item.get("id")), str(exc))
            continue
        for perm_name, flags in item.get("permissions", {}).items():
            values = {"user_id": item["id"], "permission_id": perm_ids[perm_name]}
            values |= {column: letter in flags for letter, column in PERMISSION_FLAGS.items()}
            grants.put(f"{item['id']}:{perm_ids[perm_name]}", values)
        ctx.report.imported(source)
    await ctx.refresh_lookups()


async def _seed_permissions(ctx: SeedContext, items: list[dict[str, Any]]) -> dict[str, str]:
    permissions = await Upserter.load(ctx.session, Permission)
    ids: dict[str, str] = {}
    for item in items:
        scope = PermissionScope(item["scope"])
        perm_id = f"PERM-{scope.value}-{item['name']}"
        permissions.put(perm_id, {"permission_name": item["name"], "scope": scope})
        ids[item["name"]] = perm_id
    await ctx.session.flush()
    return ids
