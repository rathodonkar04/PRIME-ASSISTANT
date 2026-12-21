# PRIME Core v1

PRIME Core v1 is a staged, local-only coordination layer for PRIME. It wraps
the already validated `PrimeCommandExecutor` without changing the wake-word,
Silero endpointing, Parakeet STT or text-to-speech pipeline.

## Security boundaries

- Binds only to `127.0.0.1` in v1.
- Requires a registered device ID and per-device bearer token for commands.
- Never places authentication tokens in request bodies or audit events.
- Refuses unknown JSON fields and oversized requests.
- Uses UUID request IDs to prevent a retried request from executing twice.
- Uses an append-only SHA-256 hash chain for the local audit log.
- Does not enable browser CORS or phone/LAN access yet.

## Included endpoints

- `GET /health` — readiness without secrets.
- `GET /v1/capabilities` — authenticated skill inventory.
- `POST /v1/commands` — authenticated command routing.
- `GET /v1/audit/recent?limit=20` — authenticated recent audit events.

## First staged run

1. Keep this candidate separate from production.
2. Run `python setup_prime_core.py` once.
3. Start `python prime_core_server.py` in one terminal.
4. Run `python test_prime_core_connection.py` in another terminal.
5. Do not connect `prime_integrated.py` until the candidate passes.

The first connection test sends only `What time is it?`, so it cannot launch
an application or browser.

