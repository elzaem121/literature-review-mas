"""Chat-templated prompt token counting with the model family's Hugging Face tokenizer."""

from functools import lru_cache
from typing import Any

DEFAULT_TOKENIZER = "Qwen/Qwen2.5-Coder-7B-Instruct"


@lru_cache(maxsize=4)
def _load_tokenizer(tokenizer_id: str) -> Any:
    """Load the Hugging Face tokenizer once per process."""
    from transformers import AutoTokenizer  # slow to import, so only token counting pays for it

    return AutoTokenizer.from_pretrained(tokenizer_id)


def tokenizer_prompt_tokens(
    messages: list[dict[str, str]], tokenizer_id: str = DEFAULT_TOKENIZER
) -> int:
    """Count the chat-templated prompt tokens with the model family's Hugging Face tokenizer."""
    tokenizer = _load_tokenizer(tokenizer_id)
    encoded = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True)
    return len(encoded["input_ids"])
