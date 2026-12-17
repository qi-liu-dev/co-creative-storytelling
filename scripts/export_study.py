"""Download study results from one read-only PostgreSQL snapshot."""

import argparse
import csv
from datetime import datetime
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from config import load_local_env


TABLES = ("sessions", "turns", "hints", "questionnaires")
LIVE_FILTER = "WHERE s.is_demo = 0 AND s.generation_source = 'live'"


def queries(include_mock):
    # Reuse the four queries that the team can run in the SQL editor.
    sql = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    statements = [s for s in sql.split(";") if s.strip()]
    for name, query in zip(TABLES, statements, strict=True):
        if f"-- {name}.csv" not in query or query.count(LIVE_FILTER) != 1:
            raise ValueError("Check the study export queries.")
        yield name, query.replace(LIVE_FILTER, "") if include_mock else query


def write_report(folder, sessions, answers, counts):
    completed = sum(s["status"] == "completed" for s in sessions)
    completed_turns = sum(s["completed_turns"] for s in sessions)
    demo = sum(s["is_demo"] for s in sessions)
    summary = (
        f"故事 {len(sessions)} 篇（含测试 {demo} 篇），已完成 {completed} 篇，"
        f"未完成 {len(sessions) - completed} 篇。\n"
        f"问卷已提交 {len(answers)} 份，未提交 {len(sessions) - len(answers)} 份。\n"
        f"已提交正文 {completed_turns} 轮，提示共展示 {counts['hints']} 次。"
    )
    with (folder / "stories-and-answers.txt").open("w", encoding="utf-8") as out:
        out.write(summary + "\n")
        for story in reversed(sessions):
            sid = story["session_id"]
            date = datetime.fromisoformat(story["started_at"]).astimezone()
            out.write(f"\n{'─' * 48}\n{date:%Y-%m-%d %H:%M:%S %Z}  ·  {story['generation_source']}  ·  {story['model']}\n")
            out.write(f"编号 {story['participant_code']}  ·  完成 {story['completed_turns']}/{story['planned_turn_count']} 轮\n")
            out.write(f"Session ID  {sid}\n\n已提交的故事\n\n{story['final_story']}\n")
            q = answers.get(sid)
            if q is None:
                out.write("\n问卷尚未提交\n")
                continue
            out.write("\n问卷  ·  1 表示非常不同意，5 表示非常同意\n")
            out.write(f"灵感 Inspiration      {q['inspiration']}/5\n")
            out.write(f"控制感 Human Agency   {q['agency']}/5\n")
            out.write(f"归属感 Ownership      {q['ownership']}/5\n")
            out.write(f"开放反馈\n{q['open_question'] or '未填写'}\n")
    return summary


def export(database_url, output, *, include_mock=False):
    options = conninfo_to_dict(database_url)
    if not options.get("host"):
        raise ValueError("Missing host.")
    if options["host"] not in {"localhost", "127.0.0.1", "::1"}:
        if options.get("sslmode") not in {"require", "verify-ca", "verify-full"}:
            raise ValueError("Remote access requires TLS.")
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    prefix = "study-all" if include_mock else "study-live"
    target = output / f"{prefix}-{datetime.now():%Y%m%d-%H%M%S-%f}"
    sessions, answers, counts = [], {}, {}
    with TemporaryDirectory(dir=output) as temp:
        folder = Path(temp) / target.name
        folder.mkdir(mode=0o700)
        with psycopg.connect(database_url, row_factory=dict_row, connect_timeout=12) as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            for name, query in queries(include_mock):
                result = db.execute(query)
                counts[name] = result.rowcount
                with (folder / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=[c.name for c in result.description])
                    writer.writeheader()
                    for row in result:
                        writer.writerow(row)
                        if name == "sessions":
                            sessions.append(row)
                        elif name == "questionnaires":
                            answers[row["session_id"]] = row
        summary = write_report(folder, sessions, answers, counts)
        archive = folder.with_suffix(".zip")
        with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
            for item in sorted(folder.iterdir()):
                bundle.write(item, item.name)
        folder.rename(target)
        archive.rename(target.with_suffix(".zip"))
    return target, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include-mock", action="store_true", help="Include test sessions too.")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        load_local_env()
        url = os.getenv("STUDY_EXPORT_DATABASE_URL") or os.getenv("DATABASE_URL")
        if not url:
            sys.exit("请先在项目 .env 中设置 STUDY_EXPORT_DATABASE_URL，详见 DEPLOY.md 第 5 节。")
        target, summary = export(url, ROOT / "exports", include_mock=args.include_mock)
    except psycopg.errors.UndefinedTable:
        sys.exit("未找到研究表，请确认使用了与研究网站相同的数据库，并已启动研究模式。")
    except (ValueError, psycopg.Error):
        sys.exit("导出失败。请检查数据库地址、SSL 参数、读取权限和表结构。")
    except OSError:
        sys.exit("无法读写本地文件，请检查项目目录权限和可用空间。")
    print(summary)
    print(f"导出目录  {target}\n压缩文件  {target.with_suffix('.zip')}")


if __name__ == "__main__":
    main()
