import json
import os
import re
import sys
from typing import Any, Dict, List, Optional

import requests

# Add the project root to the python path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from src.utils.logger import get_logger

logger = get_logger("llm_client")


class OllamaClient:
    def __init__(self, base_url: str, model_name: str, timeout: float = 120):
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.timeout = timeout

    def _chat(self, messages: List[Dict[str, str]], json_mode: bool = False, temperature: float = 0.4) -> str:
        payload: Dict[str, Any] = {
            "model": self.model_name,
            "messages": messages,
            "stream": False,
            # gemma4 is a "thinking" model: with thinking on it can spend the whole
            # output budget reasoning and return an empty answer.
            "think": False,
            "options": {"temperature": temperature},
        }
        if json_mode:
            payload["format"] = "json"
        response = requests.post(f"{self.base_url}/api/chat", json=payload, timeout=self.timeout)
        response.raise_for_status()
        return (response.json().get("message") or {}).get("content") or ""

    def chat(self, prompt: str, system_prompt: str = "You are a helpful AI assistant.") -> str:
        try:
            return self._chat(
                [{"role": "system", "content": system_prompt}, {"role": "user", "content": prompt}]
            )
        except Exception as e:
            logger.error(f"Error contacting Ollama: {e}")
            return f"Error: {e}"

    # Older code called .generate(); keep it as an alias.
    def generate(self, prompt: str) -> str:
        return self.chat(prompt)

    def chat_json(self, messages: List[Dict[str, str]], temperature: float = 0.2) -> Optional[Dict[str, Any]]:
        """Chat with JSON output enforced; returns the parsed object or None."""
        try:
            raw = self._chat(messages, json_mode=True, temperature=temperature)
        except Exception as e:
            logger.error(f"Error contacting Ollama: {e}")
            return None
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            start, end = text.find("{"), text.rfind("}")
            if start != -1 and end > start:
                try:
                    return json.loads(text[start:end + 1])
                except json.JSONDecodeError:
                    pass
        logger.error(f"Ollama returned non-JSON: {raw[:300]}")
        return None

    def generate_embeddings(self, text: str) -> List[float]:
        # Placeholder for embedding generation
        pass


if __name__ == "__main__":
    client = OllamaClient(base_url="http://localhost:11434", model_name="gemma4:12b")
    print(client.chat("Hello, are you working?"))
