"""Ask Cogdex questions about a fictional family and check the answers.

Runs the real pipeline (OCR-free ingest, embeddings, retrieval, the local chat
model) against evals/documents in a throwaway data folder. Run it before every
release with the engine running:

    uv run python scripts/eval_answers.py
    uv run python scripts/eval_answers.py --only maya-passport-number --verbose

Exits non-zero when any critical question (identifiers, dates, refusals) fails
or the overall pass rate is below --min-pass.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVALS = ROOT / "evals"

REFUSAL = re.compile(
    r"couldn't find|could not find|can't find|cannot find|don't know|do not know|"
    r"don't have|do not have|not in your|no record|not listed|no information|"
    r"not mentioned|isn't (?:in|mentioned|listed)|doesn't (?:appear|have|show|mention)|"
    r"does not (?:appear|have|show|mention)|no (?:dental|driver|passport|social)",
    re.IGNORECASE,
)


def date_forms(iso: str) -> list[str]:
    """Ways an answer may write one date: 14 March 2027, March 14, 2027, 2027-03-14, …"""
    d = date.fromisoformat(iso)
    month, mon = d.strftime("%B"), d.strftime("%b")
    return [
        d.isoformat(),
        f"{d.day} {month} {d.year}",
        f"{d.day:02d} {month} {d.year}",
        f"{month} {d.day}, {d.year}",
        f"{month} {d.day} {d.year}",
        f"{d.day} {mon} {d.year}",
        f"{d.day:02d} {mon} {d.year}",
        f"{mon} {d.day}, {d.year}",
        f"{d.month:02d}/{d.day:02d}/{d.year}",
        f"{d.month}/{d.day}/{d.year}",
        f"{d.day}{mon.upper()}{d.year}",
        f"{d.day:02d}{mon.upper()}{d.year}",
    ]


def _normalize(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("\u2011", "-").replace("\u2013", "-")
    text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text)
    return re.sub(r"\s+", " ", text).lower()


def _contains(answer: str, needle: str) -> bool:
    if needle == "refusal":
        return bool(REFUSAL.search(answer))
    if needle.startswith("date:"):
        return any(_contains(answer, form) for form in date_forms(needle[5:]))
    needle = _normalize(needle)
    if re.fullmatch(r"[a-z]+", needle):
        return re.search(rf"\b{re.escape(needle)}\b", answer) is not None
    return needle in answer


def score(case: dict, result: dict) -> list[str]:
    """Reasons the answer is wrong. Empty means it passed."""
    answer = _normalize(result["answer"])
    problems = []
    for group in case.get("expect", []):
        if not any(_contains(answer, alt) for alt in group):
            problems.append(f"missing one of {group}")
    for bad in case.get("forbid", []):
        if _contains(answer, bad):
            problems.append(f"contains forbidden {bad!r}")
    for pattern in case.get("forbid_regex", []):
        if re.search(pattern, result["answer"]):
            problems.append(f"matches forbidden /{pattern}/")
    cite = case.get("cite")
    if cite and cite not in result.get("citations", []):
        problems.append(f"cited {result.get('citations')} instead of {cite}")
    return problems


def _freeze_clock(today: date) -> None:
    """Pin "today" so ages, expiry, and "next 12 months" give the same answers every run."""
    import cogdex.agent
    import cogdex.mrz

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(today.year, today.month, today.day, 12, 0, tzinfo=tz)

    cogdex.agent.datetime = FrozenDatetime
    cogdex.mrz.datetime = FrozenDatetime


def build_library(data_dir: Path, facts: list[list[str]], evals: Path = EVALS):
    from cogdex.agent import Agent
    from cogdex.config import Settings
    from cogdex.db.connection import Database
    from cogdex.memory.episodic import EpisodicMemory, Fact
    from cogdex.memory.semantic import SemanticMemory

    settings = Settings(
        data_dir=data_dir,
        sync_dir=data_dir / "sync",
        log_dir=data_dir / "logs",
        expiry_notifications=False,
        watch_sync_dir=False,
    )
    db = Database(settings.resolved_db_path, embedding_dim=settings.embedding_dim)
    conn = db.__enter__()
    semantic = SemanticMemory(conn, settings)
    for doc in sorted((evals / "documents").iterdir()):
        if doc.is_file():
            semantic.ingest_file(doc)
    memory = EpisodicMemory(conn)
    for subject, predicate, obj in facts:
        memory.remember(Fact(subject, predicate, obj))
    conn.commit()
    return db, Agent(conn, settings)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", action="append", help="run just this question id (repeatable)")
    parser.add_argument("--evals", type=Path, default=EVALS, help="folder with questions.json and documents/")
    parser.add_argument("--min-pass", type=float, default=0.9, help="overall pass rate to require")
    parser.add_argument("--verbose", action="store_true", help="print every answer")
    parser.add_argument("--report", type=Path, help="write a JSON report here")
    args = parser.parse_args()

    spec = json.loads((args.evals / "questions.json").read_text())
    today = date.fromisoformat(spec["today"])
    cases = [c for c in spec["questions"] if not args.only or c["id"] in args.only]
    if not cases:
        print("No questions matched --only.", file=sys.stderr)
        return 2

    from cogdex.config import Settings
    from cogdex.inference.ollama import OllamaError

    _freeze_clock(today)
    model = Settings().chat_model
    print(f"Cogdex answer check · {len(cases)} questions · model {model} · today {today}")

    results = []
    with tempfile.TemporaryDirectory(prefix="cogdex-eval-") as tmp:
        try:
            db, agent = build_library(Path(tmp), spec.get("facts", []), args.evals)
        except OllamaError as exc:
            print(f"The engine is not reachable ({exc}). Start Cogdex or `ollama serve`.")
            return 2
        try:
            for case in cases:
                started = time.monotonic()
                result = agent.ask(case["question"])
                seconds = time.monotonic() - started
                problems = score(case, result)
                results.append({**case, "answer": result["answer"],
                                "citations": result["citations"], "problems": problems,
                                "seconds": round(seconds, 1)})
                mark = "PASS" if not problems else ("FAIL" if case.get("critical") else "miss")
                print(f"{mark:4}  {seconds:5.1f}s  {case['id']}")
                if problems or args.verbose:
                    print(f"        Q: {case['question']}")
                    print(f"        A: {result['answer'].strip()[:300]}")
                    for problem in problems:
                        print(f"        - {problem}")
        finally:
            db.__exit__(None, None, None)

    passed = [r for r in results if not r["problems"]]
    critical_failed = [r for r in results if r["problems"] and r.get("critical")]
    rate = len(passed) / len(results)
    print()
    by_kind: dict[str, list[dict]] = {}
    for r in results:
        by_kind.setdefault(r["kind"], []).append(r)
    for kind, rows in by_kind.items():
        ok = sum(1 for r in rows if not r["problems"])
        print(f"  {kind:<11} {ok}/{len(rows)}")
    print(f"\n{len(passed)}/{len(results)} passed ({rate:.0%}). "
          f"Critical failures: {len(critical_failed)}.")

    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps({"model": model, "today": str(today),
                                           "pass_rate": rate, "results": results}, indent=2))
        print(f"Report: {args.report}")

    if critical_failed or rate < args.min_pass:
        print("NOT READY TO RELEASE")
        return 1
    print("OK to release")
    return 0


if __name__ == "__main__":
    sys.exit(main())
