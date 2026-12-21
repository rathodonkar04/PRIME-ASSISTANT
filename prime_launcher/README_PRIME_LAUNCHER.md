# PRIME Unified Launcher v1

The launcher starts PRIME in dependency order:

1. Parakeet in WSL and waits for `127.0.0.1:8765/health`.
2. PRIME Core on Windows and verifies its audit chain at
   `127.0.0.1:8770/health`.
3. The production `prime_integrated.py` voice client in the foreground.

It reuses an already-ready service instead of creating a duplicate. Services
started by the launcher are recorded by exact PID. The stop workflow verifies
the process command line before terminating it and never uses broad Python or
WSL kill commands.

## Commands

- Start: `prime_launcher\START_PRIME.bat`
- Status: `prime_launcher\PRIME_STATUS.bat`
- Stop retained services: `prime_launcher\STOP_PRIME.bat`

Normally, pressing Ctrl+C in the running launcher stops the voice client and
the services that launcher started. An already-running service that the
launcher did not start is left untouched.

For development, `Start-Prime.ps1 -KeepServices` keeps newly started services
alive when the voice process exits. Use `STOP_PRIME.bat` afterward.

## Logs

- Core: `D:\PRIME_AI\logs\prime_core_runtime.out.log`
- Core errors: `D:\PRIME_AI\logs\prime_core_runtime.err.log`
- Parakeet: `~/prime_stt_lab/logs/prime_parakeet_runtime.log` inside WSL
