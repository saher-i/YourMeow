import pytest

pytest.importorskip("langgraph")
pytest.importorskip("aiosqlite")

from tests.test_cache_runtime import CONFIG, Slow
from yourmeow import YourMeow
from yourmeow.cache import CacheCat, CacheEntry, CacheRequest, CacheStore
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.runtime.models import AcknowledgementConfig
from yourmeow.sessions import MemoryRepository, RecordingPolicy, SessionService
from yourmeow.sessions.export import export_session, json_export


@pytest.mark.parametrize("mode", ["off", "metadata", "full"])
async def test_ack_policy_and_restore(mode):
    repo = MemoryRepository()
    service = SessionService(repo)
    handle = await service.create("notebook", "Notebook", policy=RecordingPolicy(mode=mode))
    runtime = LangGraphRuntime(
        acknowledgement=AcknowledgementConfig(text="Private acknowledgement", delay_seconds=0.01)
    )
    agent = YourMeow(config=CONFIG, backend=Slow(), runtime=runtime)
    events = [e async for e in service.execution(handle, agent, "Offer").stream()]
    assert any(e.type == "acknowledgement" for e in events)
    if mode == "off":
        assert await repo.list("sessions") == []
    else:
        saved = await export_session(repo, handle.session.id)
        assert ("Private acknowledgement" in json_export(saved)) == (mode == "full")
        assert any(e["type"] == "acknowledgement" for e in saved["runs"][0]["runtime_events"])
    await service.aclose()


async def test_cached_history_and_no_fake_invocation(tmp_path):
    store = CacheStore(tmp_path / "cache.sqlite3")
    cache = CacheCat(store)
    await cache.seed(
        [
            CacheEntry(
                scope="notebook",
                request="Hello",
                response="Reviewed answer",
                review_status="approved",
                reviewed_by="test",
                provenance="fixture",
            )
        ]
    )
    service = SessionService(MemoryRepository(), deletion_hooks=(cache.delete_source,))
    handle = await service.create("notebook", "Notebook", policy=RecordingPolicy(mode="full"))
    runtime = LangGraphRuntime(
        cache=cache,
        cache_request=lambda msgs: CacheRequest(scope="notebook", text=msgs[-1].content),
    )
    await service.execution(
        handle, YourMeow(config=CONFIG, backend=Slow(), runtime=runtime), "Hello"
    ).run()
    saved = await export_session(service.repository, handle.session.id)
    assert saved["runs"][0]["model_invocations"] == []
    assert saved["runs"][0]["run"]["model_calls"] == 0
    restored = await service.attach(handle.session.id)
    assert restored.history[-1].content == "Reviewed answer"
    derived = CacheEntry(
        scope="private",
        request="a",
        response="b",
        review_status="approved",
        reviewed_by="test",
        provenance="explicit opt-in fixture",
        source_session_id=handle.session.id,
    )
    await store.put(derived)
    await service.delete(handle.session.id)
    assert await store.get(derived.id) is None
    await service.aclose()
