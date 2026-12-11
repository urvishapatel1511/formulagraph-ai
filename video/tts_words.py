"""Voiceover lines with word timings (Microsoft neural voice via edge-tts).

Usage: python tts_words.py <narration.json> <outDir> [voice]
Writes <outDir>/<id>.mp3 per line and <outDir>/words.json: {id: [{text, start, end}, ...]} in seconds.
"""
import asyncio
import inspect
import json
import os
import sys

import edge_tts


async def speak(text: str, voice: str, path: str):
    kwargs = {"rate": "+0%"}
    if "boundary" in inspect.signature(edge_tts.Communicate.__init__).parameters:
        kwargs["boundary"] = "WordBoundary"
    for attempt in range(4):
        try:
            words, audio = [], bytearray()
            async for chunk in edge_tts.Communicate(text, voice, **kwargs).stream():
                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    s = chunk["offset"] / 1e7
                    words.append({"text": chunk["text"], "start": round(s, 3), "end": round(s + chunk["duration"] / 1e7, 3)})
            if len(audio) > 2000 and words:
                with open(path, "wb") as f:
                    f.write(audio)
                return words
            print(f"  empty result (audio {len(audio)} bytes, {len(words)} words)", flush=True)
        except Exception as e:  # network hiccups, rate limits
            print(f"  retry {attempt + 1}: {e}", flush=True)
        await asyncio.sleep(2 + attempt * 2)
    raise SystemExit(f"voice failed for {path}")


async def main(path: str, out: str, voice: str) -> None:
    os.makedirs(out, exist_ok=True)
    with open(path, encoding="utf-8-sig") as f:
        lines = json.load(f)
    result = {}
    for line in lines:
        result[line["id"]] = await speak(line["say"], voice, os.path.join(out, f"{line['id']}.mp3"))
        print(f"voice {line['id']} ok ({len(result[line['id']])} words)", flush=True)
    with open(os.path.join(out, "words.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "en-US-AndrewNeural"))
