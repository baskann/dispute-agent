"""Search over the dispute rules. One section is one chunk, they're short enough."""
import re
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

RULES = Path(__file__).resolve().parent.parent / "rules" / "card_disputes.md"

# how the payment was approved -> the section that always applies
SECTION_FOR = {"chip_pin": "2", "3ds": "3", "none": "4", "contactless": "5"}


def load_sections(path=RULES):
    parts = re.split(r"^## (\d+)\. ", path.read_text(encoding="utf-8"), flags=re.M)[1:]
    sections = []
    for number, body in zip(parts[::2], parts[1::2]):
        title, text = body.split("\n", 1)
        sections.append({"section": number, "title": title.strip(), "text": text.strip()})
    return sections


class RuleSearch:
    """Rebuilt in memory on every start. Nine sections don't need a server."""

    def __init__(self, embeddings):
        self.embeddings = embeddings
        sections = load_sections()
        self.sections = {s["section"]: s for s in sections}
        vectors = embeddings.embed_documents([f"{s['title']}\n{s['text']}" for s in sections])
        self.db = QdrantClient(":memory:")
        self.db.create_collection("rules", VectorParams(size=len(vectors[0]), distance=Distance.COSINE))
        self.db.upsert("rules", [PointStruct(id=i, vector=v, payload=s)
                                 for i, (v, s) in enumerate(zip(vectors, sections, strict=True))])

    def for_payment(self, auth):
        return self.sections[SECTION_FOR[auth]]

    def search(self, question, limit=3):
        hits = self.db.query_points("rules", query=self.embeddings.embed_query(question), limit=limit)
        return [h.payload for h in hits.points]
