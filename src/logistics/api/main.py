"""The web API.

Run: uv run uvicorn logistics.api.main:app --port 8010
Then open http://127.0.0.1:8010/docs to read and try every endpoint.
"""
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg import OperationalError
from psycopg_pool import PoolTimeout

from logistics.api import auth, data, decisions, jobs, results
from logistics.api.deps import Db, lifespan
from logistics.api.replies import Health

app = FastAPI(title="Predictive Logistics API", version="0.1.0", lifespan=lifespan,
              description="Fictional supply network with **synthetic** stock, demand and roads. Not Indian Army data. "
                          "Weather: Open-Meteo.com, CC BY 4.0.")
for part in (auth, data, decisions, results, jobs):
    app.include_router(part.router)


@app.middleware("http")
async def private(request: Request, call_next):
    """Browsers must not keep copies of answers that needed a login."""
    reply = await call_next(request)
    if request.url.path.startswith("/api"):
        reply.headers["Cache-Control"] = "no-store"
        reply.headers["X-Content-Type-Options"] = "nosniff"
    return reply


@app.exception_handler(PoolTimeout)
@app.exception_handler(OperationalError)
async def no_database(request: Request, error: Exception):
    return JSONResponse({"detail": "The database is not available."}, 503)


@app.exception_handler(RequestValidationError)
async def bad_input(request: Request, error: RequestValidationError):
    """The standard reply repeats what was sent, which could be a password. Leave that out."""
    return JSONResponse({"detail": [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in error.errors()]}, 422)


@app.get("/api/health", tags=["Health"])
def health(db: Db) -> Health:
    """Open to everyone: is the service ready?"""
    if not db.execute("SELECT EXISTS (SELECT FROM location) AS ok").fetchone()["ok"]:
        raise HTTPException(503, "The database is empty. Load the data first.")
    return {"status": "ok"}
