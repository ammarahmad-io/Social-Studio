from typing import Dict, List, Literal, Optional
from pydantic import BaseModel

PostType = Literal["long_video", "short_video", "image_carousel", "pdf_doc"]


class MediaConstraint(BaseModel):
    allowed_mime_types: List[str]
    max_file_size_mb: int
    min_width: int
    min_height: int
    max_width: int
    max_height: int
    recommended_aspect_ratios: List[str]
    min_duration_sec: Optional[float] = None
    max_duration_sec: Optional[float] = None
    max_fps: Optional[float] = None
    # When True, non-JPEG images are auto-converted to RGB JPEG during preflight
    auto_convert_to_jpeg: bool = False


class DocumentConstraint(BaseModel):
    allowed_mime_types: List[str] = ["application/pdf"]
    max_file_size_mb: int = 100
    max_pages: int = 300


class PlatformPlacementSpec(BaseModel):
    platform: str
    placement: str
    label: str
    supported_post_types: List[PostType]
    max_title_length: Optional[int] = None
    max_caption_length: int
    max_hashtags: int
    max_media_items: int
    supports_carousel: bool
    image: Optional[MediaConstraint] = None
    video: Optional[MediaConstraint] = None
    document: Optional[DocumentConstraint] = None


# Single source of truth for social platform rules & constraints
PLATFORM_SPECS_REGISTRY: Dict[str, PlatformPlacementSpec] = {
    "youtube_long": PlatformPlacementSpec(
        platform="youtube",
        placement="video",
        label="YouTube Video (Long-form)",
        supported_post_types=["long_video"],
        max_title_length=100,
        max_caption_length=5000,
        max_hashtags=15,
        max_media_items=1,
        supports_carousel=False,
        video=MediaConstraint(
            allowed_mime_types=["video/mp4", "video/quicktime", "video/webm", "video/x-matroska"],
            max_file_size_mb=4096,
            min_width=426,
            min_height=240,
            max_width=3840,
            max_height=3840,
            recommended_aspect_ratios=["16:9"],
            min_duration_sec=1.0,
            max_duration_sec=43200.0,
            max_fps=60.0,
        ),
    ),
    "youtube_shorts": PlatformPlacementSpec(
        platform="youtube",
        placement="shorts",
        label="YouTube Shorts",
        supported_post_types=["short_video"],
        max_title_length=100,
        max_caption_length=5000,
        max_hashtags=15,
        max_media_items=1,
        supports_carousel=False,
        video=MediaConstraint(
            allowed_mime_types=["video/mp4", "video/quicktime", "video/webm", "video/x-matroska"],
            max_file_size_mb=256,
            min_width=720,
            min_height=1280,
            max_width=2160,
            max_height=3840,
            recommended_aspect_ratios=["9:16", "1:1"],
            min_duration_sec=1.0,
            max_duration_sec=180.0,
            max_fps=60.0,
        ),
    ),
    "instagram_feed": PlatformPlacementSpec(
        platform="instagram",
        placement="feed",
        label="Instagram Feed",
        supported_post_types=["image_carousel", "short_video"],
        max_caption_length=2200,
        max_hashtags=30,
        max_media_items=10,
        supports_carousel=True,
        image=MediaConstraint(
            # Instagram Content Publishing API only accepts JPEG; PNG/WebP are auto-converted.
            allowed_mime_types=["image/jpeg"],
            max_file_size_mb=8,
            min_width=320,
            min_height=320,
            max_width=4096,
            max_height=4096,
            recommended_aspect_ratios=["1:1", "4:5", "1.91:1"],
            auto_convert_to_jpeg=True,
        ),
        video=MediaConstraint(
            allowed_mime_types=["video/mp4", "video/quicktime"],
            max_file_size_mb=100,
            min_width=500,
            min_height=500,
            max_width=1920,
            max_height=1920,
            recommended_aspect_ratios=["4:5", "9:16", "1:1"],
            min_duration_sec=3.0,
            max_duration_sec=90.0,
            max_fps=60.0,
        ),
    ),
    "instagram_reels": PlatformPlacementSpec(
        platform="instagram",
        placement="reels",
        label="Instagram Reels",
        supported_post_types=["short_video"],
        max_caption_length=2200,
        max_hashtags=30,
        max_media_items=1,
        supports_carousel=False,
        video=MediaConstraint(
            allowed_mime_types=["video/mp4", "video/quicktime"],
            max_file_size_mb=250,
            min_width=540,
            min_height=960,
            max_width=1920,
            max_height=1920,
            recommended_aspect_ratios=["9:16"],
            min_duration_sec=3.0,
            max_duration_sec=90.0,
            max_fps=60.0,
        ),
    ),
    "tiktok_video": PlatformPlacementSpec(
        platform="tiktok",
        placement="feed",
        label="TikTok Video",
        supported_post_types=["short_video", "long_video"],
        max_caption_length=2200,
        max_hashtags=30,
        max_media_items=1,
        supports_carousel=False,
        video=MediaConstraint(
            allowed_mime_types=["video/mp4", "video/quicktime", "video/webm"],
            max_file_size_mb=500,
            min_width=540,
            min_height=960,
            max_width=2160,
            max_height=3840,
            recommended_aspect_ratios=["9:16"],
            min_duration_sec=3.0,
            max_duration_sec=600.0,
            max_fps=60.0,
        ),
    ),
    "linkedin_post": PlatformPlacementSpec(
        platform="linkedin",
        placement="feed",
        label="LinkedIn Post / PDF Carousel",
        supported_post_types=["image_carousel", "pdf_doc", "short_video", "long_video"],
        max_caption_length=3000,
        max_hashtags=20,
        max_media_items=9,
        supports_carousel=True,
        image=MediaConstraint(
            allowed_mime_types=["image/jpeg", "image/png"],
            max_file_size_mb=10,
            min_width=400,
            min_height=400,
            max_width=4320,
            max_height=4320,
            recommended_aspect_ratios=["1.91:1", "1:1", "4:5"],
        ),
        video=MediaConstraint(
            allowed_mime_types=["video/mp4"],
            max_file_size_mb=200,
            min_width=360,
            min_height=360,
            max_width=1920,
            max_height=1920,
            recommended_aspect_ratios=["16:9", "1:1", "9:16"],
            min_duration_sec=3.0,
            max_duration_sec=600.0,
            max_fps=60.0,
        ),
        document=DocumentConstraint(
            allowed_mime_types=["application/pdf"],
            max_file_size_mb=100,
            max_pages=300,
        ),
    ),
    "facebook_post": PlatformPlacementSpec(
        platform="facebook",
        placement="feed",
        label="Facebook Page Post",
        supported_post_types=["image_carousel", "short_video", "long_video"],
        max_caption_length=63206,
        max_hashtags=30,
        max_media_items=10,
        supports_carousel=True,
        image=MediaConstraint(
            allowed_mime_types=["image/jpeg", "image/png", "image/webp"],
            max_file_size_mb=10,
            min_width=320,
            min_height=320,
            max_width=4096,
            max_height=4096,
            recommended_aspect_ratios=["1:1", "4:5", "1.91:1"],
        ),
        video=MediaConstraint(
            allowed_mime_types=["video/mp4", "video/quicktime"],
            max_file_size_mb=1024,
            min_width=540,
            min_height=540,
            max_width=3840,
            max_height=3840,
            recommended_aspect_ratios=["16:9", "9:16", "1:1"],
            min_duration_sec=1.0,
            max_duration_sec=14400.0,
            max_fps=60.0,
        ),
    ),
    "facebook_reels": PlatformPlacementSpec(
        platform="facebook",
        placement="reels",
        label="Facebook Reels",
        supported_post_types=["short_video"],
        max_caption_length=2200,
        max_hashtags=30,
        max_media_items=1,
        supports_carousel=False,
        video=MediaConstraint(
            allowed_mime_types=["video/mp4", "video/quicktime"],
            max_file_size_mb=250,
            min_width=540,
            min_height=960,
            max_width=1920,
            max_height=1920,
            recommended_aspect_ratios=["9:16"],
            min_duration_sec=3.0,
            max_duration_sec=90.0,
            max_fps=60.0,
        ),
    ),
    "x_post": PlatformPlacementSpec(
        platform="x",
        placement="timeline",
        label="X (Twitter) Post",
        supported_post_types=["image_carousel", "short_video"],
        max_caption_length=280,
        max_hashtags=10,
        max_media_items=4,
        supports_carousel=True,
        image=MediaConstraint(
            allowed_mime_types=["image/jpeg", "image/png", "image/webp", "image/gif"],
            max_file_size_mb=5,
            min_width=200,
            min_height=200,
            max_width=4096,
            max_height=4096,
            recommended_aspect_ratios=["16:9", "1:1", "4:5"],
        ),
        video=MediaConstraint(
            allowed_mime_types=["video/mp4", "video/quicktime"],
            max_file_size_mb=512,
            min_width=320,
            min_height=320,
            max_width=1920,
            max_height=1920,
            recommended_aspect_ratios=["16:9", "9:16", "1:1"],
            min_duration_sec=0.5,
            max_duration_sec=140.0,
            max_fps=60.0,
        ),
    ),
}


def get_all_platform_specs() -> Dict[str, PlatformPlacementSpec]:
    return PLATFORM_SPECS_REGISTRY


def get_platform_spec(key: str) -> Optional[PlatformPlacementSpec]:
    return PLATFORM_SPECS_REGISTRY.get(key)
