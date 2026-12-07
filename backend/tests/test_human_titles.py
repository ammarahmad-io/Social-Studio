"""Titles are written in their own step: human, different from the creator's recent ones, creative only when it fits."""

import uuid
from typing import Any, Dict, List, Optional

import pytest

from app.db.models import PostTarget
from app.graphs import parent as parent_mod
from app.graphs import strategy as st
from app.services import title_writer as tw
from app.specs.outputs import CriticVerdict, InstagramSEOOutput, ScoreBreakdown, YouTubeShortsSEOOutput
from tests.test_master_pipeline import _FakeSession, _InMemoryStore

pytestmark = pytest.mark.title_step
_TEL: Dict[str, Any] = {"llm_provider": "agnes", "llm_model": "t", "fallback_triggered": False, "fallback_reason": None, "latency_ms": 1}
BRIEF = {
    "core_thesis": "AI channels copy real creators",
    "transcript_text": "They charge $1,499 for the course. I paid $75. We found 7 ways to spot it. Three animals run it.",
}


def _fake_ai(monkeypatch: pytest.MonkeyPatch, titles: List[str], best: int = 1, untrue: Optional[List[int]] = None, style: str = "creative", **ideas: Any) -> List[str]:
    """Fakes the two title calls (write options, then pick) and returns the prompts they got."""
    prompts: List[str] = []

    def _call(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        prompts.append(messages[1].content)
        if schema is tw.TitleIdeas:
            return tw.TitleIdeas(content_style=style, moments=["$1,499"], titles=titles, **ideas), _TEL
        return tw.TitlePick(untrue=untrue or [], reaction="r", best=best), _TEL

    monkeypatch.setattr(tw, "invoke_structured_with_telemetry", _call)
    return prompts


def _write(**kw: Any) -> Any:
    args: Dict[str, Any] = dict(content_brief=BRIEF, has_title=True, language="english", notes="", recent_titles=[], tried=[], problem="")
    return tw.write_title(**{**args, **kw})


@pytest.mark.parametrize(
    "title",
    [
        "The YouTube AI Slop Economy, Mapped",
        "Calculus Is Just 3 Things. Here's What They Are",
        "5 Study Techniques That Beat Highlighting (Backed by Research)",
        "5 Study Techniques Harvard Students Actually Use",
        "You're Learning the Wrong Way",
        "The Truth About AI Channels",
        "The Wild World of AI-Generated YouTube Slop",
        "Why calculus unlocks the weird shapes",
        "Cramming Is Lying to Your Brain. Here's the Fix.",
        "The Study System Nobody Taught You in School",
    ],
)
def test_titles_that_read_like_ai_are_thrown_out(title: str) -> None:
    assert tw.sounds_like_ai(title)


@pytest.mark.parametrize(
    "title",
    ["The lion, wolf and tiger running a $1,499 YouTube course", "I paid $75 to learn how to make AI slop", "How to remember what you read", "What to expect in your first calculus class"],
)
def test_human_titles_are_kept(title: str) -> None:
    assert not tw.sounds_like_ai(title)


def test_the_viewer_only_chooses_from_titles_that_pass_the_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    prompts = _fake_ai(monkeypatch, ["The AI Slop Economy, Mapped", "x" * 61, "A wolf runs this course", "I paid $75 for this"], best=2)

    out = _write()

    assert out["title"] == "I paid $75 for this"
    assert out["content_style"] == "creative"
    assert "Mapped" not in prompts[-1] and "x" * 61 not in prompts[-1]


def test_an_untrue_title_is_never_used(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_ai(monkeypatch, ["I quit YouTube over this", "A wolf runs this course"], best=1, untrue=[1])

    assert _write()["title"] == "A wolf runs this course"


def test_numbered_lists_are_dropped_when_a_recent_title_was_one(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_ai(monkeypatch, ["7 ways to spot AI slop", "A wolf runs this course"])

    assert _write()["title"] == "7 ways to spot AI slop"
    assert _write(recent_titles=["How to learn anything: 5 moves"])["title"] == "A wolf runs this course"


def test_a_title_already_used_or_tried_is_not_offered_again(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_ai(monkeypatch, ["A wolf runs this course", "Three animals, one course", "I paid $75 for this"])

    assert _write(recent_titles=["a wolf runs this course"], tried=["Three animals, one course"])["title"] == "I paid $75 for this"


def test_recent_titles_and_the_creators_notes_reach_both_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    prompts = _fake_ai(monkeypatch, ["A wolf runs this course"])

    _write(recent_titles=["Old title one"], notes="Focus on the scam", problem="too vague")

    assert all("Old title one" in p and "Focus on the scam" in p for p in prompts)
    assert "too vague" in prompts[0]


def test_if_the_title_step_breaks_the_writer_makes_its_own_title(monkeypatch: pytest.MonkeyPatch) -> None:
    def _down(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError("AI is down")

    monkeypatch.setattr(tw, "invoke_structured_with_telemetry", _down)
    assert _write() is None


def test_if_every_option_is_thrown_out_it_tries_once_more_then_leaves_it_to_the_writer(monkeypatch: pytest.MonkeyPatch) -> None:
    prompts = _fake_ai(monkeypatch, ["The AI Slop Economy, Mapped"])

    assert _write() is None
    assert len(prompts) == 2


def test_options_sent_as_one_numbered_text_are_split(monkeypatch: pytest.MonkeyPatch) -> None:
    newline = chr(10)
    _fake_ai(monkeypatch, [f"1. A wolf runs this course{newline}2) 7 ways to spot AI slop{newline}- I paid $75 for this"], best=2)

    assert _write()["title"] == "7 ways to spot AI slop"


def test_options_joined_in_one_broken_list_are_split(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_ai(monkeypatch, ['["A wolf runs this course", "I paid $75, sadly", "Three animals, one course'], best=2)

    assert _write()["title"] == "I paid $75, sadly"


def test_with_too_few_options_it_asks_for_more(monkeypatch: pytest.MonkeyPatch) -> None:
    few = _fake_ai(monkeypatch, ["A wolf runs this course"])
    _write()
    enough = _fake_ai(monkeypatch, ["A wolf runs this course", "I paid $75 for this", "Three animals, one course"])
    _write()

    assert (len(few), len(enough)) == (3, 2)  # the last call is always the pick


def test_options_each_wrapped_in_brackets_are_cleaned(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_ai(monkeypatch, ['["A wolf runs this course"]'])

    assert _write()["title"] == "A wolf runs this course"


@pytest.mark.parametrize("title", ["How to remember what you study (5 fixes)", "The 3 pillars of calculus"])
def test_more_numbered_lists_are_recognised(monkeypatch: pytest.MonkeyPatch, title: str) -> None:
    _fake_ai(monkeypatch, [title, "A wolf runs this course"])

    assert _write(recent_titles=["5 study habits"])["title"] == "A wolf runs this course"


# --- inside the write-and-grade loop ------------------------------------------------------------


def _run(monkeypatch: pytest.MonkeyPatch, hooks: List[int], spec_key: str = "youtube_shorts", accuracy: int = 20, **kw: Any) -> Dict[str, Any]:
    """`hooks`: title points for each round. The title step returns 'Human 1', 'Human 2', …"""
    seen: Dict[str, Any] = {"title": [], "writer": [], "critic": [], "critic_system": []}
    rounds = [h for h in hooks for _ in range(2)]

    def _title(**args: Any) -> Any:
        seen["title"].append(args)
        return {"title": f"Human {len(seen['title'])}", "content_style": "creative", "latency_ms": 1}

    def _mock(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        if schema is CriticVerdict:
            seen["critic"].append(messages[1].content)
            seen["critic_system"].append(messages[0].content)
            points = rounds.pop(0)
            return CriticVerdict(
                seo_score=points + 50 + accuracy, passed=True,
                score_breakdown=ScoreBreakdown(hook_and_title=points, hook_and_title_note="too vague", discoverability=25, formatting=25, factual_accuracy=accuracy),
            ), _TEL
        seen["writer"].append(messages[1].content)
        if schema is InstagramSEOOutput:
            return InstagramSEOOutput(caption="Caption", hashtags=["#A"], pinned_comment="p", hook_rationale="h", cover_text_idea="c"), _TEL
        return YouTubeShortsSEOOutput(title="Template: 5 Moves", description="D", tags=["t"], hashtags=["#A"], pinned_comment="p", hook_rationale="h"), _TEL

    monkeypatch.setattr(st, "write_title", _title)
    monkeypatch.setattr(st, "invoke_structured_with_telemetry", _mock)
    out = st.run_seo_strategy_for_placement(post_id="p", spec_key=spec_key, content_brief=BRIEF, language="english", **kw)
    return {**out, "_seen": seen}


def test_the_human_title_is_used_even_if_the_writer_changes_it(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [28], recent_titles=["Old one"])

    assert out["draft_metadata"]["title"] == "Human 1"
    assert out["editor_fields"]["title"] == "Human 1"
    assert "Human 1" in out["_seen"]["writer"][0]
    assert out["_seen"]["title"][0]["recent_titles"] == ["Old one"]


def test_a_weak_title_gets_a_new_one_that_knows_what_was_wrong(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [20, 28])

    second = out["_seen"]["title"][1]
    assert out["draft_metadata"]["title"] == "Human 2"
    assert second["tried"] == ["Human 1"]
    assert "too vague" in second["problem"]


def test_a_good_title_is_not_rewritten_when_something_else_is_weak(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [28] * 7, accuracy=10)

    assert len(out["_seen"]["title"]) == 1


def test_an_exact_title_from_the_creator_skips_the_title_step(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [28] * 7, user_instructions='title: "My Own Title"')

    assert out["_seen"]["title"] == []


def test_captions_open_with_the_human_line(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [28], spec_key="instagram_reels")

    assert out["_seen"]["title"][0]["has_title"] is False
    assert "Human 1" in out["_seen"]["writer"][0]


def test_a_tragedy_mentioned_in_passing_is_not_used_as_a_hook(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_ai(monkeypatch, ["A Holocaust video so bad we gave up", "A wolf runs this course", "I paid $75 for this", "Three animals, one course"])

    assert _write()["title"] == "A wolf runs this course"


def test_a_video_about_a_tragedy_can_name_it(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_ai(monkeypatch, ["The man who broke into Auschwitz", "He volunteered for Auschwitz", "One prisoner got the story out"])

    assert _write()["title"] == "The man who broke into Auschwitz"


def test_the_fact_check_is_not_optional_for_the_ai() -> None:
    assert {"checks", "untrue", "best"} <= set(tw.TitlePick.model_json_schema()["required"])
    assert "moments" in tw.TitleIdeas.model_json_schema()["required"]
    assert tw.TitleIdeas(content_style="creative", titles=["t"]).moments == []  # …but a missing one is not worth a retry


def test_a_caption_keeps_its_opening_line_when_only_the_rest_is_weak() -> None:
    old = {"caption": "Human line\n\nOld body", "hashtags": ["#A"]}
    new = {"caption": "Template line\n\nNew body", "hashtags": ["#B"]}

    assert st._keep_good_parts(old, new, ["formatting"])["caption"] == "Human line\n\nNew body"
    assert st._keep_good_parts(old, new, ["factual_accuracy"])["caption"] == new["caption"]  # it may be the false part


def test_a_rewrite_that_forgets_the_hashtags_keeps_the_old_ones() -> None:
    old = {"title": "T", "description": "Old", "hashtags": ["#A"]}
    new = {"title": "T", "description": "New", "hashtags": []}

    assert st._keep_good_parts(old, new, ["formatting"]) == {"title": "T", "description": "New", "hashtags": ["#A"]}


def test_the_critic_knows_the_content_is_creative(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "creative" in _run(monkeypatch, [28])["_seen"]["critic"][0].split("ContentBrief")[0]


def test_the_critic_no_longer_rewards_title_formulas(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "fits a playbook formula" not in _run(monkeypatch, [28])["_seen"]["critic_system"][0]


def test_regenerate_sends_the_old_title_and_the_feedback(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [28], previous_version={"title": "Old", "description": "D"}, regeneration_feedback="sounds like AI")

    assert out["_seen"]["title"][0]["previous_title"] == "Old"
    assert out["_seen"]["title"][0]["feedback"] == "sounds like AI"


def test_feedback_about_something_else_keeps_the_title(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_ai(monkeypatch, ["A wolf runs this course"], keep_previous_title=True)

    assert _write(previous_title="Old", feedback="add my promo code")["title"] == "Old"


def test_the_critic_sees_the_whole_transcript_of_a_long_video(monkeypatch: pytest.MonkeyPatch) -> None:
    brief = {"transcript_text": "word " * 5400 + "Scott Payne"}  # ~27,000 characters, like a 28-minute video

    assert "Scott Payne" in st._spoken_ground_truth(brief)


def test_a_good_title_survives_a_rewrite_for_an_unrelated_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    state = {
        "revision_count": 1, "rewrite_categories": [], "deterministic_violations": ["Copy contains a placeholder like [link]."],
        "draft_metadata": {"title": "Human 1", "description": "D"}, "content_style": "creative",
    }
    monkeypatch.setattr(st, "write_title", lambda **_kw: pytest.fail("the title was fine"))

    assert st._choose_title(state, st.PLATFORM_SPECS_REGISTRY["youtube_shorts"])["title"] == "Human 1"


def test_the_writer_gets_the_creators_titles_from_other_posts(monkeypatch: pytest.MonkeyPatch) -> None:
    store = _InMemoryStore()
    current, _ = store.seed_video_post()
    other, _ = store.seed_video_post()
    store.targets += [
        PostTarget(id=uuid.uuid4(), post_id=current.id, spec_key="youtube_long", generated_metadata={"title": "This post"}),
        PostTarget(id=uuid.uuid4(), post_id=other.id, spec_key="youtube_long", generated_metadata={"title": "Older post"}),
        PostTarget(id=uuid.uuid4(), post_id=other.id, spec_key="instagram_reels", generated_metadata={"caption": "First line\nrest"}),
        PostTarget(id=uuid.uuid4(), post_id=other.id, spec_key="x_post", generated_metadata=None),
    ]
    monkeypatch.setattr(parent_mod, "SessionLocal", lambda: _FakeSession(store))

    assert parent_mod._recent_titles(current.id) == ["Older post", "First line"]


# --- titles that slipped through on real jobs -----------------------------------------------------

TALK = {"core_thesis": "Live shopping is the new QVC", "transcript_text": "Post multiple times a day. Ten years in China. A guy making $10,000 a month. In three years nobody will know."}


@pytest.mark.parametrize(
    ("title", "kept"),
    [
        ("Post 5x a day on Facebook. Seriously.", False),  # the video never says 5
        ("How to grow on Facebook in 2025", False),  # a year the video never says
        ("Make $10k a month with an AI character", True),  # $10,000 is said
        ("In 3 years nobody will know it's AI", True),  # "three years" is said
        ("China has done live shopping for 10 years", True),
        ("Live shopping is the new QVC", True),  # no numbers at all
    ],
)
def test_every_number_in_a_title_must_come_from_the_video(monkeypatch: pytest.MonkeyPatch, title: str, kept: bool) -> None:
    _fake_ai(monkeypatch, [title, "Live shopping is coming to the West"])

    assert (_write(content_brief=TALK)["title"] == title) is kept


def test_awkward_titles_are_never_used(monkeypatch: pytest.MonkeyPatch) -> None:
    prompts: List[str] = []

    def _call(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        prompts.append(messages[0].content + messages[1].content)
        if schema is tw.TitleIdeas:
            return tw.TitleIdeas(content_style="creative", titles=["Stop following. Start niche down.", "Followers don't matter anymore"]), _TEL
        return tw.TitlePick(untrue=[], awkward=[1], reaction="r", best=1), _TEL

    monkeypatch.setattr(tw, "invoke_structured_with_telemetry", _call)

    assert _write(content_brief=TALK)["title"] == "Followers don't matter anymore"
    assert "awkward" in tw.TitlePick.model_json_schema()["required"]


def test_the_title_step_knows_todays_date(monkeypatch: pytest.MonkeyPatch) -> None:
    prompts = _fake_ai(monkeypatch, ["A wolf runs this course"])
    _write()

    assert tw._today()[:4] in prompts[0]


def test_talks_and_podcasts_count_as_creative() -> None:
    prompt = tw._ideas_prompt("title", 60)

    assert "podcast" in prompt.split('"practical"')[0]


def test_the_critic_marks_down_awkward_titles(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "awkward" in st._build_critic_system_prompt(st.PLATFORM_SPECS_REGISTRY["youtube_long"]).split("hook_and_title (")[1][:900]
