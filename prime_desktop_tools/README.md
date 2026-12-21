# PRIME Desktop 2.1.1 — multitasking and flexible commands

A laptop upgrade for **your existing working PRIME installation at `D:\PRIME_AI`**.
It connects new task tools and a desktop control panel to the same authenticated Core
used by your voice loop. It does not include model weights or replace your trained wake
word, Silero recorder, Parakeet service, speech output, or Windows sign-in task.

Version 2.1.1 repairs two Windows database-handle cleanup errors in the upgrade
tests. Shutdown now waits for running workers and their final event writes to
finish; the migration test explicitly closes its fixture connection. Test output
uses stdout so PowerShell does not format ordinary test progress as a native
command error. The installer still requires all tests to pass before installation.
When replacing an earlier download, extract this ZIP into a new folder.

## Install on your laptop

1. Download the ZIP and use **Extract All** in Windows Explorer.
2. Inside the extracted `PRIME_Desktop_v2` folder, double-click **INSTALL.cmd**.
   Run under your usual Windows account. The installer needs permission to manage your
   existing `PRIME Assistant` scheduled task. If Windows reports access denied, run
   the installer as administrator under that same account.
3. The installer runs offline tests, backs up affected files, stops PRIME through its
   existing stop workflow, installs the upgrade, tests again, and starts PRIME.
   The control panel opens. Allow the existing Parakeet service time to load.
4. For flexible understanding, AI questions, planning, drafting and research, open **`D:\PRIME_AI\CONFIGURE_AI.cmd`**.
   Select the provider that actually issued your key. Enter it only in the hidden local
   prompt. A short real API request must pass before the configuration is saved.
5. Use **`D:\PRIME_AI\PRIME_DESKTOP.cmd`** whenever you want to see commands and results.
   Closing this panel leaves the existing background voice service running.

For a project installed elsewhere, run this in Windows PowerShell from the extracted folder:

```powershell
& powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File ".\Install-PrimeDesktop.ps1" -ProjectRoot "E:\PRIME_AI"
```

These are Windows instructions, not WSL Bash commands. No new Python packages or GPU
models are required by this upgrade. Python's standard Windows tkinter component is
used for the panel. Your original runtime dependencies must already be installed.

## What works

| Feature | Example |
|---|---|
| Existing wake-to-command loop | “Hey Prime”, then “Open Calculator” |
| Existing sequential actions | “Open Calculator then open Notepad and finally tell me the time” |
| Time, date, apps, websites, browser searches | “What time is it?”; “Search for Python tutorials” |
| Workspace folders | “Create folder Battery Study” |
| Exact text files | `Write file Battery Study/notes.txt containing Start with cell chemistry.` |
| File reading/search | `Read file Battery Study/notes.txt`; `Find files notes` |
| ZIP archives | “Archive folder Battery Study” |
| Notes | “Take a note Call the repair shop tomorrow”; “Show notes” |
| To-dos | “Add task Buy a notebook”; “Show tasks”; “Complete task 3” |
| Explicit personal preferences | “Remember that I prefer short answers”; “Show memories”; “Forget memory 4” |
| Reminders | “Remind me in 10 minutes to take a break”; “Show reminders”; “Cancel reminder 5” |
| Calculations | `Calculate (125 * 4) / 2` |
| AI questions | “Ask Prime explain solid state batteries” |
| Web research | “Research practical uses of solid state batteries and create a report” |
| Research alias | “Search practical uses of solid state batteries and create a report” |
| Document drafts | `Draft document battery_overview.md about solid state batteries` |
| File summaries | `Summarize file Battery Study/notes.txt` |
| Complex task planning | “Plan a battery research project with a folder, a report and a zip archive” |
| Progress/results | “Task status”; “Task status 7”; “Read task 7” |
| Plan review and execution | Review task 7 in the panel, then “Run plan 7” |
| Cancel queued work/future steps | “Cancel task 7” |
| Flexible app wording | “Could you please launch the calculator for me?” |
| Natural questions | “How does recursion work?” then “Give me a shorter example” |
| Parallel goals | “Research batteries while drafting a separate study guide” |
| See active work | “Active jobs”; “What are you doing?” |
| Pause/resume | “Pause task 7”; “Resume task 7” |
| Queue priority | “Prioritize task 7”; “Set task 7 priority low” |
| Answer a clarification | “Reply to task 7: use the Battery Study folder” |
| Reusable routines | “Save plan 7 as Study setup”; “Run routine Study setup”; “Show routines” |
| Open output | “Open latest research report”; “Open workspace” |

Use the IDs that PRIME returns; the numbers above are examples. For accurate paths or
long file content, type the command in the control panel. Speech recognizers may change
punctuation in filenames. Individual commands are limited to 1,000 characters by your
existing Core. Research and model-created drafts can generate longer output.

## How complex work runs

The planner turns a goal into up to twelve **typed, installed tools**. The complete plan is
validated before any action. Its arguments are displayed in Tasks & plans. Click
**Run selected plan** or say **Run plan N** after reviewing it. A plan cannot be submitted
twice. Independent steps can run concurrently. New steps stop after a failure or cancellation;
steps already running may finish, and the step log records their outcomes.

For example, a plan can create `Battery Study`, research a topic into that folder, write
a summary, and archive the folder. The planner cannot run arbitrary shell commands,
install software, delete your documents, send messages, or invent a new capability.
Requests outside the installed tools need a new tool implementation.

Slow work runs in up to three background jobs so Core stays responsive to voice commands.
A shared pool runs up to three plan steps, and all AI requests share a three-call limit.
Up to twelve running, queued or paused jobs are allowed. Contextual conversations run in
submission order so follow-up answers receive the preceding turn.
The panel updates as work finishes. With voice alone, use **Task status N** or **Read
task N** to hear the answer. PRIME does not interrupt microphone capture with background
speech. Completed actions are recorded; cancellation does not undo them. If PRIME
restarts during a task, that task is marked interrupted and is not replayed automatically.

## Flexible understanding and clarification

You no longer have to begin every question with **Ask Prime**. Common polite phrases and
app-launch synonyms work locally. Other wording uses the configured model, which returns
one of four outcomes: an answer, a clarification question, a supported action plan, or an
explanation of a capability PRIME does not have. Inferred action plans never execute as
part of interpretation. Read their steps and use **Run plan N**.

When a task says **needs input**, select it and click **Reply**, or type/say
`Reply to task 7: use the Battery Study folder`. The original request stays attached to the
same task. The model receives up to the last eight AI conversation messages; use **Clear
conversation** to clear that active context. It is not perfect memory and does not
retrain the model. Use **Remember that ...** for preferences you want stored explicitly.

No assistant can understand every possible command or control every app without tools.
Parakeet remains the same English speech recognizer; this upgrade does not add another
spoken language or fix transcription mistakes. A typed request can help with names and
paths. If an old explicit app workflow contains an unsupported step, its existing
preflight still blocks all actions; use **Plan ...** to request a broader supported plan.

## Parallel tasks, dependencies and control

- **Three jobs at once:** submit a research task and an unrelated document draft; both
  can progress while PRIME continues listening for wake words. Model/tool rate limits
  still apply, and throughput depends on your connection and provider.
- **Dependency-aware plans:** steps list an `id` and `after` dependencies. Independent
  steps run together; a ZIP step can wait for all its document steps. Shared folders,
  files and app actions are coordinated so conflicting work is not run simultaneously.
- **Pass results onward:** a dependent draft instruction or file content can reference
  `{{research.result}}`. The earlier result is inserted as data, not executable code.
  References cannot choose commands or paths. Expanded content is limited to 20,000
  characters and fails with an explanation if it exceeds that limit.
- **Pause:** queued jobs pause immediately. Running plans stop launching new steps and
  wait for current steps to finish. They become **paused** once drained. Then **Resume
  task N** continues remaining steps without repeating recorded successful actions.
  An already running single answer/research call cannot freeze mid-call.
- **Cancel:** stops queued work and future steps. Already running actions or network
  calls may finish; their effects remain. No automatic repeated paid retries occur.
- **Priority:** high/normal/low determines which queued job takes the next free job slot.
  It does not interrupt current work or change the dependency order inside a plan.
- **Restart:** queued/running jobs become **interrupted** and are never replayed. Plans
  already safely paused retain completed-step checkpoints and can be resumed explicitly.
- **Routines:** save a plan under a name. Running that routine creates a new reviewable
  copy with the same fixed arguments. It does not silently replace paths or overwrite
  files. Use a new plan if those arguments need to change.

The Tasks tab shows status, priority, completed step count and the activity log. For voice
results, ask **Task status N** or **Read task N**; background AI jobs do not speak over an
active microphone session. Closing the panel does not cancel jobs. Reminders keep being
checked even while background jobs are busy.

Graceful engine shutdown stops new work and waits for actions or API calls already
in progress, then closes worker resources. It can therefore take as long as a
current operation; it does not abandon a database write to return immediately.

## Provider setup and the earlier HTTP 401

The old research feature sent requests to OpenAI. A key from a different provider will
not authenticate there. This upgrade stores separate provider-specific credentials,
uses the selected provider's endpoint, catches common key/provider mismatches, and
verifies a real model call before saving.

- **Groq:** the default model is `openai/gpt-oss-120b`, served by **Groq**. Despite “openai”
  in its model name, this option requires a **Groq API key**. Research uses its browser-search tool.
- **OpenAI:** enter an available Responses API model ID from your API project. For
  research, choose one supporting `web_search`. Authentication success alone does not
  guarantee that every model/tool is permitted in your project.
- **Local commands only:** apps, explicit workflows, notes, files, reminders and calculations
  work without an AI key. AI tasks report that configuration is needed.

Your ChatGPT subscription is not used as an API credential. API access, quotas and any
charges are controlled by the selected provider. No automatic repeated paid retries are made.
The setup check uses a short generation; it does not verify research quality or every tool.

Do not put keys in source files, screenshots, logs, or chat. Windows DPAPI binds saved
credentials to your signed-in Windows account. The old research key file is left alone.

Implementation references checked for this release:

- [Groq API compatibility](https://console.groq.com/docs/openai)
- [Groq GPT-OSS browser search](https://console.groq.com/docs/tool-use/built-in-tools/browser-search)
- [Groq model deprecations](https://console.groq.com/docs/deprecations)
- [OpenAI Responses web search](https://developers.openai.com/api/docs/guides/tools-web-search)

## Files, memory and privacy

- All new document operations are scoped to **`D:\PRIME_AI\prime_workspace`**.
  Files outside it are not read or changed by these tools. Put a document there before
  asking PRIME to summarize it. Existing files are not overwritten.
- Notes, to-dos, preferences, reminders, task outputs and task event logs live in
  **`data\prime_desktop\prime.sqlite3`**. They persist across restarts.
- The API key is encrypted. The local task database and generated documents are ordinary
  local files, not encrypted. Your existing Core also keeps its command audit log.
- Explicitly saved memories are included with AI answers and planning requests to personalize
  answers. They do not retrain a model. **Forget memory N** removes an item from active
  personalization; prior task/audit history can still contain it. **Clear conversation**
  clears the in-memory AI conversation, not stored task history.
- Questions, goals, unrecognized requests, research topics, draft instructions and explicitly selected text for
  summaries are sent to your selected AI provider. The existing Parakeet voice pipeline
  stays local. When AI is configured, unrecognized command text is sent for interpretation along with
  recent AI conversation context and explicitly saved preferences. Audio and arbitrary
  files are not sent by that interpretation step. Explicit file summaries send that file text.
- Summaries use at most the first 30,000 characters of a selected file and disclose
  truncation. Files are limited to 200 KB; archive inputs to 500 files and 20 MB.
- Research HTML escapes generated text and provides clickable source links. If a provider
  returns no source URLs, the saved report explicitly says its citations need verification.

Reminders appear as Windows message boxes while PRIME Core runs in your interactive
sign-in session. Missed reminders are delivered when Core starts again. They do not
wake a powered-off laptop. The panel's reminder list is the persistent record.

## Checks after installation

1. In the panel, type `What time is it?`, then `Open Calculator`.
2. Say “Hey Prime”, then “Do not open Notepad”. It must not open Notepad.
3. Type `Create folder Desktop Test`, then `Write file Desktop Test/check.txt containing PRIME is ready.`
4. Type `Read file Desktop Test/check.txt` and check the exact text.
5. Configure AI, then `Ask Prime explain how a microphone works`. Check the Tasks tab.
6. Try a research report. Check both its content and source links.
7. Try a parallel plan. Confirm its file paths before running it. Check step dependencies
   and the activity log. Try Pause then Resume while it is running.
8. Sign out/in once to verify the retained greeting, silence handling, and wake-word loop.

`CHECK_PRIME.cmd` prints read-only diagnostics without printing credentials. The Voice
log tab shows your existing `logs\prime_autostart_runtime.out.log`. After a timeout,
inspect Tasks before submitting the same action again.

## Roll back

The installer saves affected code under `backups\prime_desktop_<timestamp>`. It restores
those files automatically if a copy, compilation or installed test fails. A later manual
rollback uses:

```powershell
& powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "D:\PRIME_AI\prime_desktop_tools\Rollback-PrimeDesktop.ps1"
```

Then start the existing `prime_autostart\RUN_PRIME_NOW.bat`. Rollback restores prior code
and retains your new documents, notes, history and settings. It does not restore or alter
model weights. Backups are not deleted automatically.

## Tested and remaining

Automated tests cover local tools, path boundaries, exact file content, cancellation,
persistent reminders, reviewed plans, stop-on-failure, provider routing, error redaction,
parallel scheduling, dependency checks, pause/resume checkpoints, queue priority,
clarification, routine storage, v2.0 database migration, and the existing Core's audit/replay contract. These tests use fake AI replies and app
launchers; they do not pretend to exercise your API account, Windows microphone, or GUI.
The Windows installer also runs a real DPAPI round-trip test.

This is a functional **laptop upgrade**, not proof that every possible task is supported.
It requires live installation and the checks above on your laptop. Phone pairing,
authenticated remote access, email/calendar integrations, unrestricted screen control,
and unattended destructive actions are not implemented in this release. Core remains
loopback-only. Those are separate extensions; do not expose its port to the internet.

## Upgrade structure

The audio/voice pipeline stays separate from `prime_desktop` (tools/providers/jobs/UI).
`command_executor.py` is the Core-compatible integration point. New tasks can be added
to `SPECS`, argument validation, resource claims, tool execution and command routing with
focused tests. The new `planning.py` and `scheduling.py` modules separate interpretation
and dependency validation from concurrency limits. Standard-library code is used throughout.
Models are selected in configuration; provider changes do not require retraining audio.
Keep this release ZIP and the installation backup for a reproducible rollback.
