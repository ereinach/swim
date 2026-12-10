"""Signing in to Claude."""
from __future__ import annotations

import threading

from fastapi import APIRouter
from pydantic import BaseModel

from .. import auth
from .common import PORT, Text

router = APIRouter()

class Login(BaseModel):
    console: bool = False


@router.post("/api/auth/login")
def login(body: Login):
    """Run `claude auth login`: the sign-in page opens in this computer's browser."""
    return auth.login(PORT, console=body.console)


@router.post("/api/auth/code")
def login_code(body: Text):
    return auth.send_code(body.text)


@router.post("/api/auth/cancel")
def login_cancel():
    return auth.cancel()


@router.post("/api/auth/check")
def login_check():
    """Check the saved login with one tiny prompt, in the background."""
    threading.Thread(target=auth.check, args=(PORT,), daemon=True).start()
    return {**auth.state(), "status": "checking"}
