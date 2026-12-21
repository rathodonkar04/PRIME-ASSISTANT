"""Read-only diagnostics; no API keys, model download or model loading."""
from __future__ import annotations
import json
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
        results.append(('OK' if health.get('status') == 'ready' else 'CHECK', 'PRIME Core: '+str(health.get('status'))))
        capabilities = client.capabilities()
        results.append(('INFO', 'Authenticated Core connection succeeded.'))
    except Exception:
        results.append(('OFFLINE', 'PRIME Core is not reachable or its local configuration needs attention.'))
    try:
        with urlopen('http://127.0.0.1:8765/health', timeout=3) as response:
            health = json.load(response)
        results.append(('INFO','Parakeet health: '+str(health.get('status', 'responding'))))
    except Exception:
        results.append(('OFFLINE','Parakeet is not reachable. The existing PRIME launcher starts it in WSL.'))
    try:
        settings = Provider(root).settings()
        results.append(('INFO', 'AI provider: '+settings['provider']+'; model: '+settings.get('model','')))
        if settings['provider'] != 'offline':
            results.append(('INFO', 'Credential file present: '+str((Provider(root).directory/(settings['provider']+'_key.dpapi')).is_file())))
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
    return 1 if any(s=='MISSING' for s,t in rows) else 0


if __name__ == '__main__':
    raise SystemExit(main())
