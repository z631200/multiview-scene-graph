"""Ollama provider using only the standard library."""

import base64
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from scene_graph.core.registry import register
from scene_graph.models.base import ChatModel, ModelError, ModelReply


@register("model", "ollama")
class OllamaModel(ChatModel):
    provider = "ollama"

    def __init__(self, name, settings=None):
        super().__init__(name, settings)
        self.url = self.settings.get("url", "http://localhost:11434").rstrip("/")
        if urlsplit(self.url).scheme not in ("http", "https"):
            raise ValueError("Ollama url must start with http:// or https://")
        self.timeout = self.settings.get("timeout", 600)
        self.options = dict(self.settings.get("options", {}))
        self.keep_alive = self.settings.get("keep_alive", "10m")
        self.capabilities = []

    def _request(self, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = Request(self.url + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                result = json.load(response)
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1500]
            raise ModelError(f"Ollama HTTP {exc.code}: {detail}") from exc
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            raise ModelError(f"Ollama request to {self.url} failed: {exc}") from exc
        if not isinstance(result, dict) or result.get("error"):
            raise ModelError(f"Ollama error: {result}")
        return result

    def prepare(self):
        info = self._request("/api/show", {"model": self.name})
        self.capabilities = info.get("capabilities", [])
        tags = self._request("/api/tags").get("models", [])
        tag = next((m for m in tags if self.name in (m.get("name"), m.get("model"))), {})
        server = self._request("/api/version").get("version")
        self.version = tag.get("digest")
        self.server_version = server
        return dict(name=self.name, version=self.version, server=server, capabilities=self.capabilities)

    def chat(self, system, prompt, images=(), schema=None, think=False):
        if images and self.capabilities and "vision" not in self.capabilities:
            raise ModelError(f"{self.name} does not accept images")
        user = {"role": "user", "content": prompt}
        if images:
            user["images"] = [base64.b64encode(image).decode("ascii") for image in images]
        payload = {"model": self.name, "stream": False, "options": self.options, "keep_alive": self.keep_alive,
                   "messages": [{"role": "system", "content": system}, user]}
        if schema is not None:
            payload["format"] = schema
        if "thinking" in self.capabilities:
            payload["think"] = bool(think)
        result = self._request("/api/chat", payload)
        text = (result.get("message") or {}).get("content") or ""
        return ModelReply(text=text, input_tokens=result.get("prompt_eval_count"),
                          output_tokens=result.get("eval_count"),
                          finished=result.get("done") is True and result.get("done_reason") != "length",
                          raw=result)
