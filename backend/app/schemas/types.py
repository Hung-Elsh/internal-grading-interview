"""Reusable validators for user-supplied strings."""

from pydantic import AfterValidator


def reject_nul(value: str) -> str:
    """Postgres text cannot hold NUL (\\x00); reject at the boundary instead of failing in the DB."""
    if "\x00" in value:
        raise ValueError("must not contain NUL characters")
    return value


NoNul = AfterValidator(reject_nul)
