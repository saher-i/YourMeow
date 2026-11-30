"""Optional local Qdrant index. SQLite remains authoritative after every match."""

from uuid import NAMESPACE_URL, uuid5


class QdrantIndex:
    def __init__(self, client, *, collection: str, dimensions: int):
        if dimensions < 1:
            raise ValueError("Embedding dimensions must be positive")
        self.client, self.collection, self.dimensions = client, collection, dimensions

    async def initialize(self):
        from qdrant_client import models

        if not await self.client.collection_exists(self.collection):
            await self.client.create_collection(
                self.collection,
                vectors_config=models.VectorParams(
                    size=self.dimensions, distance=models.Distance.COSINE
                ),
            )
        info = await self.client.get_collection(self.collection)
        if (
            info.config.params.vectors.size != self.dimensions
            or info.config.params.vectors.distance != models.Distance.COSINE
        ):
            raise ValueError(
                "Existing Qdrant collection has different embedding dimensions or distance"
            )

    async def upsert(self, entry_id, scope, vector):
        from qdrant_client import models

        await self.client.upsert(
            self.collection,
            points=[
                models.PointStruct(
                    id=str(uuid5(NAMESPACE_URL, entry_id)),
                    vector=vector,
                    payload={"entry_id": entry_id, "scope": scope},
                )
            ],
            wait=True,
        )

    async def search(self, scope, vector):
        from qdrant_client import models

        result = await self.client.query_points(
            self.collection,
            query=vector,
            limit=5,
            with_payload=True,
            query_filter=models.Filter(
                must=[models.FieldCondition(key="scope", match=models.MatchValue(value=scope))]
            ),
        )
        return [(point.payload["entry_id"], point.score) for point in result.points]
