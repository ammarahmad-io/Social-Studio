"""Chapters shown in the editor are exactly the ones that reach YouTube."""

import uuid
from typing import Any, Dict, List

from app.db.models import PostTarget
from app.services.publishers.youtube import _assemble_youtube_body
from app.specs.outputs import normalize_to_editor_fields

GOOD = [
    {"timestamp": "00:00", "title": "Intro"},
    {"timestamp": "00:15", "title": "What it is"},
    {"timestamp": "00:41", "title": "Risks"},
]


def _target(spec_key: str, description: str, chapters: List[Dict[str, Any]] | None = None) -> PostTarget:
    meta: Dict[str, Any] = {"title": "T", "description": description, "hashtags": [], "tags": []}
    if chapters is not None:
        meta["chapters"] = chapters
    return PostTarget(id=uuid.uuid4(), post_id=uuid.uuid4(), spec_key=spec_key, generated_metadata=meta)


def _desc(target: PostTarget) -> str:
    body, _ = _assemble_youtube_body(target, "private")
    return body["snippet"]["description"]


# --- Editor never invents chapters -------------------------------------------- #
def test_editor_does_not_fill_in_chapters_from_the_video_analysis() -> None:
    brief = {"chapters": [{"timestamp": "00:00", "title": "a"}, {"timestamp": "00:08", "title": "b"}]}

    fields = normalize_to_editor_fields("youtube_long", {"title": "T", "description": "No chapters here."}, content_brief=brief)

    assert fields["chapters"] == []


def test_editor_shows_chapters_written_in_the_description() -> None:
    fields = normalize_to_editor_fields(
        "youtube_long", {"title": "T", "description": "Hook\n\n00:00 Intro\n00:15 What it is\n00:41 Risks"}
    )

    assert [c["timestamp"] for c in fields["chapters"]] == ["00:00", "00:15", "00:41"]


# --- Publishing uses the editor's chapters ------------------------------------- #
def test_publish_adds_editor_chapters_to_the_description() -> None:
    desc = _desc(_target("youtube_long", "Great video about AI.", GOOD))

    assert "Great video about AI." in desc
    assert "00:00 Intro\n00:15 What it is\n00:41 Risks" in desc


def test_publish_replaces_old_chapter_lines_with_the_edited_ones() -> None:
    old = "Hook line.\n\n00:00 Old intro\n00:20 Old part\n00:50 Old end\n\nSubscribe!"

    desc = _desc(_target("youtube_long", old, GOOD))

    assert "Old intro" not in desc and "Old part" not in desc
    assert desc.index("Hook line.") < desc.index("00:00 Intro") < desc.index("Subscribe!")


def test_publish_skips_chapters_youtube_would_ignore() -> None:
    bad = [{"timestamp": "00:00", "title": "a"}, {"timestamp": "00:08", "title": "b"}, {"timestamp": "00:30", "title": "c"}]

    desc = _desc(_target("youtube_long", "Plain description.", bad))

    assert "00:08" not in desc


def test_shorts_never_get_chapters() -> None:
    desc = _desc(_target("youtube_shorts", "Short desc.", GOOD))

    assert "00:15" not in desc


def test_no_editor_chapters_keeps_the_description_as_is() -> None:
    assert _desc(_target("youtube_long", "Hook\n\n00:00 A\n00:15 B\n00:41 C")) == "Hook\n\n00:00 A\n00:15 B\n00:41 C"
