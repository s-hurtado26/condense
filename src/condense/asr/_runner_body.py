"""Standalone Whisper + speaker diarization runner executed in the Whisper Python environment.

Imported normally inside Condense (for syntax checks, linting, and unit tests) and assembled together with
`chunking.py` into `runner.WHISPER_RUNNER` when launched inside an external Whisper virtual environment.
"""
import json
import math
import os
import sys
import wave

os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")  # must be set before torch is imported

import numpy as np

#@CHUNKING_IMPORT_START@
from condense.asr.chunking import plan_chunks, read_wav_slice, shift_result, wav_loudness
#@CHUNKING_IMPORT_END@

# openai-whisper model names -> MLX-converted weights on Hugging Face (downloaded on first use)
MLX_REPOS = {
    "tiny": "mlx-community/whisper-tiny-mlx",
    "base": "mlx-community/whisper-base-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
    "large-v3": "mlx-community/whisper-large-v3-mlx",
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
}


def gpu_api_label(torch_mod) -> str:
    return "ROCm" if getattr(torch_mod.version, "hip", None) else "CUDA"


def pick_torch_device() -> str:
    import torch
    if torch.cuda.is_available():  # NVIDIA CUDA or AMD ROCm
        return "cuda"
    mps = getattr(torch.backends, "mps", None)
    return "mps" if (mps is not None and mps.is_available()) else "cpu"


def device_label(dev: str) -> str:
    if dev == "mps":
        return "Metal/MPS"
    if dev == "cuda":
        import torch
        return gpu_api_label(torch)
    return "CPU"


def _pkg_version(dist: str):
    try:
        from importlib.metadata import version
        return version(dist)
    except Exception:
        return None


def run_spectral_diarization(wav_file: str, segs: list, k_hint: int, dev: str) -> str:
    import torch
    import torch.nn.functional as F

    label = device_label(dev)
    if not segs or not os.path.exists(wav_file):
        return "Disabled"
    with wave.open(wav_file, "rb") as wf:
        sr = wf.getframerate()
        n_frames = wf.getnframes()
        n_channels = wf.getnchannels()
        raw_bytes = wf.readframes(n_frames)
    audio_np = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    if n_channels > 1:
        audio_np = audio_np.reshape(-1, n_channels).mean(axis=1)

    n_fft, hop, n_mels = 1024, 256, 40
    win = torch.hann_window(n_fft, device=dev)
    f_min, f_max = 60.0, 7600.0
    m_min = 2595.0 * math.log10(1.0 + f_min / 700.0)
    m_max = 2595.0 * math.log10(1.0 + f_max / 700.0)
    # Filterbank / DCT are built element-by-element: do that on CPU, then move once to the GPU.
    m_pts = torch.linspace(m_min, m_max, n_mels + 2)
    hz_pts = 700.0 * (10.0 ** (m_pts / 2595.0) - 1.0)
    bins = torch.floor((n_fft + 1) * hz_pts / sr).long()
    fb = torch.zeros((n_mels, n_fft // 2 + 1))
    for m in range(1, n_mels + 1):
        lo, center, hi = int(bins[m - 1]), int(bins[m]), int(bins[m + 1])
        for k in range(lo, center):
            if center > lo:
                fb[m - 1, k] = (k - lo) / (center - lo)
        for k in range(center, hi):
            if hi > center:
                fb[m - 1, k] = (hi - k) / (hi - center)
    fb = fb.to(dev)

    n_mfcc = 20
    dct_m = torch.zeros((n_mfcc, n_mels))
    for k in range(n_mfcc):
        for n in range(n_mels):
            dct_m[k, n] = math.cos(math.pi * k * (2 * n + 1) / (2 * n_mels))
    dct_m = dct_m.to(dev)

    freqs = torch.linspace(0, sr / 2.0, n_fft // 2 + 1, device=dev)
    low_band = (freqs >= 85.0) & (freqs <= 260.0)
    mid_band = (freqs > 260.0) & (freqs <= 1200.0)
    high_band = (freqs > 1200.0) & (freqs <= 4500.0)

    embeds = []
    valid_indices = []
    for idx, seg in enumerate(segs):
        s_i = max(0, int(float(seg.get("start", 0.0)) * sr))
        e_i = min(len(audio_np), int(float(seg.get("end", 0.0)) * sr))
        if e_i - s_i < int(0.15 * sr):
            s_i = max(0, s_i - int(0.15 * sr))
            e_i = min(len(audio_np), e_i + int(0.15 * sr))
        chunk = audio_np[s_i:e_i]
        if len(chunk) < n_fft:
            chunk = np.pad(chunk, (0, n_fft - len(chunk)))
        wav_t = torch.from_numpy(chunk).to(dev)
        stft = torch.stft(wav_t, n_fft=n_fft, hop_length=hop, window=win, return_complex=True)
        mag = torch.abs(stft) + 1e-7
        power = mag ** 2
        frame_energy = power.mean(dim=0)
        thresh = torch.quantile(frame_energy, 0.30) if frame_energy.numel() > 4 else 0.0
        voiced = power[:, frame_energy >= thresh]
        if voiced.shape[1] == 0:
            voiced = power

        mel_spec = torch.matmul(fb, voiced)
        log_mel = torch.log(mel_spec + 1e-7)
        mfcc = torch.matmul(dct_m, log_mel)
        mfcc_mean = mfcc.mean(dim=1)
        mfcc_std = mfcc.std(dim=1) if mfcc.shape[1] > 1 else torch.zeros_like(mfcc_mean)

        e_low = voiced[low_band, :].mean().unsqueeze(0)
        e_mid = voiced[mid_band, :].mean().unsqueeze(0)
        e_high = voiced[high_band, :].mean().unsqueeze(0)
        ratios = torch.log(torch.cat([e_low / (e_mid + 1e-7), e_mid / (e_high + 1e-7), e_low / (e_high + 1e-7)]) + 1e-7)

        embeds.append(torch.cat([mfcc_mean, mfcc_std, ratios], dim=0))
        valid_indices.append(idx)

    if len(embeds) < 2:
        for s in segs:
            s["speaker"] = "SPEAKER_01"
        return f"{label} Spectral (1 Speaker)"

    # Clustering is many tiny ops + .item() syncs; with unified memory the CPU is faster for this part.
    x = torch.stack(embeds, dim=0).to("cpu")
    x_mean = x.mean(dim=0, keepdim=True)
    x_std = x.std(dim=0, keepdim=True) + 1e-6
    x_norm = F.normalize((x - x_mean) / x_std, p=2, dim=1)

    n_items = x_norm.shape[0]
    if k_hint <= 0:
        best_k, best_score = 2, -1.0
        max_k = min(6, n_items - 1)
        if max_k < 2:
            best_k = 1
        else:
            dist_mat = 1.0 - torch.matmul(x_norm, x_norm.T)
            for cand_k in range(2, max_k + 1):
                centers = [0]
                for _ in range(cand_k - 1):
                    d_to_c = dist_mat[:, centers].min(dim=1).values
                    centers.append(int(torch.argmax(d_to_c).item()))
                centroids = x_norm[centers].clone()
                for _ in range(25):
                    labels = torch.argmin(1.0 - torch.matmul(x_norm, centroids.T), dim=1)
                    for c_i in range(cand_k):
                        mask = (labels == c_i)
                        if mask.any():
                            centroids[c_i] = F.normalize(x_norm[mask].mean(dim=0), p=2, dim=0)
                sil_vals = []
                for i in range(n_items):
                    my_c = int(labels[i].item())
                    same_mask = (labels == my_c)
                    same_mask[i] = False
                    a_i = dist_mat[i, same_mask].mean().item() if same_mask.any() else 0.0
                    b_i = 1e9
                    for other_c in range(cand_k):
                        if other_c == my_c:
                            continue
                        other_mask = (labels == other_c)
                        if other_mask.any():
                            b_i = min(b_i, dist_mat[i, other_mask].mean().item())
                    if b_i < 1e8 and max(a_i, b_i) > 0:
                        sil_vals.append((b_i - a_i) / max(a_i, b_i))
                avg_sil = sum(sil_vals) / len(sil_vals) if sil_vals else -1.0
                if avg_sil > best_score:
                    best_score = avg_sil
                    best_k = cand_k
            if best_score < 0.09:
                best_k = 1
        k_final = best_k
    else:
        k_final = min(k_hint, n_items)

    if k_final <= 1:
        for s in segs:
            s["speaker"] = "SPEAKER_01"
        return f"{label} Spectral (1 Speaker)"

    dist_mat = 1.0 - torch.matmul(x_norm, x_norm.T)
    centers = [0]
    for _ in range(k_final - 1):
        d_to_c = dist_mat[:, centers].min(dim=1).values
        centers.append(int(torch.argmax(d_to_c).item()))
    centroids = x_norm[centers].clone()
    for _ in range(30):
        labels = torch.argmin(1.0 - torch.matmul(x_norm, centroids.T), dim=1)
        for c_i in range(k_final):
            mask = (labels == c_i)
            if mask.any():
                centroids[c_i] = F.normalize(x_norm[mask].mean(dim=0), p=2, dim=0)

    raw_lbls = [int(labels[i].item()) for i in range(n_items)]
    for i in range(1, n_items - 1):
        dur = float(segs[valid_indices[i]].get("end", 0)) - float(segs[valid_indices[i]].get("start", 0))
        if dur < 1.0 and raw_lbls[i - 1] == raw_lbls[i + 1] and raw_lbls[i] != raw_lbls[i - 1]:
            raw_lbls[i] = raw_lbls[i - 1]

    remap = {}
    next_id = 1
    for i, seg_idx in enumerate(valid_indices):
        c_id = raw_lbls[i]
        if c_id not in remap:
            remap[c_id] = f"SPEAKER_{next_id:02d}"
            next_id += 1
        segs[seg_idx]["speaker"] = remap[c_id]

    return f"{label} Spectral Clustering ({len(remap)} Speakers)"


def _run_pyannote(wav_16k_path: str, segments: list, num_speakers: int, hf_token: str, device: str) -> str:
    import torch
    from pyannote.audio import Pipeline as PyannotePipeline

    repo_id = "pyannote/speaker-diarization-3.1"
    if hf_token:
        try:
            pipeline = PyannotePipeline.from_pretrained(repo_id, token=hf_token)  # pyannote >= 4
        except TypeError:
            pipeline = PyannotePipeline.from_pretrained(repo_id, use_auth_token=hf_token)  # pyannote 3.x
    else:
        pipeline = PyannotePipeline.from_pretrained(repo_id)
    if pipeline is None:
        raise RuntimeError("could not load pyannote pipeline (check HF token / model licence)")
    try:
        pipeline.to(torch.device(device))
    except Exception:
        device = "cpu"
        pipeline.to(torch.device("cpu"))
    p_kwargs = {"num_speakers": num_speakers} if num_speakers > 0 else {}
    diar = pipeline(wav_16k_path, **p_kwargs)
    turns = [(turn.start, turn.end, spk) for turn, _, spk in diar.itertracks(yield_label=True)]
    remap = {}
    next_id = 1
    for seg in segments:
        s0, s1 = float(seg.get("start", 0.0)), float(seg.get("end", 0.0))
        best_spk, best_ov = "SPEAKER_01", 0.0
        for t0, t1, spk in turns:
            ov = max(0.0, min(s1, t1) - max(s0, t0))
            if ov > best_ov:
                best_ov, best_spk = ov, spk
        if best_spk not in remap:
            remap[best_spk] = f"SPEAKER_{next_id:02d}"
            next_id += 1
        seg["speaker"] = remap[best_spk]
    return f"pyannote.audio 3.1 {device_label(device)} ({len(remap)} Speakers)"


def _pick_faster_whisper_device():
    """Return `(device, compute_type, label)` for CTranslate2 / faster-whisper.

    CTranslate2 supports NVIDIA CUDA (not AMD ROCm HIP) and CPU int8 everywhere.
    """
    cuda_ok = False
    try:
        import ctranslate2
        get_count = getattr(ctranslate2, "get_cuda_device_count", None)
        if callable(get_count):
            cuda_ok = int(get_count()) > 0
    except Exception:
        cuda_ok = False
    if not cuda_ok:
        try:
            import torch
            if torch.cuda.is_available() and not getattr(torch.version, "hip", None):
                cuda_ok = True
        except Exception:
            cuda_ok = False
    if cuda_ok:
        return "cuda", "float16", "CUDA GPU"
    return "cpu", "int8", "CPU"


def _run_faster_whisper_transcribe(model, audio, **kw):
    """Adapt `faster_whisper.WhisperModel.transcribe` to Condense's standard Whisper result dict."""
    if "hallucination_silence_threshold" in kw:
        raise TypeError("faster-whisper uses Silero VAD instead of hallucination_silence_threshold")
    fw_kw = {
        "word_timestamps": bool(kw.get("word_timestamps", True)),
        "vad_filter": bool(kw.get("vad_filter", True)),
    }
    for key in ("language", "task", "initial_prompt"):
        if kw.get(key) is not None:
            fw_kw[key] = kw[key]
    segments_iter, info = model.transcribe(audio, **fw_kw)
    segments_out = []
    texts = []
    for idx, seg in enumerate(segments_iter):
        seg_text = str(getattr(seg, "text", "") or "")
        texts.append(seg_text)
        words_out = []
        for w in (getattr(seg, "words", None) or []):
            words_out.append({
                "word": str(getattr(w, "word", "")),
                "start": float(getattr(w, "start", 0.0)),
                "end": float(getattr(w, "end", 0.0)),
                "probability": float(getattr(w, "probability", 0.85)),
            })
        seg_dict = {
            "id": idx,
            "start": float(getattr(seg, "start", 0.0)),
            "end": float(getattr(seg, "end", 0.0)),
            "text": seg_text,
            "words": words_out,
        }
        avg_lp = getattr(seg, "avg_logprob", None)
        if avg_lp is not None:
            seg_dict["avg_logprob"] = float(avg_lp)
        segments_out.append(seg_dict)
    return {
        "text": "".join(texts),
        "segments": segments_out,
        "language": getattr(info, "language", None) or kw.get("language"),
    }


def _select_backend(backend: str, model_name: str):
    """Return `(transcribe_fn, backend_label)` for the chosen Whisper backend."""
    if backend.startswith("MLX"):
        try:
            import mlx_whisper
        except ImportError:
            mlx_whisper = None
            print("mlx-whisper is not installed in this Python; falling back to openai-whisper on CPU.", flush=True)
        if mlx_whisper is not None:
            repo = MLX_REPOS.get(model_name, model_name)
            print(f"Running MLX Whisper ({repo}) on the Apple Silicon GPU. First run downloads the model.", flush=True)
            return (lambda audio, **kw: mlx_whisper.transcribe(audio, path_or_hf_repo=repo, **kw)), "MLX on Apple Silicon GPU"

    if backend.startswith("faster-whisper"):
        try:
            import faster_whisper
        except ImportError:
            faster_whisper = None
            print("faster-whisper is not installed in this Python (pip install faster-whisper); "
                  "falling back to openai-whisper.", flush=True)
        if faster_whisper is not None:
            fw_device, compute_type, dev_label = _pick_faster_whisper_device()
            try:
                print(f"Running faster-whisper '{model_name}' on {dev_label} ({compute_type}, Silero VAD). "
                      "First run downloads the model.", flush=True)
                fw_model = faster_whisper.WhisperModel(model_name, device=fw_device, compute_type=compute_type)
            except Exception as exc:
                if fw_device != "cuda":
                    raise
                print(f"faster-whisper CUDA init failed ({exc}); retrying on CPU (int8).", flush=True)
                fw_device, compute_type, dev_label = "cpu", "int8", "CPU"
                fw_model = faster_whisper.WhisperModel(model_name, device=fw_device, compute_type=compute_type)
            return (lambda audio, m=fw_model, **kw: _run_faster_whisper_transcribe(m, audio, **kw)), (
                f"faster-whisper on {dev_label} ({compute_type}, Silero VAD)"
            )

    # openai-whisper on a CUDA device: NVIDIA (CUDA) or AMD (ROCm builds of PyTorch use the same torch.cuda API).
    # Apple's MPS stays off: openai-whisper is unreliable there (sparse alignment-head tensors, fp16 NaNs).
    whisper_device, gpu_label = "cpu", ""
    if backend.startswith("PyTorch"):
        try:
            import torch
            if torch.cuda.is_available():
                whisper_device = "cuda"
                gpu_label = f"{gpu_api_label(torch)} GPU ({torch.cuda.get_device_name(0)})"
            elif sys.platform == "darwin":  # a Mac's GPU is used through MLX, not PyTorch
                print("This backend uses an NVIDIA/AMD GPU, which a Mac doesn't have; using the CPU. On a Mac, choose "
                      "'MLX (Apple Silicon GPU)' (Settings ▸ Backend).", flush=True)
            else:
                print("PyTorch sees no GPU (check the ROCm/CUDA build of torch and your GPU driver); using the CPU.", flush=True)
        except ImportError:
            print("PyTorch is not installed in this Python; using the CPU.", flush=True)
    import whisper
    if whisper_device == "cuda":
        print(f"Running openai-whisper '{model_name}' on the {gpu_label}. First run downloads the model.", flush=True)
    model = whisper.load_model(model_name, device=whisper_device)
    use_fp16 = whisper_device == "cuda"
    return (lambda audio, **kw: model.transcribe(audio, fp16=use_fp16, **kw)), (
        f"openai-whisper on {gpu_label}" if gpu_label else "openai-whisper on CPU"
    )


def main(argv=None) -> None:
    args = sys.argv[1:] if argv is None else list(argv)
    audio_path, wav_16k_path, model_name, lang, out_json, diarize_mode = args[0], args[1], args[2], args[3], args[4], args[5]
    num_speakers = int(args[6])
    backend = args[7]
    hf_token = os.environ.get("PIPELINE_HF_TOKEN", "")

    kwargs = {"word_timestamps": True, "verbose": False}
    if lang != "auto":
        kwargs["language"] = lang
    if os.environ.get("PIPELINE_TASK", "transcribe") == "translate":
        kwargs["task"] = "translate"  # any language -> English
    prompt = os.environ.get("PIPELINE_PROMPT", "").strip()
    if prompt:
        kwargs["initial_prompt"] = prompt  # vocabulary: names, places, activity words
    mode = os.environ.get("PIPELINE_MODE", "full")  # "full" or "diarize_only" (speakers for existing segments)
    chunking = os.environ.get("PIPELINE_CHUNKING", "off").strip().lower()
    chunk_seconds = float(os.environ.get("PIPELINE_CHUNK_SECONDS", "240") or 240)
    extra = {"hallucination_silence_threshold": 2.0}  # dropped for older versions that do not know it
    chunk_info = None

    def call_whisper(fn, audio, kw):
        nonlocal extra
        if extra:
            try:
                return fn(audio, **extra, **kw)
            except TypeError:  # older mlx-whisper / openai-whisper without this option
                extra = {}
        return fn(audio, **kw)

    def plan_pieces():
        """The pieces to transcribe (None: the whole file in one go)."""
        if chunking not in ("auto", "on") or not os.path.exists(wav_16k_path):
            return None
        try:
            with wave.open(wav_16k_path, "rb") as wf:
                if wf.getframerate() != 16000 or wf.getsampwidth() != 2:
                    print("Audio is not 16 kHz PCM: transcribing in one go.", flush=True)
                    return None
            db, dur = wav_loudness(wav_16k_path)
        except Exception as exc:
            print(f"Could not measure the audio ({exc}): transcribing in one go.", flush=True)
            return None
        if chunking == "auto" and dur <= 3600:
            return None
        plan = plan_chunks(db, dur, target_s=chunk_seconds, max_s=chunk_seconds * 1.5)
        if len(plan) == 1 and plan[0][0] <= 0.05 and plan[0][1] >= dur - 0.05:
            return None
        return plan, dur

    def transcribe_recording(fn):
        nonlocal chunk_info
        planned = plan_pieces()
        if planned is None:
            return call_whisper(fn, audio_path, dict(kwargs))
        plan, dur = planned
        total = sum(b - a for a, b in plan)
        print(f"Transcribing in {len(plan)} pieces split at pauses ({dur - total:.0f} s of silence left out); "
              "each piece starts fresh, so an error stays inside its piece.", flush=True)
        segs, lang_found, done = [], None, 0.0
        for k, (a, b) in enumerate(plan):
            kw = dict(kwargs)
            kw["verbose"] = None  # no progress bar per piece: the overall progress is printed below
            if lang_found and "language" not in kw:
                kw["language"] = lang_found  # the language found in the first piece, for all of them
            r = call_whisper(fn, read_wav_slice(wav_16k_path, a, b), kw)
            lang_found = lang_found or r.get("language")
            segs += shift_result(r, a)
            done += b - a
            print(f"{int(100 * done / total)}%| piece {k + 1}/{len(plan)} ({a:.0f}-{b:.0f} s)", flush=True)
        for i, sg in enumerate(segs):
            sg["id"] = i
        chunk_info = {"pieces": [[a, b] for a, b in plan], "target_s": chunk_seconds, "silence_left_out_s": round(dur - total, 1)}
        return {"text": "".join(str(sg.get("text", "")) for sg in segs), "segments": segs, "language": lang_found}

    if mode == "diarize_only":
        with open(os.environ["PIPELINE_SEGMENTS_JSON"], encoding="utf-8") as fh:
            result = {"segments": json.load(fh)}
        backend_label = "existing transcript"
        print(f"Re-running speaker detection on {len(result['segments'])} existing segments.", flush=True)
    else:
        transcribe_fn, backend_label = _select_backend(backend, model_name)
        result = transcribe_recording(transcribe_fn)
        kwargs.update(extra)  # recorded in the provenance with the other options
        if chunk_info is not None:
            result["chunking"] = chunk_info

    segments = result.get("segments", [])
    result["diarization_method"] = "Disabled"
    result["backend_label"] = backend_label

    if not diarize_mode.startswith("Disabled") and len(segments) > 0:
        try:
            import torch
            device = pick_torch_device()
        except ImportError:
            torch, device = None, None
            print("PyTorch is not installed (pip install torch); skipping speaker diarization.", flush=True)

        used_pyannote = False
        if torch is not None and "Pyannote" in diarize_mode:
            try:
                result["diarization_method"] = _run_pyannote(wav_16k_path, segments, num_speakers, hf_token, device)
                used_pyannote = True
            except Exception as exc:
                print(f"pyannote diarization unavailable ({exc}); using spectral clustering.", flush=True)

        if torch is not None and not used_pyannote:
            try:
                method_str = run_spectral_diarization(wav_16k_path, segments, num_speakers, device)
            except Exception as exc:
                if device == "cpu":
                    raise
                print(f"GPU diarization failed ({exc}); retrying on CPU.", flush=True)
                method_str = run_spectral_diarization(wav_16k_path, segments, num_speakers, "cpu")
            result["diarization_method"] = method_str

    transcribe_opts = {k: v for k, v in kwargs.items() if k != "verbose"}
    if backend_label.startswith("faster-whisper"):
        transcribe_opts["vad_filter"] = True
    result["runtime"] = {
        "python": sys.version.split()[0],
        "packages": {
            d: _pkg_version(d)
            for d in ("mlx-whisper", "mlx", "openai-whisper", "faster-whisper", "ctranslate2", "torch", "pyannote.audio", "numpy")
        },
        "mlx_repo": MLX_REPOS.get(model_name, model_name) if backend_label.startswith("MLX") else None,
        "transcribe_options": transcribe_opts,
        "chunking": chunk_info,
    }

    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print("WHISPER_DONE=1", flush=True)


if __name__ == "__main__":
    main()
