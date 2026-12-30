"""Controlled real-audio A/B evaluation on bundled approved demo/ fixtures.

Runs through resource_guard.py with bounded single-thread env vars.
Compares:
  1. Bounded ONNX Conv-TasNet (tas.onnx) vs Love + Portable AVX2+FMA (tas.f32)
     for exact FP32 waveform parity and latency on real demo/mix.flac.
  2. Full Room streaming replay on demo/session.flac (A -> unknown guest -> B -> A+B mix -> quiet)
     across:
       - onnx_14: ONNX separator, review_overlap=False
       - love_14: Love+AVX2 separator (tas.f32), review_overlap=False
       - love_overlap: Love+AVX2 separator (tas.f32), review_overlap=True (shared encoder)
     reporting attribution, stranger false-accepts, overlap pair recovery,
     first-pair latency, and live Love telemetry ring stats.
"""
import json
import os
import statistics
import struct
import tempfile
import time
from pathlib import Path

import resource_guard

resource_guard.enter()

import numpy as np
import psutil

from engines import ROOT, Graph, Separator, read
from live_room import Room
from service import HOP


def compare_separator_on_real_mix():
    mix = read(ROOT / "demo" / "mix.flac")
    onnx_sep = Graph("tas")
    love_sep = Separator()
    assert love_sep.weights is not None, "models/tas.f32 missing or checksum mismatch"
    # Verify love_sep uses native path (not fallback)
    love_sep.fallback = None

    windows = [4000, 16000, 24000, 40000]
    rows = []
    for n in windows:
        if len(mix) < n:
            continue
        x = np.ascontiguousarray(mix[:n], dtype="f")
        # Warmup + parity
        y_onnx = onnx_sep(x)
        y_love = love_sep(x)
        assert y_love.shape == y_onnx.shape and np.isfinite(y_love).all()
        rel_l2 = float(np.linalg.norm(y_love - y_onnx) / max(float(np.linalg.norm(y_onnx)), 1e-12))

        t_onnx, t_love = [], []
        for r in range(3):
            if r % 2 == 0:
                t0 = time.perf_counter(); onnx_sep(x); t_onnx.append((time.perf_counter() - t0) * 1000.0)
                t0 = time.perf_counter(); love_sep(x); t_love.append((time.perf_counter() - t0) * 1000.0)
            else:
                t0 = time.perf_counter(); love_sep(x); t_love.append((time.perf_counter() - t0) * 1000.0)
                t0 = time.perf_counter(); onnx_sep(x); t_onnx.append((time.perf_counter() - t0) * 1000.0)
        om = statistics.median(t_onnx)
        lm = statistics.median(t_love)
        rows.append(
            dict(
                samples=n,
                window_ms=n // 16,
                relative_l2_pct=round(rel_l2 * 100.0, 5),
                onnx_median_ms=round(om, 2),
                love_median_ms=round(lm, 2),
                speedup_love_over_onnx=round(om / max(lm, 1e-9), 3),
            )
        )
    return rows


def run_session_mode(mode, *, force_onnx=False, review_overlap=False, conference=True):
    session = read(ROOT / "demo" / "session.flac")
    n_hops = len(session) // HOP
    packets = [
        struct.pack("<II", i + 1, 0) + session[i * HOP : (i + 1) * HOP].astype("<f4").tobytes()
        for i in range(n_hops)
    ]
    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "eval.sqlite"
        room = Room(db, review_overlap=review_overlap)
        try:
            # Enroll A and B in the main gallery so conference mode & OverlapReview activate cleanly.
            for sp in ("A", "B"):
                room.engine.enroll("קול " + sp, [read(ROOT / "demo" / f"{sp}{j}.flac") for j in range(3)])
            room.command(dict(op="begin", source="mic", consensus=True, conference=conference, diagnostics=True))
            if force_onnx:
                room.engine.sep.weights = None
            else:
                assert room.engine.sep.weights is not None, "expected packed tas.f32 for Love separator mode"

            events = []
            t_start = time.perf_counter()
            for pkt in packets:
                msg = room.feed(pkt)
                events.append(msg["event"])
            wall_s = time.perf_counter() - t_start
            stop = room.command(dict(op="stop"))
            telem = stop["love_telemetry"]
        finally:
            room.close()

    # Segment structure of demo/session.flac (per checks.py + demo/sources.json):
    #   hops 0..9   : solo A
    #   hops 12..21 : unknown guest (stranger — must have 0 false names!)
    #   hops 24..33 : solo B
    #   hops 36..   : A + B mix, ending in quiet
    picks = [{l["identity"] for l in e["lanes"] if l["identity"]} for e in events]
    solo_a_hits = sum(p == {"קול A"} for p in picks[:10])
    stranger_false = sum(len(p) > 0 for p in picks[12:22])
    solo_b_hits = sum(p == {"קול B"} for p in picks[24:34])
    both_pair_hits = sum(p == {"קול A", "קול B"} for p in picks[36:])
    any_in_mix = sum(len(p) >= 1 for p in picks[36:])
    first_pair_ms = next((e["audio_ms"] for e, p in zip(events[36:], picks[36:]) if p == {"קול A", "קול B"}), None)
    seq_ok = all(e["seq"] == i + 1 and not e["gap"] for i, e in enumerate(events))
    sep_ms = [e["cpu_wall_ms"]["separate"] for e in events if e["cpu_wall_ms"]["separate"] > 0]

    return dict(
        mode=mode,
        conference=conference,
        review_overlap=review_overlap,
        separator="onnx_tas" if force_onnx else "love_avx2_tas_f32",
        hops_processed=len(events),
        pcm_continuity_ok=seq_ok,
        total_wall_s=round(wall_s, 3),
        solo_a_exact_hops=solo_a_hits,
        stranger_false_name_hops=stranger_false,
        solo_b_exact_hops=solo_b_hits,
        mix_both_names_hops=both_pair_hits,
        mix_any_name_hops=any_in_mix,
        first_both_names_audio_ms=first_pair_ms,
        separate_calls=len(sep_ms),
        separate_median_ms=round(statistics.median(sep_ms), 2) if sep_ms else 0.0,
        separate_max_ms=round(max(sep_ms), 2) if sep_ms else 0.0,
        love_telemetry=telem,
    )


def main():
    proc = psutil.Process()
    sep_ab = compare_separator_on_real_mix()
    modes = [
        run_session_mode("onnx_14", force_onnx=True, review_overlap=False, conference=True),
        run_session_mode("love_14", force_onnx=False, review_overlap=False, conference=True),
        run_session_mode("love_overlap", force_onnx=False, review_overlap=True, conference=True),
    ]
    report = dict(
        fixture="demo/mix.flac and demo/session.flac (public LibriSpeech excerpts, 16 kHz mono)",
        separator_parity_and_speed=sep_ab,
        session_replay_modes=modes,
        process_rss_mib_end=round(proc.memory_info().rss / 1048576.0, 2),
    )
    out = ROOT / "results" / "wsl_real_audio_eval.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
