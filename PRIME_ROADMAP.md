# PRIME | One assistant across laptop and phone

**Archived revision 1.** Use the [revised architecture and 58-task implementation plan](PRIME_MASTER_PLAN.md) for current priorities.

Planning baseline • 21 December 2026

The laptop is the first working product. Both devices will eventually share tasks, conversations, selected memories and results. Each device runs only actions it supports and has permission to perform. The phone app comes after laptop acceptance. [OpenAI Skydive](https://openai.com/index/meet-skydive/) is the reference for live desktop interaction. Continuous background service and cross-device coordination are additional PRIME goals.

## Current baseline

Keep the authenticated local Core, request IDs, audit trail, voice pipeline, command registry, SQLite job store, scheduler and panel. The previous review passed 63 tests across Core, routing, voice gateway, workflows and launcher structure. Those tests do not establish live availability.

The last observed launch failed waiting for Parakeet. Core and Parakeet were unreachable during diagnostics. The provider setting was offline. The panel reads local job records every two seconds. Restart marks queued and running jobs interrupted. Recent AI dialogue lives in memory. These are the starting points for the work below.

## P0 | Repair laptop startup and protect existing work

- [ ] 01 Back up code, settings, models and a consistent database snapshot. Verify restoration in isolation. Track source versions and dependencies separately from credentials, recordings and runtime data.
- [ ] 02 Reproduce the startup failure. Check the WSL distribution, launch account, path conversion, STT lab, NeMo environment, server file, model resources and WSL logs. Record the first failing command and fix its cause.
- [ ] 03 Start Core independently of speech and AI. Keep typed commands, jobs and reminders available during model loading or failures. Separate Core readiness from speech readiness.
- [ ] 04 Try Faster-Whisper when Parakeet is unavailable at startup. Verify the fallback model works offline. If both fail, show text-only mode and retry speech with bounded delays.
- [ ] 05 Repair shutdown and process ownership. Prevent duplicate listeners and workers. Report exit codes and distinguish intentional stops from crashes.
- [ ] 06 Extend diagnostics to check actual voice, Core, provider and scheduler readiness. Show the last failure, time, recovery action and useful exit status without exposing secrets.

**Exit test** Run three cold starts. Disable Parakeet deliberately in a test environment. Confirm typed commands and reminders still work, verify fallback transcription and restore primary speech without duplicating services.

## P1 | Make laptop operation continuous

- [ ] 07 Run Core and scheduling at boot under a restricted account with access to the intended data. Keep audio, GUI, user credentials and app automation in the signed-in session. Test account boundaries.
- [ ] 08 Add health monitoring, timeouts, restart limits, backoff and alerts for repeated failures. Respect manual stop and maintenance mode.
- [ ] 09 Handle lock, unlock, sleep, wake, power loss, network changes, audio disconnects and model failures. Queue or defer actions that require an interactive session. Define plugged-in and battery behavior.
- [ ] 10 Save job and step checkpoints. Restore unstarted work safely, preserve paused work and reconcile uncertain actions before retrying. Never silently repeat paid calls or external effects.
- [ ] 11 Persist reminder delivery state. Define missed-reminder handling and prevent duplicate notifications after recovery.
- [ ] 12 Rotate logs, monitor CPU, GPU, memory, disk and power use, and schedule backups with restore checks. Provide microphone mute, listening indicator and a stop-all control.

**Exit test** Run for 72 hours on an awake, powered laptop, then seven days before phone development. Include worker crashes, reboot, network loss and sleep/wake. Log downtime, missed reminders, duplicate actions and resource trends. Require no unexplained task loss or duplicate actions.

## P1 | Build shared progress on the laptop

- [ ] 13 Make Core the authority for tasks. Add stable global IDs alongside existing spoken task numbers, originating device, executing device, conversation ID, revision, timestamps and last heartbeat. Migrate existing records reversibly.
- [ ] 14 Define task states for queued, running, waiting for device, needs input, awaiting approval, paused, interrupted, failed, cancelled and completed. Record the current step, completed count, total when known, result links and actionable errors.
- [ ] 15 Write each state change and its ordered event together. Add authenticated snapshot, event stream and catch-up APIs. Handle reconnects, duplicate requests, conflicting edits and expired event history.
- [ ] 16 Move the panel from direct database reads to Core. Display live status, last update, active device, timeline, results and offline warnings. Show an indeterminate state when total work is unknown.
- [ ] 17 Route voice and typed status, pause, resume, cancel, priority, clarification and approval through the same task controls. Explain when a running action must finish first.
- [ ] 18 Test two independent laptop clients. Simulate disconnection, simultaneous changes, repeated submissions and restart. Check that both converge on the same result.

**Proposed target** Deliver 95% of progress changes within two seconds to connected, active clients on a healthy network. Reconcile within ten seconds of reconnect in normal tests. Display stale status immediately after detecting loss of contact.

## P1 | Live Windows control inspired by Skydive

Build alongside shared progress after startup recovery works. Keep the background scheduler available continuously. Screen access and desktop control require a visible, user-started session.

- [ ] 18a Start with read-only guidance in a selected window. Identify controls through Windows accessibility information and permitted screen capture. Highlight targets on an overlay and resolve references like “this paragraph.” Exclude sensitive windows and avoid storing screenshots by default.
- [ ] 18b Before enabling input, show the active session and implement mouse takeover, double Escape to stop, and automatic pause on lock or unexpected window changes. Drop pending input on takeover.
- [ ] 18c Enable clicking, typing, scrolling and switching between approved apps. Verify the target before each action and the result afterward. Stop on ambiguity. Treat screen content as data and require confirmation for sensitive actions.
- [ ] 18d Allow voice and text in one live session. Interrupt speech output, discard superseded actions and apply corrections against the latest screen. Give one session exclusive control of input while background jobs continue.
- [ ] 18e Publish action progress to Core without raw screen content. Measure first-action delay, correction latency, stop latency and success across display scales. Verify that a stopped session cannot resume without permission.

**Exit test** Point out a formatting control, then format a sample document by voice. Change the instruction mid-task by text, transfer selected content to a second approved app and take over with the mouse. Verify no further input after takeover. Repeat with double Escape and a locked session.

## P2 | Complete the laptop assistant

- [ ] 19 Configure a chosen AI provider and validate access, privacy preferences, usage limits, timeout handling and offline behavior. Keep explicit local commands available without AI.
- [ ] 20 Verify wake word, endpoint detection, primary and fallback transcription, voice replies, interruption and microphone recovery. Measure false wakes, missed wakes, command accuracy and latency in quiet and noisy rooms.
- [ ] 21 Persist conversations by thread with opt-in history, retention controls, clear/export/delete and explicit shared versus device-only memories. Test follow-up questions after restart.
- [ ] 22 Validate apps, browser search, calculations, files, ZIP results, notes, tasks, reminders, memory and multi-step commands. Confirm results on disk or in the target app.
- [ ] 23 Validate research with source links, drafting, summaries, reviewed plans, parallel jobs, dependencies, conflicting file operations, routines and cancellation. Require review for sensitive actions and bind approval to the reviewed plan.
- [ ] 24 Add configurable proactive alerts for deadlines, completion, failed jobs, blocked decisions and device outages. Include quiet hours, deduplication and a daily summary option.
- [ ] 25 Consolidate offline regression tests, live acceptance checks, setup instructions, recovery guide and rollback procedure. Complete a clean installation and restore rehearsal.

**Laptop release gate** Pass P0–P2, the seven-day trial and the two-client test. Start a multi-step task by voice, inspect it in the panel, recover from interruption, resume safely and retrieve the final result by voice and text.

## P3 | Connect the phone after laptop acceptance

- [ ] 26 Choose the phone platform and availability model. If progress and command intake must continue when the laptop is off, deploy an always-on home server or hosted coordinator first. Migrate authority to that single coordinator and keep the laptop as a worker.
- [ ] 27 Add a private encrypted connection, explicit device pairing, separate revocable credentials, device permissions and a lost-phone revocation flow. Keep the existing local Core port private.
- [ ] 28 Build a read-only phone dashboard first. Show device health, tasks, current step, progress, last sync, history and permitted results. Cache last-known state with clear offline labels.
- [ ] 29 Add push notifications and catch-up on open. Hide sensitive content on locked screens. Test background delivery on the chosen phone OS.
- [ ] 30 Add phone text and push-to-talk, shared conversation resume, task creation, approval, pause, resume, cancellation and priority. Route tasks to a capable available device. Expire stale queued commands.
- [ ] 31 Add permission-scoped phone actions and report their progress to the laptop. Support explicit result transfer and handoff without running the same step twice. Evaluate hands-free activation separately against OS capabilities.
- [ ] 32 Test both directions across Wi-Fi and mobile data, offline periods, simultaneous controls, laptop sleep, phone restart, revoked devices and coordinator recovery. Verify protected actions cannot run on an unauthorized device.

**Final acceptance** Start research from the phone, observe live laptop progress, approve the draft from either device and retrieve the same result on both. Start a supported phone action from the laptop and see its progress return. Disconnect and reconnect either device without losing or repeating work.
