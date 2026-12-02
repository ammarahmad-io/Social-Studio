"""Some models send list fields as JSON text ('["a", "b"]'). Accept it instead of failing over to the
slow fallback model (seen live: CriticVerdict.strengths)."""

from app.specs.outputs import CriticVerdict, YouTubeLongSEOOutput, YouTubeShortsSEOOutput


def test_critic_lists_sent_as_json_text_are_accepted() -> None:
    v = CriticVerdict.model_validate(
        {"seo_score": 85, "passed": True, "strengths": '["Strong hook", "Clear CTA"]', "feedback": "[]"}
    )

    assert v.strengths == ["Strong hook", "Clear CTA"]
    assert v.feedback == []


def test_a_single_string_becomes_a_one_item_list() -> None:
    v = CriticVerdict.model_validate({"seo_score": 85, "passed": True, "strengths": "Strong hook"})

    assert v.strengths == ["Strong hook"]


def test_writer_lists_sent_as_json_text_are_accepted() -> None:
    out = YouTubeShortsSEOOutput.model_validate(
        {"title": "T", "description": "D", "tags": '["claude", "ai apps"]', "hashtags": '["#AI", "#Claude"]',
         "pinned_comment": "p", "hook_rationale": "h"}
    )

    assert out.tags == ["claude", "ai apps"]
    assert out.hashtags == ["#AI", "#Claude"]


def test_list_of_objects_sent_as_json_text_is_accepted() -> None:
    fields = YouTubeLongSEOOutput.model_fields
    if "chapters" not in fields:
        return
    data = {name: "x" for name, f in fields.items() if f.is_required()}
    data.update({"tags": [], "hashtags": [], "chapters": '[{"timestamp": "00:00", "title": "Intro"}]'})
    out = YouTubeLongSEOOutput.model_validate(data)

    assert out.chapters[0].timestamp == "00:00"


def test_research_and_video_analysis_lists_sent_as_json_text_are_accepted() -> None:
    from app.graphs.state import ResearchContext

    rc = ResearchContext.model_validate({"title_formulas": '["[N] Things About [Topic]"]', "things_to_avoid": "Clickbait"})

    assert rc.title_formulas == ["[N] Things About [Topic]"]
    assert rc.things_to_avoid == ["Clickbait"]
