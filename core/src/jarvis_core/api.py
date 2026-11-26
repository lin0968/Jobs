"""REST API（/api/...）。"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from jarvis_protocol import PROTOCOL_VERSION, Emotion, RobotSnapshot, RobotState

router = APIRouter(prefix="/api")


class HealthResponse(BaseModel):
    status: str = "ok"
    protocol_version: int = PROTOCOL_VERSION
    clients: int


class ClientInfo(BaseModel):
    id: str
    role: str
    device_name: str | None


class StatePatch(BaseModel):
    """開發/除錯用：手動改變狀態。"""

    state: RobotState | None = None
    emotion: Emotion | None = None
    caption: str | None = None


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    return HealthResponse(clients=len(request.app.state.hub.clients))


@router.get("/state", response_model=RobotSnapshot)
async def get_state(request: Request) -> RobotSnapshot:
    return request.app.state.state.snapshot


@router.patch("/state", response_model=RobotSnapshot)
async def patch_state(patch: StatePatch, request: Request) -> RobotSnapshot:
    return await request.app.state.state.update(**patch.model_dump(exclude_none=True))


@router.get("/clients", response_model=list[ClientInfo])
async def list_clients(request: Request) -> list[ClientInfo]:
    return [
        ClientInfo(id=c.id, role=c.role.value, device_name=c.device_name)
        for c in request.app.state.hub.clients
    ]
