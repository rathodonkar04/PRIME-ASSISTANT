"""Responsive commands, contextual interpretation and bounded concurrent workflows."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import ctypes
from ctypes import wintypes
import json
import logging
import os
from pathlib import Path
import re
import threading
import time

from prime_brain.contracts import CommandResult, PermissionLevel, SkillExecution
from prime_brain.normalization import normalize_command

from .planning import interpretation, planner_prompt, resolve_step
from .providers import Provider, ProviderError
from .scheduling import BoundedProvider, Deferred
from .state import Store
from .tools import NETWORK_TOOLS, READ_TOOLS, Toolbox, ToolError

HELP = '''PRIME Desktop 2.1 commands
Speak or type naturally: "Could you launch Calculator?", "Explain recursion".
Unrecognized wording goes to your configured AI: an answer, question or reviewed plan.
Open Calculator; Open Notepad; What time is it?
Open calculator then open Notepad and finally tell me the time.
Create folder Battery Study
Write file Battery Study/notes.txt containing My first research notes.
Read file Battery Study/notes.txt; List files; Find files notes
Archive folder Battery Study
Take a note Call the repair shop tomorrow
Show notes; Add task Buy a notebook; Show tasks; Complete task 3
Remember that I prefer short answers; Show memories; Forget memory 4
Remind me in 10 minutes to take a break; Show reminders; Cancel reminder 5
Calculate (125 * 4) / 2
Ask Prime explain how solid state batteries work
Research practical uses of solid state batteries and create a report
Draft document battery_overview.md about solid state batteries
Summarize file Battery Study/notes.txt
Plan research on batteries while drafting a separate study guide, then archive both
Task status; Active jobs; Task status 7; Read task 7; Run plan 7
Pause task 7; Resume task 7; Cancel task 7; Prioritize task 7
Set task 7 priority low; Reply to task 7: use the Battery Study folder
Save plan 7 as Battery Routine; Show routines; Run routine Battery Routine
Open latest research report; Open workspace; Clear conversation

Three jobs and three plan steps can progress concurrently; dependent steps wait.
Model-inferred actions always need review and Run plan <number>.
Pause takes effect between steps; calls already running can finish.
Files stay inside this project's prime_workspace. Unknown requests and conversation
context use the configured AI provider. Local explicit commands work without it.
'''


class DesktopCapability:
    priority = 0
    def __init__(self, name, description, permission):
        self.name, self.description, self.permission = name, description, permission
    def match(self, command):
        return None
    def execute(self, match):
        return SkillExecution(False, 'Use the PRIME Desktop command dispatcher.')


def result(command, text, *, success=True, intent='desktop_command', permission=PermissionLevel.INFORMATION):
    return CommandResult(True, success, text, intent, permission, normalize_command(command))


def friendly_command(command):
    """Small deterministic aliases; preserve literal text and filenames after prefixes."""
    text = command.strip()
    text = re.sub(r'^(?:hey\s+)?prime[,!:\s]+', '', text, count=1, flags=re.I)
    for _ in range(3):
        text = re.sub(r'^(?:please\s+|(?:could|can|would) you\s+)', '', text, count=1, flags=re.I)
    m = re.fullmatch(r'(?:open(?: up)?|launch|start|bring up)\s+(?:the\s+)?(calculator|notepad|visual studio code|vs code)(?:\s+for me)?[.!?]*', text, re.I)
    if m:
        app = 'Visual Studio Code' if m[1].casefold() in ('vs code','visual studio code') else m[1]
        return 'Open '+app
    if re.fullmatch(r'(?:tell me (?:the )?(?:current )?time|what(?: is|\x27s) the time)(?: please)?[.!?]*', text, re.I):
        return 'What time is it?'
    return text


class DesktopEngine:
    def __init__(self, root, registry, *, provider=None, start_worker=True, recover=True, notifier=None):
        self.root = Path(root).resolve()
        self.registry = registry
        self.store = Store(self.root, recover=recover)
        self.provider = BoundedProvider(provider or Provider(self.root))
        self.tools = Toolbox(self.root, self.store, self.provider, registry)
        self.closed = threading.Event()
        self.notifier = notifier or self._notify
        self.history = []
        self.history_lock = threading.Lock()
        self.conversation_generation = 0
        self.worker = None
        self.job_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix='prime-job')
        self.step_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix='prime-step')
        for name, description, permission in (
            ('desktop_workspace','Workspace files, search and archives',PermissionLevel.SYSTEM_CHANGE),
            ('desktop_organizer','Notes, todos, preferences and reminders',PermissionLevel.SYSTEM_CHANGE),
            ('desktop_ai','Contextual answers and flexible command understanding',PermissionLevel.WEB_NAVIGATION),
            ('desktop_plans','Reviewed plans with parallel steps and dependencies',PermissionLevel.SYSTEM_CHANGE),
            ('desktop_jobs','Pause, resume, prioritize or cancel concurrent jobs',PermissionLevel.INFORMATION),
            ('desktop_routines','Save and reuse reviewed workflows',PermissionLevel.SYSTEM_CHANGE),
        ):
            registry.register(DesktopCapability(name,description,permission))
        if start_worker:
            self.worker = threading.Thread(target=self._work, daemon=True, name='prime-scheduler')
            self.worker.start()

    def close(self):
        """Stop new work and release worker-owned database handles before returning."""
        self.closed.set()
        if self.worker:
            self.worker.join()
        # A completed job status does not mean its final event has been written.
        # Drain job coordinators while their step pool is still available, then
        # join the step workers. Claimed jobs observe closed and finish cleanly;
        # already running actions/calls can finish, but no later steps start.
        self.job_pool.shutdown(wait=True)
        self.step_pool.shutdown(wait=True)

    @staticmethod
    def _notify(text):
        if os.name == 'nt':
            def show():
                message = ctypes.WinDLL('user32', use_last_error=True).MessageBoxW
                message.argtypes = [wintypes.HWND,wintypes.LPCWSTR,wintypes.LPCWSTR,wintypes.UINT]
                message.restype = ctypes.c_int
                message(None,text,'PRIME reminder',0x00040040)
            threading.Thread(target=show,daemon=True).start()

    def _work(self):
        running = set()
        while not self.closed.is_set():
            try:
                for reminder in self.store.due_reminders():
                    self.store.event('Reminder due: '+reminder['text'])
                    self.notifier(reminder['text'])
                running = {f for f in running if not f.done()}
                while len(running)<3 and not self.closed.is_set():
                    job = self.store.claim_next()
                    if not job:
                        break
                    running.add(self.job_pool.submit(self._process,job))
            except Exception:
                logging.warning('PRIME scheduler could not access its store; retrying without replaying actions.')
            self.closed.wait(0.1)

    def process_next(self):
        """Synchronous entry used by offline tests; the live scheduler uses three job workers."""
        job = self.store.claim_next()
        if not job:
            return False
        self._process(job)
        return True

    def _context(self):
        with self.history_lock:
            history = list(self.history)
            generation = self.conversation_generation
        preferences = '\n'.join(r['text'] for r in self.store.items('memory')[-10:])[:2500]
        return history, generation, preferences

    def _remember_turn(self, prompt, answer, generation):
        with self.history_lock:
            if generation == self.conversation_generation:
                self.history.extend([{'role':'user','content':prompt}, {'role':'assistant','content':answer[:8000]}])
                self.history = self.history[-8:]

    def _process(self, job):
        job_id, kind = job['id'],job['kind']
        try:
            payload = json.loads(job['payload'])
            current = self.store.get_job(job_id)
            if current['cancel'] or self.closed.is_set():
                self.store.finish(job_id,'cancelled','No new work started.')
                return
            if current['pause']:
                self.store.finish(job_id,'paused',job['result'])
                return
            self.store.event('Started '+kind,job_id)
            status = 'completed'
            if kind in ('plan','interpret'):
                history, generation, preferences = self._context()
                prompt = payload['prompt']
                if payload.get('clarifications'):
                    prompt += '\nClarification exchange:\n'+json.dumps(payload['clarifications'],ensure_ascii=False)
                answer = self.provider.complete(prompt, json_mode=True, history=history,
                    system=planner_prompt(interpret=kind=='interpret')+'\nExplicit saved preferences: '+preferences)
                value = json.loads(answer.text)
                if kind == 'plan' and isinstance(value,dict) and set(value)=={'question'}:
                    if not isinstance(value['question'],str) or not 1<=len(value['question'])<=2000:
                        raise ToolError('The clarification question was invalid.')
                    mode, interpreted = 'clarify',value['question']
                elif kind == 'plan':
                    mode, interpreted = 'plan',self.tools.validate_plan(value)
                else:
                    mode, interpreted = interpretation(value,self.tools)
                if mode == 'plan':
                    self.store.set_plan(job_id,interpreted)
                    output = json.dumps(interpreted,indent=2,ensure_ascii=False)
                    status = 'awaiting_confirmation'
                else:
                    output = interpreted
                    status = 'needs_input' if mode=='clarify' else 'completed'
                self._remember_turn(payload['prompt'],output,generation)
            elif kind == 'execute_plan':
                plan = self.tools.validate_plan(json.loads(job['plan'] or job['result']))
                self.store.set_plan(job_id,plan)
                status, output, error = self._execute_plan(job_id,plan)
                self.store.finish(job_id,status,output,error)
                self.store.event('Task '+status,job_id)
                return
            elif kind == 'tool':
                output = self.tools.run(payload, allowed=lambda:self._allowed(job_id))
            elif kind == 'answer':
                history,generation,preferences = self._context()
                answer = self.provider.complete(payload['prompt'],history=history,system=(
                    "You are PRIME, Onkar's laptop assistant. Give clear useful answers. You have no local "
                    'action tools in this answer request. Never claim you opened, changed, sent or researched '
                    'something. Suggest Plan <goal> for actions and Research <topic> for current facts. '
                    'Explicit saved preferences: '+preferences))
                output=answer.text
                self._remember_turn(payload['prompt'],output,generation)
            else:
                raise ToolError('Unknown background job type.')
            if self.store.get_job(job_id)['cancel']:
                status='cancelled'
                output+='\nCancellation requested. Completed actions remain; see the task event log.'
            self.store.finish(job_id,status,output)
            self.store.event('Task '+status,job_id)
        except Deferred:
            current=self.store.get_job(job_id)
            self.store.finish(job_id,'paused' if current['pause'] and not current['cancel'] else 'cancelled',job['result'])
        except Exception as error:
            message=self._error(error)
            self.store.finish(job_id,'failed',job['result'],message)
            self.store.event('Task failed: '+message,job_id)

    @staticmethod
    def _error(error):
        return str(error) if isinstance(error,(ProviderError,ToolError)) else 'Task could not finish. Check its step log and input format. No automatic retry was made.'

    def _allowed(self,job_id):
        job=self.store.get_job(job_id)
        return not self.closed.is_set() and not job['cancel'] and not job['pause']

    def _execute_plan(self,job_id,plan):
        steps={s['id']:s for s in plan['steps']}
        numbers={s['id']:i for i,s in enumerate(plan['steps'],1)}
        records=self.store.steps(job_id)
        completed={k:v for k,v in records.items() if v['status']=='completed'}
        if any(v['status'] in ('running','failed') for v in records.values()):
            return 'failed','', 'A prior step may already have run. Review the event log; this plan will not replay it.'
        pending=set(steps)-set(completed)
        active={}
        failure=''
        deferred=set()
        abort=threading.Event()

        def execute(step):
            step_id=step['id']
            resolved=resolve_step(step,completed)
            def started():
                self.store.step(job_id,step_id,'running')
                self.store.event(f"Step {numbers[step_id]} started: {step['tool']} [{step_id}]",job_id)
            try:
                return self.tools.run(resolved,allowed=lambda:not abort.is_set() and self._allowed(job_id),started=started)
            except Deferred:
                raise
            except Exception:
                abort.set()
                raise

        while pending or active:
            control=self.store.get_job(job_id)
            stop=bool(failure or control['cancel'] or control['pause'] or self.closed.is_set())
            if not stop:
                for step in plan['steps']:
                    key=step['id']
                    if key in pending and set(step['after']).issubset(completed) and len(active)<3:
                        pending.remove(key)
                        active[self.step_pool.submit(execute,step)]=key
            if not active:
                break
            done,_=wait(active,timeout=0.1,return_when=FIRST_COMPLETED)
            for future in done:
                key=active.pop(future)
                try:
                    output=future.result()
                    completed[key]={'result':output,'status':'completed'}
                    self.store.step(job_id,key,'completed',output)
                    self.store.event(f"Step {numbers[key]} completed: {steps[key]['tool']} [{key}]\n{output[:1200]}",job_id)
                except Deferred:
                    deferred.add(key)
                    self.store.step(job_id,key,'pending')
                except Exception as error:
                    abort.set()
                    message=self._error(error)
                    failure=failure or f'Step {key} failed: {message}'
                    self.store.step(job_id,key,'failed',error=message)
                    self.store.event(f'Step {key} failed: {message}',job_id)
        control=self.store.get_job(job_id)
        status=('failed' if failure else 'cancelled' if control['cancel'] or self.closed.is_set()
                else 'paused' if control['pause'] or deferred else 'completed')
        if pending and status=='completed':
            status,failure='failed','No runnable steps remain. Check dependencies.'
        for key in pending | deferred:
            self.store.step(job_id,key,'pending' if status=='paused' else 'skipped')
        output='\n\n'.join(f"Step {numbers[s['id']]} [{s['id']}]: {completed[s['id']]['result']}"
                            for s in plan['steps'] if s['id'] in completed) or 'No steps were completed.'
        if status in ('cancelled','failed'):
            output+='\nAlready running steps may have finished. Completed actions are not undone.'
        return status,output,failure

    def queue(self,command,kind,payload):
        if kind in ('plan','answer','interpret') or (kind=='tool' and payload['tool'] in NETWORK_TOOLS):
            if self.provider.settings()['provider']=='offline':
                raise ProviderError('AI is not configured. Run CONFIGURE_AI.cmd. Local explicit commands remain available.')
        if kind=='tool':
            self.tools.validate(payload)
        job_id=self.store.add_job(kind,command,payload)
        return result(command,f'Task {job_id} started. Say task status {job_id}, or view it in the PRIME control panel.',
                      intent='desktop_task_queued',permission=PermissionLevel.WEB_NAVIGATION if kind!='tool' or payload['tool'] in NETWORK_TOOLS else PermissionLevel.SYSTEM_CHANGE)

    def understand(self,command):
        try:
            if self.provider.settings()['provider']=='offline':
                return result(command,'I could not map that wording to an installed action. Configure AI for flexible '
                    'understanding, or say Prime help for explicit local commands.',success=False,intent='unknown_command')
            return self.queue(command,'interpret',{'prompt':command})
        except (ProviderError,ValueError) as error:
            return result(command,str(error),success=False,intent='desktop_request_error')

    def status(self,command,job_id=None,*,read=False):
        job=self.store.get_job(job_id)
        if not job:
            return result(command,'No matching background task.',success=False)
        text=f"Task {job['id']}: {job['status'].replace('_',' ')}. {job['title']}"
        if job['error']:
            text+='\n'+job['error']
        if job['status']=='awaiting_confirmation':
            plan=json.loads(job['plan'] or job['result'])
            text+='\n'+plan['summary']+'\n'
            text+='\n'.join(f"{s.get('id',str(i))}. {s['tool']}: {json.dumps(s['args'],ensure_ascii=False)}; after: {', '.join(s.get('after',[])) or 'independent'}"
                            for i,s in enumerate(plan['steps'],1))
            text+=f"\nReview the steps; say run plan {job['id']} to execute."
        elif job['status']=='needs_input':
            text+='\n'+job['result']+f"\nSay Reply to task {job['id']}: followed by your answer."
        elif read:
            text+='\n'+job['result'][:2500]
            if len(job['result'])>2500:
                text+='\nThe full result is in the control panel.'
        elif job['status']=='completed':
            text+='\n'+job['result'][:350]+f'\nSay read task {job["id"]} for more.'
        rows=self.store.steps(job['id'])
        if rows:
            text+='\nSteps: '+', '.join(f"{key} {value['status']}" for key,value in rows.items())
        return result(command,text,success=job['status'] not in ('failed','interrupted'),intent='desktop_task_status')

    def handle(self,command):
        try:
            return self._handle(command)
        except (ProviderError,ToolError,ValueError,OSError) as error:
            text=str(error) if isinstance(error,(ProviderError,ToolError,ValueError)) else 'That file operation could not finish. Check the path and permissions.'
            return result(command,text,success=False,intent='desktop_request_error')

    def _handle(self, command):
        raw = command.strip()
        simple = normalize_command(raw)
        match = lambda pattern: re.fullmatch(pattern, raw, re.IGNORECASE | re.DOTALL)
        if simple in ('prime help','help','what can you do','show commands'):
            return result(command, HELP, intent='desktop_help')
        if simple in ('active jobs','show jobs','list jobs','what are you doing'):
            jobs=[j for j in self.store.jobs(100) if j['status'] in ('queued','running','paused','awaiting_confirmation','needs_input')]
            return result(command, '\n'.join(f"{j['id']}. {j['status'].replace('_',' ')} | priority {j['priority']} | {j['title']}" for j in jobs)
                          or 'No active jobs. Up to three jobs can run concurrently.', intent='desktop_task_status')
        if m := re.fullmatch(r'(pause task|resume task|prioritize task|stop task) (\d+)',simple):
            operation,job_id=m[1],int(m[2])
            if operation=='pause task':
                self.store.pause_job(job_id)
                response='Pause requested. Steps already running may finish; no further steps will start.'
            elif operation=='resume task':
                self.store.resume_job(job_id)
                response='Task resumed from its saved step progress.'
            elif operation=='stop task':
                changed=self.store.cancel_job(job_id)
                return result(command,'Cancellation requested.' if changed else 'That task is already finished or does not exist.',success=changed)
            else:
                self.store.priority(job_id,2)
                response='High priority set. It takes the next available job slot; running work is not interrupted.'
            return result(command,response,intent='desktop_task_control')
        if m := re.fullmatch(r'set task (\d+) priority (low|normal|high)',simple):
            self.store.priority(int(m[1]),{'low':0,'normal':1,'high':2}[m[2]])
            return result(command,'Task priority updated.',intent='desktop_task_control')
        if m := match(r'(?:reply to|clarify) task (\d+)\s*:\s*(.+)'):
            self.store.clarify(int(m[1]),m[2])
            return result(command,f'Task {m[1]} has your clarification. Check its updated result shortly.',intent='desktop_clarification')
        if m := match(r'save plan (\d+) as (.+?)[.!]?'):
            job=self.store.get_job(int(m[1]))
            if not job or not job['plan'] or job['status'] not in ('awaiting_confirmation','completed','paused'):
                raise ToolError('Choose an existing reviewed plan with saved steps.')
            plan=self.tools.validate_plan(json.loads(job['plan']))
            self.store.save_routine(m[2],plan)
            return result(command,f'Routine saved: {m[2]}. Use Run routine {m[2]} to review a fresh copy.',permission=PermissionLevel.SYSTEM_CHANGE)
        if simple in ('show routines','list routines'):
            return result(command,'\n'.join(r['name'] for r in self.store.routines()) or 'No saved routines. Use Save plan N as a name.')
        if m := match(r'run routine (.+?)[.!]?'):
            routine=next((r for r in self.store.routines() if r['name'].casefold()==m[1].casefold()),None)
            if not routine:
                raise ToolError('No saved routine has that name. Say Show routines.')
            plan=self.tools.validate_plan(json.loads(routine['plan']))
            job_id=self.store.add_job('plan',command,{},status='awaiting_confirmation',plan=json.dumps(plan))
            self.store.finish(job_id,'awaiting_confirmation',json.dumps(plan,indent=2))
            return self.status(command,job_id)
        if simple in ('ai status','provider status'):
            config = self.provider.settings()
            return result(command, f"AI provider: {config['provider']}. Model: {config.get('model') or 'not configured'}. "
                          'Use CONFIGURE_AI.cmd to validate access.', intent='desktop_ai_status')
        if simple == 'clear conversation':
            with self.history_lock:
                self.history.clear()
                self.conversation_generation += 1
            return result(command, 'AI conversation context cleared. Saved task history remains local.')
        if simple in ('task status','research status','search status'):
            return self.status(command)
        m = re.fullmatch(r'(task status|read task|run plan|cancel task) (\d+)', simple)
        if m:
            operation, job_id = m[1], int(m[2])
            if operation == 'run plan':
                self.store.approve_plan(job_id)
                return result(command, f'Plan {job_id} submitted once. Say task status {job_id} for progress.',
                              intent='desktop_plan_approved', permission=PermissionLevel.SYSTEM_CHANGE)
            if operation == 'cancel task':
                changed = self.store.cancel_job(job_id)
                return result(command, 'Cancellation requested. The current network call may finish; further steps will stop.'
                              if changed else 'That task is already finished or does not exist.', success=changed)
            return self.status(command, job_id, read=operation == 'read task')
        if simple in ('read latest answer','read latest result'):
            return self.status(command, read=True)
        if simple in ('open workspace','open prime workspace'):
            self.tools.opener(self.tools.workspace)
            return result(command, 'Opening the PRIME workspace.', permission=PermissionLevel.APPLICATION_LAUNCH)
        if simple in ('open latest research report','open latest report'):
            reports = [p for p in self.tools.files(self.tools.workspace) if p.suffix == '.html']
            if not reports:
                raise ToolError('No new research report is saved in the workspace yet.')
            report = max(reports, key=lambda p:p.stat().st_mtime)
            self.tools.opener(report)
            return result(command, 'Opening '+report.name, permission=PermissionLevel.APPLICATION_LAUNCH)
        if m := match(r'(?:ask prime|ask|explain)\s+(.+)'):
            return self.queue(command, 'answer', {'prompt':m[1]})
        if m := match(r'(?:plan a task|make a plan for|plan)\s+(.+)'):
            return self.queue(command, 'plan', {'prompt':m[1]})
        # Content-bearing commands retain literal connectors inside their text.
        literal=re.match(r'^(?:write file|take a note|note|save note|remember|add task|add todo|remind me)\b',raw,re.I)
        if not literal and re.search(r'\b(?:while|in parallel|at the same time|simultaneously)\b',raw,re.I):
            return self.queue(command,'interpret',{'prompt':raw})
        if not literal and re.search(r'\bthen\b',raw,re.I) and re.search(r'\b(?:create|make|write|draft|research|summarize|archive|read)\b',raw,re.I):
            return self.queue(command,'interpret',{'prompt':raw})
        if m := match(r'(?:research|search)\s+(.+?)\s+and (?:create|write|make)(?: a)? report[.!]?'):
            return self.queue(command, 'tool', {'tool':'research_report','args':{'topic':m[1],'folder':'Reports'}})
        if m := match(r'research\s+(.+)'):
            return self.queue(command, 'tool', {'tool':'research_report','args':{'topic':m[1],'folder':'Reports'}})
        if m := match(r'draft document\s+(.+?)\s+about\s+(.+)'):
            return self.queue(command, 'tool', {'tool':'draft_document','args':{'path':m[1],'instruction':m[2]}})
        if m := match(r'summarize file\s+(.+)'):
            return self.queue(command, 'tool', {'tool':'summarize_file','args':{'path':m[1]}})
        step = None
        for pattern, name, key in (
            (r'(?:create|make)(?: a)? folder\s+(.+)', 'create_folder','path'),
            (r'read file\s+(.+)', 'read_file','path'),
            (r'list files(?: in)?\s+(.+)', 'list_files','path'),
            (r'find files\s+(.+)', 'find_files','query'),
            (r'archive folder\s+(.+)', 'archive_folder','path'),
            (r'(?:take a note|note|save note)\s+(.+)', 'add_note','text'),
            (r'(?:add task|add todo)\s+(.+)', 'add_todo','text'),
            (r'remember(?: that)?\s+(.+)', 'remember','text'),
            (r'calculate\s+(.+)', 'calculate','expression'),
        ):
            if m := match(pattern):
                step = {'tool':name,'args':{key:m[1]}}
                break
        direct = {'show notes':'list_notes','list notes':'list_notes','show tasks':'list_todos','list tasks':'list_todos',
                  'show memories':'list_memories','show reminders':'list_reminders'}
        if simple in direct:
            step = {'tool':direct[simple],'args':{}}
        if simple == 'list files':
            step = {'tool':'list_files','args':{'path':'.'}}
        if m := match(r'write file\s+(.+?)\s+containing\s+(.+)'):
            step = {'tool':'write_file','args':{'path':m[1],'content':m[2]}}
        if m := re.fullmatch(r'(complete task|forget memory|cancel reminder) (\d+)', simple):
            step = {'tool':{'complete task':'complete_todo','forget memory':'forget_memory','cancel reminder':'cancel_reminder'}[m[1]],
                    'args':{'id':int(m[2])}}
        if m := match(r'remind me in (\d+) (seconds?|minutes?|hours?|days?) to (.+)'):
            seconds = int(m[1]) * {'s':1,'m':60,'h':3600,'d':86400}[m[2][0].lower()]
            step = {'tool':'remind','args':{'seconds':seconds,'text':m[3]}}
        if step:
            if step['tool'] == 'archive_folder':
                return self.queue(command, 'tool', step)
            output = self.tools.run(step, wait=False)
            visible = output[:3000] + ('\nOutput shortened. Open the file in the workspace to read it all.' if len(output)>3000 else '')
            return result(command, visible, intent='desktop_'+step['tool'],
                          permission=PermissionLevel.INFORMATION if step['tool'] in READ_TOOLS else PermissionLevel.SYSTEM_CHANGE)
        return None
