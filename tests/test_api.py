import io
import time
import wave


def synthetic_wav() -> bytes:
    """WAV mono de 0,15 secunde, suficient pentru testul de upload/media."""
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b"\x00\x00" * 2400)
    return output.getvalue()


def test_upload_synthetic_audio_job_media_and_exports(client, monkeypatch):
    def fake_transcribe(source, **kwargs):
        return {
            "segments": [
                {
                    "id": "seg-1",
                    "start": 0,
                    "end": 1,
                    "text": "Test audio sintetic.",
                    "confidence": 0.9,
                    "words": [],
                    "auto_corrections": [],
                }
            ],
            "text": "Test audio sintetic.",
            "language": "ro",
            "duration": 1,
            "model": "tiny",
            "initial_prompt_terms": [],
        }

    monkeypatch.setattr("app.services.jobs.transcribe_file", fake_transcribe)
    response = client.post(
        "/api/projects",
        files={"file": ("sample.wav", synthetic_wav(), "audio/wav")},
        data={"name": "Test sintetic", "model": "tiny", "language": "ro", "vad": "true", "word_timestamps": "true"},
    )
    assert response.status_code == 202
    payload = response.json()
    project_id = payload["project"]["id"]
    job_id = payload["job"]["job_id"]

    deadline = time.time() + 5
    job = None
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in {"complete", "error"}:
            break
        time.sleep(0.03)
    assert job and job["status"] == "complete"
    events = client.get(f"/api/jobs/{job_id}/events")
    assert events.status_code == 200 and '"status": "complete"' in events.text
    project = client.get(f"/api/projects/{project_id}").json()
    assert project["segments"][0]["text"] == "Test audio sintetic."
    media = client.get(project["media_url"])
    assert media.status_code == 200
    assert media.content[:4] == b"RIFF"
    assert "Test audio sintetic." in client.get(f"/api/projects/{project_id}/export/srt").text
    assert client.get(f"/api/projects/{project_id}/export/vtt").text.startswith("WEBVTT")

    project["segments"][0]["text"] = "Test audio sintetică."
    saved = client.put(f"/api/projects/{project_id}", json={"segments": project["segments"]})
    assert saved.status_code == 200
    first_save = client.post(f"/api/projects/{project_id}/corrections", json={}).json()
    second_save = client.post(f"/api/projects/{project_id}/corrections", json={}).json()
    assert len(first_save["learned"]) == 1
    assert second_save["learned"] == []
    assert second_save["stats"]["confirmations"] == 1


def test_settings_never_return_api_keys(client):
    saved = client.put("/api/settings", json={"providers": {"gemini": {"api_key": "secret-test-value"}}})
    assert saved.status_code == 200
    body = client.get("/api/settings").json()
    assert body["providers"]["gemini"]["configured"] is True
    assert "api_key" not in str(body)
    assert "secret-test-value" not in str(body)
