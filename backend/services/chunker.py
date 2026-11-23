"""Section-aware character chunker (BRD §15: 500-800 characters, 50-100 character overlap).

Rules (tested in tests/unit/test_chunker.py):
* Chunks never cross a section boundary, so every chunk inherits exactly one section's
  manifest tags (plan §9.1).
* Every chunk is at most ``size`` characters.
* Every chunk except the last chunk of a section is at least ``min_size`` characters.
* Consecutive chunks of one section overlap by ``min_overlap``..``max_overlap`` characters
  (target ``overlap``).
* Cuts prefer word boundaries; a hard cut is used only when no whitespace is available.
* A section shorter than ``size`` is a single chunk (it may be shorter than ``min_size``,
  because merging sections would mix their tags).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkSpan:
    index: int
    start: int
    end: int


def chunk_spans(
    text: str,
    *,
    size: int = 700,
    overlap: int = 80,
    min_size: int = 500,
    min_overlap: int = 50,
    max_overlap: int = 100,
) -> list[ChunkSpan]:
    if not (min_size <= size and min_overlap <= overlap <= max_overlap < min_size):
        raise ValueError("invalid chunking parameters")
    n = len(text)
    if n == 0:
        return []
    if n <= size:
        return [ChunkSpan(0, 0, n)]
    spans: list[ChunkSpan] = []
    start = 0
    while True:
        if n - start <= size:
            spans.append(ChunkSpan(len(spans), start, n))
            return spans
        hard_end = start + size
        cut = text.rfind(" ", start + min_size, hard_end + 1)
        end = cut if cut != -1 else hard_end
        spans.append(ChunkSpan(len(spans), start, end))
        lo, hi, target = end - max_overlap, end - min_overlap, end - overlap
        space = text.rfind(" ", lo, target + 1)
        nxt = space + 1 if space != -1 and lo <= space + 1 <= hi else target
        start = nxt
