"""The FastAPI application. Each module adds its router under /api/<module>/.

This is the one application the team runs. Each member owns the router of
their own module. The include list lives here so there is one process to
deploy.

CORS_ORIGINS, when set, allows browser calls from those origins. That is how
the Azure Static Web App calls this API. When it is unset, cross-origin
browser calls stay blocked and local use is unchanged.
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from bnpl.db import create_tables, import_module_if_present

# Each module adds its router module here as it lands, for example
# "bnpl.purchases.router". The module must expose `router`.

MODULE_ROUTERS = (
    "bnpl.purchases.router",
    "bnpl.schedule.router",
    "bnpl.providers.router",
    "bnpl.reminders.router",
    "bnpl.fees.router",
    "bnpl.overview.router",
)



@asynccontextmanager
async def lifespan(_app: FastAPI):
    create_tables()
    yield


def include_module_routers(app: FastAPI) -> None:
    """Include each module's router.

    A module that has not been written yet is skipped. A module that exists
    but fails to import is not skipped: its error is raised.
    """
    for name in MODULE_ROUTERS:
        module = import_module_if_present(name)
        if module is None:
            continue
        app.include_router(module.router)


def browser_origins() -> list[str]:
    """Origins from CORS_ORIGINS, a comma-separated list.

    Example: `https://example.azurestaticapps.net`. When the variable is
    unset, the list is empty and cross-origin browser calls stay blocked.
    """
    raw = os.environ.get("CORS_ORIGINS", "")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def create_app() -> FastAPI:
    app = FastAPI(
        title="BNPL tracker",
        description="Track Buy Now, Pay Later purchases, instalments and debt.",
        lifespan=lifespan,
    )
    origins = browser_origins()
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    include_module_routers(app)
    return app


app = create_app()
