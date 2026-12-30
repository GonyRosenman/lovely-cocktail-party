# Windows / WSL2 Laptop Insights for Love, Agent Wayz Love & Lovely Cocktail Party

Observed on **2026-12-30** on WSL2 Ubuntu 24.04 x86_64 (Intel Core i7-7700HQ @ 2.80 GHz Windows laptop, 8 logical CPUs, 15 GiB RAM, shared workload, `gcc 13.3.0`, `node v18.19.1`, `python3 3.12.3`, zero root/system package installs, zero unsigned installers).

These concrete, verified findings are structured for upstream reflection to [`fire17/Love`](https://github.com/fire17/Love/tree/love) and [`fire17/agent-wayz-love`](https://github.com/fire17/agent-wayz-love).

## 1. `fire17/Love` (branch `love`) — Linux/WSL x86_64 Toolchain & Codegen

1. **No `linux-x86_64` artifact in `love-portable.yml`**:
   - `.github/workflows/love-portable.yml` builds portable `lovec` SDKs only for `windows-x86_64` and `macos-arm64`.
   - Bootstrapping `lovec` from source on Linux peaks near 10 GiB RAM (per `.github/workflows/ci.yml`), which is risky on shared 15–16 GiB laptops.
   - **Workaround verified here**: Using the SHA-256-pinned `blood 0.0.26` Linux x86_64 bootstrap archive (`48d8559540831112ae35d5699db990eec5176566eee8e3ac29505fd34e62c1e6` from `fire17/Love/.github/release/seed.json`) compiles and tests all 37 `.blood` core tests cleanly, since `core/` uses standard `.blood` syntax.
   - **Upstream suggestion**: Add `linux-x86_64` to `love-portable.yml` so WSL2/Linux contributors get a pre-sealed `lovec` + `std-store` (including `--emit love-map` and `xo` syntax) without a 10 GiB self-build.

2. **`--release` ignores `BLOOD_RELEASE_CC=libllvm` when only `gcc` is installed**:
   - On Ubuntu/WSL without `clang`, setting `BLOOD_CC=gcc` with `--release` fails because the driver passes Clang-only flags (`--target=x86_64-unknown-linux-gnu`, `-faddrsig`, `-ffile-compilation-dir=.`, `-fdebug-compilation-dir=.`) to `gcc`.
   - **Discovery**: Setting `BLOOD_DEV_CC=libllvm`, `BLOOD_TEST_CC=libllvm`, `BLOOD_CC=gcc` and compiling with `--dev --opt 3` runs LLVM's full `-O3` pipeline inside bundled `libllvm` and links cleanly with `gcc` + GNU `ld.bfd`.
   - **Upstream suggestion**: Honor `BLOOD_RELEASE_CC=libllvm` (or default to `libllvm` when `clang` is absent) so `--release` works out of the box on `gcc`-only Linux machines.

3. **`package.blood` `c_sources` also passes Clang-only `-Xclang` flags to `BLOOD_CC`**:
   - Listing `c_sources: ["tensor_portable.c"]` under `linux: Link` failed when `BLOOD_CC=gcc` because the driver passed `-Xclang -h` to `gcc`.
   - **Workaround**: Pre-compiling `core/tensor_portable.c` with `gcc -O3 -march=native -fPIC` into `core/libvl_portable.a` and referencing `lib_dirs: ["."]`, `libs: ["vl_portable", "m"]` in `core/package.blood` linked cleanly on both `blood test` and `blood build --emit cdylib`.
   - **Upstream suggestion**: Detect GCC vs Clang before appending `-Xclang` / `--target=` when compiling FFI `c_sources`.

4. **Dense FP32 GEMM codegen gap in pure Love vs AVX2+FMA C**:
   - On a controlled full 24-block Conv-TasNet workload (5,001,265 weights, 250 ms = 4,000 samples from `demo/mix.flac`), pure Love (`core/separator_love.blood` compiled with `--dev --opt 3` via `libllvm`) matched portable C to `relative_l2_diff = 4.7e-7` (exact FP32 parity), but took **1,093.3 ms** vs **60.96 ms** for our single-threaded 4×4 AVX2+FMA register-blocked `core/tensor_portable.c` (17.9× slower).
   - Meanwhile, on scalar/DSP/optimization workloads without dense 512×512 GEMM (`voice_ambience`, `voice_gd_logistic_fit`, `voice_trace_record_batch`), Love beat NumPy by **2.42× to 6.09×** in a **282.1 KiB** shared library!
   - **Upstream suggestion**: Exposing portable `simd<f32, 8>` FMA intrinsics / `-march=native` / loop bounds-check hoisting in `libllvm` would let Love close the dense GEMM gap without any C FFI shim.

## 2. `fire17/agent-wayz-love` (Standalone Love Edition) — WSL2 Verification

1. **Standalone vs Classic verified cleanly**:
   - Standalone Love edition: `https://github.com/fire17/agent-wayz-love` (pre-compiled Love WebAssembly `love/drive.wasm` + Python 3 stdlib CLI).
   - Classic edition (do not confuse): `https://github.com/fire17/agent-wayz` (Mac-only original).
2. **Works cleanly on WSL2 with zero package installs**:
   - `wayz.py init`, `sync`, `phrases`, `layers`, `inbox --check`, `op`, `drive`, `arrive`, `guide`, `rainbow check/import/gate`, and `project` all passed with Python 3.12.3 and Node v18.19.1 under a local `AGENTWAYZ_HOME`.
3. **Minor CLI quirk noted**:
   - `wayz crew MAP NAME --does ...` returns exit 1 (`this local conversation accepts sync, pause, update MAP -, and waypoint operations`) on manual `wayz init` maps, even though `--as NAME` works on `drive`/`arrive`. Worth clarifying in `wayz --help` or `docs/LANGUAGE.md`.

## 3. `fire17/lovely-cocktail-party` — Cross-Platform Portability & End-to-End Real-Audio Verification

1. Root `core/package.blood`, `build.sh`, `native.py`, `engines.py`, and `resource_guard.py` previously hardcoded macOS arm64 (`libvoice.dylib`, Apple `Accelerate`, `~/Library/Caches/VoiceLab`).
2. Adding `core/tensor_portable.c` (strictly single-threaded single-pass 3×4 AVX2+FMA with ISO C11 fallback) + `linux:` link in `core/package.blood` + `resource_guard.voice_library()` unblocked native builds, all 38 Love core tests, `resource_checks.py` (5/5), `checks.py` (3/3), `live_checks.py` (5/5), and `ambient_checks.py` (6/6) on WSL2 x86_64 without altering `core/accelerate.c`.
3. **End-to-end real-audio Conv-TasNet finding (`results/wsl_real_audio_eval.json`)**:
   - Against official ONNX Runtime `tas.onnx` on real `demo/mix.flac`, our single-threaded Love+AVX2 `tas.f32` separator achieved **0.00128%–0.00545% relative L2 difference** (well under `docs/POWER.md`'s `< 0.009%` spec) and beat 2-thread ONNX Runtime by **1.30×–1.46×** in interleaved A/B under shared laptop load.
   - In full concurrent streaming (`demo/session.flac`, conference + diagnostics), replacing 2-thread ONNX `tas.onnx` with our 1-thread Love+AVX2 `tas.f32` cut streaming p95 latency by **18.2%** under light load (`859 -> 702 ms`) and **34.6%** under heavy shared load (`2,212 -> 1,447 ms`) with identical attribution and zero stranger false-accepts (`peak RSS 341 MiB` on `live_checks.py`).
   - Wiring `OverlapReview` behind opt-in `review_overlap=True` cut streaming p95 further (`630 ms` light / `903 ms` heavy load), but traded 1 fading solo-A hop and 1 overlap onset hop on short synthetic `demo/session.flac` — confirming it should remain opt-in pending full public meeting archive replay.
