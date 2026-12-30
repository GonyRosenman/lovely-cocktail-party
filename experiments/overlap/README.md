# VoiceLab overlap experiment

The source patch is ready for review. I left it disabled in the default constructor and did not install it. The current results fall short of zero false positives, particularly in meetings with unfamiliar voices and during annotated silence.

## Two public ICSI-Bns001 clips

The original and candidate engines processed the same 640,000 samples of public 16 kHz conference audio using six enrolled voices. One 20-second clip is labeled fixed and the other overlap. Each row counts 250 ms windows or individual speaker labels. The 22 overlap windows represent 5.5 seconds of audio, with adjacent windows from the same exchanges. This material informed development.

| Measure | Bounded 1.4 | Merged candidate |
|---|---:|---:|
| Both names correct in overlap | 8 / 22 | 17 / 22 |
| Correct count during overlap | 17 / 22 | 19 / 22 |
| Correct count, all windows | 117 / 160 | 123 / 160 |
| Correct count and exact names | 100 / 160 | 113 / 160 |
| Correct speaker labels | 107 / 135 | 119 / 135 |
| Missed speaker labels | 28 | 16 |
| Extra names on speech | 5 | 0 |
| Extra names in labeled silence | 25 | 22 |
| Quiet windows with zero speakers | 17 / 47 | 20 / 47 |
| First correct pair in overlap clip, audio consumed | 1,000 ms | 500 ms |
| First correct pair in fixed clip, audio consumed | Never | 2,750 ms |

Including the arrival of audio and processing, the first pair in the paced overlap clip took approximately 557 ms from clip start, down from 1,100 ms. All 160 name and count decisions matched between paced and unpaced runs of the same build.

The remaining missed pair windows end at 2.50 s in fixed and 3.75, 5.25, 5.50 and 6.25 s in overlap. The previous version that gave only 15 extra names on the two clips also lost correct names in other rooms. I kept the more conservative version. All mismatches against the published labels count, including short pauses.

### Unfamiliar speakers

On the unpaced replays I replaced or reduced the gallery in memory and repeated the identity calculation on the recorded fingerprints. The original-gallery control reproduced all 160 decisions in both builds. The unrelated gallery produced zero names in 160 windows on each build. Removing the only speaker present gave 4 wrong names in 91 trials on 1.4 and zero in the candidate. With one speaker of a pair removed, both produced zero unrelated names in 44 trials. The remaining enrolled speaker was retained 21 times on 1.4 and 18 on the candidate. This loss is a limitation. These probes fix the acoustic path, including input-length choices. They are not 91 independent people or a bound on the true rate of false recognition.

In an additional full replay of the overlap clip I removed public speaker 6 before the first hop. The candidate produced zero false names in the 12 windows with only an unknown speaker, and nine extra names in labeled silence.

### Timings

Each paced run used the same feed interface and 250 ms arrival schedule, with no counterfactual probes. Processing time starts when the hop is available. Scheduled response also includes any backlog. Neither includes waiting for the audio itself, microphone drivers or UI rendering. The unpaced validation included the extra gallery probes. No microphone was opened.


| Measurement | Bounded 1.4 | Merged candidate |
|---|---:|---:|
| Paced fixed, processing p95 | 168.25 ms | 158.52 ms |
| Paced fixed, scheduled response p95 | 173.23 ms | 163.55 ms |
| Paced overlap, processing p95 | 171.11 ms | 165.20 ms |
| Paced overlap, scheduled response p95 | 175.56 ms | 169.39 ms |
| Paced responses over 250 ms | 1 / 160 | 0 / 160 |
| Dropped audio hops | 0 / 160 | 0 / 160 |
| Paced CPU, average / peak | 107.9% / 285.91% | 105.4% / 291.15% |
| Paced maximum resident memory | 480.86 MiB | 447.70 MiB |
| Unpaced CPU, average / peak | 235.4% / 280.44% | 241.8% / 289.32% |
| Unpaced peak resident memory | 460.14 MiB | 446.06 MiB |
| Unpaced processing p95, fixed / overlap | 165.51 / 169.67 ms | 159.83 / 167.10 ms |

100% CPU means one core. The guard measured the active test and supervisor, with zero other project app processes recorded during these paired measurements. Peak CPU increased, and average CPU during unpaced replay also increased. Sharing one single-thread model reduced peak memory further but raised overlap p95 to 243.12 ms, so I retained the bounded two-thread version. The paired runs are individual observations on a shared Mac. They do not establish a stable latency guarantee. Live microphone latency, user interface behavior and idle app memory remain unverified.

## Wider room coverage

The 14-meeting development comparison used the same 4,480 public 250 ms windows on both paths. I reused stored fingerprints, room measurements and 2,428 measurements of separated source energy, recomputed missing energy and ran the short separation path on 14 hops. The wider comparisons score identities and count decisions before anonymous UI tracking. They are useful for checking mistakes across rooms. Their runtime is not a live processing measurement.

| Development measures | Before | After |
|---|---:|---:|
| Correct active count | 3,054 | 3,061 |
| Exact count and labels | 1,718 | 1,729 |
| Correct speaker labels | 1,471 | 1,476 |
| Extra names | 174 | 163 |
| Missing speaker labels | 3,567 | 3,562 |
| Both identities correct, both enrolled | 41 / 651 | 44 / 651 |
| Correct count during overlap, including 3+ voices | 450 / 1,138 | 450 / 1,138 |
| Any false name when all active speakers were unfamiliar | 10 / 335 | 10 / 335 |

This set contains 817 two-person windows, 321 windows with three or more speakers and 653 individual speaker labels absent from the enrolled galleries. New decisions added five correct names, removed 11 wrong ones, lost zero correct ones and added zero wrong ones. The results are development measurements because I used observed failures to revise the candidate.

### Where the remaining overlap failures come from

I reranked the original public fingerprints with the same Love matcher, inspecting the true labels only for scoring. In 110 of the 651 eligible windows the original path never emitted two separated sources. In 148 of the remaining 541 the nearest identity was identical on both sources. Only 225 windows had both correct top choices. Considering the top two choices per source made the correct distinct pair available in 400 windows and the top three in 509. These are upper bounds for an ideal choice from the saved candidates, with no test of how reliably a real recognizer could select the pair.

The next experiment should use independent evidence from new speech to decide between the best distinct pair and a single known speaker with an unknown voice. The decision needs an explicit option to abstain. Simply displaying both first choices would have produced errors on most of the archived pairs.


### Five additional meetings after freezing the patch

The five remaining eligible archives contributed 1,600 windows. I did not tune the candidate against them. Some of these meetings may have been used to develop the existing engine. This is additional evidence for the patch, without a claim that all the voices were new to the underlying models.

| Additional measures | Before | After |
|---|---:|---:|
| Correct active count | 1,117 | 1,130 |
| Exact count and labels | 798 | 811 |
| Both correct in two-person overlap | 31 / 284 | 32 / 284 |
| Correct count during any overlap | 171 / 346 | 172 / 346 |
| Extra names | 128 | 115 |
| Missed speaker labels | 814 | 818 |

The new decisions lost five correct labels and added one. The lost ones occurred at 17.50 s in AMI-EN2002b fixed, 13 s in AMI-EN2002b overlap, 5.25 s in ICSI-Bed003 overlap, and 18 s in ICSI-Bmr005 overlap, where two labels were lost on a three-person frame. All reference speakers in this group were enrolled. Across the two archive groups combined, the exact-pair result is 72 to 76 out of 935 eligible windows. Extra names decreased from 302 to 278 and misses decreased from 4,381 to 4,380.

## Design and rollout

The patch uses two short acoustic votes to attempt a pair as early as 500 ms. It checks the last 250 ms of each separated source against that same source's recent energy. It compares ten 25 ms blocks to test whether both voices are still present. A mixed short fingerprint supplies a second view. If an ongoing conversation has no independently recognized name, the ordinary confirmation path cannot supply two new names. The restart path can test both fresh identities after a pause. These checks never enroll a voice.

After a sufficiently supported pause the candidate can substitute up to 750 ms for the old 2.5 s analysis window. It keeps the original audio history and performs a single separation per hop, including some early hops the baseline deferred. Low speech probability can expire a name only with corroborating evidence. One serialized model session serves the short and paired ReDimNet passes. The underlying speaker models and microphone gain are unchanged.

The source patch passed dry runs against the current VoiceLab and Lovely Cocktail Party sources. I applied it only to an isolated engine copy, compiled the merged core and ran all 31 Love tests including nine new ones. ABI checks covered source order, failed acoustic inference, invalid input, amplitude changes, opt-in behavior and state reset. The guarded supervisor passed normal exit, failure, timeout, termination and cancellation tests with no orphaned worker. The first standalone compiler run was aborted when the linker peaked at 572.33% CPU. A stricter local copy of the build supervisor then paced compiler descendants and the combined build and tests peaked at 157.57%. This build-only adjustment is outside the application patch. An early archive run also stopped when it reached AMI-TS3003a, which has just one enrolled identity. I excluded it from the two-to-seven profile mode and reran all 19 eligible meeting archives. Busy-slot attempts exited without queuing.

[Source patch](overlap.patch) · [Reproduction and integration](REPRODUCE.md) · [Per-run measurements](results/verification.json) · [Supervisor evidence](results/supervision.json)

The principal remaining limitations are false names in quiet intervals, low coverage of real simultaneous speech in other rooms, a two-source ceiling, and CPU peaks approaching three cores. The patch remains an experiment for review.
