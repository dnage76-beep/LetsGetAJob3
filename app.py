"""Local application workflow CLI. Personal payloads enter through private JSON files."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path
import ledger
import workflow
import tailoring


def read_json(path):
    return json.loads(Path(path).expanduser().read_text())


def print_summary(status):
    if not status["applications"]:
        print("No applications recorded.")
        return
    for job in status["applications"]:
        state = job["state"].replace("_", " ")
        trial = " (trial)" if job["trial"] else ""
        print(f"#{job['id']}  {state}{trial}  {job['employer']} | {job['title']}")
    print("\nRun 'python3 app.py show ID' for details.")


def main(argv=None):
    p = argparse.ArgumentParser(
        description="LetsGetAJob3 helps you set up and track a job search.",
        epilog="Start with 'guide' for visual setup or 'status --summary' to find an application.",
    )
    p.add_argument("--db", type=Path, default=ledger.default_db(), help="use a separate ledger file")
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("add", help="track a new role")
    a.add_argument("employer"); a.add_argument("title"); a.add_argument("url")
    a.add_argument("--trial", action="store_true"); a.add_argument("--ineligible", action="store_true")
    a.add_argument("--requisition", default=""); a.add_argument("--cohort", default="default")
    for name in ("claim", "transition", "checkpoint", "document", "issue", "review", "submit-check", "identify", "context", "prepare", "record-user-submission"):
        s = sub.add_parser(name); s.add_argument("id", type=int); s.add_argument("--owner", required=True)
        if name == "claim": s.add_argument("--minutes", type=int, default=30)
        elif name == "transition":
            s.add_argument("state", choices=sorted(ledger.STATES))
            s.add_argument("--confirmation", default=""); s.add_argument("--reason", default="")
        elif name not in {"submit-check", "prepare"}: s.add_argument("file", type=Path)
    for name in ("fact", "account", "followup", "followup-result", "resolve", "permit-submit", "resume"):
        s = sub.add_parser(name); s.add_argument("file", type=Path)
        if name == "resolve": s.add_argument("--owner", required=True)
    s = sub.add_parser("answer"); s.add_argument("key"); s.add_argument("--employer", default="")
    s = sub.add_parser("status", help="list tracked applications")
    s.add_argument("--cohort", help="show only this cohort")
    s.add_argument("--summary", action="store_true", help="show a readable application list")
    sub.add_parser("accounts")
    s = sub.add_parser("show", help="inspect an application by ID"); s.add_argument("id", type=int)
    s = sub.add_parser("packet", help="generate a handoff for a Codex operator"); s.add_argument("id", type=int); s.add_argument("--output", type=Path)
    s = sub.add_parser("followups"); s.add_argument("--due", help="YYYY-MM-DD; only active drafts")
    s = sub.add_parser("propose"); s.add_argument("file", type=Path)
    s = sub.add_parser("onboard", help="create or resume your editable job-search folder")
    s.add_argument("--desktop", type=Path, default=Path.home() / "Desktop",
                   help="Desktop location if it differs from ~/Desktop")
    s = sub.add_parser("guide", help="open the local onboarding guide and progress panel")
    s.add_argument("--port", type=int, default=8743)
    s.add_argument("--no-open", action="store_true", help="start the guide without opening a browser")
    sub.add_parser("doctor", help="check local prerequisites")
    args = p.parse_args(argv)
    if args.command == "guide":
        from guide import serve
        serve(port=args.port, open_browser=not args.no_open, database=args.db)
        return
    if args.command == "onboard":
        from onboarding import create_workspace
        print(json.dumps(create_workspace(args.desktop), indent=2))
        return
    if args.command == "propose":
        import terra
        payload = read_json(args.file)
        print(json.dumps(terra.propose(**payload), indent=2)); return
    if args.command == "doctor":
        import shutil
        import subprocess
        from guide import claude_status
        cli = shutil.which("codex")
        auth = subprocess.run([cli, "login", "status"], capture_output=True, text=True) if cli else None
        print(json.dumps({"python": sys.version.split()[0], "claude_code": claude_status(),
                          "codex_installed": bool(cli),
                          "chatgpt_sign_in": bool(auth and auth.returncode == 0 and "ChatGPT" in (auth.stdout + auth.stderr)),
                          "resume_header_reader": bool(shutil.which("pdftotext")),
                          "browser_email": "Requires CUA and Thunderbird in the operating Codex session; not provided by plain CLI",
                          "database": str(args.db)}, indent=2)); return
    db = ledger.connect(args.db)
    try:
        cmd = args.command
        result = None
        if cmd == "add":
            result = ledger.add(db, args.employer, args.title, args.url, eligible=not args.ineligible,
                                trial=args.trial, requisition=args.requisition, cohort=args.cohort)
        elif cmd == "claim": result = ledger.claim(db, args.id, args.owner, minutes=args.minutes)
        elif cmd == "submit-check": result = ledger.submit_check(db, args.id, args.owner)
        elif cmd == "identify": ledger.identify(db, args.id, args.owner, **read_json(args.file)); result = "Requisition identified"
        elif cmd == "context": tailoring.set_context(db, args.id, args.owner, **read_json(args.file)); result = "Role context saved"
        elif cmd == "prepare": result = tailoring.prepare(db, args.id, args.owner)
        elif cmd == "record-user-submission": result = ledger.record_user_submission(db, args.id, args.owner, **read_json(args.file))
        elif cmd == "transition":
            ledger.transition(db, args.id, args.state, owner=args.owner, confirmation=args.confirmation, reason=args.reason)
            result = "Updated"
        elif cmd == "checkpoint": result = ledger.checkpoint(db, args.id, args.owner, **read_json(args.file))
        elif cmd == "document": result = ledger.document(db, args.id, args.owner, **read_json(args.file))
        elif cmd == "issue": result = ledger.issue(db, args.id, args.owner, **read_json(args.file))
        elif cmd == "review":
            ledger.review(db, args.id, args.owner, **read_json(args.file)); result = "Review recorded"
        elif cmd == "fact": ledger.save_answer(db, **read_json(args.file)); result = "Fact saved"
        elif cmd == "resume": result = tailoring.register_resume(db, **read_json(args.file))
        elif cmd == "account": ledger.account(db, **read_json(args.file)); result = "Account metadata saved"
        elif cmd == "followup": ledger.followup(db, **read_json(args.file)); result = "Draft saved"
        elif cmd == "followup-result": ledger.followup_result(db, **read_json(args.file)); result = "Result recorded"
        elif cmd == "resolve": ledger.resolve(db, owner=args.owner, **read_json(args.file)); result = "Issue resolved"
        elif cmd == "permit-submit": ledger.permit_submit(db, **read_json(args.file)); result = "Authorization recorded"
        elif cmd == "answer":
            value = ledger.answer(db, args.key, args.employer)
            rows = db.execute("SELECT source,confirmed FROM answers WHERE question_key=? AND employer=?", (args.key, args.employer.strip().casefold())).fetchone()
            result = {"value": value, "source": rows["source"] if rows else None, "usable": value is not None}
        elif cmd == "status":
            result = ledger.status(db, args.cohort)
            if args.summary:
                print_summary(result)
                return
        elif cmd == "accounts": result = [dict(r) for r in db.execute("SELECT * FROM accounts ORDER BY origin")]
        elif cmd == "show":
            result = {"application": dict(ledger.job(db, args.id))}
            for table in ("role_contexts", "preparations", "checkpoints", "documents", "issues", "reviews", "submissions", "events", "followups"):
                result[table] = [dict(r) for r in db.execute(f"SELECT * FROM {table} WHERE application_id=?", (args.id,))]
        elif cmd == "followups":
            query, params = "SELECT * FROM followups", ()
            if args.due: query += " WHERE state='draft' AND due<=?"; params = (args.due,)
            result = [dict(r) for r in db.execute(query + " ORDER BY due,id", params)]
        elif cmd == "packet":
            text = workflow.packet(db, args.id)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                if args.output.exists() or args.output.is_symlink():
                    raise ValueError("Packet output exists; choose a new private path")
                with args.output.open("x") as f: f.write(text)
                args.output.chmod(0o600)
                result = str(args.output)
            else:
                print(text); return
        print(json.dumps(result, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
        # SQLite errors are structural; do not print raw model stderr or passwords.
        print(str(exc), file=sys.stderr)
        sys.exit(1)
