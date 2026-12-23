"""Second-model client for the persona simulator and the call judge.

It uses a different provider from the agent (Gemini), so the two quotas don't share limits.
Default: Groq free tier (set GROQ_API_KEY). Alternative: a local Ollama model (PERSONA_PROVIDER=ollama).
It uses only the Python standard library, so no new packages are needed.
"""
import json
import os
import time
import urllib.error
import urllib.request

PROVIDER = os.getenv("PERSONA_PROVIDER", "groq").lower()
PERSONA_MODEL = os.getenv("PERSONA_MODEL", "llama-3.3-70b-versatile")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
REQUEST_TIMEOUT = 60
MAX_RETRIES = 3


class PersonaLLMError(RuntimeError):
    pass


def _post(url, body, headers):
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            # Some hosts reject the default Python user agent.
            "User-Agent": "lead-agent-persona/1.0",
            **headers,
        },
    )
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8"))


def complete(messages, temperature=0.7):
    """Return the model's text for a list of {role, content} messages."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            if PROVIDER == "groq":
                if not GROQ_API_KEY:
                    raise PersonaLLMError("GROQ_API_KEY is not set")
                data = _post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    {"model": PERSONA_MODEL, "messages": messages, "temperature": temperature},
                    {"Authorization": f"Bearer {GROQ_API_KEY}"},
                )
                return data["choices"][0]["message"]["content"].strip()
            if PROVIDER == "ollama":
                data = _post(
                    f"{OLLAMA_URL}/api/chat",
                    {"model": PERSONA_MODEL, "messages": messages, "stream": False,
                     "options": {"temperature": temperature}},
                    {},
                )
                return data["message"]["content"].strip()
            raise PersonaLLMError(f"unknown PERSONA_PROVIDER '{PROVIDER}'")
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < MAX_RETRIES:  # rate limited: wait, then retry
                time.sleep(10 * attempt)
                continue
            raise PersonaLLMError(f"HTTP {exc.code}: {exc.read()[:200]!r}") from exc
        except (urllib.error.URLError, KeyError, IndexError, ValueError) as exc:
            if attempt < MAX_RETRIES:
                time.sleep(3 * attempt)
                continue
            raise PersonaLLMError(str(exc)) from exc
