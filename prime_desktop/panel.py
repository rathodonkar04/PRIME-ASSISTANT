"""Windows control panel. Uses the same authenticated Core as the voice loop."""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import queue
import re
import sqlite3
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from tkinter.scrolledtext import ScrolledText
import webbrowser

from prime_core.client import PrimeCoreClient
from prime_core.config import default_config_path
from .engine import HELP
from .providers import safe_url
from .state import Store


class Panel:
    def __init__(self, window, root):
        self.window, self.root = window, Path(root)
        self.store = Store(self.root)
        self.messages = queue.Queue()
        self.busy = False
        self.known = {j['id']:j['status'] for j in self.store.jobs()}
        window.title('PRIME 2.1 | Multitasking assistant')
        window.geometry('1080x760')
        window.minsize(850,600)
        window.configure(bg='#101828')
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TFrame', background='#101828')
        style.configure('TLabel', background='#101828', foreground='#e5edff', font=('Segoe UI',11))
        style.configure('TButton', padding=(12,8), font=('Segoe UI',10))
        style.configure('Title.TLabel', font=('Segoe UI',24,'bold'))
        outer = ttk.Frame(window, padding=22)
        outer.pack(fill='both',expand=True)
        header = ttk.Frame(outer)
        header.pack(fill='x')
        ttk.Label(header,text='PRIME',style='Title.TLabel').pack(side='left')
        self.status = tk.StringVar(value='Connecting to your laptop assistant...')
        ttk.Label(header,textvariable=self.status).pack(side='right')
        ttk.Label(outer,text='Speak naturally. Review plans. Run independent tasks together.').pack(anchor='w',pady=(5,14))
        controls = ttk.Frame(outer)
        controls.pack(fill='x',pady=(0,12))
        for text, function in [('Start PRIME',lambda:self.script('prime_autostart/Start-PrimeAtLogin.ps1')),
                              ('Stop PRIME',lambda:self.script('prime_autostart/Stop-PrimeAtLogin.ps1')),
                              ('Configure AI',self.configure),('Workspace',self.workspace),
                              ('Help',lambda:self.add('PRIME', HELP))]:
            ttk.Button(controls,text=text,command=function).pack(side='left',padx=(0,7))
        tabs = ttk.Notebook(outer)
        tabs.pack(fill='both',expand=True)
        chat_frame, task_frame, organizer_frame, log_frame = [ttk.Frame(tabs,padding=10) for _ in range(4)]
        for frame,title in zip((chat_frame,task_frame,organizer_frame,log_frame),('Conversation','Tasks & plans','Notes & reminders','Voice log')):
            tabs.add(frame,text=title)
        self.chat = self.text_area(chat_frame)
        self.chat.pack(fill='both',expand=True)
        self.chat.tag_configure('speaker',foreground='#91b8ff',font=('Segoe UI',11,'bold'))
        self.chat.tag_configure('body',foreground='#edf2ff')
        bar = ttk.Frame(chat_frame)
        bar.pack(fill='x',pady=(10,0))
        self.entry = ttk.Entry(bar,font=('Segoe UI',12))
        self.entry.pack(side='left',fill='x',expand=True,padx=(0,10))
        self.entry.bind('<Return>',lambda event:self.send())
        self.send_button = ttk.Button(bar,text='Send',command=self.send)
        self.send_button.pack(side='right')
        self.tasks = ttk.Treeview(task_frame,columns=('id','state','priority','progress','title'),show='headings',height=7)
        for key,title,width in [('id','Task',50),('state','State',130),('priority','Priority',70),('progress','Steps',60),('title','Request',420)]:
            self.tasks.heading(key,text=title)
            self.tasks.column(key,width=width)
        self.tasks.pack(fill='x')
        self.tasks.bind('<<TreeviewSelect>>',lambda e:self.show_task())
        actions = ttk.Frame(task_frame)
        actions.pack(fill='x',pady=8)
        ttk.Button(actions,text='Run selected plan',command=self.approve).pack(side='left',padx=(0,8))
        for title,action in [('Pause',lambda:self.task_control('pause task')),('Resume',lambda:self.task_control('resume task')),
                             ('Prioritize',lambda:self.task_control('prioritize task')),('Cancel',self.cancel),
                             ('Reply',self.clarify),('Save routine',self.save_routine)]:
            ttk.Button(actions,text=title,command=action).pack(side='left',padx=(0,4))
        self.detail = self.text_area(task_frame)
        self.detail.pack(fill='both',expand=True)
        self.organizer = self.text_area(organizer_frame)
        self.organizer.pack(fill='both',expand=True)
        self.log = self.text_area(log_frame)
        self.log.pack(fill='both',expand=True)
        self.add('PRIME','Your voice service keeps running when this window closes. Up to three background jobs can progress at once. '
                 'Use Active jobs, or ask in your own words. AI interpretations may need a clarification or plan review.')
        self.entry.focus_set()
        self.window.after(250,self.tick)
        self.probe()

    @staticmethod
    def text_area(parent):
        return ScrolledText(parent,wrap='word',font=('Segoe UI',11),bg='#172238',fg='#edf2ff',
                            insertbackground='white',padx=14,pady=12,relief='flat',state='disabled')

    @staticmethod
    def replace(widget, text):
        widget.configure(state='normal')
        widget.delete('1.0','end')
        widget.insert('end',text)
        Panel.linkify(widget)
        widget.configure(state='disabled')

    @staticmethod
    def linkify(widget):
        text = widget.get('1.0','end-1c')
        for index, m in enumerate(re.finditer(r'https?://[^\s<>\]]+',text)):
            url = m[0].rstrip('.,);]')
            if not safe_url(url):
                continue
            tag = 'url'+str(index)
            widget.tag_add(tag,f'1.0+{m.start()}c',f'1.0+{m.start()+len(url)}c')
            widget.tag_configure(tag,foreground='#80bfff',underline=True)
            widget.tag_bind(tag,'<Button-1>',lambda e,u=url:webbrowser.open(u))

    def add(self, who, text):
        self.chat.configure(state='normal')
        self.chat.insert('end',f'{who}  {datetime.now():%H:%M}\n','speaker')
        self.chat.insert('end',text+'\n\n','body')
        self.linkify(self.chat)
        self.chat.configure(state='disabled')
        self.chat.see('end')

    def client(self):
        return PrimeCoreClient.from_config(config_path=default_config_path(self.root),project_root=self.root,
                                           device_id='prime-laptop',timeout=5)

    def send(self, command=None):
        command = command or self.entry.get().strip()
        if self.busy or not command:
            return
        if len(command)>1000:
            messagebox.showinfo('PRIME','Use at most 1,000 characters per command.')
            return
        self.entry.delete(0,'end')
        self.add('YOU',command)
        self.busy = True
        self.send_button.configure(state='disabled')
        def worker():
            try:
                response = self.client().execute(command)
                self.messages.put(('reply',response.get('response','No response text.')))
            except Exception:
                self.messages.put(('reply','PRIME Core could not be reached. Start PRIME and check the Voice log. '
                                  'If a request timed out, inspect Tasks before submitting it again.'))
        threading.Thread(target=worker,daemon=True).start()

    def script(self, relative):
        path = self.root / relative
        if not path.is_file():
            messagebox.showerror('PRIME','Missing launcher: '+str(path))
            return
        subprocess.Popen(['powershell.exe','-NoLogo','-NoProfile','-ExecutionPolicy','Bypass','-File',str(path)],
                         cwd=self.root,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.add('PRIME','Requested '+('stop' if 'Stop-' in relative else 'start')+'. Service readiness may take a minute.')

    def configure(self):
        subprocess.Popen([str(self.root/'.venv/Scripts/python.exe'),'-m','prime_desktop.configure'],cwd=self.root,
                         creationflags=getattr(subprocess,'CREATE_NEW_CONSOLE',0))

    def workspace(self):
        path = self.root/'prime_workspace'
        path.mkdir(exist_ok=True)
        os.startfile(str(path))

    def selected(self):
        selected = self.tasks.selection()
        return int(selected[0]) if selected else None

    def show_task(self):
        job_id = self.selected()
        job = self.store.get_job(job_id) if job_id else None
        if job:
            events = '\n'.join(e['message'] for e in self.store.events(job_id))
            steps='\n'.join(f"{key}: {row['status']}"+(f" — {row['error']}" if row['error'] else '')
                            for key,row in self.store.steps(job_id).items())
            plan=''
            if job['plan']:
                parsed=json.loads(job['plan'])
                plan='\n\nPlan: '+parsed['summary']+'\n'+'\n'.join(
                    f"{s.get('id',str(i))}. {s['tool']} {json.dumps(s['args'],ensure_ascii=False)}\n   After: {', '.join(s.get('after',[])) or 'independent'}"
                    for i,s in enumerate(parsed['steps'],1))
            self.replace(self.detail,f"Task {job_id} — {job['status']}\n{job['title']}\n\n"+
                         (job['error'] or job['result'])+plan+'\n\nStep progress\n'+steps+'\n\nActivity\n'+events)

    def approve(self):
        job_id = self.selected()
        job = self.store.get_job(job_id) if job_id else None
        if not job or job['status']!='awaiting_confirmation':
            messagebox.showinfo('PRIME','Select a plan awaiting confirmation.')
            return
        self.show_task()
        if messagebox.askyesno('Run this plan?', 'Run the exact steps shown for task '+str(job_id)+'?'):
            self.send('run plan '+str(job_id))

    def cancel(self):
        if self.selected():
            self.send('cancel task '+str(self.selected()))

    def task_control(self, operation):
        if self.selected():
            self.send(operation+' '+str(self.selected()))

    def clarify(self):
        job_id=self.selected()
        job=self.store.get_job(job_id) if job_id else None
        if not job or job['status']!='needs_input':
            messagebox.showinfo('PRIME','Select a task waiting for your reply.')
            return
        answer=simpledialog.askstring('PRIME needs a detail',job['result'],parent=self.window)
        if answer and answer.strip():
            self.send(f'Reply to task {job_id}: {answer.strip()}')

    def save_routine(self):
        if self.selected():
            name=simpledialog.askstring('Save workflow','Name this reusable routine:',parent=self.window)
            if name and name.strip():
                self.send(f'Save plan {self.selected()} as {name.strip()}')

    def probe(self):
        def worker():
            try:
                ready = self.client().health().get('status')=='ready'
                self.messages.put(('health','Core ready' if ready else 'Core starting'))
            except Exception:
                self.messages.put(('health','Core offline — click Start PRIME'))
        threading.Thread(target=worker,daemon=True).start()
        self.window.after(12000,self.probe)

    def tick(self):
        try:
            self.refresh()
        except (OSError, sqlite3.Error):
            self.status.set('A local file is temporarily unavailable; retrying...')
        finally:
            self.window.after(2000,self.tick)

    def refresh(self):
        while True:
            try:
                kind, text = self.messages.get_nowait()
            except queue.Empty:
                break
            if kind=='reply':
                self.add('PRIME',text)
                self.busy=False
                self.send_button.configure(state='normal')
            elif kind=='health':
                self.status.set(text)
        jobs = self.store.jobs()
        for job in jobs:
            key = str(job['id'])
            steps=self.store.steps(job['id'])
            total=len(json.loads(job['plan'])['steps']) if job['plan'] else len(steps)
            progress=f"{sum(s['status']=='completed' for s in steps.values())}/{total}" if total else '—'
            values = (job['id'],job['status'].replace('_',' '),{0:'low',1:'normal',2:'high'}[job['priority']],progress,job['title'])
            if self.tasks.exists(key):
                self.tasks.item(key,values=values)
            else:
                self.tasks.insert('',0,iid=key,values=values)
            if job['status']!=self.known.get(job['id']) and job['status'] in ('completed','failed','awaiting_confirmation','needs_input','paused','cancelled','interrupted'):
                self.add('TASK '+key,job['status'].replace('_',' ')+':\n'+(job['error'] or job['result'])[:16000])
            self.known[job['id']]=job['status']
        self.show_task()
        lines=[]
        for kind,label in [('note','NOTES'),('todo','TASKS'),('memory','SAVED PREFERENCES'),('reminder','REMINDERS')]:
            lines.append(label)
            for row in self.store.items(kind,include_done=kind=='reminder')[-30:]:
                due = datetime.fromtimestamp(row['due']).strftime('%d %b %H:%M') if row['due'] else ''
                lines.append(f"{row['id']}. {row['text']} "+(f"— {due} {'(delivered)' if row['done'] else ''}" if due else ''))
            lines.append('')
        self.replace(self.organizer,'\n'.join(lines))
        path=self.root/'logs/prime_autostart_runtime.out.log'
        if path.exists():
            with path.open('rb') as file:
                file.seek(max(0,path.stat().st_size-30000))
                text=file.read(30000).decode('utf-8',errors='replace')
            self.replace(self.log,text)
            self.log.see('end')


def main():
    window=tk.Tk()
    Panel(window,Path(__file__).resolve().parents[1])
    window.mainloop()


if __name__=='__main__':
    main()
