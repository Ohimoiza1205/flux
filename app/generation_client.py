"""
Pluggable image generation client.

Two backends are wired up: Gemini and OpenAI (DALL-E). Pick whichever you
have an API key for. Both implementations return a public-ish URL or a
base64 payload; adjust `save_result` if you want to persist to disk or S3
instead of returning raw bytes.

Set GENERATION_BACKEND=gemini or GENERATION_BACKEND=openai in your .env,
plus the matching API key (GEMINI_API_KEY or OPENAI_API_KEY).
"""

import base64
import os
import time
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent.parent / "generated"
OUTPUT_DIR.mkdir(exist_ok=True)


async def generate_gemini(prompt: str) -> str:
    """Requires: pip install google-genai"""
    from google import genai

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    response = client.models.generate_images(
        model="imagen-3.0-generate-002",
        prompt=prompt,
    )
    image_bytes = response.generated_images[0].image.image_bytes
    return _save(image_bytes, prompt)


async def generate_openai(prompt: str) -> str:
    """Requires: pip install openai"""
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])
    response = await client.images.generate(
        model="dall-e-3",
        prompt=prompt,
        size="1024x1024",
        response_format="b64_json",
    )
    image_bytes = base64.b64decode(response.data[0].b64_json)
    return _save(image_bytes, prompt)


def _save(image_bytes: bytes, prompt: str) -> str:
    filename = f"{int(time.time() * 1000)}.png"
    path = OUTPUT_DIR / filename
    path.write_bytes(image_bytes)
    return f"/generated/{filename}"


async def generate(prompt: str) -> str:
    backend = os.environ.get("GENERATION_BACKEND", "gemini")
    if backend == "gemini":
        return await generate_gemini(prompt)
    elif backend == "openai":
        return await generate_openai(prompt)
    else:
        raise ValueError(f"unknown GENERATION_BACKEND: {backend}")
