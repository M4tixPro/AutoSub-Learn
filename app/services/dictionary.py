"""Dicționar adaptiv SQLite: corecții confirmate, context și aplicare automată."""

from __future__ import annotations

import csv
import difflib
import io
import json
import math
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.config import database_path, load_settings

_WORD_RE = re.compile(r"\w+", re.UNICODE)


def _connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path else database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=20)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_database(db_path: str | Path | None = None) -> None:
    with _connect(db_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS corrections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                wrong TEXT NOT NULL,
                correct TEXT NOT NULL,
                language TEXT NOT NULL DEFAULT 'auto',
                context_before TEXT NOT NULL DEFAULT '',
                context_after TEXT NOT NULL DEFAULT '',
                confidence REAL,
                frequency INTEGER NOT NULL DEFAULT 1,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(wrong COLLATE NOCASE, correct COLLATE NOCASE, language)
            );
            CREATE TABLE IF NOT EXISTS application_events (
                id TEXT PRIMARY KEY,
                correction_id INTEGER NOT NULL REFERENCES corrections(id) ON DELETE CASCADE,
                project_id TEXT NOT NULL DEFAULT '',
                undone INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_corrections_language ON corrections(language, active);
            CREATE INDEX IF NOT EXISTS idx_events_project ON application_events(project_id, undone);
            """
        )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _words(text: str) -> list[str]:
    return [match.group(0) for match in _WORD_RE.finditer(text or "")]


def diff_words(original: str, corrected: str) -> list[dict[str, Any]]:
    """Extrage înlocuirile de cuvinte din text; inserările/ștergerile nu învață."""
    before = _words(original)
    after = _words(corrected)
    matcher = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
    changes: list[dict[str, Any]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != "replace" or i1 == i2 or j1 == j2:
            continue
        old, new = before[i1:i2], after[j1:j2]
        pairs = list(zip(old, new, strict=True)) if len(old) == len(new) else [(" ".join(old), " ".join(new))]
        for wrong, correct in pairs:
            if wrong.casefold() == correct.casefold():
                continue
            changes.append(
                {
                    "wrong": wrong,
                    "correct": correct,
                    "context_before": before[i1 - 1] if i1 > 0 else "",
                    "context_after": before[i2] if i2 < len(before) else "",
                }
            )
    return changes


def record_correction(
    wrong: str,
    correct: str,
    *,
    language: str = "auto",
    context_before: str = "",
    context_after: str = "",
    confidence: float | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    wrong, correct = str(wrong).strip(), str(correct).strip()
    if not wrong or not correct or wrong.casefold() == correct.casefold():
        raise ValueError("Corecția trebuie să conțină două valori diferite.")
    if len(wrong) > 250 or len(correct) > 250:
        raise ValueError("Termenii din dicționar pot avea maximum 250 de caractere.")
    language = str(language or "auto").strip()[:32] or "auto"
    context_before = str(context_before or "").strip()[:100]
    context_after = str(context_after or "").strip()[:100]
    if confidence is not None:
        confidence = float(confidence)
        if not math.isfinite(confidence):
            raise ValueError("Încrederea trebuie să fie un număr finit între 0 și 1.")
        confidence = max(0.0, min(1.0, confidence))
    now = _now()
    with _connect(db_path) as connection:
        connection.execute(
            """INSERT INTO corrections (wrong, correct, language, context_before, context_after, confidence, frequency, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
               ON CONFLICT(wrong, correct, language) DO UPDATE SET
                 frequency = frequency + 1,
                 confidence = CASE WHEN excluded.confidence IS NULL THEN confidence
                   WHEN confidence IS NULL THEN excluded.confidence
                   ELSE (confidence * frequency + excluded.confidence) / (frequency + 1) END,
                 context_before = CASE WHEN context_before = '' THEN excluded.context_before ELSE context_before END,
                 context_after = CASE WHEN context_after = '' THEN excluded.context_after ELSE context_after END,
                 active = 1,
                 updated_at = excluded.updated_at""",
            (wrong, correct, language or "auto", context_before, context_after, confidence, now, now),
        )
        row = connection.execute(
            """SELECT * FROM corrections WHERE wrong = ? COLLATE NOCASE AND correct = ? COLLATE NOCASE
               AND language = ?""",
            (wrong, correct, language or "auto"),
        ).fetchone()
        return dict(row)


def learning_key(wrong: str, correct: str, language: str) -> str:
    """Cheie stabilă pentru a nu număra de două ori aceeași pereche într-un proiect."""
    return "\x1f".join((wrong.casefold(), correct.casefold(), (language or "auto").casefold()))


def learn_from_text(
    original: str,
    corrected: str,
    *,
    language: str = "auto",
    confidence: float | None = None,
    skip_keys: set[str] | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    learned = []
    seen: set[str] = set()
    skipped = skip_keys or set()
    for change in diff_words(original, corrected):
        key = learning_key(change["wrong"], change["correct"], language)
        if key in seen or key in skipped:
            continue
        seen.add(key)
        learned.append(
            record_correction(
                change["wrong"],
                change["correct"],
                language=language,
                context_before=change["context_before"],
                context_after=change["context_after"],
                confidence=confidence,
                db_path=db_path,
            )
        )
    return learned


def _match_case(source: str, replacement: str) -> str:
    if source.isupper():
        return replacement.upper()
    if source.istitle():
        return replacement[:1].upper() + replacement[1:].lower()
    if source[:1].isupper() and source[1:].islower():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def _context_matches(text: str, start: int, end: int, row: dict[str, Any]) -> bool:
    before = str(row.get("context_before", ""))
    after = str(row.get("context_after", ""))
    left = text[:start]
    right = text[end:]
    previous = _WORD_RE.findall(left)
    following = _WORD_RE.findall(right)
    before_mismatch = before and (not previous or previous[-1].casefold() != before.casefold())
    after_mismatch = after and (not following or following[0].casefold() != after.casefold())
    return not (before_mismatch or after_mismatch)


def apply_auto_corrections(
    text: str,
    *,
    language: str = "auto",
    min_confirmations: int | None = None,
    context_matching: bool | None = None,
    project_id: str = "",
    db_path: str | Path | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Înlocuiește doar expresii întregi cu suficiente confirmări.

    Returnează textul nou și adnotări cu ID-uri reversibile pentru UI.
    """
    settings = load_settings()
    threshold = min_confirmations or int(settings.get("min_confirmations", 2))
    use_context = settings.get("context_matching", False) if context_matching is None else context_matching
    with _connect(db_path) as connection:
        rows = connection.execute(
            """SELECT * FROM corrections WHERE active = 1 AND frequency >= ?
               AND (language = ? OR language = 'auto') ORDER BY length(wrong) DESC, frequency DESC""",
            (threshold, language or "auto"),
        ).fetchall()
        rules = [dict(sql_row) for sql_row in rows]
        targets_by_wrong: dict[str, set[str]] = {}
        for rule in rules:
            targets_by_wrong.setdefault(rule["wrong"].casefold(), set()).add(rule["correct"].casefold())
        ambiguous = {wrong for wrong, targets in targets_by_wrong.items() if len(targets) > 1}
        output = text
        applied: list[dict[str, Any]] = []
        for row in rules:
            wrong = row["wrong"]
            if wrong.casefold() in ambiguous and (
                not use_context or not (row["context_before"] or row["context_after"])
            ):
                # Nu alegem arbitrar o corecție pentru omonime fără context.
                continue
            pattern = re.compile(r"(?<!\w)" + re.escape(wrong) + r"(?!\w)", re.IGNORECASE | re.UNICODE)

            def replace(
                match: re.Match[str],
                *,
                rule: dict[str, Any] = row,
                source_text: str = output,
            ) -> str:
                if use_context and not _context_matches(source_text, match.start(), match.end(), rule):
                    return match.group(0)
                replacement = _match_case(match.group(0), rule["correct"])
                event_id = str(uuid4())
                connection.execute(
                    "INSERT INTO application_events (id, correction_id, project_id, created_at) VALUES (?, ?, ?, ?)",
                    (event_id, rule["id"], project_id, _now()),
                )
                applied.append(
                    {
                        "wrong": match.group(0),
                        "correct": replacement,
                        "correction_id": rule["id"],
                        "event_id": event_id,
                    }
                )
                return replacement

            output = pattern.sub(replace, output)
        return output, applied


def undo_application(event_id: str, *, db_path: str | Path | None = None) -> bool:
    with _connect(db_path) as connection:
        cursor = connection.execute("UPDATE application_events SET undone = 1 WHERE id = ? AND undone = 0", (event_id,))
        return cursor.rowcount > 0


def list_corrections(
    *,
    query: str = "",
    language: str | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM corrections WHERE 1 = 1"
    parameters: list[Any] = []
    if query:
        sql += " AND (wrong LIKE ? OR correct LIKE ? OR context_before LIKE ? OR context_after LIKE ?)"
        term = f"%{query}%"
        parameters.extend([term] * 4)
    if language:
        sql += " AND language = ?"
        parameters.append(language)
    sql += " ORDER BY updated_at DESC, id DESC"
    with _connect(db_path) as connection:
        return [dict(row) for row in connection.execute(sql, parameters).fetchall()]


def update_correction(correction_id: int, changes: dict[str, Any], *, db_path: str | Path | None = None) -> bool:
    allowed = {"wrong", "correct", "language", "context_before", "context_after", "active"}
    values = {key: changes[key] for key in allowed if key in changes}
    if not values:
        return False
    with _connect(db_path) as connection:
        existing = connection.execute(
            "SELECT wrong, correct FROM corrections WHERE id = ?", (correction_id,)
        ).fetchone()
        if not existing:
            return False
        wrong = str(values.get("wrong", existing["wrong"])).strip()
        correct = str(values.get("correct", existing["correct"])).strip()
        if not wrong or not correct or wrong.casefold() == correct.casefold():
            raise ValueError("Corecția trebuie să conțină două valori diferite.")
        if len(wrong) > 250 or len(correct) > 250:
            raise ValueError("Termenii din dicționar pot avea maximum 250 de caractere.")
        if "wrong" in values:
            values["wrong"] = wrong
        if "correct" in values:
            values["correct"] = correct
        for key in ("language", "context_before", "context_after"):
            if key in values:
                limit = 32 if key == "language" else 100
                cleaned = str(values[key] or "").strip()[:limit]
                values[key] = (cleaned or "auto") if key == "language" else cleaned
        if "active" in values:
            values["active"] = int(bool(values["active"]))
        values["updated_at"] = _now()
        assignments = ", ".join(f"{column} = ?" for column in values)
        try:
            cursor = connection.execute(
                f"UPDATE corrections SET {assignments} WHERE id = ?",
                [*values.values(), correction_id],
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("O regulă cu această pereche există deja în dicționar.") from exc
        return cursor.rowcount > 0


def delete_correction(correction_id: int, *, db_path: str | Path | None = None) -> bool:
    with _connect(db_path) as connection:
        cursor = connection.execute("DELETE FROM corrections WHERE id = ?", (correction_id,))
        return cursor.rowcount > 0


def prompt_terms(*, language: str = "auto", limit: int = 100, db_path: str | Path | None = None) -> list[str]:
    with _connect(db_path) as connection:
        rows = connection.execute(
            """SELECT correct FROM corrections WHERE active = 1 AND (language = ? OR language = 'auto')
               GROUP BY correct COLLATE NOCASE ORDER BY MAX(frequency) DESC, correct LIMIT ?""",
            (language or "auto", limit),
        ).fetchall()
    return [str(row["correct"]) for row in rows]


def dictionary_stats(db_path: str | Path | None = None) -> dict[str, Any]:
    with _connect(db_path) as connection:
        totals = connection.execute(
            "SELECT COUNT(*) AS total, SUM(CASE WHEN active = 1 THEN 1 ELSE 0 END) AS active FROM corrections"
        ).fetchone()
        counts = connection.execute(
            """SELECT COUNT(*) AS applied, SUM(CASE WHEN undone = 1 THEN 1 ELSE 0 END) AS undone
               FROM application_events"""
        ).fetchone()
        confirmations = connection.execute("SELECT COALESCE(SUM(frequency), 0) AS value FROM corrections").fetchone()
    applied = int(counts["applied"] or 0)
    undone = int(counts["undone"] or 0)
    completed = applied - undone
    denominator = max(1, applied)
    return {
        "total_entries": int(totals["total"] or 0),
        "active_entries": int(totals["active"] or 0),
        "confirmations": int(confirmations["value"] or 0),
        "auto_applied": applied,
        "auto_applied_active": completed,
        "undone": undone,
        "improvement_rate": round(completed / denominator, 4),
    }


def export_dictionary(format_name: str = "json", *, db_path: str | Path | None = None) -> tuple[str, str]:
    rows = list_corrections(db_path=db_path)
    if format_name.lower() == "csv":
        output = io.StringIO(newline="")
        fields = [
            "wrong",
            "correct",
            "language",
            "context_before",
            "context_after",
            "confidence",
            "frequency",
            "active",
            "created_at",
        ]
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows({key: row.get(key) for key in fields} for row in rows)
        return output.getvalue(), "text/csv; charset=utf-8"
    return json.dumps(rows, ensure_ascii=False, indent=2), "application/json; charset=utf-8"


def import_dictionary(content: str, format_name: str, *, db_path: str | Path | None = None) -> int:
    if format_name.lower() == "csv":
        rows = list(csv.DictReader(io.StringIO(content)))
    else:
        value = json.loads(content)
        rows = value if isinstance(value, list) else value.get("corrections", [])
    count = 0
    for row in rows:
        if not isinstance(row, dict) or not row.get("wrong") or not row.get("correct"):
            continue
        record_correction(
            str(row["wrong"]),
            str(row["correct"]),
            language=str(row.get("language") or "auto"),
            context_before=str(row.get("context_before") or ""),
            context_after=str(row.get("context_after") or ""),
            confidence=float(row["confidence"]) if row.get("confidence") not in (None, "") else None,
            db_path=db_path,
        )
        count += 1
    return count
