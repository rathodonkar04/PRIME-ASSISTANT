# PRIME Production Promotion and Windows Login Autostart v1

This package promotes the fully validated startup behavior to
`D:\PRIME_AI\prime_integrated.py` and registers PRIME for the current Windows
user at sign-in.

## Result

At each Windows sign-in PRIME will:

1. wait 20 seconds for Windows audio, WSL and the GPU driver;
2. start or reuse PRIME Core and require a verified audit chain;
3. try Parakeet in PRIME-STT and allow local Faster-Whisper fallback;
4. load the personalized `hey_prime_v2` wake-word model;
5. greet Onkar once according to the time of day;
6. wait two seconds so its own greeting cannot trigger Silero;
7. offer one six-second direct-command window without requiring `Hey Prime`;
8. enter background wake-word mode when that window is silent; and
9. route accepted commands through Silero, hybrid speech recognition and authenticated PRIME
   Core only.

There is no local command-executor fallback.

## Safety and recovery

- The installer refuses promotion while a PRIME voice process is running.
- The existing production entry point is backed up before replacement.
- An existing autostart directory and same-named scheduled task are backed up.
- The task runs only in the signed-in user's interactive session and does not
  request administrator privileges.
- Task Scheduler ignores duplicate task starts, and a named mutex blocks a
  second supervisor instance.
- The stop script matches exact script paths and saved process IDs. It never
  uses broad Python termination or `wsl --shutdown`.
- Three one-minute restart attempts are allowed if the runtime fails.
- A rollback script restores the previous production entry point and previous
  scheduled task.

## Install

First stop the live candidate with `Ctrl+C`. Do not leave the normal launcher
running during promotion.

Extract this package. Open PowerShell in the extracted directory and run:

```powershell
Set-Location D:\path\to\prime_production_autostart_v1

powershell.exe `
    -NoLogo `
    -NoProfile `
    -ExecutionPolicy Bypass `
    -File ".\Install-PrimeProductionAutostart.ps1"
```

The default settings are:

- project: `D:\PRIME_AI`
- display name: `Onkar`
- login delay: 20 seconds
- scheduled task: `PRIME Assistant`

The installer compiles and tests the package before changing production. It
then checks every installed dependency, backs up the current state, promotes
the entry point, registers the task, and reports the backup directory.

Administrator access is not requested. The task is registered only for the
current Windows user with interactive, limited privileges so microphone and
speech output remain available.

## Test immediately

After installation, run:

```powershell
& "D:\PRIME_AI\prime_autostart\RUN_PRIME_NOW.bat"
```

The launcher runs in the background. Wait for PRIME's spoken greeting. Test:

1. after the greeting, say `What time is it?` without `Hey Prime`;
2. after PRIME returns to background mode, say `Hey Prime` and then
   `Open Calculator`;
3. say `Hey Prime`, then remain silent and confirm no command is executed.

The registered task starts automatically at the next Windows sign-in.

## Stop PRIME

```powershell
& "D:\PRIME_AI\prime_autostart\STOP_PRIME.bat"
```

This stops the current background runtime. It does not disable the next-login
autostart.

## Disable login autostart

```powershell
powershell.exe `
    -NoLogo `
    -NoProfile `
    -ExecutionPolicy Bypass `
    -File "D:\PRIME_AI\prime_autostart\Uninstall-PrimeAutostart.ps1"
```

This unregisters the scheduled task but keeps production PRIME and its files.

## Roll back the promotion

```powershell
powershell.exe `
    -NoLogo `
    -NoProfile `
    -ExecutionPolicy Bypass `
    -File "D:\PRIME_AI\prime_autostart\Rollback-PrimeProduction.ps1"
```

Rollback stops PRIME, unregisters the new task, restores the previous
`prime_integrated.py`, restores any previous same-named task, and places the
promoted files in a timestamped rollback snapshot instead of deleting them.

## Logs and state

The background runtime writes:

- `D:\PRIME_AI\logs\prime_autostart_supervisor.log`
- `D:\PRIME_AI\logs\prime_autostart_runtime.out.log`
- `D:\PRIME_AI\logs\prime_autostart_runtime.err.log`
- existing PRIME Core runtime logs in `D:\PRIME_AI\logs`
- Parakeet runtime log in WSL at
  `~/prime_stt_lab/logs/prime_parakeet_runtime.log`

Installation state is recorded at:

`D:\PRIME_AI\data\prime_runtime\production_autostart_install.json`

## Changing the greeting name or delay

Re-run the installer with explicit values:

```powershell
powershell.exe `
    -NoLogo `
    -NoProfile `
    -ExecutionPolicy Bypass `
    -File ".\Install-PrimeProductionAutostart.ps1" `
    -DisplayName "Onkar" `
    -LoginDelaySeconds 20
```

Each installation creates a new timestamped backup before applying changes.
