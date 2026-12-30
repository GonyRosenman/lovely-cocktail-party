# Independent 700 ms review experiment

This directory is an experiment. It contains no microphone recordings or writes to the app. The scores below describe this exact Love rule, which can differ from any integrated variant.

## Reproduction

With the same public meeting fixtures and caches, set LOVE_BIN to the local Love compiler, then run these commands inside work/fresh-agent.

```sh
sh build.sh
python3 -B prepare.py
python3 -B replay.py
python3 -B smoke.py
```

The decision is in core/near.blood. The adapter in near.py combines gallery dot products, mixed and lane margins, relative source level, the original displayed label and the room estimate. It returns at most two suggestions with distinct source indices. A weaker match requires another, independently supported name. The adapter leaves the current labels, recording and profile store unchanged.

For evidence, see near-results.json for split and meeting scores, near-windows.jsonl for original and proposed names and times, and smoke.json for incremental timing. The other model sweeps are exploratory scratch runs. They include different thresholds and partial datasets.

## Replay audit

All original displayed names were recreated exactly on 6,400 cached ticks. The extra fingerprint uses the previous 700 ms of unseparated audio ending on each tick, with less at clip start. It has no future audio. The comparison keeps the baseline room count, enforcing a floor of the total displayed names for each variant. It does not rerun separation or tracking. No names are fed back into enrollment.

On 4,800 ticks outside the app's original five calibration meetings, correct names increased from 1,281 to 1,357 and incorrect names fell from 234 to 139. The proposal would remove **100 correct and 106 wrong** assignments and introduce **176 correct and 11 wrong** assignments. In two meetings the total number of correct names fell. The undercount rose from 993 to 1,023 ticks. The proposal returned two names on 31 ticks, both exactly correct on 20 of 651 eligible two-speaker ticks. Eight proposed pairs included someone absent. Three included two active speakers among more than two.

On frames with only unregistered speakers, mistaken displays fell from 13 to 9 of 420. A harsher test removed all current speakers from each tick's gallery, retaining at least one other room participant. Errors fell from 98 to 51 of 3,076. On the subset with one unchanged withheld speaker over four consecutive 250 ms annotations, errors fell from 9 to 2 of 1,197. With a different AMI team's four-person gallery, both versions had no false displays in 3,711 voiced ticks. The gallery-removal tests use annotations only to define the negative trials. They cannot estimate the rate of mistakes per person, session or hour.

## Limitations

* These are comparisons on known fixtures. Thresholds were selected after looking at outcomes, people recur in AMI, and consecutive ticks share audio. There is no untouched validation set in this experiment.
* The mixed fingerprint may favor the louder talker, include the preceding speaker during changes, or combine two people. It cannot independently separate people. The two embeddings and two windows share signal and model families. Treat scores as similarities.
* The same-room gallery includes only one to seven profiles. The live helper abstains outside that range. It does not solve anonymous clustering, phone distance, Hebrew speech, or three or more simultaneous names.
* The smoke test checks five ticks from the overlap clip in each meeting. It reruns the short fingerprint and Love decision for 98 active ticks with no discrepancies in 100 checks. The final run took 21.3 ms median and 26.2 ms p95 extra on active checks. CPU load changes timings. This excludes the original pipeline, capture, queueing, and wall time to first identification.
* Preserve the independent anchor if sources collide. Treat room features as auxiliary and fail open on missing or invalid input. Capture the original labels separately and avoid automatic updates to the database. Keep these results advisory until verified with disjoint speakers and continuous sessions.
