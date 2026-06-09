from __future__ import annotations

import sys
from pathlib import Path

import httpx


SAMPLES = [
    {
        "name": "attention_is_all_you_need.pdf",
        "url": "https://arxiv.org/pdf/1706.03762",
    },
    {
        "name": "bert.pdf",
        "url": "https://arxiv.org/pdf/1810.04805",
    },
    {
        "name": "gpt3_language_models_are_few_shot_learners.pdf",
        "url": "https://arxiv.org/pdf/2005.14165",
    },
    {
        "name": "retrieval_augmented_generation.pdf",
        "url": "https://arxiv.org/pdf/2005.11401",
    },
    {
        "name": "longformer.pdf",
        "url": "https://arxiv.org/pdf/2004.05150",
    },
]


def main() -> int:
    output_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("pdfs")
    output_dir.mkdir(parents=True, exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=60) as client:
        for sample in SAMPLES:
            destination = output_dir / sample["name"]
            if destination.exists():
                print(f"skip {destination}")
                continue
            print(f"download {sample['url']} -> {destination}")
            response = client.get(sample["url"])
            response.raise_for_status()
            destination.write_bytes(response.content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
