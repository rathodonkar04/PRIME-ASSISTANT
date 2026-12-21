"""Provider-specific endpoints, Windows account encryption, and bounded HTTP."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler


class ProviderError(RuntimeError):
    pass


ENDPOINTS = {
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "openai": "https://api.openai.com/v1/responses",
}
DEFAULT_MODELS = {"groq": "openai/gpt-oss-120b", "openai": "", "offline": ""}


def protect(data: bytes, *, decrypt=False) -> bytes:
    """DPAPI CurrentUser. Neither key nor plaintext travels in command arguments."""
    if os.name != "nt":
        raise ProviderError("Configure the provider in Windows under your normal sign-in account.")

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    output = Blob()
    operation = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    operation.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob),
                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    operation.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise ProviderError("Windows could not access this credential for the signed-in account.")
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        kernel.LocalFree(output.data)


def validate_key(provider, key):
    if not isinstance(key, str) or len(key) < 20 or any(c.isspace() for c in key):
        raise ProviderError("The API key is missing or contains whitespace. Run CONFIGURE_AI.cmd.")
    if provider == "openai" and key.startswith("gsk_"):
        raise ProviderError("This looks like a Groq key. Select Groq in CONFIGURE_AI.cmd.")
    if provider == "groq" and key.startswith("sk-"):
        raise ProviderError("This looks like an OpenAI key. Select OpenAI in CONFIGURE_AI.cmd.")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request_json(url, key, payload):
    if url not in ENDPOINTS.values():
        raise ProviderError("Unsupported provider endpoint.")
    request = Request(url, data=json.dumps(payload).encode(), method="POST", headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with build_opener(NoRedirect).open(request, timeout=120) as response:
            raw = response.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise ProviderError("The provider response exceeded the size limit.")
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except HTTPError as error:
        # Do not echo response bodies: some APIs include credential fragments.
        messages = {
            401: "Authentication failed (401). Run CONFIGURE_AI.cmd and use a key from the selected provider.",
            403: "Access denied (403). Check the API project's model/tool permissions.",
            429: "API limit or quota reached (429). Check the selected provider's quota and retry later.",
            400: "The provider rejected this model or request (400). Check model and browser-search support.",
            404: "Model or endpoint unavailable (404). Choose an available model in CONFIGURE_AI.cmd.",
        }
        raise ProviderError(messages.get(error.code, f"Provider HTTP {error.code}. No automatic retry was made.")) from None
    except (URLError, TimeoutError, OSError):
        raise ProviderError("The AI service is unreachable or timed out. Local PRIME commands still work.") from None
    except (ValueError, KeyError, TypeError):
        raise ProviderError("The provider returned an invalid response.") from None


def safe_url(url):
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("https", "http") and bool(parsed.hostname) and not parsed.username and not parsed.password
    except (ValueError, TypeError):
        return False


@dataclass
class Answer:
    text: str
    sources: list[str]
    searched: bool = False


class Provider:
    def __init__(self, root, *, transport=request_json):
        self.root = Path(root)
        self.directory = self.root / "data" / "prime_desktop"
        self.transport = transport

    def settings(self):
        path = self.directory / "settings.json"
        if not path.is_file():
            return {"provider": "offline", "model": ""}
        try:
            value = json.loads(path.read_text(encoding="utf-8-sig"))
            if value.get("provider") not in ("offline", "groq", "openai"):
                raise ValueError()
            return value
        except (ValueError, AttributeError):
            raise ProviderError("AI settings are invalid. Run CONFIGURE_AI.cmd.") from None

    def key(self, settings):
        path = self.directory / (settings["provider"] + "_key.dpapi")
        if not path.is_file():
            raise ProviderError("No key is saved for this provider. Run CONFIGURE_AI.cmd.")
        value = protect(path.read_bytes(), decrypt=True).decode("utf-8").strip()
        validate_key(settings['provider'], value)
        return value

    def complete(self, prompt, *, system="", research=False, json_mode=False,
                 config=None, key=None, history=None):
        config = config or self.settings()
        provider = config['provider']
        if provider == 'offline':
            raise ProviderError("AI is not configured. Open CONFIGURE_AI.cmd; local commands already work.")
        model = config.get('model', '')
        if not isinstance(model, str) or not re.fullmatch(r'[A-Za-z0-9_./:-]{1,120}', model):
            raise ProviderError("Choose a valid model ID in CONFIGURE_AI.cmd.")
        key = key if key is not None else self.key(config)
        validate_key(provider, key)
        messages = [{"role": "system", "content": system or "You are PRIME, a clear and helpful assistant."}]
        messages += (history or [])[-8:]
        messages.append({"role": "user", "content": prompt})
        if provider == 'groq':
            payload = {"model": model, "messages": messages, "max_completion_tokens": 4096}
            if json_mode:
                payload['response_format'] = {"type": "json_object"}
            if research:
                payload.update(tools=[{"type": "browser_search"}], tool_choice="required", reasoning_effort="low")
        else:
            payload = {"model": model, "input": messages, "store": False, "max_output_tokens": 4096}
            if json_mode:
                payload['text'] = {"format": {"type": "json_object"}}
            if research:
                payload.update(tools=[{"type": "web_search"}], tool_choice="required")
        document = self.transport(ENDPOINTS[provider], key, payload)
        try:
            return self.parse(provider, document, research=research)
        except (KeyError, IndexError, TypeError, AttributeError):
            raise ProviderError("The AI service returned an unexpected response format.") from None

    @staticmethod
    def parse(provider, document, *, research=False):
        sources = []
        if provider == 'groq':
            choice = document['choices'][0]
            if choice.get('finish_reason') == 'length':
                raise ProviderError("AI response was truncated. Use a shorter request.")
            text = choice['message'].get('content') or ''
            # Groq browser search returns content containing its citations.
            # Preserve that content rather than fabricating URL mappings.
            sources = [u.rstrip('.,);]') for u in re.findall(r'https?://[^\s<>\"\]]+', text)]
            searched = bool(research)
        else:
            if document.get('status') not in (None, 'completed'):
                raise ProviderError("AI response did not complete. No actions were taken.")
            fragments = []
            searched = any(i.get('type') == 'web_search_call' for i in document.get('output', []))
            for item in document.get('output', []):
                if item.get('type') != 'message':
                    continue
                for part in item.get('content', []):
                    if part.get('type') != 'output_text':
                        continue
                    value = part['text']
                    for citation in sorted(part.get('annotations', []), key=lambda a: a.get('start_index', 0), reverse=True):
                        if citation.get('type') == 'url_citation' and safe_url(citation.get('url', '')):
                            url = citation['url']
                            sources.append(url)
                            start, end = citation.get('start_index'), citation.get('end_index')
                            if isinstance(start, int) and isinstance(end, int) and 0 <= start <= end <= len(value):
                                value = value[:start] + f' [source]({url}) ' + value[end:]
                    fragments.append(value)
            text = '\n\n'.join(fragments)
        if not text.strip():
            raise ProviderError("The AI service returned no answer. Nothing was executed.")
        sources = list(dict.fromkeys(u for u in sources if safe_url(u)))
        return Answer(text.strip(), sources, searched)
