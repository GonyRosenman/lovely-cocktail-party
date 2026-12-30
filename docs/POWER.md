# Lovely Cocktail Party 1.4 on Apple silicon

[Native app](../README.md) · [Run summaries](../results/resources.json) · [Requirement map](../Map/review.json) · [Name and sample controls](NAMES.md)

## Operating limits

- At rest, the recognition worker reads the local gallery without creating inference sessions. Start prepares the models before capture. Stop releases the model references and executor. The current accepted samples and temporary tracks stay available for save or review.
- A single application can hold the live lease. Capture takes precedence over lab work. A second test is declined without a queue. Clicking the running lab action requests cancellation. Waiting for a blocked worker cannot silently start a second test.
- [Love](../core/resources.blood) selects the worker counts and the test abort conditions. One executor, one CAM++ caller, a two-thread ReDimNet session, single-threaded segmentation and a single-threaded short comparison share the work. The short comparison can run during two-way separation. ONNX inter-op parallelism and spin waits are disabled. There may be additional sleeping system threads.
- The [test supervisor](../resource_guard.py) samples roughly every 120 ms. It ends the test on a sample above 335% CPU, resident memory above 2,048 MiB, cancellation, a live lease or a timeout. This is a sampled trip point. Shorter spikes can escape observation. CPU is reported as 100% per logical core. The supervisor adds its process, the test tree and detected open project app processes. Shared pages can count twice. The numbers exclude unrelated programs. The live window keeps recording under load. It never changes device gain to reduce compute.
- The native worker writes CPU and resident memory readings for the app and worker to the local event journal. The [recording index](../review.py) includes the last cumulative reading and the count of gap events on new recordings. There is no periodic meter on idle windows.
- The [Love separator](../core/separator.blood) keeps the original FP32 parameters. [External components and rationale](SOURCES.md) cover vector operations, ONNX, macOS capture and the process adapter. Model identity, thresholds and scoring are unchanged. Tiny numerical differences from reduction order are possible.


## Evidence from the same meeting

Each test uses ICSI Bns001 in conference mode with diagnostics, a six-speaker gallery from the public meeting and mono 16 kHz input. The two clips run for 20 seconds each. One result is due every 250 ms. No private identity, recording or device was used in these tests. [Audio provenance and earlier runs](RESTART.md) and [summary JSON](../results/resources.json) are available locally.

| Signed engine, same timing script | Regular p50 / p95 | Overlap clip p50 / p95 | Over 250 ms |
| --- | ---: | ---: | ---: |
| Archived 1.2.1, lighter load | 65 / 167 ms | 148 / 189 ms | 0 / 160 |
| Archived 1.2.1, with another job | 94 / 251 ms | 211 / 293 ms | 23 / 160 |
| 1.4, one VoiceLab test | 109 / 251 ms | 188 / 236 ms | 6 / 160 |

The old low-load timing was faster. Relative to that archive, 1.4 has a latency regression. These are processing times, excluding device capture, time needed to accumulate enough speech, queueing and drawing. The signed 1.4 test averaged 225% CPU, peaked at 281% and used 489 MiB peak RSS. The archive has no matched aggregate CPU or RSS samples. We did not run a high-thread legacy binary. System load from unrelated applications varied.

### Real-time delivery in the 1.4 replay

| Clip | Input | Processing p95 | Arrival to result p95 | Responses over 250 ms |
| --- | ---: | ---: | ---: | ---: |
| Regular | 320,000 samples | 191 ms | 196 ms | 0 / 80 |
| Overlap | 320,000 samples | 262 ms | 288 ms | 7 / 80 |

Paced playback used 123% mean CPU, 287% sampled peak and 513 MiB peak RSS across the test and supervisor. The isolated engine started at 60 MiB and retained 371 MiB after stop in this run. The app window was closed. The separate unpaced replay with cached profiles had p95 of 179 and 239 ms, with three slow frames. The clocks and enrollment options differ between the signed, paced and cached runs.

Each replay checked all 160 sequence numbers, one 4,000-sample block per result, elapsed sample time and gap flags. All 640,000 samples were processed. This tests the recognition stream. It does not simulate live hardware loss or the entire native input queue. The native test separately checked exact PCM continuity across an injected two-channel switch, plus recording index idempotence.

### Attribution

The same 160 active counts and displayed name sets matched their archived values in every window. This comparison does not imply correct attribution. It also does not check every confidence value, the temporary anonymous IDs or the initial time to recognize a person.

| Ground truth measure | Archive | 1.4 |
| --- | ---: | ---: |
| Correct number active | 117 / 160 | 117 / 160 |
| Count and complete name set correct | 100 / 160 | 100 / 160 |
| Correct individual names | 107 / 135 | 107 / 135 |
| Extra name assignments | 30 | 30 |
| Missing name assignments | 28 | 28 |
| Both speakers counted during true overlap | 17 / 22 | 17 / 22 |
| Both names correct during true overlap | 8 / 22 | 8 / 22 |
| Silent windows correctly called silent | 17 / 47 | 17 / 47 |

All annotated speakers in these clips were represented in the gallery. The 30 incorrect assignments cannot be interpreted as a false-accept rate on unknown visitors. The previous [unseen and absent speaker tests](TURNS.md) still matter. A guaranteed zero error rate, every room, distance change, unknown visitor, hardware microphone combination and reliable live deadlines remain unverified.


## Isolating the change in separation

This smaller control uses the first 18 consecutive windows of the same overlap clip. Both runs used the new thread limits, model files, cached gallery, paired encoder and playback harness. Only the separator changed. The runs were sequential and external work on the computer was uncontrolled.

| Metric | Bounded ONNX | Love and Accelerate |
| --- | ---: | ---: |
| CPU time inside frame processing | 11.46 s | 6.23 s |
| Aggregate average / peak CPU | 205.5% / 272.1% | 203.3% / 277.2% |
| Peak sum of RSS | 602 MiB | 461 MiB |
| p50 / p95 | 323 / 422 ms | 173 / 202 ms |
| Late windows | 12 / 18 | 0 / 18 |
| Changed counts or names vs archive | 0 | 0 |

The new path used 46% less processing CPU time and 23% less peak RSS in this control. Peak CPU percentage was slightly higher. The gain concerns this short control only. The original ONNX separator remains a fallback. A separate PCM comparison on 16,000, 20,825, 32,000 and 40,000 samples gave relative L2 differences below 0.009%. The new encoder batches the two separated channels from one timestamp, with independent batch entries. It does not wait for the next block.

Before batching, heavy unrelated builds coincided with an overlap response p95 of 2,609 ms. A subsequent run gave 864 ms, with 45 late responses. The paired path gave 288 ms with seven late responses. These are observations at different system loads. In a separate short pair of serial encoder trials, CPU work fell but p95 rose from 922 to 1,010 ms as the Mac reached saturation. Tests paused when the computer was saturated. Disabling the Red model memory arena raised the 18-window peak to 859 MiB. Enabling memory-pattern caching used 478 MiB without a measurable latency gain. Neither was retained. A temporary scheduling-priority experiment also failed to improve delivery and is disabled.

## Shutdown and verification

- At first inspection the earlier heavy jobs had already ended. There was no queued project comparison to cancel. The owner had reported peaks around 706%, 689%, 539% and 1,079% for concurrent work. Those reports are separate from the matched control above.
- Four idle app copies and their workers summed to 2,690 MiB at 0% in the initial samples. After checking for active recordings, the three older idle copies were quit normally. The remaining 1.3 app and worker used 351 MiB at 0%. They subsequently exited without intervention. No window was reopened. No private database, recording or older app bundle was removed.
- The supervisor stopped one compiler run at 356% with zero surviving children. Limited compilation later peaked at 98%. An exit race occurred after producing the desktop binary. A separate compiler child changed process group and stayed suspended. That owned child was resumed, and the limiter now targets individual owned compiler processes. A new compiler probe passed. The complete compiler suite has not been rerun with the final pacing implementation.
- The Love suites passed 22 core and four desktop tests. All five profile lifecycle tests passed. The signed app passed the injected-channel and isolated-gallery checks, including removal of a name, separate sample deletion, startup failure recovery and the live lease. The meter was exercised with a simulated live session. A normal window plus a physical microphone was not measured.
- Repeated supervisor checks left no child after success, nonzero exit, timeout, interrupt or termination, even with a nested child ignoring termination. The simultaneous second request returned busy with no queue. This cannot guarantee cleanup after an uncatchable kill of the supervisor itself or for commands launched independently outside this project.

[Persistent project guidance](../AGENTS.md) · [Supervisor checks](../resource_checks.py) · [Paced harness](../resource_check.py) · [Same-script timing](../latency_check.py) · [Separation check](../separator_check.py)

