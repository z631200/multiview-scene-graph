"""One chat interface for every model provider.

A model config (configs/models/<name>.yaml) names the provider and its settings:

    provider: ollama
    name: qwen3.8:27b
    url: http://localhost:11434
    think_level: low
    think_token_limit: 2048
    think: "on"        # optional: "on", "off" or "auto"; wins over --think (keep the quotes)
    options: {temperature: 0.2, seed: 42, num_ctx: 32768, num_predict: 16384}
"""

from dataclasses import dataclass, field
import json
from pathlib import Path

from scene_graph.core import registry
from scene_graph.core.config import read_config
from scene_graph.core.model_configs import model_config_path


class ModelError(RuntimeError):
    """The model could not be reached or returned an unusable reply."""


@dataclass
class ModelReply:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    finished: bool = True
    raw: dict = field(default_factory=dict)
    thinking_tokens: int | None = None
    stop_reason: str = "stop"  # stop, length (output limit), thinking_limit, incomplete

    def json(self):
        try:
            return json.loads(self.text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Reply is not valid JSON: {exc}") from exc


class ChatModel:
    """Providers implement `chat`; `name` and `version` identify the exact model used."""

    provider = "base"

    def __init__(self, name, settings=None):
        self.name = name
        self.settings = dict(settings or {})
        self.version = None

    def describe(self):
        return dict(name=self.name, version=self.version)

    def prepare(self):
        """Check the model is reachable and record its exact version. Called once before use."""

    def chat(self, system, prompt, images=(), schema=None, think=False):
        """Send one request. `images` are PNG/JPEG bytes; `schema` asks for JSON output."""
        raise NotImplementedError


def load_model(config):
    """Build a model from a config path, a name in configs/models/, or a mapping."""
    if isinstance(config, (str, Path)):
        config = read_config(model_config_path(config))
    settings = dict(config)
    settings.pop("think", None)  # used per request, see core.model_configs
    provider = settings.pop("provider")
    name = settings.pop("name")
    import scene_graph.models.ollama  # noqa: F401  (registers the provider)

    return registry.get("model", provider)(name, settings)
