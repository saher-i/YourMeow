import asyncio

import pytest

from yourmeow.acknowledgements import AcknowledgementChoice, SemanticAcknowledgements


class Embedder:
    async def embed(self, text):
        return {"offer": [1.0, 0.0], "hold": [0.0, 1.0], "uncertain": [0.7, 0.7]}[text]


async def test_authored_selection_suppression_and_uncertainty():
    selector = SemanticAcknowledgements(
        Embedder(),
        [
            {
                "id": "terms",
                "examples": ["offer"],
                "phrases": ["Reviewing terms", "Considering terms"],
            },
            {"id": "pause", "examples": ["hold"], "phrases": []},
        ],
    )
    await selector.initialize()
    choice = await selector.select("offer", variant=1, fallback="Wait")
    assert choice.text == "Considering terms" and choice.category == "terms"
    assert (await selector.select("hold", fallback="Wait")).text is None
    unsure = await selector.select("uncertain", fallback="Wait")
    assert unsure.text == "Wait" and unsure.source == "neutral_fallback"
    assert (
        await selector.select("x" * 1001, fallback="Wait")
    ).fallback_reason == "catalog_unavailable_or_long_input"
    choices = await asyncio.gather(
        selector.select("offer", fallback="A"), selector.select("hold", fallback="B")
    )
    assert choices[0].text == "Reviewing terms" and choices[1].text is None


async def test_selected_acknowledgment_and_suppression_are_request_scoped():
    pytest.importorskip("langgraph")
    from tests.test_cache_runtime import CONFIG, Slow
    from yourmeow import Message
    from yourmeow.runtime.graph import LangGraphRuntime
    from yourmeow.runtime.models import AcknowledgementConfig

    async def choose(messages):
        return AcknowledgementChoice(
            text="Reviewing terms" if messages[-1].content == "offer" else None, source="test"
        )

    runtime = LangGraphRuntime(
        acknowledgement=AcknowledgementConfig(text="Wait", delay_seconds=0.01),
        acknowledgement_selector=choose,
    )

    async def run(text):
        return [
            e
            async for e in runtime.stream(
                config=CONFIG,
                backend=Slow(),
                messages=[Message(role="user", content=text)],
                tools=(),
            )
        ]

    a, b = await asyncio.gather(run("offer"), run("hold"))
    assert [e.acknowledgement for e in a if e.type == "acknowledgement"] == ["Reviewing terms"]
    assert not any(e.type == "acknowledgement" for e in b)
    assert runtime.acknowledgement.text == "Wait"


async def test_selector_timeout_fallback_and_cancellation():
    pytest.importorskip("langgraph")
    from tests.test_cache_runtime import CONFIG, Slow
    from yourmeow import Message
    from yourmeow.runtime.graph import LangGraphRuntime
    from yourmeow.runtime.models import AcknowledgementConfig

    async def slow(messages):
        await asyncio.sleep(10)

    runtime = LangGraphRuntime(
        acknowledgement=AcknowledgementConfig(text="Neutral", delay_seconds=0.2),
        acknowledgement_selector=slow,
    )

    async def run():
        return [
            e
            async for e in runtime.stream(
                config=CONFIG,
                backend=Slow(delay=0.1),
                messages=[Message(role="user", content="x")],
                tools=(),
            )
        ]

    events = await run()
    ack = next(e for e in events if e.type == "acknowledgement")
    assert ack.acknowledgement == "Neutral"
    assert ack.acknowledgement_details["fallback_reason"] == "TimeoutError"
    task = asyncio.create_task(run())
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
