"""Shadow GD verification harness for fire17/lovely-cocktail-party#1.

Evaluates the unified live_room.py / gd_pair_eval.py duet feature history,
internal recent-embedding passing (diagnostics on vs off parity), withheld/pending/
expired identity guard, dual-clock telemetry (compute vs scheduled deadline + gaps/
dropped samples), separate-room generalization, and missing-speaker galleries.
"""
import argparse
import json
import struct
import time
from collections import Counter
from pathlib import Path

import resource_guard

resource_guard.enter()

import numpy as np

from live_room import Room, love, read
from meetings import summarize

ROOT = Path(__file__).resolve().parent


def load_gallery(room, folder, cache_dir, omit_speaker=None):
    meta = json.loads((folder / "case.json").read_text())
    cache_dir.mkdir(parents=True, exist_ok=True)
    refs_cache = cache_dir / f"{folder.name}_gallery.npz"
    if refs_cache.exists():
        with np.load(refs_cache) as b:
            labels, counts, db = list(b["labels"]), list(b["counts"]), b["db"]
    else:
        tmp = Room(":memory:")
        try:
            for ref in meta["refs"]:
                try:
                    tmp.engine.enroll(ref["speaker"], [read(folder / ref["path"])])
                except ValueError:
                    continue
            labels, counts, db = list(tmp.main.labels), list(tmp.main.counts), tmp.main.db.copy()
        finally:
            tmp.close()
        np.savez(refs_cache, labels=np.array(labels), counts=np.array(counts), db=db)
    for label, n, c in zip(labels, counts, db):
        if omit_speaker is not None and str(label) == str(omit_speaker):
            continue
        room.main.conn.execute("INSERT INTO voices_v1 VALUES(?,?,?,0)", (str(label), int(n), c.tobytes()))
    room.main.conn.commit()
    room.main.load()
    return meta


def pick_most_active_overlap_speaker(meta, gallery_labels):
    counts = Counter()
    gset = set(gallery_labels)
    for ex in meta["examples"]:
        if ex["kind"] not in ("fixed", "overlap"):
            continue
        for truth in ex["truth"]:
            present = [s for s in truth if s in gset]
            if len(present) >= 2:
                for s in present:
                    counts[s] += 1
    if not counts:
        return gallery_labels[0]
    return counts.most_common(1)[0][0]


def run_room_eval(folder, clips, cache_dir, *, diagnostics=True, pace=False, yield_s=0.06,
                  use_duet_gd=False, duet_gd_shadow=True, omit_speaker=None):
    progress = love.bind("progress", [love.i] * 4)
    r = Room(":memory:", review_overlap=True, use_duet_gd=use_duet_gd, duet_gd_shadow=duet_gd_shadow)
    try:
        meta = load_gallery(r, folder, cache_dir, omit_speaker=omit_speaker)
        gallery = list(r.main.labels)
        clips_out = {}
        all_base_rows = []
        all_shadow_rows = []
        all_hops = []
        for clip in clips:
            desc = next(s for s in meta["examples"] if s["kind"] == clip)
            pcm = read(folder / desc["path"])
            r.command(dict(op="begin", source="mic", conference=True, diagnostics=diagnostics))
            n = len(pcm) // 4000
            runtime = []
            response = []
            base_rows = []
            shadow_rows = []
            hop_records = []
            gaps = 0
            dropped = 0
            t0 = time.monotonic()
            for i in range(n):
                schedule = t0 + i * 0.25
                if pace:
                    time.sleep(max(0.0, schedule - time.monotonic()))
                elif yield_s > 0:
                    time.sleep(yield_s)
                x = pcm[i * 4000 : (i + 1) * 4000]
                tick = time.monotonic()
                e = r.feed(
                    struct.pack("<II", i + 1, 0) + x.astype("<f4").tobytes(),
                    scheduled_at=(schedule if pace else None),
                )["event"]
                elapsed = time.monotonic()
                assert "recent_error" not in e and "duet_gd_error" not in e and e["room"]["available"]
                assert progress(i + 1, e["audio_ms"], int(e.get("dropped", 0)), int(e["gap"])) == 1
                gaps += int(bool(e.get("gap")))
                dropped += int(e.get("dropped", 0))
                runtime.append(round((elapsed - tick) * 1000.0, 2))
                response.append(round((elapsed - (schedule if pace else tick)) * 1000.0, 2))
                labels = sorted(l["identity"] for l in e["lanes"] if l["display"] and l["identity"] is not None)
                sh = e.get("duet_gd_shadow")
                sh_labels = list(labels)
                sh_active = int(e["active"])
                if sh and sh.get("eligible") and duet_gd_shadow:
                    sh_labels = sorted(sh["pair"])
                    sh_active = max(sh_active, 2)
                b_row = dict(labels=labels, truth=desc["truth"][i], active=int(e["active"]), gallery=gallery)
                s_row = dict(labels=sh_labels, truth=desc["truth"][i], active=sh_active, gallery=gallery)
                base_rows.append(b_row)
                shadow_rows.append(s_row)
                all_base_rows.append(b_row)
                all_shadow_rows.append(s_row)
                hop_rec = dict(
                    clip=clip,
                    hop=i,
                    audio_ms=int(e["audio_ms"]),
                    truth=desc["truth"][i],
                    labels=labels,
                    active=int(e["active"]),
                    shadow_labels=sh_labels,
                    shadow=sh,
                )
                hop_records.append(hop_rec)
                all_hops.append(hop_rec)
            telem = r.telemetry()
            clips_out[clip] = dict(
                hops=n,
                gaps=gaps,
                dropped_samples=dropped,
                compute_p95_ms=round(float(np.percentile(runtime, 95)), 2),
                compute_over_budget_hops=sum(v > 250.0 for v in runtime),
                scheduled_p95_ms=round(float(np.percentile(response, 95)), 2) if pace else None,
                scheduled_deadline_misses=sum(v > 250.0 for v in response) if pace else None,
                baseline_score=summarize(base_rows),
                shadow_gd_score=summarize(shadow_rows),
                shadow_proposals=[h for h in hop_records if h["shadow"] is not None],
                love_telemetry=telem,
            )
        r.command({"op": "stop"})
        return dict(
            meeting=folder.name,
            gallery=gallery,
            omitted_speaker=omit_speaker,
            diagnostics=diagnostics,
            paced=pace,
            use_duet_gd=use_duet_gd,
            duet_gd_shadow=duet_gd_shadow,
            combined_baseline_score=summarize(all_base_rows),
            combined_shadow_gd_score=summarize(all_shadow_rows),
            eligible_promotions=[
                dict(clip=h["clip"], hop=h["hop"], audio_ms=h["audio_ms"], truth=h["truth"],
                     base=h["labels"], proposed=h["shadow"]["pair"])
                for h in all_hops
                if h["shadow"] and h["shadow"].get("eligible")
            ],
            blocked_by_withheld=[
                dict(clip=h["clip"], hop=h["hop"], audio_ms=h["audio_ms"], truth=h["truth"],
                     base=h["labels"], proposed=h["shadow"]["pair"],
                     blocked_ids=h["shadow"].get("blocked_ids"),
                     blocked_lanes=h["shadow"].get("blocked_lanes"),
                     blocked_hop=h["shadow"].get("blocked_hop"))
                for h in all_hops
                if h["shadow"] and h["shadow"].get("blocked_by_withheld")
            ],
            clips=clips_out,
            hops=all_hops,
        )
    finally:
        r.close()


def compare_diag_parity(res_on, res_off):
    assert len(res_on["hops"]) == len(res_off["hops"])
    diffs = []
    for a, b in zip(res_on["hops"], res_off["hops"]):
        if (
            a["labels"] != b["labels"]
            or a["active"] != b["active"]
            or a["shadow_labels"] != b["shadow_labels"]
            or a["shadow"] != b["shadow"]
        ):
            diffs.append(dict(clip=a["clip"], hop=a["hop"], audio_ms=a["audio_ms"], on=a, off=b))
    return dict(total_hops=len(res_on["hops"]), mismatches=len(diffs), sample_diffs=diffs[:5])


def strip_hops(res):
    return {k: v for k, v in res.items() if k != "hops"}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["single", "diag_parity", "separate_room", "missing_speaker"], required=True)
    p.add_argument("--meeting", required=True)
    p.add_argument("--clips", nargs="+", default=["fixed", "overlap"])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--omit-speaker", type=str, default=None)
    p.add_argument("--auto-omit-overlap", action="store_true")
    p.add_argument("--pace", action="store_true")
    p.add_argument("--use-duet-gd", action="store_true")
    p.add_argument("--no-shadow", dest="shadow", action="store_false")
    p.add_argument("--no-diagnostics", dest="diagnostics", action="store_false")
    p.add_argument("--yield-s", type=float, default=0.05)
    p.set_defaults(shadow=True, diagnostics=True)
    a = p.parse_args()
    folder = ROOT / "work" / "meetings" / a.meeting
    cache = ROOT / "work" / "cache"

    if a.mode == "single":
        omit = a.omit_speaker
        if a.auto_omit_overlap and omit is None:
            meta = json.loads((folder / "case.json").read_text())
            tmp = Room(":memory:")
            try:
                load_gallery(tmp, folder, cache)
                all_labels = list(tmp.main.labels)
            finally:
                tmp.close()
            omit = pick_most_active_overlap_speaker(meta, all_labels)
        out_doc = run_room_eval(
            folder,
            a.clips,
            cache,
            diagnostics=a.diagnostics,
            pace=a.pace,
            yield_s=a.yield_s,
            use_duet_gd=a.use_duet_gd,
            duet_gd_shadow=a.shadow,
            omit_speaker=omit,
        )
    elif a.mode == "diag_parity":
        on_sh = run_room_eval(folder, a.clips, cache, diagnostics=True, pace=True, duet_gd_shadow=True)
        off_sh = run_room_eval(folder, a.clips, cache, diagnostics=False, pace=False, yield_s=0.05, duet_gd_shadow=True)
        parity_shadow = compare_diag_parity(on_sh, off_sh)
        on_act = run_room_eval(folder, ["overlap"], cache, diagnostics=True, pace=False, yield_s=0.05, use_duet_gd=True, duet_gd_shadow=False)
        off_act = run_room_eval(folder, ["overlap"], cache, diagnostics=False, pace=False, yield_s=0.05, use_duet_gd=True, duet_gd_shadow=False)
        parity_active = compare_diag_parity(on_act, off_act)
        sh_ov_labels = [h["shadow_labels"] for h in on_sh["hops"] if h["clip"] == "overlap"]
        act_ov_labels = [h["labels"] for h in on_act["hops"]]
        shadow_vs_active_mismatches = sum(x != y for x, y in zip(sh_ov_labels, act_ov_labels))
        out_doc = dict(
            mode=a.mode,
            meeting=a.meeting,
            diagnostics_parity_shadow=parity_shadow,
            diagnostics_parity_active_overlap=parity_active,
            shadow_vs_active_overlap_mismatches=shadow_vs_active_mismatches,
            paced_diagnostics_on=strip_hops(on_sh),
        )
    elif a.mode == "separate_room":
        on_sh = run_room_eval(folder, a.clips, cache, diagnostics=True, pace=True, duet_gd_shadow=True)
        off_sh = run_room_eval(folder, a.clips, cache, diagnostics=False, pace=False, yield_s=0.05, duet_gd_shadow=True)
        parity_shadow = compare_diag_parity(on_sh, off_sh)
        out_doc = dict(
            mode=a.mode,
            meeting=a.meeting,
            diagnostics_parity_shadow=parity_shadow,
            paced_diagnostics_on=strip_hops(on_sh),
        )
    elif a.mode == "missing_speaker":
        meta = json.loads((folder / "case.json").read_text())
        tmp = Room(":memory:")
        try:
            load_gallery(tmp, folder, cache)
            all_labels = list(tmp.main.labels)
        finally:
            tmp.close()
        omit = a.omit_speaker or pick_most_active_overlap_speaker(meta, all_labels)
        res = run_room_eval(folder, a.clips, cache, diagnostics=False, pace=False, yield_s=0.05,
                            duet_gd_shadow=True, omit_speaker=omit)
        out_doc = dict(mode=a.mode, meeting=a.meeting, omitted_speaker=omit, result=strip_hops(res))

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out_doc, indent=2) + "\n")
    print(f"Saved {a.mode} ({a.meeting}) -> {a.out}", flush=True)
