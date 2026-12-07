"""Writes the title (or a caption's opening line) in its own step, so it sounds like a person.

One AI call writes options from different angles, code throws out clichés, and a second AI call picks
one as a viewer would. Creative videos get a different way of thinking; practical ones stay clear.
"""

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import ConfigDict, Field

from app.services.creator_direction import normalize_title
from app.services.llm import invoke_structured_with_telemetry
from app.specs.outputs import AIOutput, require_in_ai_schema

logger = logging.getLogger(__name__)

TITLE_MAX_CHARS = 60  # phones cut titles off here
OPENING_LINE_MAX_CHARS = 110
MIN_OPTIONS = 3  # fewer than this left after the rules: ask for more once
IDEA_TEMPERATURE = 0.8  # varied ideas; the picking step uses 0

_AI_TITLE_RE = re.compile(
    r"\bhere['’]s\b"
    r"|\b(mapped|explained|exposed|decoded|unpacked|demystified|revealed)\b\W*$"
    r"|\bthe ([\w-]+ )?(truth|side|rise|death|secret|power|world|future|art|economy) (about|of|behind|to)\b"
    r"|\b(no one|nobody) (talks|tells|told|teaches|taught)\b"
    r"|\b(actually|unlock\w*|ultimate|game.?changer|game.?changing)\b"
    r"|\b\w+[- ]backed\b|\bbacked by\b"
    r"|\byou['’]?re\b.*\bwrong\b"
    r"|\beverything you need\b|\bchanges? everything\b"
    r"|:\s+\d+\b",  # "How to Learn Anything: 5 Moves"
    re.IGNORECASE,
)
_LIST_TITLE_RE = re.compile(
    r"\b(\d+|two|three|four|five|six|seven|eight|nine|ten)\s+([\w'’-]+\s+){0,3}"
    r"(moves|techniques|methods|habits|ways|things|tips|secrets|steps|reasons|strategies|rules|lessons|hacks|mistakes|tricks|ideas|tools|skills|concepts|systems|fixes|pillars|blocks|principles|parts|pieces)\b",
    re.IGNORECASE,
)

_TRAGEDY_RE = re.compile(
    r"\b(holocaust|auschwitz|crematori\w+|genocide|massacre|9/11|terror\w*|suicide|murder\w*|rape\w*|school shooting)\b", re.IGNORECASE
)
_NUMBER_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)(?:\s*(k|m|b|thousand|million|billion)\b)?|\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"fifteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)\b",
    re.IGNORECASE,
)
_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
}
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}


def _numbers(text: str, *, with_raw: bool = False) -> set:
    """Every number in the text: "$10k" and "10,000" are both 10000; "three" is 3."""
    found = set()
    for digits, scale, word in _NUMBER_RE.findall(text):
        if word:
            found.add(float(_NUMBER_WORDS[word.lower()]))
            continue
        try:
            value = float(digits.replace(",", ""))
        except ValueError:
            continue
        found.add(value * _SCALE.get(scale.lower(), 1) if scale else value)
        if with_raw:  # "1.75 million" also matches a title's "1.75"
            found.add(value)
    return found


def _numbers_are_real(title: str, source: str) -> bool:
    """Code check: a title may only use numbers (counts, prices, years) that the video or notes contain."""
    return _numbers(title) <= _numbers(source, with_raw=True)


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class TitleIdeas(AIOutput):
    model_config = ConfigDict(json_schema_extra=require_in_ai_schema("moments"))

    content_style: Literal["creative", "practical"] = Field(
        description="creative = people watch for the story, the people or their ideas (incl. talks, podcasts, opinions); "
        "practical = it teaches how to do something"
    )
    moments: List[str] = Field(default_factory=list, description="5 most surprising, specific or human moments really in the video")
    titles: List[str] = Field(description="10 options, each from a different angle")
    keep_previous_title: bool = Field(
        default=False, description="Only on a regenerate: True if the creator's feedback is about other things, not the title"
    )


class TitlePick(AIOutput):
    model_config = ConfigDict(json_schema_extra=require_in_ai_schema("checks", "untrue", "awkward"))

    checks: List[str] = Field(
        default_factory=list,
        description="One line per option: its number, the exact words from the video that prove every part of it, then TRUE or FALSE, then NATURAL or AWKWARD",
    )
    untrue: List[int] = Field(
        default_factory=list, description="Numbers of the options that claim or promise something the video does not contain"
    )
    awkward: List[int] = Field(
        default_factory=list,
        description="Numbers of the options a native speaker wouldn't say exactly like this: broken grammar, jargon, "
        "or words that don't belong together",
    )
    reaction: str = Field(default="", description="Your honest one-sentence reaction to the strongest option")
    best: int = Field(description="Number of the option you would click")


def sounds_like_ai(title: str) -> bool:
    return bool(_AI_TITLE_RE.search(title))


def _ideas_prompt(what: str, max_chars: int) -> str:
    return f"""You help a human creator write the {what} for their own video or post. Write the way they talk, not the way an SEO tool does.

First decide content_style. "creative": stories, documentaries, essays, investigations, vlogs, comedy, entertainment, and also talks, podcasts, interviews, commentary, opinions and predictions (people watch for the people and their ideas). "practical": only when the video teaches how to do something: tutorials, lessons, how-tos, reviews, product news.

Then list the moments a viewer would retell to a friend: a strange detail, a price, a mistake, a confession, a contradiction. Use only what is really there.

Then write 10 options, each built a different way.
- creative: think differently. Start from one real moment, not from the topic. Leave something unsaid. Humour, understatement and a first-person voice are welcome when they match the creator's tone. The search keyword is not needed. For a talk, podcast or interview, the boldest real claim or line said in it often makes the best title: keep its meaning exactly, and don't turn an opinion into an instruction.
- practical: be clear first. Say plainly what the viewer gets, in the words they would search for, ideally with one specific detail other videos on the topic don't have. Name the topic in the first few words. Don't be clever at the cost of clarity.

Every option:
- sounds like something a person would say out loud to a friend
- is true: never invent a number, year, time limit, result, promise or personal experience
- is plain, natural English (or the requested language): no broken grammar, no jargon a newcomer wouldn't get
- makes sense to someone who has not seen the video: no names of people, companies or tools they wouldn't know
- respects the viewer: no insults, scolding or shouting
- can't be misread: never use a real tragedy, death or crime as a hook, a joke, or in a way that could sound like doubting it happened
- is short: aim for 45 characters, never more than {max_chars}
- is in the requested language
- does not reuse the structure of the creator's recent ones

Never write like AI: "X: N Moves/Techniques/Secrets", "Here's What/Why/How", "..., Mapped/Explained/Exposed", "The Truth About", "The Dark Side of", "Nobody Talks About", "Actually", "(Backed by Research)", "You're Doing X Wrong", "isn't X, it's Y", or a noun phrase that could be a report heading.

The creator's direction comes first: if they gave a focus, angle or tone, every option follows it."""


_PICK_PROMPT = """You are a person scrolling on your phone, not a marketer. You have seen thousands of titles and skip anything that smells like AI or a template.
First check every option against the video, word by word: is each person, place, number, school, animal, time limit and promise really what the video says? One wrong detail, a twisted quote, or saying the creator did or felt something they didn't makes it untrue. Then mark every option a native speaker wouldn't say exactly like this (broken grammar, jargon, words that don't belong together) as awkward. Then pick the one true, natural option you would click.
- If people watch this to learn something: pick the one that makes it plainest what they will get, and sounds like a good teacher talking.
- If people watch it for the story or the idea: pick the one that makes you need to know what happened.
An option that makes no sense until you have seen the video loses, and so does one that leans on a name you don't know. One that insults you loses. One that could be misread as mocking or doubting a real tragedy always loses. One built like the creator's recent titles loses. If the creator gave a direction, one that ignores it loses."""


def _clean(titles: List[str]) -> List[str]:
    """Some answers come as one numbered text, one broken list, or with each title in its own brackets."""
    lines = [line for title in titles for line in re.split(r'\n|"\s*,\s*"', title)]
    return [re.sub(r"^\s*(\d+[.)]|[-*•])\s+", "", line).strip(' []"“”') for line in lines]


def _usable(titles: List[str], max_chars: int, recent: List[str], used: List[str]) -> List[str]:
    seen = {normalize_title(t) for t in [*recent, *used]}
    no_lists = any(_LIST_TITLE_RE.search(t) for t in recent)
    kept = []
    for title in _clean(titles):
        if (
            title
            and len(title) <= max_chars
            and normalize_title(title) not in seen
            and not sounds_like_ai(title)
            and not (no_lists and _LIST_TITLE_RE.search(title))
        ):
            kept.append(title)
    return kept


def write_title(
    *,
    content_brief: Dict[str, Any],
    has_title: bool,
    language: str,
    notes: str,
    recent_titles: List[str],
    tried: List[str],
    problem: str,
    previous_title: str = "",
    feedback: str = "",
) -> Optional[Dict[str, Any]]:
    """{title, content_style, latency_ms}, or None if this step failed (the writer then makes its own title)."""
    what, max_chars = ("title", TITLE_MAX_CHARS) if has_title else ("opening line of the caption", OPENING_LINE_MAX_CHARS)
    context = (
        f"Today's date: {_today()} (never put a year in it unless the video says it)\n"
        f"Language: {language}\nCreator's direction: {notes or 'none'}\n"
    )
    if recent_titles:
        context += "Creator's recent titles:\n" + "\n".join(f"- {t}" for t in recent_titles) + "\n"
    video = f"\nVideo or post:\n{json.dumps(content_brief, ensure_ascii=False)}"
    history = ""
    if tried:
        history += "\nAlready tried and rejected (write something clearly different):\n" + "\n".join(f"- {t}" for t in tried)
    if problem:
        history += f"\nWhat was wrong: {problem}"
    if previous_title:
        history += f'\nThe creator saw "{previous_title}" and said: {feedback or "(see their direction)"}'

    try:
        latency = 0
        options: List[str] = []
        for _ in range(2):
            ideas, tel = invoke_structured_with_telemetry(
                TitleIdeas,
                [SystemMessage(content=_ideas_prompt(what, max_chars)), HumanMessage(content=context + video + "\n" + history)],
                temperature=IDEA_TEMPERATURE,
            )
            latency += int(tel.get("latency_ms", 0))
            if previous_title and ideas.keep_previous_title:
                return {"title": previous_title, "content_style": ideas.content_style, "latency_ms": latency}
            options += _usable(ideas.titles, max_chars, recent_titles, [*tried, previous_title, *options])
            if len(options) >= MIN_OPTIONS:
                break
        if not options:
            logger.warning("No usable %s in two tries; the writer will make its own.", what)
            return None
        source = f"{json.dumps(content_brief, ensure_ascii=False)} {notes}"
        options = [t for t in options if _numbers_are_real(t, source)]
        if not options:
            logger.warning("Every %s used a number the video doesn't contain; the writer will make its own.", what)
            return None
        # A tragedy that is only a side topic makes a hook that can be badly misread.
        calm = [t for t in options if not _TRAGEDY_RE.search(t)]
        if len(calm) * 2 > len(options):
            options = calm
        reason = "enjoy the story, the people or their ideas" if ideas.content_style == "creative" else "learn something"
        numbered = "\n".join(f"{i}. {t}" for i, t in enumerate(options, 1))
        pick, tel = invoke_structured_with_telemetry(
            TitlePick,
            [
                SystemMessage(content=_PICK_PROMPT),
                HumanMessage(content=f"Options for the {what}:\n{numbered}\n\nPeople watch this to: {reason}\n{context}{video}"),
            ],
            temperature=0.0,
        )
    except Exception as exc:  # noqa: BLE001 - a title step that fails must not fail the whole run
        logger.warning("Title step failed (%s); the writer will make its own title.", str(exc)[:240])
        return None

    true_ones = [t for i, t in enumerate(options, 1) if i not in pick.untrue and i not in pick.awkward]
    if not true_ones:
        return None
    chosen = options[pick.best - 1] if 1 <= pick.best <= len(options) else true_ones[0]
    return {
        "title": chosen if chosen in true_ones else true_ones[0],
        "content_style": ideas.content_style,
        "latency_ms": latency + int(tel.get("latency_ms", 0)),
    }
