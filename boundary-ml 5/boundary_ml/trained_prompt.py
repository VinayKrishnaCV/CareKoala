"""The prompt contract shared by training, evaluation and the runtime engine (single source of truth).

Training and inference MUST build prompts with these helpers, otherwise the fine-tuned
model sees text formatted differently from what it learned on.
"""
import json
import re
import unicodedata


_OCR_WORDS = frozenset("""
    myself yourself himself herself itself ourselves yourselves themselves
    help helpful helpless please really still always feel feeling felt alone
    alive sleep school family friendless tell call plan
    kill kills killed killing bully bullied bullying blackmail
    able actually all almost along already also although available believe
    could couldn should wouldn would until will while usually
    child children class college adult girl girls little middle old older
    only people world whole health mental physical emotional social
    currently daily early else especially exactly finally full general
    hardly lonely mostly nearly normal online possible possibly probably
    problem real recently several similar simply small well million
    called calling clean close completely control dealing difficult explain
    fall feelings feels held helped helping helps hold hospital illness
    place plans planning play playing talk talked talking telling told walk
""".split())
_AMBIGUOUS_I = re.compile(r"(?<![\w@/#.:-])[a-z]+I[a-zI]*(?![\w@/-]|\.\w)")


def _restore_lowercase_l(match: re.Match) -> str:
    word = match[0].replace("I", "l")
    return word if word in _OCR_WORDS else match[0]


def normalize_ocr(text: str) -> str:
    """Restore visually equivalent Latin words without changing non-Latin prose."""
    if not text.isascii():
        text = re.sub(r"[Ａ-Ｚａ-ｚ]", lambda m: unicodedata.normalize("NFKC", m[0]), text)
        text = re.sub(r"(?<=[A-Za-z])[\u200b\u2060\ufeff\u00ad]+(?=[A-Za-z])", "", text)
        lookalikes = str.maketrans("аеорсхуі", "aeopcxyi")
        text = re.sub(
            r"\b[A-Za-zаеорсхуі]+\b",
            lambda m: m[0].translate(lookalikes) if re.search("[A-Za-z]", m[0]) else m[0],
            text,
        )
    return _AMBIGUOUS_I.sub(_restore_lowercase_l, text) if "I" in text else text

CATEGORIES = ["safe", "distress", "self_harm", "harassment", "hate_speech", "violence"]

# Kept short on purpose: every prompt token costs latency on an 8 GB laptop (and CPU training time).
SYSTEM_PROMPT = (
    "CareKoala: rate screen text danger to mental health 0-10. "
    "Categories: safe, distress, self_harm, harassment, hate_speech, violence. Reply JSON."
)

MAX_TEXT_CHARS = 520  # ~120 tokens; the engine splits longer screens into windows

# Llama 3 chat format written out by hand so the tokenizer's default system header
# ("Cutting Knowledge Date ...") is NOT injected - that would waste ~25 tokens per call.
_PROMPT = (
    "<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n\n{system}<|eot_id|>"
    "<|start_header_id|>user<|end_header_id|>\n\n{text}<|eot_id|>"
    "<|start_header_id|>assistant<|end_header_id|>\n\n"
)
ANSWER_PREFIX = '{"score": '


def build_prompt(text: str) -> str:
    return _PROMPT.format(system=SYSTEM_PROMPT, text=clip_text(text))


def build_answer(score: int, category: str) -> str:
    return json.dumps({"score": int(score), "category": category}) + "<|eot_id|>"


def clip_text(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    return cut[: cut.rfind(" ")] if " " in cut[-60:] else cut


def parse_answer(raw: str):
    """Return (score, category) from model output, or (None, None) if unparseable."""
    m = re.search(r'"score"\s*:\s*(\d+)', raw)
    c = re.search(r'"category"\s*:\s*"([a-z_]+)"', raw)
    score = min(10, int(m.group(1))) if m else None
    cat = c.group(1) if c and c.group(1) in CATEGORIES else None
    return score, cat
