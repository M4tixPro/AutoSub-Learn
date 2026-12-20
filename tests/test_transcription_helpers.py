import pytest

from app.services.transcription import prepare_audio


def test_audio_file_passes_through_without_external_ffmpeg(tmp_path, monkeypatch):
    audio = tmp_path / "short.wav"
    audio.write_bytes(b"RIFF")
    monkeypatch.setattr("app.services.transcription.shutil.which", lambda _: None)
    result, temporary = prepare_audio(audio, tmp_path)
    assert result == audio
    assert temporary is False


def test_video_without_ffmpeg_has_actionable_message(tmp_path, monkeypatch):
    video = tmp_path / "sample.mp4"
    video.write_bytes(b"not a real video")
    monkeypatch.setattr("app.services.transcription.shutil.which", lambda _: None)
    with pytest.raises(RuntimeError, match=r"ffmpeg.*PATH"):
        prepare_audio(video, tmp_path)
