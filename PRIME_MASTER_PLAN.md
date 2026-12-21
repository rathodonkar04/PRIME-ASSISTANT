# PRIME AI | Architecture and implementation roadmap

Revision 2 • Laptop first • 58 ordered tasks

**Goal** — One assistant that remembers approved context, works in the background, takes live guidance on Windows and reports the same task progress on a phone and laptop. [OpenAI Skydive](https://openai.com/index/meet-skydive/) is the interaction reference. This plan assumes independent Windows implementation and makes no dependency on a Skydive API or speed guarantee.

## Architecture

```text
LAPTOP RELEASE  ·  milestones 1–6

 Windows sign-in session                     Boot services
 ┌───────────────────────────────┐           ┌──────────────────────────┐
 │ Voice, text, panel, overlay   │◄─────────►│ Core API and events      │
 │ Wake → STT → speech replies   │           │ Identity and permissions │
 │ Local takeover and stop       │           │ Tasks, plans, memory     │
 └──────────────┬────────────────┘           │ Scheduler and recovery   │
                │                            └──────┬─────────────┬─────┘
 ┌──────────────▼────────────────┐                  │             │
 │ Interactive Windows worker    │◄─────────────────┘             ▼
 │ Inspect → act → verify        │         SQLite tasks, events, checkpoints
 └───────────────────────────────┘         and authorized output references
                                           Background workers report to Core
 Supervisor monitors Core and workers independently of voice availability.

CONNECTED RELEASE  ·  milestones 7–8

 Laptop client + worker ◄──► Always-on coordinator ◄──► Phone client + worker
 Local-only data              Shared tasks, threads,     Local-only data
 Windows app control          events and permissions     Permitted phone actions
                              Optional server workers
```

### Ownership and failure behavior

| Concern | Design decision |
|---|---|
| Shared state | Laptop Core owns it first. After migration the coordinator owns it. Clients keep caches and pending requests. Never synchronize live SQLite files between devices. |
| Real-time progress | Submit commands over authenticated HTTP. Stream ordered events to active clients. Resume from the last event ID, or fetch a snapshot if history expired. Push notifications prompt mobile refresh. |
| Task record | Global ID, short voice ID, thread, origin, worker, plan version, state, current step, completed and total steps when measurable, last update, blocker and authorized output links. |
| Task states | Queued, running, waiting for device, needs input, awaiting approval, paused, interrupted, failed, cancelled and completed. Show unknown progress honestly. |
| Concurrent instructions | A revision check protects changes. A repeated request returns its recorded outcome. A corrected plan invalidates superseded actions. Cancellation cannot undo completed actions. |
| Desktop control | One local session holds input control. Manual takeover is enforced on the laptop even if the model or network stops responding. Remote task approval cannot activate a screen session. |
| Availability | A powered, awake laptop can run background work without the panel. While asleep or off it cannot act. The future coordinator can accept requests and run jobs with available workers. |
| Privacy | Share permitted task data and selected memories. Keep raw screen frames, credentials and device-only content out of the shared event stream. |

### Baseline from the project review

Preserve the authenticated Core, request IDs, audit trail, trained wake word, hybrid speech adapter, command registry, SQLite store, scheduler and panel. The prior 63 passing tests covered components and launcher structure. The recorded autostart failure occurred before Parakeet became ready. Its underlying cause still needs reproduction. The prior diagnostic found both services unreachable and AI set to offline. The panel reads SQLite every two seconds, restart interrupts queued and running jobs, and recent dialogue is held in memory.

## Delivery order

Work from top to bottom. Check a task only after recording evidence. Tasks include verification of existing features. Complete milestone 6 before beginning phone integration.

| Milestone | Priority | Tasks | Outcome |
|---|---|---|---|
| 1 | P0 | 1–8 | Restore dependable startup |
| 2 | P1 | 9–16 | Run continuously and recover safely |
| 3 | P1 | 17–25 | Build the shared task system locally |
| 4 | P1 | 26–31 | Enable conversational control and shared context |
| 5 | P1 | 32–40 | Deliver Skydive-style Windows interaction |
| 6 | P2 | 41–47 | Complete laptop productivity and release |
| 7 | P3 | 48–52 | Establish independent availability and secure pairing |
| 8 | P4 | 53–58 | Ship the phone companion and verify both directions |

## 1. Restore dependable startup · P0

Completed 21 December 2026. See the [Phase 1 verification report](PHASE1_REPORT.md) and [launcher guide](prime_launcher/README_PRIME_LAUNCHER.md).

**Implementation area** — prime_launcher, prime_autostart, prime_desktop/doctor.py, speech_to_text_hybrid.py

- [x] **01** Inventory the active Windows and WSL entry points, startup account, dependencies, model paths, scheduled task and ports. Separate production files from candidate copies.
- [x] **02** Back up settings, models, source and a consistent SQLite snapshot. Restore into a scratch directory and verify sample records before migrations.
- [x] **03** Put source and dependency versions under Git. Exclude credentials, local databases, recordings, logs and model weights. Record baseline tests.
- [x] **04** Reproduce the Parakeet failure under the launch account. Check WSL distribution, path conversion, NeMo environment, server, model resources and logs. Fix the first verified failure.
- [x] **05** Launch Core and the scheduler independently of speech and AI. Allow typed commands during loading and outages.
- [x] **06** Select Faster-Whisper on primary startup failure. Test with networking disabled. Fall back to text if neither model loads and allow recovery without restarting Core.
- [x] **07** Fix shutdown ordering and process ownership. Prevent duplicate listeners and workers. Preserve exit codes and respect intentional stops.
- [x] **08** Report separate Core, scheduler, voice and provider states, last error and recovery actions in diagnostics. Distinguish an intentionally disabled provider from a broken one.

**Acceptance test** — Pass three cold starts, including a forced primary speech outage. Demonstrate a typed command and reminder with both speech engines unavailable.

## 2. Run continuously and recover safely · P1

**Implementation area** — prime_core, prime_desktop/state.py, prime_desktop/engine.py, prime_autostart

- [ ] **09** Run Core and scheduling at boot with minimal permissions. Run audio, interactive apps, user credentials and overlays in the signed-in Windows session. Verify access before and after sign-in.
- [ ] **10** Add health checks, bounded restart delays, repeated-failure alerts and maintenance mode. Check the scheduler actually processes a test job.
- [ ] **11** Define lock, unlock, power, battery, sleep and resume behavior. Defer interactive work when locked. Recover network, audio and GPU resources after interruptions.
- [ ] **12** Persist execution checkpoints and unique operation IDs. Restore unstarted work and preserve paused jobs. Mark uncertain external effects for review before retry.
- [ ] **13** Record reminder delivery and implement missed-reminder handling. Test restart around the scheduled time.
- [ ] **14** Set concurrency and resource limits. Monitor CPU, GPU, memory, disk, battery and queue depth. Rotate and redact logs.
- [ ] **15** Schedule backups and run a restore drill. Provide separate microphone mute, stop current session, pause scheduling and full shutdown controls.
- [ ] **16** Run a 72-hour trial with worker crashes, disconnected internet, reboot and sleep recovery. Record downtime, duplicate actions and lost tasks.

**Acceptance test** — Core works without the panel. Every interrupted job is accounted for. No duplicate external actions or unexplained loss in the trial.

## 3. Build the shared task system locally · P1

**Implementation area** — prime_core/service.py, prime_core/http_server.py, prime_core/client.py, prime_desktop/state.py, prime_desktop/panel.py

- [ ] **17** Make Core the only writer of shared task state. Migrate reversibly to global task IDs while preserving short spoken IDs and existing history.
- [ ] **18** Add device, capability, session and conversation records. Track originating and executing device separately, including last contact.
- [ ] **19** Define allowed task transitions, plan versions, step dependencies, progress counts, output references, failure reasons and timestamps.
- [ ] **20** Commit state changes and ordered events together. Add snapshots, event cursors, retention and snapshot recovery after a cursor expires.
- [ ] **21** Expose authenticated task queries, controls and a live event stream. Reuse request IDs, check revisions and reject conflicting updates with a fresh state.
- [ ] **22** Assign each step to one worker at a time. Expire abandoned assignments and reject late results. Verify uncertain outcomes before reassigning work.
- [ ] **23** Replace panel database polling with a Core client. Show current step, responsible device, last update, blockers, activity, outputs and offline state.
- [ ] **24** Unify voice and text controls for status, pause, resume, cancel, priority, clarification and approval. Explain any action already in progress.
- [ ] **25** Test two laptop clients with concurrent edits, repeated requests, network loss, replay and service restarts. Measure propagation and catch-up.

**Acceptance test** — Both clients converge on the same timeline. Target 95% of online updates within two seconds and normal reconnect recovery within ten seconds.

## 4. Enable conversational control and shared context · P1

**Implementation area** — prime_integrated.py, prime_core_voice_gateway.py, voice_engine.py, prime_desktop/providers.py, prime_desktop/engine.py

- [ ] **26** Configure an approved AI provider. Verify a real response, credential protection, available vision support, usage caps, timeout behavior and offline commands.
- [ ] **27** Benchmark wake word, endpointing, both recognizers and speech output with varied commands and noise. Record false wakes, misses, transcription errors and response latency.
- [ ] **28** Support one voice and text thread. Stop spoken output on interruption, distinguish corrections from new requests and prevent speech feedback loops.
- [ ] **29** Persist opt-in conversation history, project decisions, task links, explicit preferences and routines. Separate device-only and shared data before retrieval.
- [ ] **30** Implement search, retention, edit, export and deletion. Confirm private memories stay out of shared context, event logs and notifications.
- [ ] **31** Add structured planning, tool selection and clarification. Check permissions independently of model output. Bind approvals to the exact action and plan version.

**Acceptance test** — Resume a conversation after restart, correct it by text and retrieve a prior project by voice. Verify changed plans invalidate old approvals.

## 5. Deliver Skydive-style Windows interaction · P1

**Implementation area** — New signed-in Windows session agent, overlay and input controller integrated with Core

- [ ] **32** Start an explicit, visible screen session. Let the user select allowed windows. Exclude secure prompts and sensitive fields. Default to no screenshot retention.
- [ ] **33** Read Windows accessibility controls and permitted visual context. Resolve references such as ‘this paragraph’ and ask when targets are ambiguous.
- [ ] **34** Build a guidance overlay for highlights, arrows, simple drawings, next-action previews and instructions without taking input focus.
- [ ] **35** Before enabling input, implement local mouse takeover, double Escape, voice stop and a visible stop button. Drop queued input on stop, lock or unexpected focus changes.
- [ ] **36** Grant exclusive desktop control to one session. Keep unrelated background jobs running. Block overlapping app actions.
- [ ] **37** Add verified clicking, typing, scrolling, keyboard shortcuts and app switching. Check focus before acting, inspect the result and stop on unexpected changes.
- [ ] **38** Treat documents and screen text as untrusted content. Require explicit approval for sensitive actions. Stop at authentication prompts for local handoff.
- [ ] **39** Accept spoken or typed course corrections during work. Cancel superseded steps, inspect the current screen again and preserve completed work.
- [ ] **40** Publish redacted action progress and blockers to Core. Measure first-action, correction and stop latency across scaling settings, multiple displays and changing windows.

**Acceptance test** — Guide a formatting change, edit a sample document, change direction mid-task and transfer selected content to another approved app. Confirm no new input after takeover, lock or stop.

## 6. Complete laptop productivity and release · P2

**Implementation area** — prime_brain, prime_workflows.py, prime_desktop tools, planning, scheduling and panel

- [ ] **41** Verify app launching, browser search, time, calculations, folders, exact file writes, reading, search, ZIP contents, notes, to-dos, reminders and multi-step commands.
- [ ] **42** Verify research citations, drafting, summarization and saved reports. Check artifacts open correctly and references support claims.
- [ ] **43** Test parallel jobs, dependencies, file conflicts, approvals, priorities, pause, resume, cancellation, routine scheduling and partial failures.
- [ ] **44** Implement configurable completion, failure, deadline, outage and approval notifications. Add quiet hours, deduplication and optional daily summaries.
- [ ] **45** Complete the control center with live tasks, device health, memory controls, conversation history, permissions, AI settings, recovery and usage monitoring.
- [ ] **46** Consolidate offline regression and live acceptance tests. Document setup, account boundaries, dependency installation, backup, recovery and rollback. Rehearse a clean install.
- [ ] **47** Run a seven-day laptop trial including offline operation, wake and resume, interrupted work, live corrections, restore and two-client synchronization. Record failures and rerun affected tests.

**Acceptance test** — Release the laptop only after all earlier gates pass. Demonstrate a voice-started report, a live correction, recoverable interruption, verified output and accurate status on both clients.

## 7. Establish independent availability and secure pairing · P3

**Implementation area** — New private coordinator deployment and device gateway

- [ ] **48** Select phone OS and an always-on home or hosted environment. Decide where shared content may reside and which jobs can run there.
- [ ] **49** Move authoritative shared state to one coordinator with a verified backup and rollback procedure. Retire the laptop’s shared writer before accepting new remote commands.
- [ ] **50** Connect the laptop through a private authenticated channel. Keep local Core on loopback. Provide per-device pairing, scoped permissions, expiration and revocation.
- [ ] **51** Add device presence, capability routing, encrypted result transfer, offline queues, command expiration and conflict review. Keep device-only memories local.
- [ ] **52** Test the coordinator with the laptop off. Accept and track new requests, run supported independent jobs and mark Windows-only work waiting for the laptop.

**Acceptance test** — The coordinator retains history while the laptop is off. Revoked clients lose access. A stale queued action cannot run silently after reconnect.

## 8. Ship the phone companion and verify both directions · P4

**Implementation area** — New mobile client, notifications and permission-scoped phone worker

- [ ] **53** Build a read-only dashboard for tasks, current step, blockers, device health, history, permitted results, last sync and cached offline state.
- [ ] **54** Add push notifications with private lock-screen previews and event catch-up after opening. Test delayed and duplicate delivery.
- [ ] **55** Add text and push-to-talk, shared conversation resume, project context and explicit memory controls. Evaluate hands-free activation on the selected OS.
- [ ] **56** Enable task creation, modification, pause, resume, cancellation, priority, clarification and scoped approvals. Keep live screen sessions under local control.
- [ ] **57** Support permitted phone actions requested from the laptop. Show phone progress on the laptop and support explicit handoff and authorized file downloads.
- [ ] **58** Run both directions over Wi-Fi and mobile data. Test laptop sleep, phone restart, revoked credentials, lost connectivity, simultaneous edits and coordinator recovery.

**Acceptance test** — Start research on the phone, follow it on the laptop, revise it from the phone and retrieve the same output on both. Run a permitted phone action from the laptop and verify its timeline.

## Optional extensions after the core release

Prioritize by actual use. Candidate extensions include dedicated PDF, Word, spreadsheet and slide adapters, local document indexing, calendar integration, email drafts, permission-based clipboard help and a local reasoning model after hardware benchmarks. These are separate from the required live control, continuous operation and cross-device milestones.
