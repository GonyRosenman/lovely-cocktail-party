"""Incremental per-meeting duet feature extractor + Love Gradient Descent calibration.

Modes (all run under resource_guard.py):
  --extract ICSI-Bed003 [--clips overlap]     -> caches work/cache/duet_ICSI-Bed003.npz
  --fit-eval                                  -> fits 52 weights in Love (voice_gd_logistic_fit)
                                                 on Bed003 + Bro004 and evaluates strictly held-out
                                                 on ICSI-Bns001 + counterfactual stranger gallery.
"""
import argparse
import base64
import json
import struct
import time
from pathlib import Path

import resource_guard

resource_guard.enter()

import numpy as np

from live_room import Room, love, read
from meetings import summarize
import overlap_runtime as ov

ROOT = Path(__file__).resolve().parent


def extract_and_cache(meeting_name, clips, cache_dir):
    out_npz = cache_dir / f"duet_{meeting_name}.npz"
    if out_npz.exists():
        print(f"Already cached: {out_npz}", flush=True)
        return
    folder = ROOT / "work" / "meetings" / meeting_name
    meta = json.loads((folder / "case.json").read_text())
    r = Room(":memory:", review_overlap=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    refs_path = cache_dir / f"{meeting_name}_gallery.npz"
    if refs_path.exists():
        with np.load(refs_path) as b:
            for label, n, c in zip(b["labels"], b["counts"], b["db"]):
                r.main.conn.execute("INSERT INTO voices_v1 VALUES(?,?,?,0)", (str(label), int(n), c.tobytes()))
            r.main.conn.commit()
            r.main.load()
    else:
        for ref in meta["refs"]:
            try:
                r.engine.enroll(ref["speaker"], [read(folder / ref["path"])])
            except ValueError:
                continue
        np.savez(refs_path, labels=r.main.labels, counts=r.main.counts, db=r.main.db)

    labels = list(r.main.labels)
    db = r.main.db.copy()
    n_spk = len(labels)
    recs_meta = []
    feats_list, qa_list, qb_list, tail_list, m_list = [], [], [], [], []
    try:
        for clip in clips:
            desc = next((s for s in meta["examples"] if s["kind"] == clip), None)
            if desc is None:
                continue
            pcm = read(folder / desc["path"])
            r.command(dict(op="begin", source="mic", conference=True, diagnostics=True))
            # Keep offline extraction strictly single-threaded per model (well under 335% guard)
            if r.engine.red and r.engine.red.graph:
                r.engine.red = type(r.engine.red)("red", threads=1)
                if getattr(r.engine, "share_encoder", False):
                    r.engine.shortred = r.engine.red
            hist = np.zeros(28, "f")
            n_hops = len(pcm) // 4000
            for i in range(n_hops):
                time.sleep(0.025)
                x = pcm[i * 4000 : (i + 1) * 4000]
                e = r.feed(struct.pack("<II", i + 1, 0) + x.astype("<f4").tobytes())["event"]
                truth = desc["truth"][i]
                base_labels = sorted(
                    l["identity"] for l in e["lanes"] if l.get("display") and l["identity"] is not None
                )
                xs, qs = r.engine.last if r.engine.last else ([], [])
                room_p = np.zeros(3, "f")
                if e.get("room", {}).get("available"):
                    room_p[0] = float(e["room"].get("zero", 0.0))
                    room_p[1] = float(e["room"].get("single", 0.0))
                    room_p[2] = float(e["room"].get("overlap", 0.0))
                m = np.zeros(31, "f")
                n_src = len(qs)
                feat_mat = np.zeros((n_spk, 52), "f")
                has_feat = False
                qa = np.zeros(384, "f")
                qb = np.zeros(384, "f")
                tail_q = np.zeros(384, "f")
                if n_src in (1, 2) and 2 <= n_spk <= 7:
                    m[0] = float(n_src)
                    m[1] = float(e["window_ms"]) / 2500.0
                    m[2] = min(1.0, max(0.0, float(room_p[0])))
                    m[3] = min(1.0 - m[2], max(0.0, float(room_p[2])))
                    lrms = e.get("lane_rms") or []
                    if len(lrms) == 2 and max(lrms) > 1e-8:
                        hi = max(lrms)
                        m[17] = float(lrms[0]) / hi
                        m[18] = float(lrms[1]) / hi
                    else:
                        m[17] = m[18] = 1.0
                    act = e["activity"]
                    for idx, k in enumerate(love.STATS):
                        m[19 + idx] = float(act[k])
                    m[26] = float(e.get("correlation", 0.0))
                    fresh = e.get("overlap_review", {}).get("fresh")
                    if fresh and len(fresh) == 4:
                        m[27:31] = [float(v) for v in fresh]
                    elif n_src == 2 and len(xs) == 2:
                        en = np.zeros(4, "f")
                        if ov.energy(xs[0], xs[1], en):
                            m[27:31] = en
                    else:
                        m[27:31] = [1.0, 1.0, 1.0, 0.0]

                    qa[:] = qs[0]
                    qb[:] = qs[1] if n_src == 2 else qs[0]
                    if e.get("recent_embedding_f32"):
                        tail_q[:] = np.frombuffer(base64.b64decode(e["recent_embedding_f32"]), "<f4")
                    else:
                        tail_q[:] = qs[0]
                    out_f = np.zeros(n_spk * 52, "f")
                    if love.duet_features(db, qa, qb, tail_q, m, hist, out_f) == 1:
                        feat_mat[:] = out_f.reshape(n_spk, 52)
                        has_feat = True
                else:
                    hist.fill(0)

                feats_list.append(feat_mat)
                qa_list.append(qa)
                qb_list.append(qb)
                tail_list.append(tail_q)
                m_list.append(m)
                recs_meta.append(
                    dict(
                        clip=clip,
                        hop=i,
                        truth=truth,
                        base_labels=base_labels,
                        active=int(e["active"]),
                        n_src=n_src,
                        has_feat=has_feat,
                        room_zero=float(m[2]),
                        room_both=float(m[3]),
                    )
                )
    finally:
        r.close()

    np.savez(
        out_npz,
        labels=np.array(labels),
        db=db,
        feats=np.stack(feats_list),
        qa=np.stack(qa_list),
        qb=np.stack(qb_list),
        tail=np.stack(tail_list),
        meta=np.stack(m_list),
        records_json=np.array(json.dumps(recs_meta)),
    )
    print(f"Cached {meeting_name}: {len(recs_meta)} hops -> {out_npz}", flush=True)


def load_cached(meeting_name, cache_dir):
    p = cache_dir / f"duet_{meeting_name}.npz"
    with np.load(p, allow_pickle=False) as z:
        mt = dict(
            name=meeting_name,
            labels=z["labels"].tolist(),
            db=z["db"].astype("f"),
            feats=z["feats"].astype("f"),
            qa=z["qa"].astype("f"),
            qb=z["qb"].astype("f"),
            tail=z["tail"].astype("f"),
            meta=z["meta"].astype("f"),
            records=json.loads(str(z["records_json"])),
        )
    # If cached before room['zero']/room['overlap'] key fix, populate m[2]/m[3] from
    # already-cached segmentation tail_speech (m[21]) and tail_overlap (m[22]) and recompute Love duet_features.
    if float(np.max(mt["meta"][:, 3])) == 0.0:
        hist = np.zeros(28, "f")
        n_spk = len(mt["labels"])
        for idx, rec in enumerate(mt["records"]):
            m = mt["meta"][idx]
            if rec["n_src"] in (1, 2) and rec["has_feat"]:
                zero = float(np.clip(1.0 - m[21], 0.0, 1.0))
                both = float(np.clip(max(m[20], m[22]), 0.0, 1.0 - zero))
                m[2] = zero
                m[3] = both
                rec["room_zero"] = zero
                rec["room_both"] = both
                out_f = np.zeros(n_spk * 52, "f")
                if love.duet_features(mt["db"], mt["qa"][idx], mt["qb"][idx], mt["tail"][idx], m, hist, out_f) == 1:
                    mt["feats"][idx] = out_f.reshape(n_spk, 52)
            else:
                hist.fill(0)
    return mt


def build_training_matrix(meetings):
    xs, ys = [], []
    for mt in meetings:
        labels = mt["labels"]
        for idx, rec in enumerate(mt["records"]):
            if not rec["has_feat"] or rec["n_src"] != 2:
                continue
            truth_set = set(rec["truth"])
            for i, lab in enumerate(labels):
                xs.append(mt["feats"][idx, i, :51])
                ys.append(1.0 if lab in truth_set else 0.0)
    return np.ascontiguousarray(np.vstack(xs), dtype="f"), np.ascontiguousarray(np.array(ys, dtype="f"))


def fit_weights_in_love(X, y, l2=0.20, lr=0.25, epochs=400):
    avg = X.mean(axis=0).astype("f")
    std = np.maximum(X.std(axis=0), 0.08).astype("f")
    Xn = np.ascontiguousarray(((X - avg) / std).ravel(), dtype="f")
    d = X.shape[1]
    w_std = np.zeros(d + 1, "f")
    vel = np.zeros(d + 1, "f")
    grad = np.zeros(d + 1, "f")
    st = np.zeros(4, "f")
    t0 = time.perf_counter()
    ok = love.gd_logistic_fit(Xn, y, w_std, vel, grad, lr, l2, 0.85, epochs, 1e-4, st)
    fit_ms = (time.perf_counter() - t0) * 1000.0
    assert ok == 1
    w_raw = np.zeros(d + 1, "f")
    w_raw[1:] = w_std[1:] / std
    w_raw[0] = w_std[0] - float(np.dot(w_raw[1:], avg))
    return w_raw, dict(
        fit_ms=round(fit_ms, 3),
        epochs=int(st[0]),
        initial_loss=round(float(st[1]), 5),
        final_loss=round(float(st[2]), 5),
        final_grad_norm=round(float(st[3]), 5),
        n_train_rows=int(len(y)),
        n_pos=int(np.sum(y > 0.5)),
    )


def evaluate_meeting(mt, w_raw, thresholds, replace_db=None, replace_labels=None):
    labels = replace_labels if replace_labels is not None else mt["labels"]
    db = replace_db if replace_db is not None else mt["db"]
    thr = np.array(thresholds, dtype="f")
    out = np.zeros(6, "f")
    hist = np.zeros(28, "f")
    rows = []
    gd_adds = 0
    for idx, rec in enumerate(mt["records"]):
        if replace_db is not None:
            base = []
            feats = None
            if rec["n_src"] == 2 and rec["has_feat"]:
                fbuf = np.zeros(len(labels) * 52, "f")
                if love.duet_features(db, mt["qa"][idx], mt["qb"][idx], mt["tail"][idx], mt["meta"][idx], hist, fbuf) == 1:
                    feats = fbuf.reshape(len(labels), 52)
            else:
                hist.fill(0)
        else:
            base = list(rec["base_labels"])
            feats = mt["feats"][idx] if rec["has_feat"] else None

        chosen = list(base)
        active = rec["active"]
        if feats is not None and rec["n_src"] == 2:
            dec = love.duet_score(
                np.ascontiguousarray(feats.ravel(), dtype="f"),
                w_raw,
                rec["room_zero"],
                rec["room_both"],
                thr,
                out,
            )
            if dec == 2:
                pair = sorted([labels[int(out[0])], labels[int(out[1])]])
                if set(base) <= set(pair) and len(base) < 2:
                    chosen = pair
                    active = max(active, 2)
                    gd_adds += 1

        rows.append(
            dict(
                labels=chosen,
                truth=[] if replace_db is not None else rec["truth"],
                active=active,
                gallery=labels,
            )
        )
    return summarize(rows), gd_adds


def fit_and_eval(cache_dir):
    train_mts = [load_cached("ICSI-Bed003", cache_dir), load_cached("ICSI-Bro004", cache_dir)]
    test_mt = load_cached("ICSI-Bns001", cache_dir)

    X_tr, y_tr = build_training_matrix(train_mts)
    w_raw, fit_info = fit_weights_in_love(X_tr, y_tr, l2=0.05, lr=0.25, epochs=500)

    base_rows = [
        dict(labels=rec["base_labels"], truth=rec["truth"], active=rec["active"], gallery=test_mt["labels"])
        for rec in test_mt["records"]
    ]
    base_score = summarize(base_rows)

    # Select conservative thresholds strictly on TRAIN meetings + BOTH train stranger controls
    # (require strictly non-negative logits s_min >= 0.6, w_min >= 0.0 and ZERO stranger false promotions!).
    best_thr = [1.4, 0.4, 0.40, 0.15]
    best_obj = -1e9
    bed_stranger_db = train_mts[1]["db"]
    bed_stranger_labels = [f"u{i}" for i in range(len(bed_stranger_db))]
    bro_stranger_db = train_mts[0]["db"]
    bro_stranger_labels = [f"v{i}" for i in range(len(bro_stranger_db))]
    for s_min in (0.6, 0.8, 1.0, 1.4, 1.8):
        for w_min in (0.0, 0.2, 0.4, 0.6, 0.8):
            for b_min in (0.25, 0.40, 0.55):
                thr = [s_min, w_min, b_min, 0.15]
                _, st0_adds = evaluate_meeting(
                    train_mts[0], w_raw, thr, replace_db=bed_stranger_db, replace_labels=bed_stranger_labels
                )
                _, st1_adds = evaluate_meeting(
                    train_mts[1], w_raw, thr, replace_db=bro_stranger_db, replace_labels=bro_stranger_labels
                )
                if st0_adds > 0 or st1_adds > 0:
                    continue
                tr0_s, _ = evaluate_meeting(train_mts[0], w_raw, thr)
                tr1_s, _ = evaluate_meeting(train_mts[1], w_raw, thr)
                both = tr0_s["both_labels"] + tr1_s["both_labels"]
                false = tr0_s["false_labels"] + tr1_s["false_labels"]
                obj = both * 3 - false * 2
                if obj > best_obj:
                    best_obj = obj
                    best_thr = thr

    gd_score, gd_adds = evaluate_meeting(test_mt, w_raw, best_thr)
    stranger_db = train_mts[1]["db"]
    stranger_labels = [f"stranger_{i}" for i in range(len(stranger_db))]
    bns_stranger_score, bns_stranger_adds = evaluate_meeting(
        test_mt, w_raw, best_thr, replace_db=stranger_db, replace_labels=stranger_labels
    )

    weights_doc = dict(
        trained_on=["ICSI-Bed003 (overlap)", "ICSI-Bro004 (overlap)"],
        held_out_eval="ICSI-Bns001 (fixed + overlap)",
        solver="core/optimize.blood:voice_gd_logistic_fit",
        thresholds=dict(strong_min=best_thr[0], weak_min=best_thr[1], both_min=best_thr[2], zero_max=best_thr[3]),
        fit=fit_info,
        weights=[round(float(v), 6) for v in w_raw],
    )
    (ROOT / "models" / "duet_gd.json").write_text(json.dumps(weights_doc, indent=2) + "\n")

    report = dict(
        train_meetings=["ICSI-Bed003 (overlap)", "ICSI-Bro004 (overlap)"],
        held_out_test="ICSI-Bns001 (fixed + overlap, 160 windows)",
        love_gd_fit=fit_info,
        selected_thresholds_from_train_only=best_thr,
        held_out_love_overlap_baseline=base_score,
        held_out_love_overlap_plus_gd_duet=gd_score,
        gd_pair_promotions_on_bns001=gd_adds,
        counterfactual_unrelated_gallery_false_promotions=bns_stranger_adds,
        counterfactual_unrelated_gallery_false_labels=bns_stranger_score["false_labels"],
    )
    (ROOT / "results" / "wsl_gd_pairs.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--extract", type=str)
    p.add_argument("--clips", nargs="+", default=["overlap"])
    p.add_argument("--fit-eval", action="store_true")
    a = p.parse_args()
    cache = ROOT / "work" / "cache"
    if a.extract:
        extract_and_cache(a.extract, a.clips, cache)
    if a.fit_eval:
        fit_and_eval(cache)
