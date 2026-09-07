"""Serving the React console from the same process, and the same origin, as the API.

One origin is not a convenience here: the session cookie is `SameSite=Strict`, so a console on
a different origin from the API would have the browser drop it on every request -- which reads
as a login that silently never works.

Serving it from FastAPI rather than from nginx means one process, one port, and a root URL that
answers. `/` returning `{"detail":"Not Found"}` is the correct HTTP answer to a question nobody
meant to ask, and a genuinely confusing thing to hit while looking for the console.
"""

from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

#: `web/dist`, relative to the repository root. Built by `npm --prefix web run build`.
DIST = Path(__file__).resolve().parents[3] / "web" / "dist"


def mount(app):
    """Serve the built console at `/`, if it has been built.

    Called last, after every router, so nothing here can shadow an endpoint. The catch-all
    deliberately refuses `/api/...` itself: an unmatched API path must stay a JSON 404, because
    a caller that asked for a missing endpoint and got a page of HTML back cannot tell what
    went wrong.
    """
    index = DIST / "index.html"

    if not index.is_file():
        @app.get("/", include_in_schema=False)
        async def unbuilt():
            """Say what to do, rather than 404 at somebody looking for the console."""
            return JSONResponse(
                status_code=503,
                content={
                    "detail": "The console has not been built yet.",
                    "build_it": "npm --prefix web install && npm --prefix web run build",
                    "or_use_the_dev_server": "npm --prefix web run dev  (http://localhost:5173)",
                    "api_docs": "/api/docs",
                })
        return

    # Hashed filenames, so these may be cached hard.
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def console(full_path: str):
        """The console, for any path the routers did not claim.

        A single-page app owns its own routing, so `/channels/42` has to return the same
        document as `/` and let the browser sort it out. Serving a 404 there would break every
        deep link and every refresh.
        """
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="no such endpoint")
        # A real file (favicon, robots.txt) wins over the catch-all; anything else is a route.
        candidate = (DIST / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(DIST):
            return FileResponse(candidate)
        # Never cached: it names the hashed asset bundles, so a stale copy points at files
        # that a later build has already replaced.
        return FileResponse(index, headers={"Cache-Control": "no-store"})
