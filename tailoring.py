"""Deterministic application context and resume routing; no model or web calls."""
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
import ledger

LEGACY_REGIONS = {"dc", "chicago"}
FAMILIES = {"defense", "hardware", "tech", "general"}
DC = {
    "DC": {"washington", "washington dc", "district of columbia"},
    "VA": {"fairfax", "mclean", "arlington", "alexandria", "reston", "herndon",
           "vienna", "chantilly", "falls church", "ashburn", "dulles", "manassas",
           "springfield", "lorton", "sterling", "tysons", "tysons corner"},
    "MD": {"bethesda", "rockville", "gaithersburg", "silver spring", "college park",
           "suitland", "hyattsville", "greenbelt", "chevy chase", "baltimore", "fort meade"},
}
CHICAGO = {"chicago", "palatine", "elgin", "vernon hills", "lincolnshire", "naperville",
           "schaumburg", "buffalo grove", "hoffman estates", "des plaines", "itasca",
           "libertyville", "rolling meadows", "northbrook", "downers grove", "oak brook",
           "lisle", "bolingbrook", "lake zurich", "waukegan", "wheeling",
           "arlington heights", "evanston", "deerfield", "skokie", "rosemont",
           "elk grove village", "wood dale", "aurora"}
STATES = {"illinois": "IL", "virginia": "VA", "maryland": "MD", "district of columbia": "DC"}
METRO_SOURCE = "Saved metro address matches the listed office"


def valid_region(region):
    return isinstance(region, str) and re.fullmatch(r"[a-z][a-z0-9_-]*", region) is not None


def pdf_text(path):
    executable = shutil.which("pdftotext")
    if not executable:
        raise ValueError("pdftotext is required to verify a resume's contact header")
    try:
        result = subprocess.run([executable, "-f", "1", "-l", "1", str(path), "-"],
                                capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Could not inspect the resume header") from exc
    if result.returncode:
        raise ValueError("Could not read the resume PDF")
    return result.stdout


def register_resume(db, *, path, family, region, source, reader=pdf_text):
    if family not in FAMILIES or not valid_region(region) or not source.strip():
        raise ValueError("A resume family, region and source are required")
    address = ledger.answer(db, f"address.{region}")
    if not isinstance(address, dict) or not address.get("city") or not address.get("state"):
        raise ValueError("Save the confirmed contact city and state for this address region first")
    path = Path(path).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.casefold() != ".pdf":
        raise ValueError("Register an existing PDF resume")
    # Education and experience locations are outside the contact block.
    header = reader(path).lstrip().split("\n\n", 1)[0]
    city, state = address["city"].strip(), address["state"].strip()
    states = "|".join(re.escape(value) for value in {state, STATES.get(state.casefold(), state)})
    if not re.search(rf"(?<!\w){re.escape(city)}(?:\s*,\s*|\s+)(?:{states})(?!\w)", header, re.I):
        raise ValueError("Resume contact header does not match the requested address region")
    asset = {"path":str(path), "family":family, "region":region,
             "header_region":region, "sha256":hashlib.sha256(path.read_bytes()).hexdigest()}
    ledger.save_answer(db, f"asset.resume.{family}.{region}", asset, source)
    return asset


def region_for(location):
    city = location["city"].strip().casefold()
    state = STATES.get(location["state"].strip().casefold(), location["state"].strip().upper())
    country = location["country"].strip().upper()
    if country not in {"US", "USA", "UNITED STATES", "UNITED STATES OF AMERICA"}:
        return None
    if state == "IL" and city in CHICAGO:
        return "chicago"
    if city in DC.get(state, set()):
        return "dc"
    return None


def family_for(employer, title):
    text = title.casefold()
    if re.search(r"software|data scien|cyber|forward deployed|machine learning|artificial intelligence", text):
        return "tech"
    if re.search(r"mitre|leidos|asrc|boeing|northrop|bae systems|lockheed|booz allen|faa", employer.casefold()) or re.search(r"aerospace|flight test|avionics|aircraft", text):
        return "defense"
    if re.search(r"mechanical|hardware|manufacturing|product design|electrical", text):
        return "hardware"
    return None


def set_context(db, job_id, owner, *, locations, source, work_mode="unknown",
                selected_location=None, address_region=None, address_source="",
                resume_family=None, family_source="", role_summary="", requirements=None,
                allowed_work_states=None):
    ledger.require_owner(db, job_id, owner)
    row = ledger.job(db, job_id)
    if row["state"] == "submitted":
        raise ValueError("Preserve the submitted application's context")
    if not source.strip() or work_mode not in {"onsite", "hybrid", "remote", "unknown"}:
        raise ValueError("A job source and supported work mode are required")
    if not isinstance(locations, list) or not locations:
        raise ValueError("Record listed locations, including the allowed region for remote roles")
    for loc in locations:
        if not isinstance(loc, dict) or set(loc) != {"city", "state", "country"} or any(type(v) is not str for v in loc.values()) or not loc["country"].strip():
            raise ValueError("Each job location needs city, state and country strings")
    if selected_location is not None and (type(selected_location) is not int or not 0 <= selected_location < len(locations)):
        raise ValueError("Selected location must refer to a listed location")
    if address_region is not None and (not valid_region(address_region) or not address_source.strip()):
        raise ValueError("An explicit address choice requires a saved base and its source")
    if resume_family is not None and (resume_family not in FAMILIES or not family_source.strip()):
        raise ValueError("A resume override requires its family and reason")
    requirements = [] if requirements is None else requirements
    if not isinstance(requirements, list) or any(type(x) is not str or not x.strip() for x in requirements):
        raise ValueError("Requirements must be sourced text, not inferred candidate claims")
    allowed_work_states = [] if allowed_work_states is None else allowed_work_states
    if not isinstance(allowed_work_states, list) or any(type(x) is not str or not re.fullmatch(r"[A-Z]{2}", x) for x in allowed_work_states):
        raise ValueError("Remote work-state restrictions need listed two-letter state codes")
    data = dict(locations=locations, work_mode=work_mode, selected_location=selected_location,
                address_region=address_region, address_source=address_source,
                resume_family=resume_family, family_source=family_source,
                role_summary=role_summary, requirements=requirements, allowed_work_states=allowed_work_states)
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("INSERT OR REPLACE INTO role_contexts VALUES(?,?,?,?)",
                   (job_id, json.dumps(data, sort_keys=True), source, ledger.now()))
        db.execute("DELETE FROM preparations WHERE application_id=?", (job_id,))
        ledger.invalidate_review(db, job_id)
        ledger.event(db, job_id, "role_context_set", {"source": source})
        db.commit()
    except Exception:
        db.rollback()
        raise


def build_plan(db, job_id):
    row = ledger.job(db, job_id)
    saved = db.execute("SELECT * FROM role_contexts WHERE application_id=?", (job_id,)).fetchone()
    if saved is None:
        raise ValueError("Record this job's location and requirements before preparing it")
    context = json.loads(saved["data"])
    selected = context["selected_location"]
    active = [context["locations"][selected]] if selected is not None else context["locations"]
    saved_metro_regions = {name for name in LEGACY_REGIONS if ledger.answer(db, f"address.{name}")}
    mapped = {name if name in saved_metro_regions else None for name in map(region_for, active)}
    requested = context["address_region"]
    if context["work_mode"] == "remote":
        # Employer headquarters are not the applicant's physical remote-work location.
        region = requested or ledger.answer(db, "residence.current_region")
        region_source = context["address_source"] if requested else "Confirmed residence.current_region"
        if not valid_region(region):
            raise ValueError("Remote role needs the applicant's actual current address base")
    else:
        if len(mapped) == 1 and None not in mapped:
            region = mapped.pop()
            if requested and requested != region:
                raise ValueError("Address choice conflicts with the selected job location")
            region_source = METRO_SOURCE
        else:
            if len(active) > 1 and selected is None:
                raise ValueError("Choose a listed office for this multi-region role before preparing it")
            region = requested or ledger.answer(db, "residence.current_region")
            if not region and ledger.answer(db, "address.home"):
                region = "home"
            if not valid_region(region):
                raise ValueError("Record a sourced address choice or a confirmed home address")
            region_source = context["address_source"] if requested else "Confirmed contact address"
    family = context["resume_family"] or family_for(row["employer"], row["title"])
    if not context["resume_family"] and (
        not family or not ledger.answer(db, f"asset.resume.{family}.{region}")
    ) and ledger.answer(db, f"asset.resume.general.{region}"):
        family = "general"
    if family is None:
        raise ValueError("Record a resume family for this role; do not reuse the prior application")
    asset_key = f"asset.resume.{family}.{region}"
    asset = ledger.answer(db, asset_key)
    if not isinstance(asset, dict) or asset.get("region") != region or asset.get("header_region") != region or asset.get("family") != family:
        raise ValueError(f"Register the correct regional resume: {asset_key}")
    path = Path(asset["path"]).expanduser().resolve(strict=True)
    file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    if asset.get("sha256") != file_hash:
        raise ValueError("Resume changed since its header was verified; register and review the new version")
    address = ledger.answer(db, f"address.{region}")
    if not isinstance(address, dict) or any(not address.get(k) for k in ("street", "city", "state", "zip")):
        raise ValueError("The chosen address base is incomplete")
    allowed = context.get("allowed_work_states", [])
    state = STATES.get(address["state"].casefold(), address["state"].upper())
    if context["work_mode"] == "remote" and allowed and state not in allowed:
        raise ValueError("Actual remote-work residence is outside the job's listed work states; do not substitute another address")
    contact = {k: ledger.answer(db, "contact." + k) for k in ("first_name", "last_name", "email", "phone")}
    if any(v is None or v == "" for v in contact.values()):
        raise ValueError("Complete the sourced contact profile")
    # Snapshot relevant facts as well as values: changed evidence requires re-review.
    facts = [dict(r) for r in db.execute("SELECT * FROM answers WHERE confirmed=1 AND (employer=? OR (employer='' AND (question_key LIKE 'education.%' OR question_key LIKE 'work.%' OR question_key LIKE 'availability.%' OR question_key LIKE 'contact.%' OR question_key=? OR question_key=? OR question_key='residence.current_region'))) ORDER BY question_key,employer",
                                        (row["employer"].casefold(), f"address.{region}", asset_key))]
    return {
        "employer": row["employer"], "title": row["title"], "requisition": row["requisition"],
        "job_context": context, "job_source": saved["source"],
        "address_region": region, "address_source": region_source,
        "contact": contact, "address": address,
        "resume_family": family, "resume_fact_key": asset_key,
        "resume_path": str(path), "resume_sha256": file_hash,
        "facts": facts,
        "instructions": [
            "Use this address for the authorized contact-address field; permanent residence and remote-work residence require their literal meaning.",
            "Historical employers' locations and dates stay factual and do not change with the target office.",
            "Tailor emphasis to the sourced role summary and requirements using verified resume facts; never claim an unmet requirement.",
            "A selected resume is not destination-specific upload approval.",
            "Employer conflict, employment and legal questions still use their exact scoped facts.",
        ],
    }


def fingerprint(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def prepare(db, job_id, owner):
    ledger.require_owner(db, job_id, owner)
    if ledger.job(db, job_id)["state"] == "submitted":
        raise ValueError("Do not re-prepare or reapply to a submitted role")
    plan = build_plan(db, job_id)
    digest = fingerprint(plan)
    prior = db.execute("SELECT fingerprint FROM preparations WHERE application_id=?", (job_id,)).fetchone()
    if prior is None or prior[0] != digest:
        ledger.invalidate_review(db, job_id)
    db.execute("INSERT OR REPLACE INTO preparations VALUES(?,?,?,?)",
               (job_id, digest, json.dumps(plan, sort_keys=True), ledger.now()))
    return plan


def check_preparation(db, job_id):
    saved = db.execute("SELECT * FROM preparations WHERE application_id=?", (job_id,)).fetchone()
    if not saved:
        raise ValueError("Job context, profile or resume changed; prepare and review this application again")
    plan = json.loads(saved["plan"])
    current = build_plan(db, job_id)
    if current["address_source"] == METRO_SOURCE:
        # Older versions used a different label for the same automatic address match.
        current["address_source"] = plan["address_source"]
    if saved["fingerprint"] != fingerprint(current):
        raise ValueError("Job context, profile or resume changed; prepare and review this application again")
    uploaded = db.execute("SELECT sha256 FROM documents WHERE application_id=? AND path=?",
                          (job_id, plan["resume_path"])).fetchone()
    if not uploaded or uploaded["sha256"] != plan["resume_sha256"]:
        raise ValueError("Record and verify the resume selected for this job's location and role")
