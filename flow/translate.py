"""What the agents of a project wrote, in the language of the page: the viewer sends the texts it shows, and a model translates them.
usage: translate.py   (stdin: {"texts": [...], "lang", "model", "effort"}; stdout: {"rows": {<text>: <translation>}, "cost_usd", "error"})"""
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import models as MD  # noqa: E402
import review as RV  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CAP_USD, PIECE = 0.5, 6000
LANG = {"ko": "Korean"}
PROMPT = """Translate the texts below into {lang} for the person who reads the page of a laboratory design. They are parts of one page.
Write as a Korean engineer would have written it, not as a translation: plain, short sentences in the 합니다 style where a text is a
sentence, and a noun phrase where it is a label. Do not explain, add or leave out anything. Keep as they are: numbers and units, ids (M02, R05, C11, W18, S06, P14, Q02), file names, code, product names and
part numbers, and words that Korean engineers use in English (CAD, PLC, STEP). No middle dots.{terms}
Answer with one JSON object and nothing else, with a row for every text, also when two texts are alike. A row holds the first three words
of the text as they are, then its translation: {{"1": ["<first three words of text 1>", "<translation of text 1>"], "2": ["...", "..."]}}

{texts}"""


def bare(text: str) -> str:
    return re.sub(r"\W+", "", text).lower()


def terms(lang: str, texts: list) -> str:
    """The words of terms_<lang>.txt that these texts use, so that every page says them alike."""
    said, file = " ".join(texts).lower(), Path(__file__).with_name(f"terms_{lang}.txt")
    rows = [r for r in file.read_text(encoding="utf-8").splitlines() if re.search(r"\b" + re.escape(r.split(" = ")[0].lower()), said)]
    return "\nUse these words: " + "; ".join(rows) + "." if rows else ""


def cut(texts: list, size: int) -> list:
    pieces = [[]]
    for t in texts:
        if pieces[-1] and sum(map(len, pieces[-1])) + len(t) > size:
            pieces.append([])
        pieces[-1].append(t)
    return pieces


def piece(model: str, lang: str, texts: list, effort, rec: Path) -> tuple[dict, float, str | None]:
    said = json.dumps({str(i): t for i, t in enumerate(texts, 1)}, ensure_ascii=False, indent=0)
    try:
        answer, cost, err = RV._ask(ROOT, model, PROMPT.format(lang=LANG[lang], terms=terms(lang, texts), texts=said), rec, CAP_USD, 4, effort=effort)
    except SystemExit as e:  # the usage of the plan is over its limit
        return {}, 0, str(e)
    m = re.search(r"\{.*\}", answer or "", re.S)
    try:
        doc = json.loads(m.group(0)) if m else {}
    except ValueError:
        doc = {}
    rows = {}
    for i, t in enumerate(texts, 1):  # the first words show that the row belongs to this text: a model may slip by one
        row = doc.get(str(i))
        if isinstance(row, list) and len(row) == 2 and all(isinstance(x, str) and x.strip() for x in row) and bare(t).startswith(bare(row[0])[:12]):
            rows[t] = row[1].strip()
    return rows, cost or 0, None if rows else err or "the model gave no translation"


def main() -> None:
    data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    model, lang = data.get("model"), data.get("lang")
    texts = list(dict.fromkeys(str(t) for t in data.get("texts") or [] if str(t).strip()))[:600]
    if not MD.valid(model) or lang not in LANG or not texts:
        return print(json.dumps({"rows": {}, "error": "choose a model for the helper first" if texts else "nothing to translate"}))
    keep = ROOT / ".runtime" / "chat"
    keep.mkdir(parents=True, exist_ok=True)
    at = time.strftime("%Y%m%d_%H%M%S")
    rows, spent, error = {}, 0, None
    with ThreadPoolExecutor(4) as pool:
        for size in (PIECE, PIECE // 3):  # what did not come back is asked once more, in smaller pieces
            left = [t for t in texts if t not in rows]
            if not left:
                break
            got = list(pool.map(lambda p: piece(model, lang, p[1], data.get("effort"), keep / f"{at}_translate_{size}_{p[0]}.json"), enumerate(cut(left, size))))
            for some, cost, why in got:
                rows.update(some)
                spent, error = spent + cost, why or error
    print(json.dumps({"rows": rows, "cost_usd": spent, "error": error if len(rows) < len(texts) else None}, ensure_ascii=False))


if __name__ == "__main__":
    main()
