"""API route modules for AgriVeda backend."""

from backend.routes.chat import router as chat_router
from backend.routes.crop import router as crop_router
from backend.routes.health import router as health_router
from backend.routes.notifications import router as notifications_router
from backend.routes.plan import router as plan_router
from backend.routes.scan import router as scan_router
from backend.routes.transcribe import router as transcribe_router
from backend.routes.tts import router as tts_router

__all__ = [
    "chat_router",
    "crop_router",
    "health_router",
    "notifications_router",
    "plan_router",
    "scan_router",
    "transcribe_router",
    "tts_router",
]
