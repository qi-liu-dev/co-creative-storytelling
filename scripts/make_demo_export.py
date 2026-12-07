"""Create a complete mock example without changing the app database."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import session_config
from generation import generate_hint
from storage import Storage


def make_example(output_dir: Path) -> str:
    opening = "The fishing boat slid into a bay thick with fog."
    texts = [
        "The creak became a whisper of warning in the captain's mind, and he loosened his grip on the rail.",
        'An unfamiliar guilt stirred in him as he whispered, "We should never have come back."',
        "He cut the engine and listened, but the bay was completely silent.",
    ]
    labels = ["adapted", "used", "not_used"]
    config = session_config("mock", 3)
    with tempfile.TemporaryDirectory(prefix="cocreative-example-") as temp_dir:
        store = Storage(Path(temp_dir) / "example.sqlite3")
        session_id = store.create_session(opening, "demo-example", config)
        for index, (text, label) in enumerate(zip(texts, labels), start=1):
            session = store.get_session(session_id)
            turn = session["turns"][index - 1]
            current_hint_id = None
            previous = []
            for _ in range(3 if index == 1 else 1):
                result = generate_hint(
                    turn["story_before"], turn["assigned_hint_type"], previous, config
                )
                hint = store.add_hint(
                    session_id,
                    index,
                    result["hint_text"],
                    result.get("request_latency_seconds"),
                    expected_hint_id=current_hint_id,
                )
                current_hint_id = hint["hint_id"]
                previous.append(hint["hint_text"])
            store.submit_turn(session_id, index, text, label, current_hint_id)
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "session.json").write_text(
            store.export_json(session_id), encoding="utf-8"
        )
        for kind in ("turns", "hints"):
            (output_dir / f"{kind}.csv").write_text(
                store.export_csv(session_id, kind), encoding="utf-8", newline=""
            )
        assert store.get_session(session_id)["status"] == "completed"
        return session_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "examples" / "demo-mock"
    )
    args = parser.parse_args()
    result_id = make_example(args.output)
    print(f"Created mock/demo exports for {result_id} in {args.output}")
