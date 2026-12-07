"""The HTTP API, one module per resource; `router` is all of them."""

from fastapi import APIRouter

from compass.routes import (
    ai,
    categories,
    chats,
    notes,
    study,
    system,
    tags,
    transfer,
    trash,
)

router = APIRouter()
for part in (
    notes.router,
    trash.router,
    tags.router,
    transfer.export_router,
    transfer.import_router,
    categories.router,
    system.settings_router,
    ai.router,
    chats.router,
    study.router,
    system.about_router,
    system.data_router,
):
    router.include_router(part)
