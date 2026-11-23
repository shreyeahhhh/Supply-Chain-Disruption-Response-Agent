from __future__ import annotations

import itertools

import pytest

from services.chunker import chunk_spans

WORDS = ["supplier", "allocation", "freight", "approved", "inventory", "a", "of", "the", "delivery", "spend",
         "evidence", "contract", "procedure", "review", "x"]


def text_of(length: int) -> str:
    out, cycle = [], itertools.cycle(WORDS)
    while len(" ".join(out)) < length:
        out.append(next(cycle))
    return " ".join(out)[:length].rstrip()


def check(text, spans, size, overlap_range, min_size):
    assert spans[0].start == 0 and spans[-1].end == len(text)
    for a, b in zip(spans, spans[1:]):
        assert overlap_range[0] <= a.end - b.start <= overlap_range[1], (a, b)
        assert b.start > a.start
    for i, s in enumerate(spans):
        length = s.end - s.start
        assert length <= size
        if i < len(spans) - 1:
            assert length >= min_size
        assert s.index == i


@pytest.mark.parametrize("length", [701, 900, 1500, 2600, 5000])
@pytest.mark.parametrize(("size", "overlap"), [(700, 80), (500, 50), (800, 100), (650, 60)])
def test_long_text_obeys_size_and_overlap_bounds(length, size, overlap):
    text = text_of(length)
    spans = chunk_spans(text, size=size, overlap=overlap, min_size=500)
    assert len(spans) == 1 if len(text) <= size else len(spans) >= 2
    check(text, spans, size, (50, 100), 500)


def test_cuts_land_on_word_boundaries():
    text = text_of(2000)
    for span in chunk_spans(text):
        assert span.start == 0 or text[span.start - 1] == " "
        assert span.end == len(text) or text[span.end] == " "


def test_text_without_spaces_uses_hard_cuts_within_bounds():
    text = "x" * 2000
    spans = chunk_spans(text)
    check(text, spans, 700, (50, 100), 500)


def test_short_section_is_one_chunk():
    assert [(s.start, s.end) for s in chunk_spans("short section text")] == [(0, 18)]
    exact = text_of(700)
    assert len(chunk_spans(exact)) == 1


def test_empty_text_has_no_chunks():
    assert chunk_spans("") == []


@pytest.mark.parametrize("kw", [dict(size=400), dict(overlap=40), dict(overlap=120), dict(size=700, min_size=800)])
def test_invalid_parameters_rejected(kw):
    with pytest.raises(ValueError):
        chunk_spans("abc", **kw)


def test_deterministic():
    text = text_of(3000)
    assert chunk_spans(text) == chunk_spans(text)
