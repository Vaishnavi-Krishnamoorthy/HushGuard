import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import auth, emergencies, evidence, location, notifications, privacy, system, users_contacts
from app.core.config import settings
from app.middleware.rate_limit import InMemoryRateLimitMiddleware
from app.websocket.routes import router as websocket_router


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("hushguard")

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Privacy-preserving emergency alert API for HushGuard.",
    docs_url="/docs",
    redoc_url="/redoc",
)
app.add_middleware(InMemoryRateLimitMiddleware, enabled=settings.rate_limit_enabled)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    request_id = str(uuid.uuid4())
    details = [
        {
            "field": ".".join(str(part) for part in item.get("loc", ())),
            "reason": item.get("type", "invalid"),
        }
        for item in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "One or more fields are invalid.",
                "details": details,
                "request_id": request_id,
            }
        },
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    request_id = str(uuid.uuid4())
    detail = exc.detail
    if isinstance(detail, dict):
        code = str(detail.get("code", "HTTP_ERROR"))
        message = str(detail.get("message", "Request could not be completed."))
        extra = {key: value for key, value in detail.items() if key not in {"code", "message"}}
    else:
        code = "HTTP_ERROR"
        message = str(detail)
        extra = {}
    return JSONResponse(
        status_code=exc.status_code,
        headers=exc.headers,
        content={
            "error": {
                "code": code,
                "message": message,
                "request_id": request_id,
                **extra,
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = str(uuid.uuid4())
    logger.exception("Unhandled request error %s", request_id, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "An unexpected error occurred.",
                "request_id": request_id,
            }
        },
    )


@app.on_event("startup")
def validate_runtime_configuration():
    settings.validate_deployment_secrets()


app.include_router(auth.router, prefix="/api/v1")
app.include_router(users_contacts.router, prefix="/api/v1")
app.include_router(emergencies.router, prefix="/api/v1")
app.include_router(location.router, prefix="/api/v1")
app.include_router(evidence.router, prefix="/api/v1")
app.include_router(notifications.router, prefix="/api/v1")
app.include_router(privacy.router, prefix="/api/v1")
app.include_router(system.router)
app.include_router(websocket_router)
