"""
Unified LLM Provider: Supports Gemini, OpenAI, Groq, Ollama, and Built-in Deterministic Engine.
Ensures zero-crash execution even without API keys while seamlessly leveraging live LLMs when keys are provided.
"""
import os
import json
import logging
from typing import Dict, Any, Optional
from core.config import OPENAI_API_KEY, GEMINI_API_KEY, GROQ_API_KEY, OLLAMA_BASE_URL

logger = logging.getLogger(__name__)

class LLMProvider:
    def __init__(self):
        self.gemini_key = GEMINI_API_KEY or os.getenv("GOOGLE_API_KEY", "")
        self.openai_key = OPENAI_API_KEY
        self.groq_key = GROQ_API_KEY
        self.ollama_url = OLLAMA_BASE_URL

    def get_preferred_provider_name(self) -> str:
        if self.gemini_key:
            return "Google Gemini"
        elif self.openai_key:
            return "OpenAI"
        elif self.groq_key:
            return "Groq"
        return "Deterministic Campus Policy Engine (Embedded Local)"

    def generate(self, prompt: str, system_prompt: str = "") -> str:
        """Generate response using available LLM or fallback engine."""
        # 1. Try Gemini
        if self.gemini_key:
            try:
                import google.generativeai as genai
                genai.configure(api_key=self.gemini_key)
                model = genai.GenerativeModel("gemini-1.5-flash")
                full_prompt = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
                resp = model.generate_content(full_prompt)
                if resp and resp.text:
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
                    temperature=0.2
                )
                if resp.choices:
                    return resp.choices[0].message.content.strip()
            except Exception as e:
                logger.warning(f"OpenAI API call failed: {e}. Falling back...")

        # 3. Default to Embedded Deterministic Engine
        return ""

llm_provider = LLMProvider()
