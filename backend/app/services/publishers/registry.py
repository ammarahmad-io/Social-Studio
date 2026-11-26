"""Placement -> Platform Publisher Adapter Registry."""

from typing import Tuple

from app.services.publishers.base import BasePublisher, PublishError
from app.services.publishers.youtube import YouTubePublisher

_COMING_SOON_NOTES = {
    "linkedin_post": "LinkedIn publishing adapter is scheduled for Workflow 6B.",
    "instagram_feed": "Instagram publishing adapter is scheduled for Workflow 6C.",
    "instagram_reels": "Instagram Reels publishing adapter is scheduled for Workflow 6C.",
    "facebook_post": "Facebook publishing adapter is scheduled for Workflow 6C.",
    "facebook_reels": "Facebook Reels publishing adapter is scheduled for Workflow 6C.",
    "tiktok_video": "TikTok publishing adapter is scheduled for Workflow 6C.",
    "x_post": "X publishing adapter is scheduled for Workflow 6C.",
}


def get_publisher_for_placement(placement_key: str) -> Tuple[str, BasePublisher]:
    """Return (platform_name, publisher_instance) for a placement key."""
    if placement_key in ("youtube_long", "youtube_shorts"):
        return "youtube", YouTubePublisher()
    if placement_key in _COMING_SOON_NOTES:
        raise PublishError(
            _COMING_SOON_NOTES[placement_key],
            retryable=False,
            error_code="adapter_not_implemented",
        )
    raise PublishError(
        f"Unsupported placement '{placement_key}' for live publishing.",
        retryable=False,
        error_code="unsupported_placement",
    )
