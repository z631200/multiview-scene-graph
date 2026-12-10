"""Ollama streaming: think level, thinking token limit and stop reasons (no server needed)."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scene_graph.core.usage_log import UsageLog
from scene_graph.models import ollama
from scene_graph.models.json_call import ModelOutputError, ask_json


def stream(chunks):
    return io.BytesIO("".join(json.dumps(c) + "\n" for c in chunks).encode("utf-8"))


def reply_chunks(thinking, content, done_reason="stop"):
    chunks = [{"message": {"thinking": t}, "done": False} for t in thinking]
    chunks += [{"message": {"content": c}, "done": False} for c in content]
    chunks.append({"message": {"content": ""}, "done": True, "done_reason": done_reason,
                   "prompt_eval_count": 10, "eval_count": len(thinking) + len(content)})
    return chunks


class OllamaStreamTests(unittest.TestCase):
    def model(self, limit=5):
        model = ollama.OllamaModel("qwen3.8:27b", dict(think_level="low", think_token_limit=limit))
        model.capabilities = ["completion", "vision", "thinking"]
        return model

    def run_chat(self, model, chunks, think=True):
        sent = []

        def fake_urlopen(request, timeout=None):
            sent.append(json.loads(request.data))
            return stream(chunks)

        with mock.patch.object(ollama, "urlopen", fake_urlopen):
            reply = model.chat("sys", "prompt", images=[b"x"], schema={"type": "object"}, think=think)
        return sent[0], reply

    def test_sends_level_and_reads_stream(self):
        payload, reply = self.run_chat(self.model(), reply_chunks(["a", "b"], ['{"x"', ": 1}"]))
        self.assertEqual((payload["think"], payload["stream"]), ("low", True))
        self.assertEqual(reply.json(), {"x": 1})
        self.assertTrue(reply.finished)
        self.assertEqual((reply.thinking_tokens, reply.output_tokens, reply.input_tokens), (2, 4, 10))
        self.assertEqual(reply.raw["message"]["thinking"], "ab")

    def test_think_off_sends_false_and_no_limit(self):
        payload, reply = self.run_chat(self.model(limit=1), reply_chunks([], ["{}"]), think=False)
        self.assertIs(payload["think"], False)
        self.assertTrue(reply.finished)

    def test_thinking_over_limit_stops(self):
        _, reply = self.run_chat(self.model(limit=3), reply_chunks(["t"] * 10, ["{}"]))
        self.assertFalse(reply.finished)
        self.assertEqual((reply.stop_reason, reply.thinking_tokens), ("thinking_limit", 4))

    def test_repeat_limit_keeps_the_partial_reply(self):
        chunks = [{"message": {"thinking": "t"}, "done": False}, {"message": {"content": "apple "}, "done": False},
                  {"error": "prediction aborted, token repeat limit reached"}]
        _, reply = self.run_chat(self.model(), chunks)
        self.assertEqual((reply.finished, reply.stop_reason, reply.text), (False, "repeat_limit", "apple "))
        self.assertEqual(reply.raw["message"]["thinking"], "t")
        self.assertIn("repeat limit", reply.raw["error"])

    def test_other_stream_errors_still_raise(self):
        with self.assertRaises(ollama.ModelError):
            self.run_chat(self.model(), [{"error": "model failed to load"}])

    def test_output_limit_is_length(self):
        _, reply = self.run_chat(self.model(), reply_chunks(["t"], ['{"x"'], done_reason="length"))
        self.assertEqual((reply.finished, reply.stop_reason), (False, "length"))

    def test_limit_is_a_logged_build_failure(self):
        model = self.model(limit=2)
        model.chat = lambda *a, **k: self.run_chat(self.model(limit=2), reply_chunks(["t"] * 5, ["{}"]))[1]
        with tempfile.TemporaryDirectory() as tmp:
            log = UsageLog(Path(tmp) / "usage.jsonl")
            with self.assertRaises(ModelOutputError) as caught:
                ask_json(model, "p", schema={"type": "object"}, usage_log=log, records_dir=Path(tmp) / "r",
                         name="ask", usage=dict(stage="s04_describe", scene="S", task="describe_objects"),
                         think="on")
            self.assertIn("thinking token limit", str(caught.exception))
            (record,) = log.read()
            self.assertEqual((record["status"], record["thinking_tokens"]), ("failed", 3))
            saved = json.loads((Path(tmp) / "r/ask.reply.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["stop_reason"], "thinking_limit")


if __name__ == "__main__":
    unittest.main()
