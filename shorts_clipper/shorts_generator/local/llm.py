"""Local LLM backend — Ollama (default), OpenAI or Gemini, selected by LLM_PROVIDER."""
import json
import requests

from ..config import (
    GEMINI_MODEL,
    LLM_PROVIDER,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    OLLAMA_NUM_CTX,
    OLLAMA_TIMEOUT,
    OPENAI_MODEL,
    require_gemini_key,
    require_openai_key,
)


def check_ollama() -> None:
    """Fail fast with a clear message if Ollama is down or the model isn't pulled."""
    try:
        resp = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=10)
        resp.raise_for_status()
    except requests.RequestException as e:
        raise RuntimeError(
            f"Ollama is not reachable at {OLLAMA_BASE_URL}. Start it (open the Ollama app "
            f"or run `ollama serve`). Details: {e}"
        ) from e
    names = {m.get("name") for m in resp.json().get("models", [])}
    if OLLAMA_MODEL not in names:
        raise RuntimeError(
            f"Ollama model {OLLAMA_MODEL!r} is not installed. Run `ollama pull {OLLAMA_MODEL}` "
            f"or set OLLAMA_MODEL to one of: {', '.join(sorted(n for n in names if n))}"
        )


def call_ollama_llm(prompt: str) -> str:
    """Ollama /api/chat backend.

    Thinking is turned off (gemma4 otherwise spends its output budget on
    reasoning and returns an empty answer) and JSON output is enforced, since
    every prompt in highlights.py expects JSON back.
    """
    # Gemma sometimes loops on JSON lists ("token repeat limit reached") or returns broken JSON:
    # retry warmer with a repeat penalty before giving up.
    last_err = ""
    for temperature, repeat_penalty in ((0.3, 1.0), (0.6, 1.15), (0.8, 1.25)):
        payload = {
            "model": OLLAMA_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "think": False,
            "format": "json",
            "options": {
                "temperature": temperature,
                "repeat_penalty": repeat_penalty,
                "num_ctx": OLLAMA_NUM_CTX,
            },
        }
        resp = requests.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload, timeout=OLLAMA_TIMEOUT)
        if resp.status_code >= 400:
            last_err = f"Ollama error {resp.status_code}: {resp.text[:500]}"
            if "repeat" in resp.text or resp.status_code == 500:
                continue
            raise RuntimeError(last_err)
        content = (resp.json().get("message") or {}).get("content") or ""
        try:
            json.loads(content)
            return content
        except ValueError:
            last_err = f"Ollama returned invalid JSON: {content[:200]!r}"
    raise RuntimeError(last_err)


def call_openai_llm(prompt: str) -> str:
    """OpenAI Chat Completions backend used by --mode local."""
    try:
        from openai import OpenAI  # type: ignore
    except ImportError as e:
        raise RuntimeError(
            "openai is required for LLM_PROVIDER=openai. Install it with:\n"
            "    pip install openai"
        ) from e

    client = OpenAI(api_key=require_openai_key())
    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        temperature=0.7,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.choices[0].message.content or ""


def call_gemini_llm(prompt: str) -> str:
    """Gemini backend used by --mode local when LLM_PROVIDER=gemini."""
    try:
        from google import genai  # type: ignore
    except ImportError as e:
        raise RuntimeError(
            "google-genai is required for LLM_PROVIDER=gemini. Install it with:\n"
            "    pip install google-genai"
        ) from e

    client = genai.Client(api_key=require_gemini_key())
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config={
            "temperature": 0.2,
            "response_mime_type": "application/json",
            "max_output_tokens": 8192,
        },
    )
    return response.text or ""


def call_local_llm(prompt: str) -> str:
    """Dispatch to the configured local LLM provider."""
    provider = (LLM_PROVIDER or "ollama").strip().lower()
    if provider == "ollama":
        return call_ollama_llm(prompt)
    if provider == "openai":
        return call_openai_llm(prompt)
    if provider == "gemini":
        return call_gemini_llm(prompt)
    raise RuntimeError(
        f"Unknown LLM_PROVIDER={provider!r}. Use 'ollama', 'openai' or 'gemini'."
    )
