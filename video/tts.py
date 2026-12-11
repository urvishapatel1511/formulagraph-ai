"""Natural voiceover with Microsoft's neural voices (edge-tts). Writes a<i>.mp3 per scene.

Usage: python tts.py <scenes.json> <outDir> [voice]
Retries each scene and fails loudly if any file is missing or empty.
"""
import asyncio
import json
import os
import sys

import edge_tts


async def speak(text: str, voice: str, path: str) -> None:
    for attempt in range(4):
        try:
            await edge_tts.Communicate(text, voice, rate="+2%").save(path)
            if os.path.getsize(path) > 2000:
                return
        except Exception as e:  # network hiccups, rate limits
            print(f"  retry {attempt + 1}: {e}", flush=True)
        await asyncio.sleep(2 + attempt * 2)
    raise SystemExit(f"voice failed for {path}")


async def main(path: str, out: str, voice: str) -> None:
    with open(path, encoding="utf-8-sig") as f:
        scenes = json.load(f)
    for i, s in enumerate(scenes):
        await speak(s["say"], voice, os.path.join(out, f"a{i}.mp3"))
        print(f"voice {s['id']} ok", flush=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "en-US-AndrewNeural"))
