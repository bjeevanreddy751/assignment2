"""
Unified LLM Provider: Supports Gemini, OpenAI, Groq, Ollama, and Built-in RAG Synthesis Engine.
Ensures zero-crash execution even without API keys while seamlessly leveraging live LLMs when configured.
"""
import logging
from typing import Optional
import requests
from core.config import (
    OPENAI_API_KEY,
    GEMINI_API_KEY,
    GROQ_API_KEY,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
)

logger = logging.getLogger(__name__)


class LLMProvider:
    def __init__(self):
        self.gemini_key = GEMINI_API_KEY
        self.openai_key = OPENAI_API_KEY
        self.groq_key = GROQ_API_KEY
        self.ollama_url = OLLAMA_BASE_URL.rstrip("/")
        self.ollama_model = OLLAMA_MODEL
        self._groq_model_cache: Optional[str] = None

    def _resolve_groq_model(self, client) -> str:
        """Select an available Groq chat model for the current account."""
        if self._groq_model_cache:
            return self._groq_model_cache
        preferred = [
            "llama-3.3-70b-versatile",
            "openai/gpt-oss-120b",
            "openai/gpt-oss-20b",
            "qwen/qwen3.8-27b",
            "llama-3.1-8b-instant",
        ]
        try:
            available = {m.id for m in client.models.list().data}
            for candidate in preferred:
                if candidate in available:
                    self._groq_model_cache = candidate
                    return candidate
            excluded = ("whisper", "orpheus", "guard", "safeguard", "tts")
            for mid in sorted(available):
                if not any(x in mid.lower() for x in excluded):
                    self._groq_model_cache = mid
                    return mid
        except Exception:
            pass
        return "openai/gpt-oss-120b"

    def _is_ollama_available(self) -> Optional[str]:
        """Return first available Ollama model name if local Ollama server is reachable."""
        if not self.ollama_url:
            return None
        try:
            resp = requests.get(f"{self.ollama_url}/api/tags", timeout=1.0)
            if resp.status_code == 200:
                models = [m.get("name", "") for m in resp.json().get("models", []) if m.get("name")]
                if not models:
                    return None
                for m in models:
                    if m.startswith(self.ollama_model):
                        return m
                return models[0]
        except requests.RequestException:
            return None
        return None

    def get_preferred_provider_name(self) -> str:
        if self.gemini_key:
            return "Google Gemini"
        if self.openai_key:
            return "OpenAI"
        if self.groq_key:
            return "Groq"
        ollama_model = self._is_ollama_available()
        if ollama_model:
            return f"Local Ollama ({ollama_model})"
        return "Built-in RAG Synthesis Engine (Local)"

    def generate(self, prompt: str, system_prompt: str = "") -> str:
        """Generate response using available LLM or return empty string for local RAG synthesis."""
        # 1. Try Gemini (supports google-genai and legacy google-generativeai)
        if self.gemini_key:
            full_prompt = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
            try:
                from google import genai
                client = genai.Client(api_key=self.gemini_key)
                resp = client.models.generate_content(
                    model="gemini-2.5-flash",
                    contents=full_prompt,
                )
                if getattr(resp, "text", None):
                    return resp.text.strip()
            except Exception as e:
                logger.warning(f"google-genai call failed: {e}. Trying legacy SDK...")
            try:
                import google.generativeai as genai_legacy
                genai_legacy.configure(api_key=self.gemini_key)
                model = genai_legacy.GenerativeModel("gemini-2.0-flash")
                resp = model.generate_content(full_prompt)
                if resp and getattr(resp, "text", None):
                    return resp.text.strip()
            except Exception as e:
                logger.warning(f"Gemini API call failed: {e}. Falling back...")

        # 2. Try OpenAI
        if self.openai_key:
            try:
                from openai import OpenAI
                client = OpenAI(api_key=self.openai_key)
                messages = []
                if system_prompt:
                    messages.append({"role": "system", "content": system_prompt})
                messages.append({"role": "user", "content": prompt})
                resp = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=messages,
                    temperature=0.2,
                )
                if resp.choices and resp.choices[0].message.content:
                    return resp.choices[0].message.content.strip()
            except Exception as e:
                logger.warning(f"OpenAI API call failed: {e}. Falling back...")

        # 3. Try Groq (OpenAI-compatible endpoint)
        if self.groq_key:
            try:
                from openai import OpenAI
                client = OpenAI(api_key=self.groq_key, base_url="https://api.groq.com/openai/v1")
                model_id = self._resolve_groq_model(client)
                messages = []
                if system_prompt:
                    messages.append({"role": "system", "content": system_prompt})
                messages.append({"role": "user", "content": prompt})
                resp = client.chat.completions.create(
                    model=model_id,
                    messages=messages,
                    temperature=0.2,
                )
                if resp.choices and resp.choices[0].message.content:
                    return resp.choices[0].message.content.strip()
            except Exception as e:
                logger.warning(f"Groq API call failed: {e}. Falling back...")

        # 4. Try Local Ollama
        ollama_model = self._is_ollama_available()
        if ollama_model:
            try:
                messages = []
                if system_prompt:
                    messages.append({"role": "system", "content": system_prompt})
                messages.append({"role": "user", "content": prompt})
                resp = requests.post(
                    f"{self.ollama_url}/api/chat",
                    json={"model": ollama_model, "messages": messages, "stream": False},
                    timeout=20,
                )
                if resp.status_code == 200:
                    content = resp.json().get("message", {}).get("content", "").strip()
                    if content:
                        return content
            except Exception as e:
                logger.warning(f"Ollama API call failed: {e}. Falling back...")

        # 5. Signal caller to use local query-specific RAG synthesis
        return ""


llm_provider = LLMProvider()
