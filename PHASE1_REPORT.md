# PRIME Phase 1 | Verification report

21 December 2026 • Windows laptop • Baseline commit `c21b46f`

## Repairs

The installed WSL service pointed to a missing executable. Ubuntu-22.04 pointed to an absent D:\WSL\PRIME-Ubuntu directory. The old launcher aborted before starting Core. The old registration is preserved, and its missing files were not recovered.

Reinstalled Microsoft WSL 3.0.5 and provisioned Ubuntu 24.04 as PRIME-STT at D:\WSL\PRIME-STT. A dedicated Linux user runs the local model. The [launcher guide](prime_launcher/README_PRIME_LAUNCHER.md) includes the production inventory, runtime paths, model checksum, dependency snapshots and restore procedure.

Core now starts first. The launcher checks the audit chain, attempts Parakeet, allows local Whisper fallback and preserves typed work if speech initialization fails. Launcher ownership records, a singleton lock and graceful scheduler shutdown protect against duplicate workers. The diagnostic shows scheduler status, provider configuration and speech availability.

## Evidence

| Check | Observed result |
|---|---|
| Baseline recovery | 11,790 files extracted and hashes matched. SQLite integrity and five table counts matched. Backup is local and contains private data. |
| Dependencies | Windows pip check passed. Ubuntu uv checked 155 compatible packages. |
| Automated tests | 66 passed across Core, command routing, voice gateway, workflows, launcher structure and Phase 1 tests. |
| Full service cold starts | Three independent starts and stops with Core, scheduler, GPU service and speech initialization. No system reboot. |
| GPU recognition | NVIDIA RTX 2050, CUDA FP16. Five saved WAVs produced five matching transcripts after case and punctuation normalization. No recorded command was executed. |
| Latency | First benchmark request 8.408 seconds, following four 1.442–1.563 seconds. Small sample only. |
| Primary outage | Stopped Parakeet deliberately. Offline base.en transcribed the time question. The scheduler stayed up. Rerunning the launcher recovered Parakeet with the same Core PID. |
| Both speech engines unavailable | Simulated empty cache with primary down. Voice failed and Core returned 250 for a typed calculation. A duplicate launch reused Core. |
| Scheduler without speech | An isolated temporary database and test notifier confirmed one due reminder, with no duplicate due record. |
| Voice hardware | Validated configured microphone settings, personalized wake model, Silero and Windows SAPI initialization. No recording or playback. |

## Boundaries and next step

The original scheduled task is still configured for sign-in. No reboot, real spoken session, visible notification, AI provider request or extended reliability trial was performed. The AI provider remains configured offline. Test services were stopped after verification. The new Windows and Linux model copies are separate from the pre-repair archive.

Next is milestone 2. Boot-time background service operation, automatic crash supervision and long-duration reliability work remain open.
