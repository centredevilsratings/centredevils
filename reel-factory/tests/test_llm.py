"""The logic around Claude's answers, with a canned client. The live API is not called here."""
import io
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from reel_factory.llm import LLM, LLMError, Script

TREND = {"topic": "a famous film blooper", "hook_pattern": "story", "format": "clip_reaction"}
PAGE = {"name": "Actors Mess Up", "handle": "@actorsmessup"}


def search(*urls, stop="end_turn", text="- fact one\n- fact two"):
    return NS(stop_reason=stop, content=[NS(type="web_search_tool_result", content=[NS(url=u) for u in urls]),
                                         NS(type="text", text=text)])


def written(*sources, hook="Our hook"):
    return NS(stop_reason="end_turn", parsed_output=Script(hook=hook, caption="A caption #film", sources=list(sources)))


def llm(cfg, *responses):
    queue, requests = list(responses), []

    def answer(**kw):
        requests.append(kw)
        return queue.pop(0)

    return LLM(cfg, client=NS(beta=NS(messages=NS(create=answer, parse=answer)))), requests


def test_only_sources_that_came_back_from_search_are_kept(cfg):
    model, _ = llm(cfg, search("https://bbc.com/a", "https://www.britannica.com/b"),
                   written("https://bbc.com/a", "https://www.britannica.com/b", "https://made-up.example/c"))
    assert model.script(TREND, PAGE).sources == ["https://bbc.com/a", "https://www.britannica.com/b"]


def test_fewer_than_two_distinct_sites_is_refused(cfg):
    model, _ = llm(cfg, search("https://bbc.com/a", "https://www.bbc.com/b"), written("https://bbc.com/a", "https://www.bbc.com/b"))
    with pytest.raises(LLMError, match="fewer than two"):
        model.script(TREND, PAGE)


def test_unverifiable_topic_is_refused(cfg):
    model, _ = llm(cfg, search(text="UNVERIFIED"))
    with pytest.raises(LLMError, match="not verified"):
        model.script(TREND, PAGE)


def test_source_on_screen_text_is_kept_verbatim(cfg):
    model, requests = llm(cfg, search("https://a.example/1", "https://b.example/2"),
                          written("https://a.example/1", "https://b.example/2", hook="something else"))
    assert model.script(TREND, PAGE, "THE SOURCE TEXT").hook == "THE SOURCE TEXT"
    assert "THE SOURCE TEXT" in requests[1]["messages"][0]["content"]


def test_paused_search_turn_is_resumed(cfg):
    model, requests = llm(cfg, search("https://a.example/1", stop="pause_turn"), search("https://b.example/2"),
                          written("https://a.example/1", "https://b.example/2"))
    assert len(model.script(TREND, PAGE).sources) == 2
    assert requests[1]["messages"][-1]["role"] == "assistant"  # the paused turn is sent back unchanged


def test_look_turns_pixel_box_into_fractions_and_ignores_implausible_boxes(cfg):
    frame = io.BytesIO()
    Image.new("RGB", (400, 800)).save(frame, "JPEG")
    box = NS(text=" HEADLINE ", left=0, top=200, right=400, bottom=900)
    model, _ = llm(cfg, NS(stop_reason="end_turn", parsed_output=box), NS(stop_reason="end_turn", parsed_output=NS(
        text="", left=0, top=0, right=40, bottom=40)))
    assert model.look(frame.getvalue()) == ("HEADLINE", (0.0, 0.25, 1.0, 1.0))
    assert model.look(frame.getvalue()) == ("", (0.0, 0.0, 1.0, 1.0))


def test_refusal_or_schema_failure_is_not_used(cfg):
    model, _ = llm(cfg, NS(stop_reason="schema_enforcement_failed", parsed_output=None))
    with pytest.raises(LLMError):
        model.classify(["a caption"])
