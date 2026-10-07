"""Optional repair pass through any OpenAI-compatible chat endpoint.

Bring your own key, or point it at a local server such as Ollama or LM Studio.
The model only ever proposes replacement text for numbered words. It never sees
or returns timestamps, and proposals that do not sound like the original are
dropped.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from .align import normalize, similarity
from .slots import Slot, split_edges

MIN_SIMILARITY = 0.3
MAX_NEW_WORDS = 3
CHUNK = 250

SYSTEM_PROMPT = (
    "You correct speech-to-text errors. The user sends a JSON list of [index, word] pairs. "
    "Find words the recogniser misheard: wrong homophones, garbled names, split jargon. "
    "Do not rephrase, reorder, translate or fix the speaker's grammar. "
    'Reply with JSON only: {"fixes": [{"i": <index>, "text": "<corrected word>"}]}. '
    'Reply {"fixes": []} when nothing is wrong.'
)


class LLMError(RuntimeError):
    """The endpoint could not be reached or did not return usable JSON."""


Transport = Callable[[str, dict, dict], dict]


def _post_json(url: str, headers: dict, body: dict) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **headers}
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        raise LLMError(f"the language model endpoint returned HTTP {error.code}") from error
    except (OSError, ValueError) as error:
        raise LLMError(f"could not use the language model endpoint: {error}") from error


@dataclass
class LLMClient:
    model: str
    base_url: str = "http://localhost:11434/v1"
    api_key: str = field(default="", repr=False)
    transport: Transport = _post_json

    def propose(self, words: Sequence[tuple[int, str]]) -> dict[int, str]:
        """Return ``{index: corrected text}`` for the words the model would change."""
        if not self.base_url.startswith(("http://", "https://")):
            raise LLMError("the language model URL must start with http:// or https://")
        reply = self.transport(
            self.base_url.rstrip("/") + "/chat/completions",
            {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {},
            {
                "model": self.model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": json.dumps(words, ensure_ascii=False)},
                ],
            },
        )
        try:
            return _parse(reply["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise LLMError("the language model did not reply with the expected JSON") from error


def _parse(content: str) -> dict[int, str]:
    match = re.search(r"\{.*\}", content, re.DOTALL)  # tolerate code fences and preambles
    if not match:
        raise ValueError("no JSON object in reply")
    return {
        fix["i"]: fix["text"].strip()
        for fix in json.loads(match.group())["fixes"]
        if isinstance(fix.get("i"), int) and isinstance(fix.get("text"), str)
    }


def apply_llm(slots: Sequence[Slot], client: LLMClient) -> None:
    """Apply the model's plausible proposals to words no earlier stage settled."""
    for offset in range(0, len(slots), CHUNK):
        chunk = [(offset + k, s.text) for k, s in enumerate(slots[offset : offset + CHUNK])]
        for i, text in client.propose(chunk).items():
            if not offset <= i < offset + len(chunk) or slots[i].locked:
                continue
            slot = slots[i]
            lead, core, trail = split_edges(slot.text)
            fixed = split_edges(text)[1]
            if not fixed or fixed == core or len(fixed.split()) > MAX_NEW_WORDS:
                continue
            joined = "".join(normalize(t) for t in fixed.split())
            score = similarity(normalize(core), joined)
            if score >= MIN_SIMILARITY:
                slot.replace((lead + fixed + trail).split(), "llm", score)
