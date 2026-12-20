from app.services.exporters import export_subtitles, to_ass, to_srt, to_vtt

SEGMENTS = [
    {"id": "1", "start": 0, "end": 1.25, "text": "Salut, lume!", "words": []},
    {"id": "2", "start": 2.5, "end": 4, "text": "Subtitrări sincronizate.", "words": []},
]


def test_srt_and_vtt_timecodes_and_headers():
    srt = to_srt(SEGMENTS)
    assert "1\n00:00:00,000 --> 00:00:01,250\nSalut, lume!" in srt
    assert "2\n00:00:02,500 --> 00:00:04,000" in srt
    vtt = to_vtt(SEGMENTS)
    assert vtt.startswith("WEBVTT\n")
    assert "00:00:00.000 --> 00:00:01.250" in vtt


def test_ass_style_and_karaoke_override():
    karaoke = [
        {
            "start": 0,
            "end": 1.25,
            "text": "Salut lume",
            "words": [
                {"start": 0, "end": 0.4, "text": "Salut", "probability": 0.9},
                {"start": 0.4, "end": 1.25, "text": "lume", "probability": 0.9},
            ],
        }
    ]
    ass = to_ass(
        karaoke, {"font_name": "Arial", "font_size": 48, "color": "#FFCC00", "position": "bottom", "karaoke": True}
    )
    assert "[V4+ Styles]" in ass
    assert "&H0000CCFF" in ass
    assert "{\\k40}Salut" in ass


def test_export_formats_wrap_edited_text_at_42_characters():
    long_segment = [{"start": 0, "end": 4, "text": "Subtitrări profesionale și sincronizate pentru proiectele locale."}]
    srt = to_srt(long_segment)
    cue_text = srt.split("\n", 2)[2].strip().splitlines()
    assert all(len(line) <= 42 for line in cue_text)
    assert len(cue_text) == 2


def test_all_export_formats_have_expected_mime_type():
    expected = {"srt", "vtt", "ass", "txt", "json"}
    for name in expected:
        content, content_type = export_subtitles(name, SEGMENTS)
        assert content
        assert "charset=utf-8" in content_type
