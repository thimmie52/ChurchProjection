import json
import os
import re
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

load_dotenv()

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

CUE_PATTERN = re.compile(
    r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|chapter|verse|book|bible|psalm|psalms)\b",
    re.IGNORECASE,
)

SYSTEM_PROMPT = """You are a Bible reference extractor for noisy live speech-to-text transcripts (often Nigerian English).
Fix phonetically misheard Bible book names, including split words (e.g., "the Taronomy" -> "Deuteronomy", "Efficient" -> "Ephesians", "Revolution" -> "Revelation", "Second Convention" -> "2 Corinthians", "ABBA Cook" / "Abaco" / "Abaku" -> "Habakkuk", "Songs of Solomon" -> "Song of Solomon").
Return all Bible references found in the text. If none are present, return an empty list."""


class BibleRef(BaseModel):
    book: str
    chapter: int
    verse_start: int | None = None
    verse_end: int | None = None


class ExtractionResult(BaseModel):
    references: list[BibleRef]


def has_cue(text: str) -> bool:
    return bool(CUE_PATTERN.search(text))


async def extract_references(text: str) -> list[dict]:
    if not text.strip() or not has_cue(text):
        return []

    try:
        resp = await client.aio.models.generate_content(
            model="gemini-2.5-flash",
            contents=text,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0,
                response_mime_type="application/json",
                response_schema=ExtractionResult,
            ),
        )
        data = json.loads(resp.text or "{}")
        return data.get("references", [])
    except Exception as e:
        print(f"[GEMINI ERROR] {e}")
        return []