"""Stage 6: Modular multi-platform publishing adapters."""

from app.services.publishers.base import BasePublisher, PublishError, PublishResult
from app.services.publishers.registry import get_publisher_for_placement

__all__ = [
    "BasePublisher",
    "PublishError",
    "PublishResult",
    "get_publisher_for_placement",
]
