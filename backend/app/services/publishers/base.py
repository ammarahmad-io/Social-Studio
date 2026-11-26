"""Base publishing interface, result schema, and structured error type."""

from abc import ABC, abstractmethod
from typing import Optional

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.models import Post, PostTarget, SocialAccount


class PublishError(Exception):
    """Structured publishing failure distinguishing retryable vs. terminal errors."""

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = True,
        error_code: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable
        self.error_code = error_code


class PublishResult(BaseModel):
    platform: str
    placement_key: str
    external_post_id: str
    published_url: str
    privacy_status: str = "private"


class BasePublisher(ABC):
    """Abstract base class implemented by every platform publisher adapter."""

    platform: str

    @abstractmethod
    def publish(
        self,
        db: Session,
        post: Post,
        target: PostTarget,
        account: SocialAccount,
        visibility: str = "private",
    ) -> PublishResult:
        """Upload media and create the live post on the target platform."""
