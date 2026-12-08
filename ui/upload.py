"""Index files independently so one unusable upload does not block the others."""
from collections.abc import Iterable

from app import pipeline
from app.ingest import IngestError


def add_uploaded_files(store, files: Iterable[tuple[bytes, str]]) -> tuple[int, list[str]]:
    added, problems = 0, []
    for data, filename in files:
        try:
            added += pipeline.add_documents(store, [(data, filename)])
        except IngestError as exc:
            problems.append(str(exc))
    return added, problems
