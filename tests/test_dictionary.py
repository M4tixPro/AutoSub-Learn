from app.services.dictionary import (
    apply_auto_corrections,
    dictionary_stats,
    diff_words,
    init_database,
    learn_from_text,
    record_correction,
)


def test_word_diff_records_replacement_and_context():
    changes = diff_words("Am vizitat Bucuresti astăzi", "Am vizitat București astăzi")
    assert len(changes) == 1
    assert changes[0] == {
        "wrong": "Bucuresti",
        "correct": "București",
        "context_before": "vizitat",
        "context_after": "astăzi",
    }


def test_insertions_and_deletions_do_not_become_word_corrections():
    assert diff_words("Bună lume", "Bună lume frumoasă") == []
    assert diff_words("Bună lume frumoasă", "Bună lume") == []


def test_auto_rule_requires_configured_confirmations_and_preserves_case(tmp_path):
    db = tmp_path / "dictionary.sqlite3"
    init_database(db)
    first = learn_from_text("Vizitez Bucuresti.", "Vizitez București.", language="ro", db_path=db)
    assert first[0]["frequency"] == 1
    unchanged, annotations = apply_auto_corrections("Bucuresti", language="ro", min_confirmations=2, db_path=db)
    assert unchanged == "Bucuresti"
    assert annotations == []

    learn_from_text("Ajung în Bucuresti.", "Ajung în București.", language="ro", db_path=db)
    corrected, annotations = apply_auto_corrections(
        "BUCURESTI, Bucuresti! Bucurestia",
        language="ro",
        min_confirmations=2,
        db_path=db,
    )
    assert corrected == "BUCUREȘTI, București! Bucurestia"
    assert len(annotations) == 2
    assert all(item["event_id"] for item in annotations)
    assert dictionary_stats(db)["auto_applied"] == 2


def test_whole_word_and_inactive_rules(tmp_path):
    db = tmp_path / "dictionary.sqlite3"
    init_database(db)
    entry = record_correction("cat", "cut", language="en", db_path=db)
    corrected, _ = apply_auto_corrections("cat category", language="en", min_confirmations=1, db_path=db)
    assert corrected == "cut category"

    from app.services.dictionary import update_correction

    assert update_correction(entry["id"], {"active": False}, db_path=db)
    unchanged, _ = apply_auto_corrections("cat", language="en", min_confirmations=1, db_path=db)
    assert unchanged == "cat"


def test_homonyms_are_not_guessed_without_context(tmp_path):
    db = tmp_path / "dictionary.sqlite3"
    init_database(db)
    record_correction("bank", "shore", language="en", context_before="river", db_path=db)
    record_correction("bank", "financial institution", language="en", context_before="my", db_path=db)

    source = "river bank and my bank."
    unchanged, _ = apply_auto_corrections(
        source, language="en", min_confirmations=1, context_matching=False, db_path=db
    )
    assert unchanged == source
    corrected, _ = apply_auto_corrections(source, language="en", min_confirmations=1, context_matching=True, db_path=db)
    assert corrected == "river shore and my financial institution."
