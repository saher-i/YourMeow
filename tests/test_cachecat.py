import asyncio
from time import time

import pytest
from pydantic import ValidationError

from yourmeow import AgentResponse, MockBackend, ModelConfig
from yourmeow.cache import (
    CacheCat,
    CacheEntry,
    CacheRequest,
    CacheStore,
    JudgeCat,
    VerificationDecision,
)


def entry(**changes):
    return CacheEntry(
        scope="generic:prompt-v1",
        request="Hello",
        response="Hi!",
        review_status="approved",
        reviewed_by="test_author",
        provenance="synthetic fixture",
        **changes,
    )


def request(text="Hello", **changes):
    return CacheRequest(text=text, scope="generic:prompt-v1", **changes)


async def test_exact_review_and_scope(tmp_path):
    store = CacheStore(tmp_path / "cache.sqlite3")
    cache = CacheCat(store)
    original = entry(max_history_messages=0)
    await cache.seed([original])
    found = await cache.lookup(request(" Hello "))
    assert found.response == "Hi!" and found.trace.source == "exact"
    assert found.trace.duration_seconds > 0
    assert (await cache.lookup(request(history_messages=1))).response is None
    assert (await cache.lookup(CacheRequest(text="Hello", scope="another-agent"))).response is None
    assert (await cache.lookup(request("HELLO"))).response is None
    await store.put(original.model_copy(update={"review_status": "draft"}))
    assert (await cache.lookup(request())).response is None
    await store.put(original.model_copy(update={"expires_at": time() - 1}))
    assert (await cache.lookup(request())).response is None
    with pytest.raises(ValueError, match="provenance"):
        await store.put(original.model_copy(update={"reviewed_by": None}))


class Embed:
    async def embed(self, text):
        return [1.0, 0.0]


class Index:
    def __init__(self, ident):
        self.ident = ident
        self.indexed = []

    async def upsert(self, *args):
        self.indexed.append(args)

    async def search(self, scope, vector):
        return [(self.ident, 0.99)]


class Judge:
    name = "synthetic-verifier"

    def __init__(self):
        self.calls = 0

    async def verify(self, req, cached):
        self.calls += 1
        return VerificationDecision(reusable=True, reason="Synthetic test only")


async def test_semantic_is_shadow_and_judge_only_offpath(tmp_path):
    original = entry()
    judge, index = Judge(), Index(original.id)
    store = CacheStore(tmp_path / "cache.sqlite3")
    cache = CacheCat(store, embedder=Embed(), index=index, verifier=judge)
    await cache.seed([original])
    await cache.reindex()
    assert len(index.indexed) == 1
    found = await cache.lookup(request("Hi there"))
    assert found.trace.status == "shadow" and found.response is None
    assert not cache.pending and judge.calls == 0
    req = request("Hi there", allow_verification=True)
    await cache.lookup(req)
    assert judge.calls == 0 and len(cache.pending) == 1
    assert (await cache.review_pending())[0]["promoted"]
    found = await cache.lookup(req)
    assert found.response == "Hi!" and found.trace.source == "verified_alias"
    # Re-loading identical seed must preserve aliases, changing it must invalidate them.
    await cache.seed([original])
    assert (await store.lookup(req))[1] == "verified_alias"
    await store.put(original.model_copy(update={"response": "Changed"}))
    assert await store.lookup(req) is None
    await store.delete(original.id)
    assert (await cache.lookup(req)).response is None  # stale Qdrant point cannot serve


async def test_judge_cannot_resurrect_deleted_source(tmp_path):
    store = CacheStore(tmp_path / "cache.sqlite3")
    original = entry(source_session_id="deleted-session")
    await store.put(original)
    await store.delete_source("deleted-session")
    assert not await store.promote(request("Hi"), original, "judge")
    assert await store.get(original.id) is None


async def test_lookup_failure_timeout_and_cancellation(tmp_path):
    class Slow(Embed):
        async def embed(self, text):
            await asyncio.sleep(10)

    cache = CacheCat(
        CacheStore(tmp_path / "cache.sqlite3"),
        embedder=Slow(),
        index=Index("missing"),
        lookup_timeout_seconds=0.01,
    )
    assert (await cache.lookup(request())).trace.error == "TimeoutError"
    task = asyncio.create_task(cache.lookup(request()))
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_concurrent_scopes_and_reopen(tmp_path):
    path = tmp_path / "cache.sqlite3"
    store = CacheStore(path)
    await asyncio.gather(*(store.put(entry(id=str(i))) for i in range(5)))
    assert len(await CacheStore(path).entries()) == 5
    assert all(
        x.response == "Hi!"
        for x in await asyncio.gather(*(CacheCat(store).lookup(request()) for _ in range(4)))
    )


async def test_judgecat_uses_model_only_strict_output():
    class Backend(MockBackend):
        async def run(self, *, config, messages, tools):
            assert config.name == "JudgeCat" and tools == ()
            assert messages[0].role == "system"
            return AgentResponse(content='{"reusable":true,"reason":"Equivalent"}')

    judge = JudgeCat(Backend(), ModelConfig(provider="mock", name="fixture"))
    assert (await judge.verify(request(), entry())).reusable
    with pytest.raises(ValidationError):
        VerificationDecision.model_validate_json('{"reusable":"true","reason":"bad"}')


async def test_source_alias_deletion_and_inflight_judge_tombstone(tmp_path):
    store = CacheStore(tmp_path / "cache.sqlite3")
    original = entry()
    await store.put(original)
    req = request("Hi", allow_verification=True, source_session_id="session")
    assert await store.promote(req, original, "judge")
    await store.delete_source("session")
    assert await store.lookup(req) is None
    assert not await store.promote(req, original, "inflight-judge")
    assert await store.get(original.id) is not None


async def test_local_embedding_adapter():
    from yourmeow.cache import LocalEmbedder

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": [{"embedding": [1, 0.5]}]}

    class Client:
        async def post(self, endpoint, json):
            assert endpoint == "http://127.0.0.1:1234/v1/embeddings"
            assert json == {"model": "explicit-model", "input": "Hello"}
            return Response()

    with pytest.raises(ValueError):
        LocalEmbedder(Client(), endpoint="https://external.example/embeddings", model="model")
    assert await LocalEmbedder(
        Client(), endpoint="http://127.0.0.1:1234/v1/embeddings", model="explicit-model"
    ).embed("Hello") == [1.0, 0.5]


async def test_qdrant_actual_embedded_adapter(tmp_path):
    qdrant = pytest.importorskip("qdrant_client")
    from yourmeow.cache.qdrant import QdrantIndex

    client = qdrant.AsyncQdrantClient(path=str(tmp_path / "vectors"))
    try:
        index = QdrantIndex(client, collection="synthetic-test-embedder-v1", dimensions=2)
        await index.initialize()
        await index.upsert("a", "scope1", [1.0, 0.0])
        await index.upsert("b", "scope2", [1.0, 0.0])
        found = await index.search("scope1", [1.0, 0.0])
        assert found == [("a", 1.0)]
        with pytest.raises(ValueError, match="dimensions"):
            await QdrantIndex(
                client, collection="synthetic-test-embedder-v1", dimensions=3
            ).initialize()
    finally:
        await client.close()


async def test_embedder_rejects_unregistered_or_chat_models():
    from yourmeow.cache import LocalEmbedder

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": [{"id": "chat", "capabilities": ["chat"]}]}

    class Client:
        async def get(self, endpoint):
            assert endpoint.endswith("/v1/models")
            return Response()

    with pytest.raises(ValueError, match="registered"):
        await LocalEmbedder(
            Client(), endpoint="http://localhost:11234/v1/embeddings", model="missing"
        ).verify_model()
    with pytest.raises(ValueError, match="advertise embeddings"):
        await LocalEmbedder(
            Client(), endpoint="http://localhost:11234/v1/embeddings", model="chat"
        ).verify_model()
