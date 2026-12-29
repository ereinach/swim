"""The knowledge base, the folder's own docs and the principles (still /doctrine)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from .. import kbsearch, office, store
from .common import Text

router = APIRouter()


def _thread(request: Request) -> str:
    """The thread an agent's call comes from, kept with the change it makes (kbhistory.py); none for the owner's."""
    return (getattr(request.state, "thread", "") or "") if getattr(request.state, "agent", None) else ""


@router.get("/api/ws/{wid}/knowledge")
def knowledge(wid: str):
    return store.list_knowledge(wid)


@router.get("/api/ws/{wid}/knowledge-search")
def knowledge_search(wid: str, q: str = ""):
    """The files of the knowledge base and of the workspace folder that hold every word of `q` (kbsearch.py)."""
    store.workspace(wid)
    return kbsearch.search(wid, q)


@router.post("/api/ws/{wid}/knowledge")
async def add_knowledge_file(wid: str, request: Request, name: str = "", folder: str = ""):
    """A file dropped on Knowledge, sent as the raw body, kept in the knowledge base as it is."""
    store.workspace(wid)
    if int(request.headers.get("content-length") or 0) > store.UPLOAD_MAX:
        raise ValueError(f"a file is at most {store.UPLOAD_MAX // (1024 * 1024)} MB")
    return {"name": store.add_knowledge_file(wid, folder, name, await request.body())}


@router.get("/api/ws/{wid}/knowledge/{name:path}")
def knowledge_file(wid: str, name: str, raw: bool = False, view: bool = False):
    try:
        if view:  # a spreadsheet or a Word document, read as data for the page (office.py)
            return office.view(store.knowledge_path(wid, name))
        if raw:  # a document, shown by the browser, sandboxed as a projection is (threads.projection)
            p = store.knowledge_path(wid, name)
            kind, page = p.suffix.lower(), "sandbox allow-scripts allow-forms allow-modals allow-popups"
            box = {".html": page, ".htm": page, ".pdf": ""}.get(kind, "sandbox")  # a browser's PDF reader does not open in a sandbox
            return FileResponse(p, filename=p.name, content_disposition_type="inline",
                                headers={"X-Content-Type-Options": "nosniff", **({"Content-Security-Policy": box} if box else {})})
        return {"name": name, "text": store.read_knowledge(wid, name)}
    except FileNotFoundError:
        raise HTTPException(404, "not found")


@router.put("/api/ws/{wid}/knowledge/{name:path}")
def save_knowledge(wid: str, name: str, body: Text, request: Request):
    return {"name": store.write_knowledge(wid, name, body.text, thread=_thread(request))}


@router.delete("/api/ws/{wid}/knowledge/{name:path}")
def delete_knowledge(wid: str, name: str, request: Request):
    store.delete_knowledge(wid, name, thread=_thread(request))
    return {"ok": True}


@router.get("/api/ws/{wid}/docs")
def docs(wid: str):
    """The .md files in the workspace folder itself, read only."""
    return store.list_docs(wid)


@router.get("/api/ws/{wid}/docs/{path:path}")
def doc_file(wid: str, path: str):
    try:
        return {"path": path, "text": store.read_doc(wid, path)}
    except FileNotFoundError:
        raise HTTPException(404, "not found")


@router.put("/api/ws/{wid}/docs/{path:path}")
def save_doc(wid: str, path: str, body: Text):
    """The owner editing a file of the workspace folder from Knowledge."""
    try:
        store.write_doc(wid, path, body.text)
    except FileNotFoundError:
        raise HTTPException(404, "not found")
    return {"path": path}


@router.get("/api/ws/{wid}/doctrine")
def doctrine(wid: str):
    return {"text": store.read_doctrine(wid)}


@router.put("/api/ws/{wid}/doctrine")
def save_doctrine(wid: str, body: Text, request: Request):
    store.write_doctrine(wid, body.text, thread=_thread(request))
    return {"ok": True}
