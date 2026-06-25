"""Smoke-test configured chat and embedding providers."""

from __future__ import annotations

import asyncio
import sys

from personal_os.llm.factory import get_embedding_provider, get_provider


async def verify() -> None:
    llm = get_provider()
    response = await llm.complete(
        "Reply with exactly: ok",
        max_tokens=8,
        temperature=0,
    )
    if not response.text.strip():
        raise RuntimeError("LLM completion returned an empty response.")

    embeddings = await get_embedding_provider().embed(["Personal OS setup smoke test"])
    if not embeddings or not embeddings[0]:
        raise RuntimeError("Embedding provider returned an empty vector.")

    print(
        "LLM verification passed: "
        f"chat_model={response.model_name}, embedding_dim={len(embeddings[0])}"
    )


def main() -> int:
    try:
        asyncio.run(verify())
    except Exception as exc:
        print(f"LLM verification failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
