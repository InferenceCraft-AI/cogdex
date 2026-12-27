from abc import ABC, abstractmethod


class VectorStore(ABC):
    """Abstraction for semantic search; swap sqlite-vec for Chroma/LanceDB later."""

    @abstractmethod
    def add_chunks(
        self,
        texts: list[str],
        embeddings: list[list[float]],
        source_path: str,
        content_hashes: list[str],
    ) -> None:
        ...

    @abstractmethod
    def search(self, query_embedding: list[float], k: int = 3) -> list[dict]:
        ...
