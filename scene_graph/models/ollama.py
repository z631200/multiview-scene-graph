"""Ollama provider using only the standard library.

Model config settings (configs/models/<name>.yaml):
- think_level: what to send as `think` when reasoning is on: true, or a level such as "low"
  for models that offer levels (see /api/show "thinking").
- think_token_limit: hard limit on reasoning tokens. Replies are streamed; when the reasoning
  passes the limit the request is stopped and the reply is marked unfinished with
  stop_reason "thinking_limit" (a build failure, never asked again).
"""

import base64
import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from scene_graph.core.registry import register
from scene_graph.models.base import ChatModel, ModelError, ModelReply

# Ollama aborts a reply that keeps repeating the same tokens with this error text.
REPEAT_LIMIT = "token repeat limit reached"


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
        self.think_level = self.settings.get("think_level", True)
        self.think_token_limit = self.settings.get("think_token_limit")
        self.capabilities = []
        self.think_values = None

    def _open(self, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = Request(self.url + path, data=data, headers={"Content-Type": "application/json"})
        try:
            return urlopen(request, timeout=self.timeout)
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1500]
            raise ModelError(f"Ollama HTTP {exc.code}: {detail}") from exc
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            raise ModelError(f"Ollama request to {self.url} failed: {exc}") from exc

    def _request(self, path, payload=None):
        try:
            with self._open(path, payload) as response:
                result = json.load(response)
        except (TimeoutError, OSError, ValueError) as exc:
            raise ModelError(f"Ollama request to {self.url} failed: {exc}") from exc
        if not isinstance(result, dict) or result.get("error"):
            raise ModelError(f"Ollama error: {result}")
        return result

    def prepare(self):
        info = self._request("/api/show", {"model": self.name})
        self.capabilities = info.get("capabilities", [])
        self.think_values = (info.get("thinking") or {}).get("values")
        if (self.think_level not in (True, False) and self.think_values is not None
                and self.think_level not in self.think_values):
            raise ModelError(f"{self.name} does not offer think level {self.think_level!r}; "
                             f"it offers {self.think_values}")
        tags = self._request("/api/tags").get("models", [])
        tag = next((m for m in tags if self.name in (m.get("name"), m.get("model"))), {})
        server = self._request("/api/version").get("version")
        self.version = tag.get("digest")
        self.server_version = server
        return dict(name=self.name, version=self.version, server=server, capabilities=self.capabilities,
                    think_values=self.think_values)

    def describe(self):
        return dict(name=self.name, version=self.version)

    def think_setting(self, think):
        """The `think` value sent to Ollama, or None when the model has no reasoning mode."""
        if "thinking" not in self.capabilities:
            return None
        return self.think_level if think else False

    def chat(self, system, prompt, images=(), schema=None, think=False):
        if images and self.capabilities and "vision" not in self.capabilities:
            raise ModelError(f"{self.name} does not accept images")
        user = {"role": "user", "content": prompt}
        if images:
            user["images"] = [base64.b64encode(image).decode("ascii") for image in images]
        payload = {"model": self.name, "stream": True, "options": self.options, "keep_alive": self.keep_alive,
                   "messages": [{"role": "system", "content": system}, user]}
        if schema is not None:
            payload["format"] = schema
        think_value = self.think_setting(think)
        if think_value is not None:
            payload["think"] = think_value
        return self._stream(payload, limit=self.think_token_limit if think_value else None)

    def _stream(self, payload, limit):
        """Read the streamed reply; stop when reasoning passes `limit` tokens (one chunk ~ one token)."""
        content, thinking, thinking_chunks, last = [], [], 0, {}
        stop_reason, started = None, time.perf_counter()
        try:
            with self._open("/api/chat", payload) as response:
                for line in response:
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    if chunk.get("error"):
                        if REPEAT_LIMIT in str(chunk["error"]):
                            # Ollama stopped a repeating answer: keep what was generated, as a cut-off reply
                            stop_reason, last = "repeat_limit", dict(last, error=chunk["error"])
                            break
                        raise ModelError(f"Ollama error: {chunk['error']}")
                    message = chunk.get("message") or {}
                    if message.get("thinking"):
                        thinking.append(message["thinking"])
                        thinking_chunks += 1
                        if limit is not None and thinking_chunks > limit:
                            stop_reason = "thinking_limit"
                            break
                    if message.get("content"):
                        content.append(message["content"])
                    last = chunk
                    if chunk.get("done"):
                        break
        except (TimeoutError, OSError, ValueError) as exc:
            raise ModelError(f"Ollama request to {self.url} failed: {exc}") from exc
        if stop_reason is None:
            if not last.get("done"):
                stop_reason = "incomplete"
            elif last.get("done_reason") == "length":
                stop_reason = "length"
        raw = {k: v for k, v in last.items() if k != "message"}
        raw.update(message=dict(role="assistant", content="".join(content), thinking="".join(thinking)),
                   thinking_chunks=thinking_chunks, think=payload.get("think"), think_token_limit=limit,
                   stop_reason=stop_reason or "stop", client_seconds=time.perf_counter() - started)
        output_tokens = last.get("eval_count") if stop_reason != "thinking_limit" else thinking_chunks
        return ModelReply(text="".join(content), input_tokens=last.get("prompt_eval_count"),
                          output_tokens=output_tokens, finished=stop_reason is None, raw=raw,
                          thinking_tokens=thinking_chunks, stop_reason=stop_reason or "stop")
