from app.services.segmentation import segment_text, segment_words, wrap_lines


def _words(phrases):
    result = []
    cursor = 0.0
    for text in phrases:
        duration = max(0.28, len(text) / 14)
        result.append({"start": cursor, "end": cursor + duration, "text": text, "probability": 0.92})
        cursor += duration + 0.06
    return result


def test_segments_respect_line_width_duration_and_confidence():
    words = _words(
        [
            "AutoSub",
            "învață",
            "vocabularul",
            "tău",
            "din",
            "fiecare",
            "corecție.",
            "Creează",
            "subtitrări",
            "clare",
            "și",
            "sincronizate",
            "pentru",
            "proiectele",
            "tale.",
        ]
    )
    segments = segment_words(words)
    assert len(segments) >= 2
    for segment in segments:
        assert len(segment["lines"]) <= 2
        assert all(len(line) <= 42 for line in segment["lines"])
        assert segment["end"] >= segment["start"]
        assert segment["end"] - segment["start"] <= 7.0
        assert segment["confidence"] == 0.92


def test_sentence_boundary_and_word_timestamps_are_preserved():
    words = _words(["Prima", "propoziție.", "A", "doua", "propoziție!"])
    segments = segment_words(words)
    texts = [segment["text"] for segment in segments]
    assert any(text.endswith(".") for text in texts)
    assert any(text.endswith("!") for text in texts)
    assert segments[0]["words"][0]["text"] == "Prima"


def test_fallback_text_segmenter_and_line_wrapper():
    segments = segment_text("Aceasta este o subtitrare de test, care trebuie să rămână ușor de citit.", 0, 5)
    assert segments
    assert all(len(segment["lines"]) <= 2 for segment in segments)
    assert wrap_lines("x" * 90, 42) == ["x" * 42, "x" * 42, "x" * 6]
