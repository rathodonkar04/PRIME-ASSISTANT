# PRIME launcher | Phase 1

## Start and stop

Use `prime_autostart/RUN_PRIME_NOW.bat` for the usual sign-in workflow with no initial delay. Use `prime_autostart/STOP_PRIME.bat` to stop the scheduled instance. The Windows task is **PRIME Assistant**, running in the signed-in account after a 20-second delay. The control panel is `PRIME_DESKTOP.cmd`. Closing it leaves Core running.

For direct tests from the project root in PowerShell, run one command at a time.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File prime_launcher\Start-Prime.ps1 -TextOnly
powershell.exe -NoProfile -ExecutionPolicy Bypass -File prime_launcher\Start-Prime.ps1 -SpeechCheck
.\.venv\Scripts\python.exe -B -m prime_desktop.doctor
powershell.exe -NoProfile -ExecutionPolicy Bypass -File prime_launcher\Stop-Prime.ps1
```

- The first command starts only Core and scheduling. The second initializes recognition without opening a microphone. Both leave started services available. Use the stop command to release them.
- The normal launcher also starts interactive audio. Closing voice or losing a microphone leaves a healthy Core available. A repeated launch can attach to Core. The launcher only stops services it owns.
- `-SkipParakeet` skips starting the WSL service. The recognizer will still use an existing healthy primary. Whisper requires a locally cached base.en model. A failed voice startup returns a nonzero exit code. Check Core separately.
- `CHECK_PRIME.cmd` wraps the Python diagnostic. The Python exit codes are 0 for healthy checks, 1 for a missing requirement or unavailable Core, 2 for degraded checks. Offline AI mode is a setting. Provider billing and live microphones are excluded from diagnostics.
- The stop script requests a graceful Core shutdown. If an active job needs more than 30 seconds, let it finish and retry. Do not remove launcher state during a running session.

## Active paths

| Component | Location |
|---|---|
| Sign-in | prime_autostart/Start-PrimeAtLogin.ps1 |
| Launcher | prime_launcher/Start-Prime.ps1 and Stop-Prime.ps1 |
| Authenticated local Core | prime_core_server.py on 127.0.0.1 port 8770 |
| Commands | command_executor.py, prime_brain, prime_workflows.py, prime_desktop/engine.py |
| Desktop | prime_control_panel.py and prime_desktop/panel.py |
| Voice | prime_integrated.py, prime_wake_word.py, prime_command_recorder_silero.py, speech_to_text_hybrid.py, speech_to_text.py, voice_engine.py |
| Primary STT | PRIME-STT, user prime, ~/prime_stt_lab/prime_parakeet_server.py on 127.0.0.1 port 8765 |
| Diagnostics | logs/prime_autostart_runtime.*.log, logs/prime_core_runtime.*.log and ~/prime_stt_lab/logs/prime_parakeet_runtime.log |
| Local data | data/prime_core, data/prime_desktop, data/prime_runtime and prime_workspace |

Old candidate directories, installer copies and timestamped backups are historical. They are outside the active launch chain.

## Rebuild and restore

The Windows dependency snapshot is `requirements-windows.lock` for Python 3.12. The local baseline in `backups/phase1_baseline` includes credentials, personal recordings and application data. Keep this folder private. It is on the same drive as the project. The ZIP contains the original project under `project/` and the original Systran base.en Hugging Face cache under `whisper-cache/`. Its manifest maps restored relative paths to SHA-256 values.

For rollback, stop PRIME, extract to a separate directory, verify hashes, then restore only the required files. Preserve newer user records. Never restore stale PID files. Rebuild the Windows virtual environment if moving the project. The original missing Linux disk is outside this backup.

The replacement uses WSL 2, Ubuntu 24.04 and a dedicated unprivileged Linux account named prime. The project invokes the distribution explicitly. The previous Ubuntu-22.04 registration is untouched. The Linux runtime requires NVIDIA GPU access, Python 3.12, python3-venv, ffmpeg, libsndfile1, libgomp1, build-essential and git. Check GPU access from Windows with:

```powershell
wsl.exe -d PRIME-STT -u prime --exec nvidia-smi
wsl.exe -d PRIME-STT -u prime --exec tail -30 /home/prime/prime_stt_lab/logs/prime_parakeet_runtime.log
```

The deployment source is `prime_parakeet_server.py` in the Windows root. Copy it to the Linux lab after updates while the server is stopped. Use the virtual environment at `~/prime_stt_lab/.venv_nemo3`. Keep a verified copy of `parakeet-unified-en-0.6b.nemo` in the lab. The project model copy is under `models/`.

Model provenance is [NVIDIA Parakeet Unified English 0.6B](https://huggingface.co/nvidia/parakeet-unified-en-0.6b/tree/fe53cd885760c96b6a5f51a0bfd362cb4584a98b). The expected checkpoint SHA-256 is `ec23ed9150c8fde49072c3e2d61678ab903dbcef389d658db833420cbc1da35b`.
The tested Linux freeze is `prime_launcher/requirements-linux.lock`. It uses NeMo 3.0.0 and the PyTorch and torchaudio 2.11.0 CUDA 12.6 wheels. Use the official PyTorch CUDA 12.6 wheel index alongside PyPI. A fresh installation under the non-admin prime account can use the following commands after the system packages are installed.

```bash
set -e
mkdir -p ~/prime_stt_lab
cd ~/prime_stt_lab
python3 -m venv .venv_nemo3
source .venv_nemo3/bin/activate
python -m pip install uv==0.14.0
uv pip install --index https://download.pytorch.org/whl/cu126 -r /mnt/d/PRIME_AI/prime_launcher/requirements-linux.lock
uv pip check
cp /mnt/d/PRIME_AI/prime_parakeet_server.py .
cp /mnt/d/PRIME_AI/models/parakeet-unified-en-0.6b.nemo .
echo 'ec23ed9150c8fde49072c3e2d61678ab903dbcef389d658db833420cbc1da35b  parakeet-unified-en-0.6b.nemo' | sha256sum -c -
```
