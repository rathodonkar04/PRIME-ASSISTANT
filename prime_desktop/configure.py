"""Windows-only interactive setup; a real provider request gates saving."""
from __future__ import annotations
import getpass
import json
from pathlib import Path

from .providers import DEFAULT_MODELS, Provider, ProviderError, protect, validate_key


def main(root=None):
    root = Path(root) if root else Path(__file__).resolve().parents[1]
    provider = Provider(root)
    print('PRIME AI setup\n1. Local commands only\n2. Groq\n3. OpenAI')
    choice = input('Choose 1, 2 or 3: ').strip()
    if choice not in ('1','2','3'):
        print('No settings changed.')
        return 1
    selected = {'1':'offline','2':'groq','3':'openai'}[choice]
    config = {'schema_version':1, 'provider':selected, 'model':DEFAULT_MODELS[selected]}
    directory = provider.directory
    directory.mkdir(parents=True, exist_ok=True)
    if selected != 'offline':
        print('\nAI questions, plans, research topics and explicitly selected document text are sent to '+selected+'.')
        print('Voice recognition stays with your existing local Parakeet service.')
        print('Explicitly saved memories are included with AI questions to personalize answers.')
        print('A short verification request is required and may use API quota. Never paste the key into chat.')
        model = input(f"Model ID [{config['model'] or 'required'}]: ").strip()
        if model:
            config['model'] = model
        key = getpass.getpass(f'{selected.title()} API key (hidden): ').strip()
        try:
            validate_key(selected, key)
            print('Verifying the selected provider and model...')
            answer = provider.complete('Reply with READY.', config=config, key=key)
            if not answer.text:
                raise ProviderError('Verification returned no answer.')
            encrypted = protect(key.encode('utf-8'))
            path = directory / (selected+'_key.dpapi')
            staging = path.with_suffix('.pending')
            staging.write_bytes(encrypted)
            staging.replace(path)
        except ProviderError as error:
            print('\nSetup failed: '+str(error))
            print('The prior settings were kept.')
            return 1
        finally:
            key = ''
    staging = directory / 'settings.pending.json'
    staging.write_text(json.dumps(config, indent=2), encoding='utf-8')
    staging.replace(directory / 'settings.json')
    print('\nPRIME AI CONFIGURATION PASSED')
    print('Provider:', selected)
    print('Settings are read on each new request. No restart is required.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
