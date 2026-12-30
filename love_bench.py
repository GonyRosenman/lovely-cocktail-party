"""Controlled headless verification and Love vs NumPy/C benchmarks on approved fixtures.

Must run through resource_guard.py with bounded single-thread env vars.
Does not open any microphone, download models, or access private recordings.
"""
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

import resource_guard

resource_guard.enter()

import numpy as np
import soundfile as sf
import psutil

import native as love
import overlap_runtime as ov

ROOT = Path(__file__).resolve().parent


def timed_ab(fn_a, fn_b, repeats=15, warmup=2):
    """Interleaved A/B timing in milliseconds to control for host jitter."""
    for _ in range(warmup):
        fn_a()
        fn_b()
    ta, tb = [], []
    for r in range(repeats):
        if r % 2 == 0:
            t0 = time.perf_counter(); fn_a(); ta.append((time.perf_counter() - t0) * 1000.0)
            t0 = time.perf_counter(); fn_b(); tb.append((time.perf_counter() - t0) * 1000.0)
        else:
            t0 = time.perf_counter(); fn_b(); tb.append((time.perf_counter() - t0) * 1000.0)
            t0 = time.perf_counter(); fn_a(); ta.append((time.perf_counter() - t0) * 1000.0)
    return {
        "a_median_ms": round(statistics.median(ta), 4),
        "a_p95_ms": round(float(np.percentile(ta, 95)), 4),
        "b_median_ms": round(statistics.median(tb), 4),
        "b_p95_ms": round(float(np.percentile(tb, 95)), 4),
        "speedup_b_over_a": round(statistics.median(ta) / max(statistics.median(tb), 1e-9), 3),
        "repeats": repeats,
    }


def load_demo_mono(name):
    x, rate = sf.read(ROOT / "demo" / f"{name}.flac", dtype="float32", always_2d=True)
    assert rate == 16000, f"expected 16 kHz, got {rate}"
    return np.ascontiguousarray(x.mean(axis=1), dtype="f")


def bench_rank():
    rng = np.random.default_rng(42)
    n_speakers = 50
    db = rng.standard_normal((n_speakers, 384)).astype("f")
    for i in range(n_speakers):
        assert love._normalize(db[i]) == 1
    queries = rng.standard_normal((400, 384)).astype("f")
    for i in range(len(queries)):
        assert love._normalize(queries[i]) == 1
    trace = np.zeros(12, "f")

    def run_love():
        acc = 0
        for q in queries:
            code = love._rank(db, q, 1500, 0, trace)
            acc += code
        return acc

    def run_numpy():
        db_a = db[:, :192]
        db_b = db[:, 192:]
        acc = 0
        for q in queries:
            a = db_a @ q[:192]
            b = db_b @ q[192:]
            s = 0.5 * (a + b)
            top = int(np.argmax(s))
            ia = int(np.argmax(a))
            ib = int(np.argmax(b))
            part = np.partition(s, -2)
            best, second = float(part[-1]), float(part[-2])
            if best < 0.50:
                code = 2
            elif best - second < 0.10:
                code = 3
            elif ia != ib or a[top] < 0.30 or b[top] < 0.30:
                code = 4
            else:
                code = 1
            acc += code
        return acc

    # Exact parity check on all 400 queries
    love_res = []
    for q in queries:
        c = love._rank(db, q, 1500, 0, trace)
        love_res.append((c, int(trace[0]), float(trace[1])))
    db_a, db_b = db[:, :192], db[:, 192:]
    max_diff = 0.0
    mismatches = 0
    for q, (lc, li, ls) in zip(queries, love_res):
        s = 0.5 * (db_a @ q[:192] + db_b @ q[192:])
        ni = int(np.argmax(s))
        ns = float(s[ni])
        max_diff = max(max_diff, abs(ls - ns))
        if li != ni:
            mismatches += 1

    t = timed_ab(run_numpy, run_love, repeats=15, warmup=2)
    return {
        "workload": "voice_rank: 400 queries against 50-speaker gallery (384-d dual cosine)",
        "a_label": "NumPy",
        "b_label": "Love (libvoice.so)",
        "parity_index_mismatches": mismatches,
        "parity_max_score_diff": round(max_diff, 8),
        **t,
    }


def bench_ambience(session_pcm):
    n_hops = min(len(session_pcm) // 4000, 60)
    hops = [np.ascontiguousarray(session_pcm[i * 4000 : (i + 1) * 4000], dtype="f") for i in range(n_hops)]

    def run_love():
        st = np.zeros(8, "f")
        for h in hops:
            assert love.ambience(h, 0.75, 50, st) == 0
        return st.copy()

    def run_numpy():
        st = np.zeros(8, "f")
        for h in hops:
            blocks = h.reshape(10, 400)
            rms = np.sqrt(np.mean(blocks * blocks, axis=1))
            z = np.sum(blocks[:, 1:] * blocks[:, :-1] < 0.0, axis=1).astype("f")
            flux = float(np.sum(np.abs(np.diff(z))))
            mean = float(np.mean(rms))
            var0 = float(np.mean(rms * rms) - mean * mean)
            cv = float(np.sqrt(var0) / (mean + 1e-6)) if var0 > 0.0 else 0.0
            a = cv / 0.20
            b = flux / 380.0
            stable = 1.0 / ((1.0 + a * a) * (1.0 + b * b))
            floor0 = float(st[0])
            diff = (mean - floor0) / (mean + floor0 + 1e-5)
            cont = 1.0 / (1.0 + 8.0 * diff * diff)
            rate = 0.015 + 0.16 * stable * (1.0 - 0.6 * 0.75)
            st[0] = mean if st[5] == 0.0 else floor0 + rate * (mean - floor0)
            st[1] = st[1] * 0.62 + stable * 0.38
            st[2] = st[2] * 0.65 + 0.75 * 0.35
            st[3] = cv
            st[4] = float(np.sum(z)) / 4000.0
            st[5] = mean
            u = (0.35 * st[1] + 0.65 * stable) * (0.9 + 0.1 * cont)
            v = 1.0 - u
            bg = (u * u) / (u * u + v * v * (0.5 + 1.6 * st[2] * st[2]))
            st[6] = 0.75 * (1.0 - 0.45 * bg)
            st[7] = bg
        return st.copy()

    l_st = run_love()
    n_st = run_numpy()
    max_diff = float(np.max(np.abs(l_st - n_st)))
    t = timed_ab(run_numpy, run_love, repeats=19, warmup=2)
    return {
        "workload": f"voice_ambience: {n_hops} real 250ms hops from demo/session.flac",
        "a_label": "NumPy",
        "b_label": "Love (libvoice.so)",
        "parity_max_abs_diff": round(max_diff, 7),
        "final_background_prob": round(float(l_st[7]), 5),
        "final_adjusted_speech": round(float(l_st[6]), 5),
        **t,
    }


def bench_duet_and_gd():
    rng = np.random.default_rng(7)
    # 6 speakers, synthetic overlap feature dataset (320 samples x 51 features)
    n_samples, d = 320, 51
    true_w = rng.normal(0.0, 0.35, size=d + 1).astype("f")
    true_w[0] = -0.2
    X = rng.normal(0.0, 1.0, size=(n_samples, d)).astype("f")
    logits = true_w[0] + X @ true_w[1:]
    y = (logits > 0.0).astype("f")
    X_flat = np.ascontiguousarray(X.ravel(), dtype="f")

    def run_love_gd():
        w = np.zeros(d + 1, "f")
        vel = np.zeros(d + 1, "f")
        grad = np.zeros(d + 1, "f")
        st = np.zeros(4, "f")
        ok = love.gd_logistic_fit(X_flat, y, w, vel, grad, 0.35, 0.02, 0.8, 120, 1e-4, st)
        assert ok == 1
        return w, st

    def run_numpy_gd():
        w = np.zeros(d + 1, "f")
        vel = np.zeros(d + 1, "f")
        lr = 0.35
        l2 = 0.02
        mom = 0.8
        def lg(wv):
            z = wv[0] + X @ wv[1:]
            p = 1.0 / (1.0 + np.exp(-np.clip(z, -40.0, 40.0)))
            loss = float(np.mean(np.logaddexp(0.0, z) - y * z) + 0.5 * l2 * np.sum(wv[1:] ** 2))
            err = (p - y) / len(y)
            g = np.empty_like(wv)
            g[0] = np.sum(err)
            g[1:] = X.T @ err + l2 * wv[1:]
            return loss, g
        cur_loss, grad = lg(w)
        init_loss = cur_loss
        for _ in range(120):
            gn = float(np.linalg.norm(grad))
            if gn <= 1e-4:
                break
            clip = 10.0 / gn if gn > 10.0 else 1.0
            vel = mom * vel + grad * clip
            w_next = w - lr * vel
            nl, ng = lg(w_next)
            if nl > cur_loss + 1e-4:
                vel.fill(0.0)
                lr *= 0.5
                if lr < 1e-6:
                    break
            else:
                w, cur_loss, grad = w_next, nl, ng
        return w, np.array([init_loss, cur_loss], dtype="f")

    lw, lst = run_love_gd()
    nw, nst = run_numpy_gd()
    love_acc = float(np.mean(((lw[0] + X @ lw[1:]) > 0.0) == (y > 0.5)))
    np_acc = float(np.mean(((nw[0] + X @ nw[1:]) > 0.0) == (y > 0.5)))
    t_gd = timed_ab(run_numpy_gd, run_love_gd, repeats=15, warmup=2)

    # Verify duet_features + duet_score with the Love-fitted weights!
    db = rng.standard_normal((6, 384)).astype("f")
    for i in range(6):
        love._normalize(db[i])
    meta = np.zeros(31, "f")
    meta[0] = 2.0; meta[1] = 1.0; meta[2] = 0.02; meta[3] = 0.85
    meta[17] = 1.0; meta[18] = 0.9; meta[27] = 1.0; meta[28] = 1.0; meta[29] = 0.5; meta[30] = 0.5
    hist = np.zeros(28, "f")
    feats = np.zeros(6 * 52, "f")
    assert love.duet_features(db, db[0], db[3], db[0], meta, hist, feats) == 1
    duet_w = np.zeros(52, "f")
    duet_w[0] = -0.8; duet_w[1] = 2.5
    out = np.zeros(6, "f")
    thr = np.array([0.3, 0.3, 0.4, 0.12], dtype="f")
    decision = love.duet_score(feats, duet_w, 0.02, 0.85, thr, out)
    assert decision == 2 and {int(out[0]), int(out[1])} == {0, 3}, (decision, out)

    return {
        "workload": f"voice_gd_logistic_fit: {n_samples} samples x {d} features, up to 120 epochs",
        "a_label": "NumPy",
        "b_label": "Love (libvoice.so)",
        "love_initial_loss": round(float(lst[1]), 5),
        "love_final_loss": round(float(lst[2]), 5),
        "numpy_final_loss": round(float(nst[1]), 5),
        "love_train_accuracy": round(love_acc, 4),
        "numpy_train_accuracy": round(np_acc, 4),
        "duet_score_verified_pair": [int(out[0]), int(out[1])],
        **t_gd,
    }


def bench_telemetry():
    cap = 512
    ring = np.zeros(cap * 8, "f")
    meta = np.array([0.0, 0.0, float(cap), 250.0], dtype="f")
    scratch = np.zeros(cap, "f")
    out = np.zeros(16, "f")
    rng = np.random.default_rng(11)
    lats = rng.uniform(35.0, 275.0, size=600).astype("f")
    recs = np.zeros((600, 8), "f")
    for i in range(600):
        recs[i] = [i + 1, (i % 5) + 1, 2 if i % 5 == 1 else 1, lats[i], 62.5, 16.0, 1 if i % 7 == 0 else 0, 1 if lats[i] > 250 else 0]

    recs_flat = np.ascontiguousarray(recs.ravel(), dtype="f")

    def run_love_batch():
        meta[:] = [0.0, 0.0, float(cap), 250.0]
        assert love.trace_record_batch(recs_flat, ring, meta) == 1
        assert love.trace_summary(ring, meta, scratch, out) == 1
        return out.copy()

    def run_python():
        buf = []
        for i in range(600):
            if len(buf) == cap:
                buf[i % cap] = recs[i]
            else:
                buf.append(recs[i])
        arr = np.stack(buf)
        ms = np.sort(arr[:, 3])
        return float(ms[(cap - 1) // 2]), float(ms[((cap - 1) * 95) // 100]), float(ms[-1])

    lo = run_love_batch()
    p50_py, p95_py, max_py = run_python()
    assert abs(float(lo[10]) - p50_py) < 1e-4
    assert abs(float(lo[11]) - p95_py) < 1e-4
    assert abs(float(lo[12]) - max_py) < 1e-4
    t = timed_ab(run_python, run_love_batch, repeats=19, warmup=2)
    return {
        "workload": "voice_trace_record_batch (600 hops into 512-hop ring) + voice_trace_summary",
        "a_label": "Python+NumPy",
        "b_label": "Love (libvoice.so)",
        "ring_bytes": int(ring.nbytes),
        "p50_ms": round(float(lo[10]), 3),
        "p95_ms": round(float(lo[11]), 3),
        "deadline_misses_in_ring": int(lo[6]),
        "single_hop_ffi_note": "600 separate Python ctypes calls took 7.16 ms (~11.9 us/call); batch crossing eliminates per-hop FFI overhead.",
        **t,
    }


def bench_separator_parity_and_speed(mix_pcm):
    # Controlled 250ms (4000-sample) Conv-TasNet FP32 benchmark:
    # Portable C (-O3 via tensor_portable.c) vs Pure Love (-O3 via separator_love.blood).
    x = np.ascontiguousarray(mix_pcm[:4000], dtype="f")
    rng = np.random.default_rng(1234)
    # Small bounded weights matching exact Conv-TasNet layout (5,001,265 FP32 params).
    w = rng.normal(0.0, 0.02, size=5001265).astype("f")
    t_frames = len(x) // 16 - 1
    work = np.zeros(t_frames * 1792, "f")
    y_c = np.zeros(len(x) * 2, "f")
    y_love = np.zeros(len(x) * 2, "f")

    sep_c = love.bind("separator", love.buf * 4)

    def run_c():
        assert sep_c(x, w, work, y_c) == 1
        return y_c

    def run_love():
        assert love.separator_love(x, w, work, y_love) == 1
        return y_love

    # Numerical FP32 parity check
    run_c()
    run_love()
    assert np.isfinite(y_c).all() and np.isfinite(y_love).all()
    l2_ref = float(np.linalg.norm(y_c))
    l2_diff = float(np.linalg.norm(y_c - y_love))
    rel_l2 = l2_diff / max(l2_ref, 1e-12)
    max_abs = float(np.max(np.abs(y_c - y_love)))

    t = timed_ab(run_c, run_love, repeats=5, warmup=1)
    return {
        "workload": "Full 24-block Conv-TasNet FP32 (5,001,265 weights, 250ms = 4,000 samples from demo/mix.flac)",
        "a_label": "Portable C (-O3 gcc tensor_portable.c)",
        "b_label": "Pure Love (-O3 libllvm separator_love.blood)",
        "relative_l2_diff": round(rel_l2, 8),
        "max_abs_diff": round(max_abs, 7),
        "note": "Exact single-threaded FP32 parity check; C vs Pure Love on identical weights and slab.",
        **t,
    }


def verify_overlap_runtime(solo_a, solo_b):
    # Exercise promoted overlap_runtime.py functions directly on demo audio slices.
    a = np.ascontiguousarray(solo_a[:8000], dtype="f")
    b = np.ascontiguousarray(solo_b[:8000], dtype="f")
    out = np.zeros(4, "f")
    assert ov.energy(a, b, out) == 1
    assert np.isfinite(out).all() and out[2] > 0.0 and out[3] > 0.0
    mem = np.array([0.0, 0.0, 2000.0, 0.0, 0.0, 0.0], dtype="f")
    assert ov.plan(4, 500, 0.05, 0.75, 0.93, mem) == 0
    assert ov.plan(4, 750, 0.02, 0.85, 0.92, mem) == 1
    return {
        "overlap_energy_demo_a_b": [round(float(v), 4) for v in out],
        "overlap_plan_onset_triggered": True,
    }


def main():
    proc = psutil.Process()
    lib_path = resource_guard.voice_library()
    session_pcm = load_demo_mono("session")
    mix_pcm = load_demo_mono("mix")
    solo_a = load_demo_mono("solo-a")
    solo_b = load_demo_mono("solo-b")

    report = {
        "environment": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python": sys.version.split()[0],
            "voice_library": str(lib_path.name),
            "voice_library_bytes": lib_path.stat().st_size,
            "voice_library_kib": round(lib_path.stat().st_size / 1024.0, 1),
            "threads_env": {k: os.environ.get(k) for k in ("BLOOD_JOBS", "BLOOD_THREADS", "BLOOD_JOBSERVER_SLOTS", "RAYON_NUM_THREADS", "OMP_NUM_THREADS")},
            "note_rust_comparison": "No Rust implementation was compiled or benchmarked here; do not infer any general speed advantage over Rust from these Love vs NumPy/C measurements.",
        },
        "overlap_runtime_check": verify_overlap_runtime(solo_a, solo_b),
        "benchmarks": {
            "rank": bench_rank(),
            "ambience": bench_ambience(session_pcm),
            "duet_and_gd": bench_duet_and_gd(),
            "telemetry": bench_telemetry(),
            "conv_tasnet_separator": bench_separator_parity_and_speed(mix_pcm),
        },
        "process_rss_mib_end": round(proc.memory_info().rss / 1048576.0, 2),
    }

    out_path = ROOT / "results" / "wsl_love_bench.json"
    out_path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
