"""Adapter for the Love overlap module promoted into libvoice. Cross-platform."""
import ctypes as c
import numpy as np
import native as love

def bind(lib, method, args):
    fn = getattr(lib, 'voice_overlap_' + method)
    fn.restype = c.c_int32
    fn.argtypes = args
    def call(*vs):
        raw = []
        for v in vs:
            if isinstance(v, np.ndarray):
                raw.extend((v, v.size))
            else:
                raw.append(v)
        rc = fn(*raw)
        if lib.blood_last_trap_code():
            raise ValueError('overlap core error')
        return rc
    return call

lib = love.lib
fall = bind(lib, 'fall', [love.f, love.f] + love.buf)
plan = bind(lib, 'plan', [love.i, love.i, love.f, love.f, love.f] + love.buf)
pair = bind(lib, 'pair', love.buf * 3)
energy = bind(lib, 'energy', love.buf * 3)
stale = bind(lib, 'stale', [love.f] * 5)
anchor = bind(lib, 'anchor', [love.i, love.i, love.f, love.f])
confirm = bind(lib, 'confirm', [love.f] * 3)
carry = bind(lib, 'carry', [love.f, love.i, love.f, love.f, love.f])
transition = bind(lib, 'transition', love.buf * 3 + [love.f] * 3)

class OverlapReview:
    def __init__(self):
        self.levels = np.zeros(2, 'f')
        self.memory = np.zeros(6, 'f')
        self.posterior = np.zeros(3, 'f')
        self.strength = np.zeros(4, 'f')
        self.reset()

    def reset(self):
        self.levels[:] = (-200., 0.)
        self.falling = False
        self.memory[:] = (0., 0., 2000., 0., 0., 0.)
        self.request = None
        self.decision = 0
        self.available = False
        self.hits = None
        self.pair_ok = False
        self.timing = {}

    def prepare(self, job, weights):
        self.request = (job, weights)
        self.decision = 0
        self.available = False
        self.hits = None
        self.pair_ok = False
        self.timing = {}

    def select(self, status, ms):
        if self.request is None:
            return 0
        job, weights = self.request
        self.request = None
        try:
            f, _ = job.result()
            if f is None or love.room_vote(f, weights, self.posterior) < 0:
                self.reset()
                return 0
            self.vad = float(f[0])
            self.decision = plan(status, ms, self.posterior[0], self.posterior[2], self.vad, self.memory)
            if self.decision < 0:
                self.reset()
                return 0
            self.falling = bool(fall(f[5], self.vad, self.levels))
            self.available = True
            self.timing = dict(plan=self.decision, history_ms=ms, falling=self.falling)
            return self.decision
        except Exception:
            self.reset()
            return 0

    def observe(self, hits, lanes):
        if not self.available or not len(lanes):
            return
        if not energy(lanes[0], lanes[-1], self.strength):
            self.available = False
            return
        self.classify(hits)

    def classify(self, hits):
        if len(hits) == 2:
            self.hits = (hits[0][1], hits[1][1])
            self.pair_ok = bool(pair(hits[0][1], hits[1][1], self.strength))
        self.timing.update(fresh=[round(float(n), 4) for n in self.strength], pair_ok=self.pair_ok)

    def apply(self, e):
        if not self.available or not e['lanes']:
            return
        audit = e['overlap_review'] = self.timing
        lanes = e['lanes']
        edge = 0
        if len(lanes) == 2 and self.hits is not None:
            if self.decision:
                e['offer'] = 0
            keys = {l['identity'] for l in lanes if l['identity'] is not None}
            proposed = {l['nearest'][0]['id'] for l in lanes if l['nearest']}
            recent = [l.get('recent_top_pct', -100) / 100 for l in lanes]
            if len(proposed) == 2 and keys <= proposed and self.decision != 1:
                edge = transition(*self.hits, self.strength, self.posterior[2], *recent)
                if edge:
                    audit['transition'] = edge
                if keys and edge in (3, 4):
                    lane = lanes[4 - edge]
                    best = lane['nearest'][0]
                    if lane['identity'] is None and best['id'] not in keys:
                        lane.update(identity=best['id'], reason='handoff', match_source='handoff',
                                    matched_similarity_pct=best['similarity_pct'])
                        e['offer'] = 0
                        e['active'] = max(1, e['active'])
            backed = self.pair_ok and (
                anchor(self.decision, len(keys), *recent)
                or (not self.decision and len(keys) == 1 and confirm(self.posterior[2], *recent))
            )
            if len(proposed) == 2 and keys <= proposed and (backed or (edge == 5 and len(keys) == 1)):
                e['offer'] = 0
                if self.decision == 2:
                    self.memory[4] = 1.0
                for l in lanes:
                    best = l['nearest'][0]
                    l.update(identity=best['id'], reason='fresh_pair', match_source='fresh_pair',
                             matched_similarity_pct=best['similarity_pct'])
                e['active'] = 2
                audit['pair_applied'] = True
            elif self.decision == 1:
                # Without a supported pair retain the original pending state.
                e.update(lanes=[], route='pending', active=0, lane_rms=[])
                audit['pending'] = True
                return
        risk = carry(self.memory[2], audit.get('history_ms', e['window_ms']), self.posterior[2], self.vad, self.posterior[0])
        for j, l in enumerate(lanes):
            if l['identity'] is None:
                continue
            why = stale(self.posterior[0], self.vad, self.strength[j], self.strength[2 + j], self.posterior[2])
            if why == 1 and not self.falling:
                why = 0
            if edge in (1, 2) and edge == j + 1:
                why = 4
            if risk and len(lanes) == 2 and max(self.strength[:2]) >= 0.5 and not audit.get('pair_applied'):
                why = 3
            if why:
                l.update(withheld_identity=l['identity'], identity=None, reason='expired', freshness_veto=why)
                e['offer'] = 0
                audit['withheld'] = True
