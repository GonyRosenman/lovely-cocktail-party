# VoiceLab Studio

Explore speaker matching, voice activity and the timing of decisions in a local meeting.

[Love Apps](https://github.com/fire17/love-apps) · [Love language and SDK](https://github.com/fire17/Love/tree/love/love)

## Try it

Examine core/live.blood and desktop/signal.blood. Show how the system handles an uncertain speaker without opening the microphone.

From this checkout, with the prerequisites below in place, run

```sh
lovec test core desktop --offline
```

Source edition. Models, audio, private profiles and packaged runtimes are excluded. Use consenting speakers and properly licensed assets.

[Signal processing](core) · [Desktop](desktop) · [Model references](SOURCES.md). Use macOS 14.4+, LLVM 20 and a matching Love SDK. Set LOVE_BIN and BLOOD_STD_STORE and run `sh build.sh` to test and build the core. The desktop packaging recipe additionally expects local models, demo audio, Python dependencies and vendor runtimes. Do not use private meeting material as example data.


## For agents

Start with the example above. Read the relevant source and tests before changing anything. Use a scratch directory for generated outputs and report the revision, platform and observed result. Ask before accessing personal data, using paid services or enabling persistent integrations.
