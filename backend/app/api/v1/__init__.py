from fastapi import APIRouter

from app.api.v1 import alerts, gateway, metrics, rules, tenants

api_router = APIRouter()
api_router.include_router(tenants.router, prefix="/tenants", tags=["Tenants"])
api_router.include_router(rules.router, prefix="/rules", tags=["Rate Limit Rules"])
api_router.include_router(metrics.router, prefix="/metrics", tags=["Metrics & Telemetry"])
api_router.include_router(alerts.router, prefix="/alerts", tags=["Breach Alerts"])
api_router.include_router(gateway.router, prefix="/gateway", tags=["Protected Gateway API"])
