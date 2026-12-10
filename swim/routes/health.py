"""The connections a service refuses, for the line above a workspace's pages (health.py)."""
from __future__ import annotations

from fastapi import APIRouter

from .. import health

router = APIRouter()


@router.get("/api/ws/{wid}/health")
def health_problems(wid: str):
    return {"problems": health.problems(wid)}
