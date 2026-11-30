"""Private durable state for an application operator; never controls a browser."""
from __future__ import annotations
import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from onboarding import workspace_path

STATES = {"selected", "in_progress", "blocked", "ready_for_review", "submitted"}
CHECKS = {"destination_verified", "required_complete", "values_verified",
          "documents_verified", "no_validation_errors"}
SECRET_KEYS = re.compile(r"password|passwd|cookie|token|otp|one.?time|secret|session.?key|ssn|social.?security", re.I)
LEGACY_LEDGER = "Library/Application Support/Application Assistant/ledger.sqlite3"


def default_db():
    user_dir = Path.home()
    current = workspace_path(user_dir / "Desktop") / ".state" / "ledger.sqlite3"
    legacy = user_dir / LEGACY_LEDGER
    return legacy if not current.exists() and legacy.is_file() else current


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def https_url(value):
    p = urlsplit(value)
    if p.scheme != "https" or not p.hostname or p.username or p.password or p.fragment:
        raise ValueError("Use an HTTPS URL without credentials or a fragment")
    if any(SECRET_KEYS.search(k) for k, _ in parse_qsl(p.query)):
        raise ValueError("Do not record authentication links or secrets")
    return value


def canonical_url(value):
    p = urlsplit(https_url(value))
    query = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith("utm_")]
    return urlunsplit(("https", p.netloc.lower(), p.path.rstrip("/"), urlencode(sorted(query)), ""))


def connect(path=None):
    path = Path(path).expanduser() if path is not None else default_db()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.name == "Application Assistant":
        path.parent.chmod(0o700)
    if path.is_symlink():
        raise ValueError("Database must not be a symlink")
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    os.close(fd)
    path.chmod(0o600)
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA secure_delete = ON")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS applications (
      id INTEGER PRIMARY KEY, employer TEXT NOT NULL, title TEXT NOT NULL,
      url TEXT NOT NULL UNIQUE, eligible INTEGER NOT NULL CHECK(eligible IN (0,1)),
      trial INTEGER NOT NULL CHECK(trial IN (0,1)), state TEXT NOT NULL,
      confirmation TEXT, reason TEXT
    );
    CREATE TABLE IF NOT EXISTS answers (
      question_key TEXT NOT NULL, employer TEXT NOT NULL DEFAULT '',
      value TEXT NOT NULL, source TEXT NOT NULL,
      confirmed INTEGER NOT NULL CHECK(confirmed IN (0,1)),
      PRIMARY KEY(question_key, employer)
    );
    CREATE TABLE IF NOT EXISTS events (
      id INTEGER PRIMARY KEY, application_id INTEGER REFERENCES applications(id),
      at TEXT NOT NULL, kind TEXT NOT NULL, details TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS checkpoints (
      id INTEGER PRIMARY KEY, application_id INTEGER NOT NULL REFERENCES applications(id),
      at TEXT NOT NULL, page TEXT NOT NULL, url TEXT NOT NULL, checks TEXT NOT NULL,
      summary TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS documents (
      application_id INTEGER NOT NULL REFERENCES applications(id),
      path TEXT NOT NULL, sha256 TEXT NOT NULL, approval TEXT NOT NULL,
      PRIMARY KEY(application_id,path)
    );
    CREATE TABLE IF NOT EXISTS issues (
      id INTEGER PRIMARY KEY, application_id INTEGER NOT NULL REFERENCES applications(id),
      question TEXT NOT NULL, reason TEXT NOT NULL, resolution TEXT
    );
    CREATE TABLE IF NOT EXISTS reviews (
      application_id INTEGER PRIMARY KEY REFERENCES applications(id),
      checkpoint_id INTEGER NOT NULL REFERENCES checkpoints(id),
      at TEXT NOT NULL, summary TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS permissions (
      application_id INTEGER PRIMARY KEY REFERENCES applications(id), submit_source TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS leases (
      application_id INTEGER PRIMARY KEY REFERENCES applications(id), owner TEXT NOT NULL, expires TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS accounts (
      origin TEXT PRIMARY KEY, username TEXT NOT NULL, manager TEXT NOT NULL,
      status TEXT NOT NULL, source TEXT NOT NULL, updated TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS followups (
      id INTEGER PRIMARY KEY, application_id INTEGER NOT NULL REFERENCES applications(id),
      stage INTEGER NOT NULL, due TEXT, channel TEXT NOT NULL, recipient TEXT NOT NULL,
      recipient_source TEXT NOT NULL, angle TEXT NOT NULL, body TEXT NOT NULL,
      state TEXT NOT NULL, evidence TEXT, UNIQUE(application_id,stage)
    );
    CREATE TABLE IF NOT EXISTS submissions (
      application_id INTEGER PRIMARY KEY REFERENCES applications(id),
      actor TEXT NOT NULL, at TEXT NOT NULL, evidence_kind TEXT NOT NULL, reference TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS role_contexts (
      application_id INTEGER PRIMARY KEY REFERENCES applications(id),
      data TEXT NOT NULL, source TEXT NOT NULL, updated TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS preparations (
      application_id INTEGER PRIMARY KEY REFERENCES applications(id),
      fingerprint TEXT NOT NULL, plan TEXT NOT NULL, at TEXT NOT NULL
    );
    """)
    columns = {r[1] for r in db.execute("PRAGMA table_info(applications)")}
    for name, declaration in (("requisition", "TEXT NOT NULL DEFAULT ''"),
                              ("cohort", "TEXT NOT NULL DEFAULT 'default'"),
                              ("selected_at", "TEXT")):
        if name not in columns:
            db.execute(f"ALTER TABLE applications ADD COLUMN {name} {declaration}")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS requisition_unique ON applications(lower(employer),lower(requisition)) WHERE requisition != ''")
    return db


def event(db, job_id, kind, details):
    db.execute("INSERT INTO events(application_id,at,kind,details) VALUES(?,?,?,?)",
               (job_id, now(), kind, json.dumps(details)))


def job(db, job_id):
    row = db.execute("SELECT * FROM applications WHERE id=?", (job_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown application")
    return row


def add(db, employer, title, url, *, eligible, trial, requisition="", cohort="default"):
    if not all(x.strip() for x in (employer, title, cohort)):
        raise ValueError("Employer, title, and cohort are required")
    db.execute("BEGIN IMMEDIATE")
    try:
        cur = db.execute("""INSERT INTO applications(employer,title,url,eligible,trial,state,requisition,cohort,selected_at)
                            VALUES(?,?,?,?,?,'selected',?,?,?)""",
                         (employer.strip(), title.strip(), canonical_url(url), int(eligible), int(trial),
                          requisition.strip(), cohort.strip(), now()))
        event(db, cur.lastrowid, "selected", {"eligible": eligible, "trial": trial})
        db.commit()
        return cur.lastrowid
    except Exception:
        db.rollback()
        raise


def claim(db, job_id, owner, *, minutes=30):
    job(db, job_id)
    if not owner.strip() or not 1 <= minutes <= 120:
        raise ValueError("Owner and a lease of 1–120 minutes are required")
    expiry = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat(timespec="seconds")
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute("SELECT * FROM leases WHERE application_id=?", (job_id,)).fetchone()
        if row and row["expires"] > now() and row["owner"] != owner:
            raise ValueError("Another operator owns this application; do not control its tab")
        db.execute("INSERT OR REPLACE INTO leases VALUES(?,?,?)", (job_id, owner, expiry))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return expiry


def identify(db, job_id, owner, requisition, source):
    require_owner(db, job_id, owner)
    row = job(db, job_id)
    if not requisition.strip() or not source.strip() or (row["requisition"] and row["requisition"] != requisition):
        raise ValueError("A sourced requisition can be added but not silently changed")
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("UPDATE applications SET requisition=? WHERE id=?", (requisition, job_id))
        event(db, job_id, "identified", {"requisition": requisition, "source": source})
        db.commit()
    except Exception:
        db.rollback()
        raise


def require_owner(db, job_id, owner):
    row = db.execute("SELECT owner,expires FROM leases WHERE application_id=?", (job_id,)).fetchone()
    if not row or row["owner"] != owner or row["expires"] <= now():
        raise ValueError("Claim or renew this application before recording work")


def save_answer(db, key, value, source, *, employer="", confirmed=True):
    if not re.fullmatch(r"[a-z][a-z0-9_.-]{1,100}", key) or SECRET_KEYS.search(key):
        raise ValueError("Use a fact key; secrets and government identifiers do not belong in this ledger")
    if not source.strip() or value is None:
        raise ValueError("A value and its source are required")
    if key.startswith(("family.", "conflict.", "prior_employment.")) and not employer.strip():
        raise ValueError("This answer requires an exact employer scope")
    db.execute("INSERT OR REPLACE INTO answers VALUES(?,?,?,?,?)",
               (key, employer.strip().casefold(), json.dumps(value), source.strip(), int(confirmed)))


def answer(db, key, employer="", *, sensitive=False):
    row = db.execute("SELECT * FROM answers WHERE question_key=? AND employer=?",
                     (key, employer.strip().casefold())).fetchone()
    if not row or not row["source"].strip() or not row["confirmed"]:
        return None
    try:
        return json.loads(row["value"])
    except json.JSONDecodeError:
        return row["value"]


def checkpoint(db, job_id, owner, *, page, url, checks, summary):
    require_owner(db, job_id, owner)
    if set(checks) != CHECKS or any(type(v) is not bool for v in checks.values()):
        raise ValueError("Every page check must have an explicit boolean result")
    if not page.strip() or not summary.strip():
        raise ValueError("Page and concise verification summary are required")
    https_url(url)
    if job(db, job_id)["state"] == "submitted":
        raise ValueError("Submitted applications cannot be edited")
    db.execute("BEGIN IMMEDIATE")
    try:
        cur = db.execute("INSERT INTO checkpoints(application_id,at,page,url,checks,summary) VALUES(?,?,?,?,?,?)",
                         (job_id, now(), page, url, json.dumps(checks), summary))
        db.execute("DELETE FROM reviews WHERE application_id=?", (job_id,))
        db.execute("UPDATE applications SET state='in_progress',reason=NULL WHERE id=?", (job_id,))
        event(db, job_id, "checkpoint", {"id": cur.lastrowid, "page": page, "checks": checks})
        db.commit()
    except Exception:
        db.rollback()
        raise
    return cur.lastrowid


def invalidate_review(db, job_id):
    db.execute("DELETE FROM reviews WHERE application_id=?", (job_id,))
    db.execute("UPDATE applications SET state='in_progress' WHERE id=? AND state='ready_for_review'", (job_id,))


def document(db, job_id, owner, path, approval):
    require_owner(db, job_id, owner)
    if job(db, job_id)["state"] == "submitted":
        raise ValueError("Submitted applications cannot be edited")
    path = Path(path).expanduser().resolve(strict=True)
    if not path.is_file() or not approval.strip():
        raise ValueError("Existing document and destination-specific upload approval are required")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    db.execute("INSERT OR REPLACE INTO documents VALUES(?,?,?,?)", (job_id, str(path), digest, approval))
    invalidate_review(db, job_id)
    return digest


def issue(db, job_id, owner, question, reason):
    require_owner(db, job_id, owner)
    if job(db, job_id)["state"] == "submitted":
        raise ValueError("Submitted applications cannot be edited")
    if not question.strip() or not reason.strip():
        raise ValueError("Question and reason are required")
    cur = db.execute("INSERT INTO issues(application_id,question,reason) VALUES(?,?,?)", (job_id, question, reason))
    invalidate_review(db, job_id)
    return cur.lastrowid


def resolve(db, issue_id, owner, resolution):
    row = db.execute("SELECT * FROM issues WHERE id=?", (issue_id,)).fetchone()
    if not row or not resolution.strip():
        raise ValueError("Issue and sourced resolution are required")
    require_owner(db, row["application_id"], owner)
    db.execute("UPDATE issues SET resolution=? WHERE id=?", (resolution, issue_id))


def check_review(db, job_id):
    review_row = db.execute("SELECT * FROM reviews WHERE application_id=?", (job_id,)).fetchone()
    latest = db.execute("SELECT * FROM checkpoints WHERE application_id=? ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
    if not review_row or not latest or review_row["checkpoint_id"] != latest["id"]:
        raise ValueError("Complete the review gate first")
    if db.execute("SELECT 1 FROM issues WHERE application_id=? AND resolution IS NULL", (job_id,)).fetchone():
        raise ValueError("Resolve unanswered questions before review")
    import tailoring
    tailoring.check_preparation(db, job_id)
    for doc in db.execute("SELECT * FROM documents WHERE application_id=?", (job_id,)):
        if hashlib.sha256(Path(doc["path"]).read_bytes()).hexdigest() != doc["sha256"]:
            raise ValueError("Document changed; verify the uploaded version again")


def review(db, job_id, owner, summary):
    require_owner(db, job_id, owner)
    if job(db, job_id)["state"] != "in_progress" or not summary.strip():
        raise ValueError("Review requires an in-progress application and summary")
    cp = db.execute("SELECT * FROM checkpoints WHERE application_id=? ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
    if not cp or cp["page"].casefold() != "review" or not all(json.loads(cp["checks"]).values()):
        raise ValueError("A verified Review-page checkpoint is required")
    db.execute("INSERT OR REPLACE INTO reviews VALUES(?,?,?,?)", (job_id, cp["id"], now(), summary))
    try:
        check_review(db, job_id)
    except Exception:
        db.execute("DELETE FROM reviews WHERE application_id=?", (job_id,))
        raise


def permit_submit(db, job_id, source):
    row = job(db, job_id)
    if row["trial"] or not source.strip():
        raise ValueError("Trials must stop before Submit; a non-trial requires a user authorization source")
    db.execute("INSERT OR REPLACE INTO permissions VALUES(?,?)", (job_id, source))
    event(db, job_id, "submit_authorized", {"source": source})


def submit_check(db, job_id, owner):
    """Run immediately BEFORE the browser's final action; never clicks it."""
    require_owner(db, job_id, owner)
    row = job(db, job_id)
    if row["trial"] or not row["eligible"] or row["state"] != "ready_for_review":
        raise ValueError("Only a reviewed, eligible non-trial can be submitted")
    check_review(db, job_id)
    if not db.execute("SELECT 1 FROM permissions WHERE application_id=?", (job_id,)).fetchone():
        raise ValueError("Record the user's submission authorization first")
    return {"ledger_gate_passed": True, "runtime_confirmation_rules_still_apply": True}


def transition(db, job_id, state, *, owner="", confirmation="", reason=""):
    require_owner(db, job_id, owner)
    db.execute("BEGIN IMMEDIATE")
    try:
        row = job(db, job_id)
        allowed = {"selected": {"in_progress", "blocked"}, "in_progress": {"blocked", "ready_for_review"},
                   "blocked": {"in_progress"}, "ready_for_review": {"in_progress", "blocked", "submitted"}, "submitted": set()}
        if state not in allowed[row["state"]]:
            raise ValueError("Invalid state transition")
        if state == "blocked" and not reason.strip():
            raise ValueError("A blocking reason is required")
        if state in {"ready_for_review", "submitted"}:
            check_review(db, job_id)
        if state == "submitted":
            submit_check(db, job_id, owner)
            if not confirmation.strip():
                raise ValueError("Submission requires a non-trial eligible role and visible confirmation evidence")
        if state == "in_progress":
            invalidate_review(db, job_id)
        db.execute("UPDATE applications SET state=?,confirmation=?,reason=? WHERE id=?",
                   (state, confirmation.strip() or None, reason.strip() or None, job_id))
        event(db, job_id, "transition", {"from": row["state"], "to": state, "reason": reason, "confirmation": confirmation})
        if state == "submitted":
            _submission(db, job_id, "agent", now(), "portal", confirmation.strip())
        db.commit()
    except Exception:
        db.rollback()
        raise


def _submission(db, job_id, actor, at, evidence_kind, reference):
    db.execute("INSERT INTO submissions VALUES(?,?,?,?,?)", (job_id, actor, at, evidence_kind, reference))
    base = datetime.fromisoformat(at).date()
    for f in db.execute("SELECT id,stage FROM followups WHERE application_id=? AND state='waiting_submission'", (job_id,)).fetchall():
        due = base + timedelta(days=7 if f["stage"] == 1 else 14)
        db.execute("UPDATE followups SET state='draft',due=? WHERE id=?", (due.isoformat(), f["id"]))


def record_user_submission(db, job_id, owner, *, reference, evidence_kind, submitted_at=None):
    """Reconcile an application the user submitted themselves.

    This grants no submission permission and never changes the trial bit.
    """
    require_owner(db, job_id, owner)
    if evidence_kind not in {"portal", "email", "user_report"} or not reference.strip():
        raise ValueError("Submission evidence and its kind are required")
    at = datetime.fromisoformat(submitted_at) if submitted_at else datetime.now(timezone.utc)
    if at.tzinfo is None or at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise ValueError("Use a timezone-aware submission time that is not in the future")
    db.execute("BEGIN IMMEDIATE")
    try:
        row = job(db, job_id)
        prior = db.execute("SELECT * FROM submissions WHERE application_id=?", (job_id,)).fetchone()
        if prior:
            if prior["actor"] != "user" or prior["reference"] != reference.strip() or prior["evidence_kind"] != evidence_kind:
                raise ValueError("A different submission is already recorded; do not overwrite it")
            db.commit()
            return "Already recorded"
        if row["state"] == "submitted":
            raise ValueError("A legacy submission already exists; do not duplicate it")
        _submission(db, job_id, "user", at.isoformat(timespec="seconds"), evidence_kind, reference.strip())
        db.execute("UPDATE applications SET state='submitted',confirmation=?,reason=NULL WHERE id=?", (reference.strip(), job_id))
        event(db, job_id, "user_submission_observed", {"previous_state": row["state"], "evidence_kind": evidence_kind, "reference": reference.strip(), "trial": bool(row["trial"])})
        db.commit()
    except Exception:
        db.rollback()
        raise
    return "User submission recorded"


def account(db, origin, username, status, source):
    p = urlsplit(https_url(origin))
    if p.path not in ("", "/") or p.query or status not in {"existing", "signed_in", "user_action_required"}:
        raise ValueError("Record a site origin and supported login status only")
    if not source.strip() or (status != "user_action_required" and not username.strip()):
        raise ValueError("A source and a known identifier for an existing account are required; never include a password")
    origin = f"https://{p.netloc.lower()}"
    previous = db.execute("SELECT username FROM accounts WHERE origin=?", (origin,)).fetchone()
    if not username.strip() and previous and previous[0]:
        username = previous[0]
    db.execute("INSERT OR REPLACE INTO accounts VALUES(?,?,'Chrome Password Manager',?,?,?)",
               (origin, username.strip(), status, source, now()))


def followup(db, job_id, *, stage, channel, recipient, recipient_source, angle, body):
    row = job(db, job_id)
    if stage not in (1, 2) or channel not in {"email", "linkedin", "portal", "research_contact"}:
        raise ValueError("Use stage 1/2 and a supported channel")
    if not all(x.strip() for x in (recipient, recipient_source, angle, body)):
        raise ValueError("Verified recipient, source, specific angle, and draft are required")
    if len(body.split()) > 160:
        raise ValueError("Keep follow-ups under 160 words")
    if db.execute("SELECT 1 FROM followups WHERE body=? AND application_id!=?", (body, job_id)).fetchone():
        raise ValueError("Write an employer-specific follow-up")
    existing = db.execute("SELECT state FROM followups WHERE application_id=? AND stage=?", (job_id, stage)).fetchone()
    if existing and existing[0] in {"sent", "cancelled"}:
        raise ValueError("Do not overwrite a completed follow-up")
    state, due = "waiting_submission", None
    if row["state"] == "submitted":
        state = "draft"
        sent = db.execute("SELECT at FROM submissions WHERE application_id=?", (job_id,)).fetchone()
        if sent is None:  # Older ledgers recorded the timestamp only as an event.
            sent = db.execute("SELECT at FROM events WHERE application_id=? AND kind='transition' AND json_extract(details,'$.to')='submitted' ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
        if sent is None:
            raise ValueError("Submission date is unknown; reconcile the receipt before scheduling")
        due = (datetime.fromisoformat(sent[0]).date() + timedelta(days=7 if stage == 1 else 14)).isoformat()
    db.execute("""INSERT INTO followups(application_id,stage,due,channel,recipient,recipient_source,angle,body,state)
                  VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(application_id,stage) DO UPDATE SET
                  due=excluded.due,channel=excluded.channel,recipient=excluded.recipient,
                  recipient_source=excluded.recipient_source,angle=excluded.angle,body=excluded.body,state=excluded.state""",
               (job_id, stage, due, channel, recipient, recipient_source, angle, body, state))


def followup_result(db, followup_id, state, evidence):
    row = db.execute("SELECT * FROM followups WHERE id=?", (followup_id,)).fetchone()
    if not row or state not in {"sent", "cancelled"} or not evidence.strip():
        raise ValueError("Follow-up, result, and evidence are required")
    if row["state"] != "draft":
        raise ValueError("Only an active submitted application's draft can be completed")
    db.execute("UPDATE followups SET state=?,evidence=? WHERE id=?", (state, evidence, followup_id))
    event(db, row["application_id"], "followup_" + state, {"id": followup_id, "evidence": evidence})


def rate(db, cohort=None):
    where, args = "eligible=1 AND trial=0", ()
    if cohort is not None:
        where += " AND cohort=?"
        args = (cohort,)
    total, submitted = db.execute(f"SELECT COUNT(*),COALESCE(SUM(state='submitted'),0) FROM applications WHERE {where}", args).fetchone()
    return submitted, total, submitted / total if total else None


def status(db, cohort=None):
    submitted, total, fraction = rate(db, cohort)
    rows = db.execute("SELECT * FROM applications" + (" WHERE cohort=?" if cohort else "") + " ORDER BY id", (cohort,) if cohort else ()).fetchall()
    return {"submitted": submitted, "eligible_selected": total, "rate": fraction,
            "above_80_percent": fraction > .8 if fraction is not None else None,
            "trials_ready": sum(bool(r["trial"]) and r["state"] == "ready_for_review" for r in rows),
            "trials_submitted_by_user": sum(bool(r["trial"]) and r["state"] == "submitted" and db.execute("SELECT 1 FROM submissions WHERE application_id=? AND actor='user'", (r["id"],)).fetchone() is not None for r in rows),
            "applications": [dict(r) for r in rows]}
