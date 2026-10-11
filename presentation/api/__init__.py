"""presentation/api.

────────────────────────────────────────────────────────────────────────────
HTTP presentation layer for the Bayan Central API Core.

This package is a *pure presentation interface*: it translates HTTP requests
into application use-case calls and serialises the resulting DTOs back to JSON.
It contains no business logic, no SQL, and no Telegram — it is a sibling of
``presentation/telegram`` and shares the same application layer.

Modules
───────
dependencies.py   — FastAPI Depends providers that resolve use cases / repos
                    from the shared DI container, plus AppError→HTTP mapping.
routers/          — APIRouter modules, one per resource (books, requests, admin).
schemas.py        — (added in Step 5) Pydantic request/response models.
"""

__all__: list[str] = []
