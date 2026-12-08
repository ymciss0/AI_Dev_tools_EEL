"""Check how well we extract text from PDF and DOCX, using the .txt as ground truth.

For each file it prints:
- text recall:  share of the .txt lines found in the extracted text
                (ignores case and line breaks, so wrapped lines still count)
- bullets:      bullet lines our chunker recognizes vs. bullets in the .txt
- chunk recall: chunks identical to the ones made from the .txt, per section
- missing:      .txt lines not found, with the closest extracted line
- bad chunks:   chunks that don't match any expected chunk

Run from the repo root:  python scripts/check_extraction.py
Or on other files:       python scripts/check_extraction.py my_cv.txt my_cv.pdf my_cv.docx
"""
import difflib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.ingest import BULLET_RE, chunk_text, read_file  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "sample_data"


def canon(line: str) -> str:
    """Compare content only: drop leading bullet symbols, extra spaces and case."""
    line = re.sub(r"^[^\w(]+", "", line.strip())
    return re.sub(r"\s+", " ", line).casefold()


def content_lines(text: str) -> list[str]:
    return [canon(l) for l in text.splitlines() if canon(l)]


def check(truth_txt: str, path: Path):
    text = read_file(path.read_bytes(), path.name)
    truth = content_lines(truth_txt)
    got = content_lines(text)
    flat = " ".join(got)  # all extracted text on one line, so wrapped lines still match

    missing = [l for l in truth if l not in flat]
    exp_bullets = sum(1 for l in truth_txt.splitlines() if BULLET_RE.match(l))
    got_bullets = sum(1 for l in text.splitlines() if BULLET_RE.match(l))

    exp = chunk_text(truth_txt, "truth")
    out = chunk_text(text, path.name)
    out_texts = {canon(c.text) for c in out}
    exp_texts = {canon(c.text) for c in exp}
    sections = sorted({c.section or "(none)" for c in exp + out})

    print(f"\n=== {path.name} ===")
    print(f"text recall : {len(truth) - len(missing)}/{len(truth)} ({1 - len(missing) / len(truth):.0%})")
    print(f"bullets     : {got_bullets}/{exp_bullets} recognized")
    ok = sum(canon(c.text) in out_texts for c in exp)
    print(f"chunk recall: {ok}/{len(exp)} ({ok / len(exp):.0%})   [{len(out)} chunks made]")
    for sec in sections:
        e = [c for c in exp if (c.section or "(none)") == sec]
        hit = sum(canon(c.text) in out_texts for c in e)
        made = sum(1 for c in out if (c.section or "(none)") == sec)
        flag = "" if hit == len(e) == made else "   <-- differs"
        print(f"   {sec:12} {hit:3}/{len(e):<3} matched   ({made} made){flag}")
    if missing:
        print("missing or changed lines:")
        for l in missing:
            close = difflib.get_close_matches(l, got, n=1, cutoff=0.5)
            print(f"   - {l[:70]!r}")
            print(f"     closest: {close[0][:70]!r}" if close else "     closest: (none)")
    bad = [c for c in out if canon(c.text) not in exp_texts]
    if bad:
        print("bad chunks (not in the expected set):")
        for c in bad:
            print(f"   [{c.section or '(none)'}] {c.text[:75]!r}")
    odd = sorted({ch for ch in text if ord(ch) > 127 and not ch.isalpha()})
    if odd:
        print("non-ASCII symbols:", ", ".join(f"{c!r} U+{ord(c):04X}" for c in odd))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        truth_path, *others = map(Path, sys.argv[1:])
    else:
        truth_path = DATA / "sample_cv.txt"
        others = [DATA / "sample_cv.pdf", DATA / "sample_cv.docx"]
    truth_txt = truth_path.read_text()
    for p in [truth_path, *others]:
        if p.exists():
            check(truth_txt, p)
        else:
            print(f"\n(skipped {p.name}: not found)")