"""FastAPI backend for the MAVForge web studio.

A thin HTTP layer over :mod:`mavforge.api`, which the in-browser studio also
runs (under Pyodide). The browser keeps the project and posts it to stateless
endpoints, so the server never stores user data.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api import ApiError, Raw, dispatch
from .registry import Registry

WEB = Path(__file__).parent / "web"
app = FastAPI(title="MAVForge", version=__version__)
registry = Registry()


@app.api_route("/api/{name}", methods=["GET", "POST"])
async def api(name: str, request: Request):
    body = None
    if request.method == "POST":
        try:
            body = json.loads(await request.body() or b"null")
        except ValueError:
            return JSONResponse({"detail": "request body is not valid JSON"}, status_code=422)
    try:
        out = dispatch(registry, request.method, name, dict(request.query_params), body)
    except ApiError as e:
        return JSONResponse({"detail": e.detail}, status_code=e.status)
    if isinstance(out, Raw):
        headers = {"Content-Disposition": f'attachment; filename="{out.filename}"'} if out.filename else None
        return Response(out.content, media_type=out.media_type, headers=headers)
    return JSONResponse(out)


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


app.mount("/static", StaticFiles(directory=WEB), name="static")
