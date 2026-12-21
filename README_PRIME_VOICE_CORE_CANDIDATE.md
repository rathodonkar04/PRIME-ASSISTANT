# PRIME Voice-to-Core Candidate v1

This candidate keeps PRIME's validated voice pipeline unchanged:

- personalized OpenWakeWord v2 activation;
- Silero neural voice endpointing;
- Parakeet primary speech recognition with Faster-Whisper fallback;
- existing text-to-speech output.

Only command execution changes. Transcribed commands are sent to the local,
authenticated PRIME Core service. The candidate does not import or instantiate
the local command executor.

## Safety behavior

- The Core health and audit-chain status are checked at startup.
- Every command receives a UUID request ID.
- Core responses must match the request and device IDs.
- Malformed responses are rejected.
- Network failures are not automatically retried.
- No local command-execution fallback exists.
- Production `prime_integrated.py` is not replaced by this candidate.

## Required running services

1. The Parakeet service on `127.0.0.1:8765`.
2. PRIME Core on `127.0.0.1:8770`.

Run the unit test before the live candidate. The unit test performs no command
side effects.

For the first live validation, use:

1. `What time is it?`
2. `Open Calculator`
3. `Do not open Notepad`

Stop the candidate with Ctrl+C after those three checks. Do not promote it over
the production entry point until all three behave correctly.
