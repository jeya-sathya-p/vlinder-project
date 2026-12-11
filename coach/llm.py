"""Optional Groq API integration with a safe local fallback."""
import json
import os
import urllib.request
import urllib.error


class GroqClient:
    def __init__(self, api_key=None, model=None):
        self.api_key = api_key or os.getenv("GROQ_API_KEY")
        self.model = model or os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
        self.last_error = None

    @property
    def enabled(self):
        return bool(self.api_key)

    def chat(self, messages, temperature=0.7, max_tokens=700):
        if not self.enabled:
            self.last_error = "GROQ_API_KEY is not configured"
            return None
        payload = json.dumps({
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }).encode("utf-8")
        request = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=payload,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                result = json.loads(response.read().decode("utf-8"))
            return result["choices"][0]["message"]["content"].strip()
        except urllib.error.HTTPError as error:
            self.last_error = f"Groq HTTP {error.code}"
            return None
        except urllib.error.URLError as error:
            self.last_error = f"Groq connection error: {error.reason}"
            return None
        except (TimeoutError, KeyError, json.JSONDecodeError) as error:
            self.last_error = f"Groq response error: {type(error).__name__}"
            return None
