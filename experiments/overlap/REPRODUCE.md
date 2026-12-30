# Reproduce the overlap experiment

This folder is a side experiment with an opt-in patch for the 1.4 engine.
The desktop app, microphone, personal recordings and persistent gallery are outside its test path.
There is no listener or test queue. The patch contains no model weights, voice samples or test data.

## Try the isolated build

From the local VoiceLab-Overlap directory, choose one command at a time. Each creates a fresh run directory, prints its location and uses the shared project test lock. A busy project returns 73 without starting a job.

```sh
./run.sh checks
./run.sh replay --baseline
./run.sh replay
./run.sh replay --gallery missing --omit 6 --clips overlap --no-probes
./run.sh replay --pace --no-probes
./run.sh cache ICSI-Bro004 ICSI-Bdb001 AMI-IS1009a AMI-TS3003b
```

The default replay reads the public ICSI-Bns001 fixed and overlap clips. It asserts sample progress, gap flags, unique names, valid room and short evidence, and an unchanged in-memory gallery. Each 250 ms hop is scored immediately. No future audio or reference identity reaches the decision code. A missing prepared gallery can be reconstructed in RAM from the public enrollment clips. The optional counterfactual tests rerank the same fingerprints with other galleries. They keep the original audio routing, so a separate end-to-end missing-person replay is stronger evidence. A disabled probe leaves only the engine in the timed loop. The pace option schedules a hop every 250 ms and also measures completion relative to that schedule.

The optional --energy argument reuses four scalar measurements per input from a previous run on exactly the same public files. The cache command reads existing public meeting materials in work/meeting-cache, work/inspo/additional, work/meetings and work/fresh-agent. It reconstructs the old and new naming decisions, computes the sound levels of the original separated tracks again and reruns separation and fingerprinting when the input length changes. It cannot measure live latency or the effects of a changed identity on subsequent anonymous tracks. It requires the two-to-seven-profile conference path. Cases with a single saved speaker do not use the feature.

## Integrate later

Use `git apply --check /absolute/path/to/overlap.patch` at the target source root. Apply the patch only to the branch selected for integration, then rebuild the existing Love core and application using the project guard. The patch adds core/overlap.blood and overlap_runtime.py, hooks service.py and live_room.py, and packages the adapter in build-desktop.sh. The feature is disabled unless the caller constructs `Room(path, review_overlap=True)`. The ordinary constructor retains the prior engine. A merged build uses the exports in libvoice.dylib directly. It does not need the standalone liboverlap.dylib.

The host still performs capture, scheduling, database access, array transport and model execution. Love handles onset timing, duration selection, energy ratios, pair and transition decisions and stale-name rejection. No new model or package is required. The existing Python host, NumPy, ONNX Runtime, sherpa-onnx, soundfile and macOS Accelerate provide the model and audio interfaces. psutil provides local resource measurements.

## Rebuild the experiment on this Mac

This is a local reproduction kit. The existing VoiceLab project, 1.4 app resources, Love compiler and public evaluation caches are required. The snapshot script initializes a separate work/side-overlap tree and only fills missing files. The staging script refreshes the experimental adapter and emits its source patch from the snapshot. It never patches the app or shared source. The separate build-pacing.patch is only for the disposable compiler supervisor. Its local root assumes the working directory is outputs/VoiceLab. It is excluded from the engine patch.

For a new scratch tree, run `python3 -B ../VoiceLab-Overlap/snapshot.py` in outputs/VoiceLab. The stricter build supervisor belongs in work/side-overlap/build beside its local libvoice.dylib. Apply build-pacing.patch there once when creating that copy. Run compiler commands from the guarded build wrapper with BLOOD_JOBS, BLOOD_THREADS, BLOOD_JOBSERVER_SLOTS and RAYON_NUM_THREADS set to 1, macOS target 14.4 and the existing LOVE_BIN and BLOOD_STD_STORE. Use ./build-local.sh test or ./build-local.sh build. In the isolated folder the two underlying compiler commands are `lovec test core` and `lovec build voice --target macos-arm64 --release --emit cdylib --emit-header overlap.h -o liboverlap.dylib`. Run `python3 -B ../VoiceLab-Overlap/stage.py` after rebuilding. Use the project resource guard for all inference tests. Never run compiler and recognition tests concurrently.
