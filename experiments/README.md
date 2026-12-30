# Development snapshot

Source capture on 2026-12-30T16:37:53+00:00. The project was active during capture. The [conversation archive](../conversations/) has its own cutoff.

| Component | Available here |
| --- | --- |
| [Lovely-1.5](Lovely-1.5/) | Ongoing local integration of the acoustic engine, overlap review, delayed startup and optional context. Packaging, validation and default settings are still in progress. |
| [Overlap](overlap/) | Love code, patch, replay scripts, [verification](overlap/results/verification.json) and [supervision](overlap/results/supervision.json). The isolated candidate got both names right in 17 of 22 overlap windows on the two development clips. That figure describes the separate experiment. |
| [VoiceLab-Pairs](VoiceLab-Pairs/) | Follow-up work on identifying both voices across meetings. This code was changing at capture. |
| [Lean-start](Lean-start/) | Three startup variants with [measurements](Lean-start/results.json) of startup and active use. |
| [Independent review](independent/AUDIT.md) | Earlier recognition experiment, Love sources, timing and public meeting replay results. |
| [Context](../optional/) | Local Hebrew reader, optional text service and [speech recognition comparison](../optional/comparison.json). The comparison measures transcription. The effect on speaker recognition remains unverified. |

Use [the root setup](../README.md) for the published preview. The experimental scripts assume the original local workspace layout and prepared public meeting fixtures. In that layout the base checkout lives in `outputs/VoiceLab`, the overlap folder in `outputs/VoiceLab-Overlap`, and the independent review in `work/fresh-agent`. Some scripts also refer to local work directories. Keep experimental builds separate. Run only one bounded headless job at a time using the [project rules](../AGENTS.md).

The snapshot includes source code and shareable results. It excludes local recordings, voiceprints, credentials, caches, vendor libraries, local app bundles and model weights. Local machine paths were removed or replaced by environment variables. The optional reader requires separately licensed assets via `GENIE_OUTPUTS`. Its text service requires explicit consent and a key. Nothing in this snapshot enables it in the published preview.
