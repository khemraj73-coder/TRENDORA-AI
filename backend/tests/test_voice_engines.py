import sys
import types

import pytest

from app.voice import (
    VoiceError,
    resolve_engine,
    synthesize_chatterbox,
    synthesize_kokoro,
    synthesize_with_engine,
)


class _FakeTensor:
    def __init__(self, values):
        self._values = values

    def tolist(self):
        return self._values


def test_resolve_engine_prefers_premium_engines() -> None:
    available = lambda engine: engine in {"kokoro", "chatterbox"}
    assert resolve_engine("auto", "en", has_reference=False, is_available=available) == "kokoro"
    assert resolve_engine("auto", "hi", has_reference=True, is_available=available) == "chatterbox"
    assert resolve_engine("auto", "ne", has_reference=False, is_available=available) == "piper"
    assert resolve_engine("piper", "en", has_reference=False, is_available=available) == "piper"
    only_chatterbox = lambda engine: engine == "chatterbox"
    assert resolve_engine("auto", "hi", has_reference=False, is_available=only_chatterbox) == "chatterbox"


def test_kokoro_synthesis_with_fake_pipeline(tmp_path, monkeypatch) -> None:
    class FakePipeline:
        def __init__(self, lang_code):
            self.lang_code = lang_code

        def __call__(self, text, voice=None, speed=1.0):
            assert self.lang_code == "h"
            assert voice == "hf_alpha"
            yield ("text", "phonemes", _FakeTensor([0.0, 0.5, -0.5, 1.0]))

    fake_module = types.ModuleType("kokoro")
    fake_module.KPipeline = FakePipeline
    monkeypatch.setitem(sys.modules, "kokoro", fake_module)

    output = tmp_path / "kokoro.wav"
    metadata = synthesize_kokoro(
        text="नमस्ते दुनिया",
        language="hi",
        voice="",
        speed=1.0,
        output_path=output,
    )
    assert metadata["engine"] == "kokoro"
    assert metadata["voice"] == "hf_alpha"
    assert output.is_file()
    assert output.stat().st_size > 44


def test_kokoro_rejects_nepali(tmp_path) -> None:
    with pytest.raises(VoiceError) as exc_info:
        synthesize_kokoro(
            text="नमस्ते",
            language="ne",
            voice="",
            speed=1.0,
            output_path=tmp_path / "ne.wav",
        )
    assert exc_info.value.code == "engine_language_unsupported"


def test_chatterbox_synthesis_with_fake_model(tmp_path, monkeypatch) -> None:
    class FakeModel:
        sr = 24000

        @classmethod
        def from_pretrained(cls, device=None, t3_model=None):
            assert device == "cpu"
            assert t3_model == "v3"
            return cls()

        def generate(self, text, language_id=None, exaggeration=None, audio_prompt_path=None):
            assert language_id == "hi"
            assert audio_prompt_path is None
            return _FakeTensor([[0.25, -0.25, 0.0]])

    fake_mtl = types.ModuleType("chatterbox.mtl_tts")
    fake_mtl.ChatterboxMultilingualTTS = FakeModel
    fake_pkg = types.ModuleType("chatterbox")
    monkeypatch.setitem(sys.modules, "chatterbox", fake_pkg)
    monkeypatch.setitem(sys.modules, "chatterbox.mtl_tts", fake_mtl)

    output = tmp_path / "chatterbox.wav"
    metadata = synthesize_chatterbox(
        text="नमस्ते",
        language="hi",
        exaggeration=0.5,
        reference_path=None,
        device="cpu",
        output_path=output,
    )
    assert metadata["engine"] == "chatterbox"
    assert output.is_file()


def test_chatterbox_rejects_nepali(tmp_path) -> None:
    with pytest.raises(VoiceError) as exc_info:
        synthesize_chatterbox(
            text="नमस्ते",
            language="ne",
            exaggeration=0.5,
            reference_path=None,
            device="cpu",
            output_path=tmp_path / "ne.wav",
        )
    assert exc_info.value.code == "engine_language_unsupported"


def test_dispatch_rejects_unknown_engine(tmp_path) -> None:
    with pytest.raises(VoiceError) as exc_info:
        synthesize_with_engine(
            engine="elevenlabs",
            text="hello",
            language="en",
            output_path=tmp_path / "x.wav",
        )
    assert exc_info.value.code == "unsupported_voice_engine"
