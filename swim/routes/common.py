"""What the routes share: where Swim runs from, and the request bodies more than one of them takes."""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from pydantic import BaseModel

WEB = Path(__file__).parent.parent / "web"
REPO = Path(__file__).resolve().parent.parent.parent
PORT = int(os.environ.get("SWIM_PORT", "4747"))
DEV = os.environ.get("SWIM_DEV") == "1"  # the page reloads itself when a file of the web app changes


def web_version() -> int:
    return max(int(p.stat().st_mtime * 1000) for p in WEB.iterdir() if p.is_file())


def fast(data) -> Response:
    """A large answer as JSON, straight: FastAPI walks every value of what a route returns before encoding it, which
    took two seconds for an Inbox of 17,000 conversations on an old machine, against a tenth for the encoder alone.
    What plain JSON does not hold (a path, a model, a set) is handed to FastAPI's own encoder, as before."""
    return Response(json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=jsonable_encoder).encode("utf-8"),
                    media_type="application/json")


class Text(BaseModel):
    text: str
