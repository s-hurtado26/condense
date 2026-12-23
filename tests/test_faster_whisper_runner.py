"""Unit tests for the optional faster-whisper (CTranslate2) + Silero VAD backend."""
from __future__ import annotations

import builtins
import json
import os
import subprocess
import sys
import types
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))

from condense.asr import _runner_body as rb  # noqa: E402
from condense.asr.worker import WhisperWorker  # noqa: E402

FW_BACKEND = "faster-whisper (GPU / CPU — fast, VAD)"


def _make_fake_faster_whisper(calls: list, *, fail_cuda: bool = False):
    mod = types.ModuleType("faster_whisper")

    class FakeWord:
        def __init__(self, word, start, end, probability):
            self.word = word
            self.start = start
            self.end = end
            self.probability = probability

    class FakeSegment:
        def __init__(self, seg_id, start, end, text, words, avg_logprob=-0.12):
            self.id = seg_id
            self.start = start
            self.end = end
            self.text = text
            self.words = words
            self.avg_logprob = avg_logprob

    class FakeInfo:
        def __init__(self, language="en"):
            self.language = language
            self.language_probability = 0.99

    class FakeWhisperModel:
        def __init__(self, model_size_or_path, device="auto", compute_type="default", **kw):
            calls.append(("init", model_size_or_path, device, compute_type, kw))
            if fail_cuda and device == "cuda":
                raise RuntimeError("CUDA runtime unavailable")
            self.model_size_or_path = model_size_or_path
            self.device = device
            self.compute_type = compute_type

        def transcribe(self, audio, **kw):
            calls.append(("transcribe", audio, dict(kw)))
            segs = [
                FakeSegment(
                    0,
                    0.0,
                    1.6,
                    " Hello Robin",
                    [
                        FakeWord(" Hello", 0.0, 0.7, 0.96),
                        FakeWord(" Robin", 0.7, 1.6, 0.91),
                    ],
                ),
                FakeSegment(
                    1,
                    2.0,
                    3.2,
                    " Ready now",
                    [
                        FakeWord(" Ready", 2.0, 2.6, 0.88),
                        FakeWord(" now", 2.6, 3.2, 0.93),
                    ],
                ),
            ]
            # Return a generator (like real faster-whisper) to verify materialisation
            return (s for s in segs), FakeInfo(language=kw.get("language") or "en")

    mod.WhisperModel = FakeWhisperModel
    return mod


def test_faster_whisper_backend_offered_on_all_platforms():
    for plat in ("mac", "linux", "windows"):
        env = dict(os.environ, CONDENSE_PLATFORM=plat, PYTHONPATH=str(ROOT / "src"))
        out = subprocess.check_output(
            [sys.executable, "-c", "import json; from condense.platform import WHISPER_BACKENDS; print(json.dumps(WHISPER_BACKENDS))"],
            env=env,
            text=True,
        )
        backends = json.loads(out)
        assert FW_BACKEND in backends, (plat, backends)


def test_faster_whisper_schema_vad_prompt_and_translate(monkeypatch):
    calls = []
    fake_fw = _make_fake_faster_whisper(calls)
    fake_ct2 = types.ModuleType("ctranslate2")
    fake_ct2.get_cuda_device_count = lambda: 1

    monkeypatch.setitem(sys.modules, "faster_whisper", fake_fw)
    monkeypatch.setitem(sys.modules, "ctranslate2", fake_ct2)

    fn, label = rb._select_backend(FW_BACKEND, "large-v3-turbo")
    assert "faster-whisper" in label
    assert "CUDA" in label and "float16" in label and "Silero VAD" in label
    assert calls[0] == ("init", "large-v3-turbo", "cuda", "float16", {})

    res = fn("clip.wav", word_timestamps=True, language="de", task="translate", initial_prompt="Robin, Sam")
    assert calls[1][0] == "transcribe"
    assert calls[1][1] == "clip.wav"
    assert calls[1][2] == {
        "word_timestamps": True,
        "vad_filter": True,
        "language": "de",
        "task": "translate",
        "initial_prompt": "Robin, Sam",
    }

    assert res["text"] == " Hello Robin Ready now"
    assert res["language"] == "de"
    assert len(res["segments"]) == 2
    s0 = res["segments"][0]
    assert s0["id"] == 0 and s0["start"] == 0.0 and s0["end"] == 1.6 and s0["text"] == " Hello Robin"
    assert s0["words"] == [
        {"word": " Hello", "start": 0.0, "end": 0.7, "probability": 0.96},
        {"word": " Robin", "start": 0.7, "end": 1.6, "probability": 0.91},
    ]


def test_faster_whisper_avoids_cuda_on_rocm_and_falls_back_on_cuda_error(monkeypatch):
    calls = []
    fake_fw = _make_fake_faster_whisper(calls)
    fake_ct2 = types.ModuleType("ctranslate2")
    fake_ct2.get_cuda_device_count = lambda: 0

    fake_torch = types.ModuleType("torch")
    fake_torch.cuda = types.SimpleNamespace(is_available=lambda: True)
    fake_torch.version = types.SimpleNamespace(hip="6.4.0", cuda=None)

    monkeypatch.setitem(sys.modules, "faster_whisper", fake_fw)
    monkeypatch.setitem(sys.modules, "ctranslate2", fake_ct2)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)

    _fn, label = rb._select_backend(FW_BACKEND, "small")
    assert "CPU" in label and "int8" in label
    assert calls[-1][2:4] == ("cpu", "int8")

    # If CUDA is reported by ctranslate2 but model init fails, fall back cleanly to CPU int8
    calls2 = []
    fake_fw_fail = _make_fake_faster_whisper(calls2, fail_cuda=True)
    fake_ct2.get_cuda_device_count = lambda: 1
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_fw_fail)

    _fn2, label2 = rb._select_backend(FW_BACKEND, "small")
    assert "CPU" in label2 and "int8" in label2
    assert calls2[0][2:4] == ("cuda", "float16")
    assert calls2[1][2:4] == ("cpu", "int8")


def test_faster_whisper_missing_falls_back_to_openai_whisper(monkeypatch, capsys):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "faster_whisper":
            raise ImportError("No module named 'faster_whisper'")
        return real_import(name, *args, **kwargs)

    whisper_calls = []
    fake_whisper = types.ModuleType("whisper")

    class FakeOpenAIModel:
        def transcribe(self, audio, **kw):
            whisper_calls.append(("transcribe", audio, kw))
            return {"text": " fallback", "segments": [], "language": "en"}

    def load_model(name, device="cpu"):
        whisper_calls.append(("load", name, device))
        return FakeOpenAIModel()

    fake_whisper.load_model = load_model
    monkeypatch.delitem(sys.modules, "faster_whisper", raising=False)
    monkeypatch.setitem(sys.modules, "whisper", fake_whisper)
    monkeypatch.setattr(builtins, "__import__", fake_import)

    fn, label = rb._select_backend(FW_BACKEND, "tiny")
    out = capsys.readouterr().out
    assert "faster-whisper is not installed" in out
    assert label == "openai-whisper on CPU"
    res = fn("sample.wav", word_timestamps=True)
    assert res["text"] == " fallback"
    assert whisper_calls[0] == ("load", "tiny", "cpu")


def test_faster_whisper_main_records_runtime_and_vad(tmp_path, monkeypatch):
    calls = []
    fake_fw = _make_fake_faster_whisper(calls)
    fake_ct2 = types.ModuleType("ctranslate2")
    fake_ct2.get_cuda_device_count = lambda: 0

    monkeypatch.setitem(sys.modules, "faster_whisper", fake_fw)
    monkeypatch.setitem(sys.modules, "ctranslate2", fake_ct2)
    monkeypatch.setenv("PIPELINE_PROMPT", "Clay, Workshop")
    monkeypatch.setenv("PIPELINE_TASK", "translate")
    monkeypatch.setenv("PIPELINE_MODE", "full")
    monkeypatch.setenv("PIPELINE_CHUNKING", "off")

    out_json = tmp_path / "out.json"
    rb.main(["audio.wav", "audio16k.wav", "small", "auto", str(out_json), "Disabled", "0", FW_BACKEND])

    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["backend_label"].startswith("faster-whisper on CPU")
    assert "faster-whisper" in data["runtime"]["packages"]
    assert "ctranslate2" in data["runtime"]["packages"]
    assert data["runtime"]["transcribe_options"]["vad_filter"] is True
    assert data["runtime"]["transcribe_options"]["task"] == "translate"
    assert data["runtime"]["transcribe_options"]["initial_prompt"] == "Clay, Workshop"
    assert "hallucination_silence_threshold" not in data["runtime"]["transcribe_options"]
    assert len(data["segments"]) == 2


def test_persistent_worker_caches_faster_whisper_model(tmp_path, monkeypatch):
    fake_pkg = tmp_path / "fake_pkgs"
    fake_pkg.mkdir()
    (fake_pkg / "ctranslate2.py").write_text("def get_cuda_device_count():\n    return 0\n", encoding="utf-8")
    (fake_pkg / "faster_whisper.py").write_text(
        "LOADS = 0\n"
        "class _W:\n"
        "    def __init__(self, w, s, e, p): self.word, self.start, self.end, self.probability = w, s, e, p\n"
        "class _S:\n"
        "    def __init__(self): self.id, self.start, self.end, self.text, self.words = 0, 0.0, 1.0, ' Hi', [_W(' Hi', 0.0, 1.0, 0.9)]\n"
        "class _I:\n"
        "    language = 'en'\n"
        "class WhisperModel:\n"
        "    def __init__(self, name, device='cpu', compute_type='int8', **kw):\n"
        "        global LOADS\n"
        "        LOADS += 1\n"
        "        print(f'FW_LOAD_COUNT={LOADS}', flush=True)\n"
        "    def transcribe(self, audio, **kw):\n"
        "        return iter([_S()]), _I()\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PYTHONPATH", str(fake_pkg) + os.pathsep + os.environ.get("PYTHONPATH", ""))

    worker = WhisperWorker(sys.executable, idle_s=30.0)
    try:
        lines_1, lines_2 = [], []
        out1 = tmp_path / "r1.json"
        out2 = tmp_path / "r2.json"
        rc1 = worker.run(["a.wav", "a16.wav", "small", "en", str(out1), "Disabled", "0", FW_BACKEND], {}, lines_1.append)
        rc2 = worker.run(["b.wav", "b16.wav", "small", "en", str(out2), "Disabled", "0", FW_BACKEND], {}, lines_2.append)
        assert rc1 == 0 and rc2 == 0
        assert any("FW_LOAD_COUNT=1" in ln for ln in lines_1)
        assert not any("FW_LOAD_COUNT=" in ln for ln in lines_2)
        assert json.loads(out1.read_text(encoding="utf-8"))["segments"][0]["text"] == " Hi"
        assert json.loads(out2.read_text(encoding="utf-8"))["segments"][0]["text"] == " Hi"
    finally:
        worker.stop(now=True)
