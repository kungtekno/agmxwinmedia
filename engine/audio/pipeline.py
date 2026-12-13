"""Audio synthesis, procedural comic SFX, 2-frame-lead viseme alignment, and -14 LUFS mastering."""

from __future__ import annotations

import json
import math
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np

from engine.schemas.episode import ApprovedScript, StoryboardXSheet

SAMPLE_RATE = 48000

VOICE_PROFILES = {
    # Dry, measured lower-pitched bureaucrat
    "char_vance": {"voice": "en-us", "pitch": "36", "speed": "148"},
    # Slightly brighter, expressive everyday American
    "char_marv": {"voice": "en-us+m3", "pitch": "56", "speed": "162"},
}


def _read_wav_mono_float(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)
    if sampwidth != 2:
        raise ValueError(f"Expected 16-bit PCM WAV, got {sampwidth * 8}-bit")
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if n_channels > 1:
        data = data.reshape(-1, n_channels).mean(axis=1)
    return data


def _write_wav_stereo_int16(path: Path, mono: np.ndarray, sr: int = SAMPLE_RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(mono, -0.98, 0.98)
    pcm = (clipped * 32767.0).astype(np.int16)
    stereo = np.column_stack((pcm, pcm)).ravel()
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())


def _synthesize_line_wav(actor_id: str, text: str, out_wav: Path) -> np.ndarray:
    prof = VOICE_PROFILES.get(actor_id, VOICE_PROFILES["char_marv"])
    raw_wav = out_wav.with_suffix(".raw.wav")
    subprocess.run(
        [
            "espeak-ng",
            "-v", prof["voice"],
            "-p", prof["pitch"],
            "-s", prof["speed"],
            "-w", str(raw_wav),
            text,
        ],
        check=True,
    )
    # Resample cleanly to 48kHz mono PCM
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(raw_wav),
            "-ar", str(SAMPLE_RATE),
            "-ac", "1",
            "-c:a", "pcm_s16le",
            str(out_wav),
        ],
        check=True,
    )
    raw_wav.unlink(missing_ok=True)
    return _read_wav_mono_float(out_wav)


def _generate_procedural_sfx(sfx_id: str, dur_sec: float = 0.6) -> np.ndarray:
    n = int(dur_sec * SAMPLE_RATE)
    t = np.linspace(0.0, dur_sec, n, endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(42)

    if sfx_id == "sfx/whoosh_smear":
        noise = rng.normal(0.0, 1.0, n).astype(np.float32)
        env = np.sin(math.pi * (t / dur_sec)) ** 2
        # Soft lowpass smoothing via moving average
        kernel = np.ones(18, dtype=np.float32) / 18.0
        shaped = np.convolve(noise, kernel, mode="same") * env * 0.28
        return shaped.astype(np.float32)

    if sfx_id == "sfx/deadpan_cricket":
        # Subtle comic cricket chirp burst during deadpan pause
        carrier = np.sin(2.0 * math.pi * 4200.0 * t)
        pulse = (np.sin(2.0 * math.pi * 24.0 * t) > 0.25).astype(np.float32)
        env = np.exp(-3.5 * t)
        return (carrier * pulse * env * 0.12).astype(np.float32)

    if sfx_id == "sfx/wheel_tick":
        # Game show wheel clicks + bright ding
        sig = np.zeros(n, dtype=np.float32)
        for tick_t in np.linspace(0.05, dur_sec - 0.1, 14):
            idx = int(tick_t * SAMPLE_RATE)
            click_len = min(400, n - idx)
            ct = np.linspace(0, click_len / SAMPLE_RATE, click_len, dtype=np.float32)
            sig[idx : idx + click_len] += np.sin(2 * math.pi * 1100 * ct) * np.exp(-55 * ct) * 0.24
        return sig

    if sfx_id == "sfx/stamp_slam":
        # Heavy punchy comic stamp thud
        freq = 160.0 * np.exp(-12.0 * t) + 42.0
        phase = 2.0 * math.pi * np.cumsum(freq) / SAMPLE_RATE
        thud = np.sin(phase) * np.exp(-9.0 * t) * 0.45
        return thud.astype(np.float32)

    return np.zeros(n, dtype=np.float32)


def _text_to_viseme_sequence(text: str) -> list[str]:
    """Map English orthography into approximate Preston Blair viseme sequence (A-H)."""
    seq: list[str] = []
    clean = text.lower()
    i = 0
    while i < len(clean):
        ch = clean[i]
        if ch in "ao":
            seq.append("D" if ch == "a" else "E")
        elif ch in "ei":
            seq.append("C")
        elif ch == "u":
            seq.append("H")
        elif ch in "fv":
            seq.append("F")
        elif ch in "bmp":
            seq.append("X")
        elif ch in "szcdgjkntlr":
            seq.append("B")
        elif ch in "wy":
            seq.append("H")
        i += 1
    return seq or ["A"]


def build_episode_audio_and_visemes(
    script: ApprovedScript,
    storyboard: StoryboardXSheet,
    scratch_dir: Path,
    viseme_lead_frames: int = 2,
) -> tuple[StoryboardXSheet, Path, Path]:
    """Synthesize dialogue + SFX, fit shot durations accurately, generate 2-frame-lead visemes, master to -14 LUFS."""
    audio_dir = scratch_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    fps = storyboard.fps

    beat_map = {b.beat_id: b for b in script.beats}
    beat_clips: dict[str, np.ndarray] = {}
    beat_durations: dict[str, float] = {}

    # 1. Synthesize each dialogue line and compute exact natural durations (no cut-off speech!)
    for beat in script.beats:
        if beat.dialogue.strip() and beat.speaker_id:
            line_wav = audio_dir / f"{beat.beat_id}.wav"
            samples = _synthesize_line_wav(beat.speaker_id, beat.dialogue, line_wav)
            beat_clips[beat.beat_id] = samples
            natural_dur = len(samples) / float(SAMPLE_RATE) + 0.30 + beat.pause_after_sec
            beat_durations[beat.beat_id] = max(1.6, round(natural_dur, 2))
        else:
            beat_durations[beat.beat_id] = max(0.7, round(beat.pause_after_sec or 0.9, 2))

    # 2. Retime storyboard shots sequentially to match actual synthesized speech cleanly
    cursor = 0.0
    retimed_shots = []
    for shot in storyboard.shots:
        dur = beat_durations.get(shot.beat_id, shot.end_sec - shot.start_sec)
        start_s = round(cursor, 3)
        end_s = round(cursor + dur, 3)
        retimed_shots.append(shot.model_copy(update={"start_sec": start_s, "end_sec": end_s}))
        cursor = end_s

    retimed_sb = storyboard.model_copy(update={"shots": retimed_shots})
    total_sec = cursor
    total_samples = int(math.ceil(total_sec * SAMPLE_RATE))
    total_frames = int(math.ceil(total_sec * fps))

    # 3. Mix dialogue + subtle office room tone + procedural SFX
    rng = np.random.default_rng(101)
    mix = (rng.normal(0.0, 0.0022, total_samples)).astype(np.float32)  # Subtle organic room tone
    viseme_frames: list[dict[str, str]] = [{} for _ in range(total_frames)]

    for shot in retimed_sb.shots:
        beat = beat_map.get(shot.beat_id)
        shot_start_sample = int(shot.start_sec * SAMPLE_RATE)

        # Mix SFX cues
        for sfx_id in shot.sfx_asset_ids:
            sfx_dur = min(1.8, shot.end_sec - shot.start_sec)
            sfx_wave = _generate_procedural_sfx(sfx_id, dur_sec=max(0.35, sfx_dur))
            end_idx = min(total_samples, shot_start_sample + len(sfx_wave))
            mix[shot_start_sample:end_idx] += sfx_wave[: end_idx - shot_start_sample]

        if beat and beat.beat_id in beat_clips and beat.speaker_id:
            clip = beat_clips[beat.beat_id]
            onset = shot_start_sample + int(0.12 * SAMPLE_RATE)
            end_idx = min(total_samples, onset + len(clip))
            mix[onset:end_idx] += clip[: end_idx - onset] * 0.92

            # Compute frame-accurate energy-gated Preston Blair visemes shifted `viseme_lead_frames` AHEAD!
            vis_seq = _text_to_viseme_sequence(beat.dialogue)
            clip_frames = int(math.ceil(len(clip) / float(SAMPLE_RATE) * fps))
            onset_frame = int((onset / float(SAMPLE_RATE)) * fps)
            samples_per_frame = SAMPLE_RATE // fps

            for cf in range(clip_frames):
                s0 = cf * samples_per_frame
                s1 = min(len(clip), s0 + samples_per_frame)
                rms = float(np.sqrt(np.mean(clip[s0:s1] ** 2))) if s1 > s0 else 0.0
                target_f = max(0, onset_frame + cf - viseme_lead_frames)
                if target_f < total_frames:
                    if rms > 0.025:
                        seq_idx = min(len(vis_seq) - 1, int((cf / max(1, clip_frames)) * len(vis_seq)))
                        viseme_frames[target_f][beat.speaker_id] = vis_seq[seq_idx]
                    else:
                        viseme_frames[target_f][beat.speaker_id] = "X"

    # 4. Write raw mix then master with FFmpeg EBU R128 two-pass loudnorm to exact -14.0 LUFS / -1.5 dBTP
    raw_mix_wav = audio_dir / "raw_mix.wav"
    master_wav = audio_dir / "master_lufs14.wav"
    _write_wav_stereo_int16(raw_mix_wav, mix, SAMPLE_RATE)

    # Pass 1: measure loudness statistics
    measure_cmd = [
        "ffmpeg", "-y", "-i", str(raw_mix_wav),
        "-af", "loudnorm=I=-14.0:TP=-1.5:LRA=11:print_format=json",
        "-f", "null", "-",
    ]
    p1 = subprocess.run(measure_cmd, capture_output=True, text=True, check=True)
    stderr = p1.stderr
    json_start = stderr.rfind("{")
    json_end = stderr.rfind("}") + 1
    stats = json.loads(stderr[json_start:json_end])

    # Pass 2: linear EBU R128 mastering to exact -14.0 LUFS
    norm_filter = (
        f"loudnorm=I=-14.0:TP=-1.5:LRA=11:linear=true:"
        f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
        f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
        f"offset={stats['target_offset']}"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(raw_mix_wav),
            "-af", norm_filter,
            "-ar", str(SAMPLE_RATE),
            "-ac", "2",
            "-c:a", "pcm_s16le",
            str(master_wav),
        ],
        check=True,
    )

    visemes_path = audio_dir / "audio_visemes.json"
    visemes_payload = {
        "episode_id": retimed_sb.episode_id,
        "fps": fps,
        "viseme_lead_frames": viseme_lead_frames,
        "total_frames": total_frames,
        "frames": viseme_frames,
    }
    visemes_path.write_text(json.dumps(visemes_payload, indent=2), encoding="utf-8")
    return retimed_sb, master_wav, visemes_path
