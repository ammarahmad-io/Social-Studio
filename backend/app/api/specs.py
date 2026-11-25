from typing import Dict
from fastapi import APIRouter, HTTPException

from app.specs.registry import (
    PlatformPlacementSpec,
    get_all_platform_specs,
    get_platform_spec,
)

router = APIRouter(prefix="/api/platform-specs", tags=["Platform Specs"])


@router.get("", response_model=Dict[str, PlatformPlacementSpec])
def list_platform_specs() -> Dict[str, PlatformPlacementSpec]:
    """GET /api/platform-specs - Return single source of truth for all social platform rules."""
    return get_all_platform_specs()


@router.get("/{spec_key}", response_model=PlatformPlacementSpec)
def read_platform_spec(spec_key: str) -> PlatformPlacementSpec:
    """GET /api/platform-specs/{spec_key} - Return rules for a specific placement."""
    spec = get_platform_spec(spec_key)
    if not spec:
        raise HTTPException(status_code=404, detail=f"Platform spec '{spec_key}' not found.")
    return spec
