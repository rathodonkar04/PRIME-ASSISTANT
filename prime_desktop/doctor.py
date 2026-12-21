"""Read-only diagnostics; no API keys, model download or model loading."""
from __future__ import annotations
import json
import os
from pathlib import Path
import sys
from urllib.request import urlopen
from .providers import Provider, ProviderError


def check(root):
    root = Path(root).resolve()
    results = []
    required = ('prime_integrated.py','prime_command_recorder_silero.py','prime_wake_word.py',
                'speech_to_text_hybrid.py','voice_engine.py','prime_core_server.py',
                'prime_core/config.py','prime_brain/registry.py','prime_workflows.py',
                'prime_autostart/RUN_PRIME_NOW.bat','prime_autostart/STOP_PRIME.bat',
                'models/wake_word/openwakeword/hey_prime_v2.onnx',
                'models/vad/silero_vad_16k_op15.onnx')
    for relative in required:
        results.append(('OK' if (root/relative).is_file() else 'MISSING', relative))
    try:
        from prime_core.config import load_core_config, default_config_path
        from prime_core.client import PrimeCoreClient
        cfg = load_core_config(default_config_path(root), root)
        client = PrimeCoreClient.from_config(config_path=cfg.config_path, project_root=root,
                                            device_id='prime-laptop', timeout=3)
        health = client.health()
        ready = health.get('status') == 'ready' and health.get('audit_chain') == 'verified'
        results.append(('OK' if ready else 'CHECK', 'PRIME Core: '+str(health.get('status'))))
        scheduler = health.get('scheduler', 'unknown')
        results.append(('OK' if scheduler == 'running' else 'CHECK', 'Scheduler: '+scheduler))
        capabilities = client.capabilities()
        results.append(('INFO', 'Authenticated Core connection succeeded.'))
    except Exception:
        results.append(('ERROR', 'Core connection failed. Check data/prime_core/config.json and logs/prime_core_runtime.err.log.'))
    runtime = root/'data'/'prime_runtime'
    try:
        state = json.loads((runtime/'launcher_state.json').read_text(encoding='utf-8-sig'))
        status = state.get('voice_status','unknown')
        pid = int(state.get('voice_pid',0))
        if pid:
            import ctypes
            kernel = ctypes.WinDLL('kernel32')
            kernel.OpenProcess.restype = ctypes.c_void_p
            handle = kernel.OpenProcess(0x100000, False, pid)
            if handle:
                handle = ctypes.c_void_p(handle)
                alive = kernel.WaitForSingleObject(handle,0) == 258
                kernel.CloseHandle(handle)
            else:
                alive = False
            marker = runtime/'voice_ready.pid'
            if not alive:
                status = 'offline'
            elif marker.exists() and str(pid) in marker.read_text().split():
                status = 'initialized'
        results.append(('OK' if status=='initialized' else 'INFO', 'Voice: '+status+' at '+state['created_at']))
        if status=='failed':
            results.append(('CHECK','See logs/prime_autostart_runtime.err.log and retry the launcher.'))
    except (OSError, KeyError, ValueError):
        results.append(('INFO','No current launcher record. Start PRIME to check voice.'))
    try:
        with urlopen('http://127.0.0.1:8765/health', timeout=3) as response:
            health = json.load(response)
        results.append(('INFO','Parakeet health: '+str(health.get('status', 'responding'))))
    except Exception:
        results.append(('OFFLINE','Parakeet unreachable. Check wsl.exe --version and the Ubuntu speech environment.'))
        home = Path(os.getenv('HF_HOME', Path.home()/'.cache/huggingface'))
        cache = Path(os.getenv('HF_HUB_CACHE', home/'hub'))/'models--Systran--faster-whisper-base.en/snapshots'
        cached = any(all((p/name).is_file() for name in ('model.bin','config.json','tokenizer.json'))
                     for p in cache.glob('*'))
        results.append(('INFO' if cached else 'CHECK','Offline Whisper cache present: '+str(cached)))
    try:
        settings = Provider(root).settings()
        results.append(('INFO', 'AI provider: '+settings['provider']+'; model: '+settings.get('model','')))
        if settings['provider'] != 'offline':
            present = (Provider(root).directory/(settings['provider']+'_key.dpapi')).is_file()
            results.append(('INFO' if present else 'CHECK', 'Credential file present: '+str(present)))
    except ProviderError as error:
        results.append(('CHECK', str(error)))
    return results


def main():
    root = Path(__file__).resolve().parents[1]
    print('PRIME Desktop diagnostic\nProject:', root, '\nPython:', sys.executable)
    rows = check(root)
    for state, text in rows:
        print(f'{state:8} {text}')
    print('\nThe microphone, sign-in greeting, and paid API access require live Windows checks.')
    if any(s in ('MISSING','ERROR') for s,t in rows):
        return 1
    return 2 if any(s in ('CHECK','OFFLINE') for s,t in rows) else 0


if __name__ == '__main__':
    raise SystemExit(main())
