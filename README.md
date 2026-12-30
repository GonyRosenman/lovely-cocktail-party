# Lovely Cocktail Party

Local speaker recognition for Apple silicon. See who may be speaking, inspect a pair of overlapping voices, replay a decision against recorded audio and save a voice with or without a name. The desktop interface is in Hebrew.

**Research preview 1.4** · [macOS downloads](https://github.com/fire17/lovely-cocktail-party/releases) · [Development conversations](conversations/) · [Measured results](docs/POWER.md) · [Hebrew guide](docs/STUDIO.md)

## Try it on a Mac

1. Use macOS 14.4 or later on Apple silicon and install Python 3.12. The setup uses Apple's local command-line signing tools.
2. Download the **macOS arm64 ZIP** attached to the release and extract it to a writable folder. GitHub's automatic source ZIP requires the Love SDK.
3. Run `./Setup.command` from the extracted folder. It installs pinned Python packages in a local virtual environment, downloads the public models listed in [the manifest](models/manifest.json), checks their hashes and assembles the app. Internet access is needed for setup.
4. Keep the folder together. Open **Live.command** and choose **ניסוי עם דוגמה** for a public speech example. Choose **הפעלת מיקרופון** only when everyone present agrees to be recorded.

The build is locally signed. It has no Apple notarization. Setup never starts a listening session. The base app processes audio locally. Each session saves audio and diagnostic events under `private/Recordings` in this checkout. The gallery stays in `private/profiles.sqlite`. Keep both private. Removing a name preserves the voiceprint. Deleting samples removes the gallery entry. Both actions leave existing session archives intact.

## What works and what still fails

The live pipeline processes 250 ms blocks, with up to two simultaneous voices. A match score describes embedding similarity. It is not a probability of identity. On the two reported ICSI clips, active counts were correct in 117 of 160 windows. Both names were correct in only 8 of 22 two-speaker windows. Seven responses in the paced replay missed their deadline. See [the full measurements](docs/POWER.md) and [machine-readable results](results/resources.json) before drawing conclusions about a new room.

## Develop

The [Love core](core/) implements classification, separation scheduling, matching, tracking and resource limits. [Desktop Love code](desktop/) drives the native UI. Objective-C connects AppKit and audio devices. The [Accelerate adapter](core/accelerate.c) supplies optimized tensor operations. Python hosts the model runtimes and local database. The historical internal executable and storage names retain compatibility with existing VoiceLab installations.

For a source build, install LLVM 20, lld 20, FFmpeg, librsvg and the [Love SDK](https://github.com/fire17/Love/tree/love/love). Set `LOVE_BIN` to the compiler and `BLOOD_STD_STORE` to its standard library store. Run `./Setup.command` from a fresh clone. For a headless check after setup, run these commands one at a time.

```sh
source .venv/bin/activate
python -B resource_checks.py
python -B live_checks.py -v
check_dir="$(mktemp -d)"
python -B resource_guard.py --seconds 45 -- "./Lovely Cocktail Party.app/Contents/MacOS/VoiceLab" --headless-test "$check_dir"
python -B headless_checks.py "$check_dir"
```

[Contribution rules](AGENTS.md) · [Recording and room evaluation](docs/MEETINGS.md) · [Public data and model credits](SOURCES.md) · [Demo attribution](demo/LICENSE.txt) · [Love Apps](https://github.com/fire17/love-apps)

## Development snapshot

The [1.5 source](experiments/Lovely-1.5/) is a work in progress. The root application and downloadable preview remain on 1.4. [Experiment notes](experiments/) cover overlap, pair selection, startup, independent recognition and optional context. [Read the project conversations](conversations/) or jump to the [cross-chat handoffs](conversations/handoffs.txt).

## Development snapshot

The [1.5 source](experiments/Lovely-1.5/) is a work in progress. The root application and downloadable preview remain on 1.4. [Experiment notes](experiments/) cover overlap, pair selection, startup, independent recognition and optional context. [Read the project conversations](conversations/) or jump to the [cross-chat handoffs](conversations/handoffs.txt).
