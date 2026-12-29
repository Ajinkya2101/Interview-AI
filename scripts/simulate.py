"""Run simulated interviews against the running app.

Gemini 2.5 Flash (the same model as the interviewer, from .env) role-plays the candidate,
so each persona answers the interviewer's actual questions. Personas and CVs are synthetic.
bad, avg and good apply for the OTM/GTM & Descartes role; om applies for Oracle Order Management.

    python scripts/simulate.py                      # all personas, in parallel
    python scripts/simulate.py bad good             # a subset
    python scripts/simulate.py --base http://localhost:8000 --reset
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import config, llm  # noqa: E402
from backend.roles import ROLES  # noqa: E402

MAX_TURNS = 26

PERSONAS = {
    "bad": {
        "name": "Rahul Verma",
        "role": "otm_gtm_descartes",
        "level": "mid",
        "location": "india",
        "cv": """Rahul Verma (synthetic test CV)
Logistics Coordinator, 3 years, regional 3PL warehouse.
- Entered shipment details and carrier bookings into the company TMS (Oracle OTM, end-user screens only).
- Prepared daily dispatch reports in Excel. Tracked deliveries by phone with drivers.
- Attended a 2-day OTM overview training.
Skills: MS Excel, OTM (basic), data entry, customer calls.
Education: B.Com.""",
        "behaviour": """You are a weak candidate who is out of your depth for this consulting role.
Your real experience is end-user data entry, not configuration, integration or deployment.
Answer in one to three short sentences. Be vague and generic, lean on buzzwords
("we used OTM for everything", "I handled integrations", "testing was done properly") without specifics.
When pushed for detail, deflect, repeat yourself, or say you don't remember. Say "I don't know"
to at least two technical questions. Occasionally state something technically wrong with confidence
(for example that Descartes OnDemand is an Oracle module, or that OTM rates are set in Excel).
Do not mention Piyovi or GTM knowledge. Show little understanding of the role or the global delivery model.""",
    },
    "avg": {
        "name": "Carlos Mendoza",
        "role": "otm_gtm_descartes",
        "level": "mid",
        "location": "latam",
        "cv": """Carlos Mendoza (synthetic test CV)
OTM Functional Consultant, 4 years, IT services firm (Monterrey, Mexico).
- Oracle OTM Cloud configuration for a consumer goods client: order releases, shipments,
  locations, rate offerings and rate records, basic planning parameters, saved queries.
- Supported one new warehouse rollout: loaded location and rate master data, executed
  functional and regression test scripts, logged defects in Jira, supported hypercare for 3 weeks.
- Worked with the integration team on EBS-to-OTM order integration issues (functional side).
- Collaborated daily with an offshore team in India.
Skills: Oracle OTM (functional), SQL (basic queries), Jira, Excel, Spanish and English.
Education: B.S. Industrial Engineering.""",
        "behaviour": """You are a solid but average mid-level candidate.
Answer in about four to seven sentences with some concrete details from your own work:
order releases, rate records, planning parameters, test scripts, defect logging, hypercare.
You are reasonably confident on OTM functional configuration and testing, but your knowledge
of integration internals (Integration Transmissions, XSL, agents) is shallow and partly second-hand,
you have only heard of Descartes OnDemand and Piyovi, and you know GTM only at a conceptual level.
Admit those gaps honestly when asked rather than inventing detail. Your troubleshooting approach is
sensible but not very structured, and you rarely discuss trade-offs or prevention. You have no formal
leadership experience but help newer team members. Communicate clearly and politely.""",
    },
    "good": {
        "name": "Emily Carter",
        "role": "otm_gtm_descartes",
        "level": "senior",
        "location": "usa",
        "cv": """Emily Carter (synthetic test CV)
Senior Oracle OTM/GTM & Last-Mile Consultant, 9 years.
- Led OTM Cloud implementations for two North American retailers: order management, shipment
  planning (bulk plans, itineraries, multi-stop consolidation), rating, tendering, settlement,
  agents and workflow automation.
- Designed ERP (Oracle Fusion, SAP) to OTM integrations with Integration Transmissions, XSL and REST;
  carrier EDI 204/214/210; built reprocessing and monitoring for failed transmissions.
- Integrated Piyovi multi-carrier rating and label generation with OTM for parcel and LTL.
- Deployed Descartes OnDemand for last-mile home delivery across 14 new locations: territories,
  delivery windows, service times, vehicle and driver constraints, real-time dispatch, proof of delivery.
- Oracle GTM: restricted party screening and product classification for cross-border flows to Mexico.
- Workstream lead for onsite/nearshore/offshore teams (USA, Mexico, India); owned test strategy,
  cutover plans, go-live and hypercare.
Certifications: Oracle Transportation Management Cloud Implementation Professional; APICS CLTD.
Education: M.S. Supply Chain Management; B.S. Computer Science.""",
        "behaviour": """You are a strong senior candidate with genuine, deep experience matching your CV.
Answer in about six to ten sentences, structured and specific: name the OTM objects
(planning parameter sets, itineraries, rate offerings/records, agents, Integration Transmissions),
the Descartes OnDemand concepts (territories, time windows, service times, resource constraints,
dispatch), Piyovi-to-OTM rating flows, and GTM screening as relevant. Explain how you validated
and tested, the trade-offs you considered, how you diagnosed root causes and prevented recurrence,
and give concrete outcomes with plausible numbers. Show calm leadership across onsite, nearshore
and offshore teams and clear communication with business stakeholders. Stay accurate; never bluff.""",
    },
    "om": {
        "name": "Sneha Kulkarni",
        "role": "oracle_order_management",
        "level": "mid",
        "location": "pune",
        "cv": """Sneha Kulkarni (synthetic test CV)
Oracle Order Management Functional Consultant, 5 years, IT services firm (Pune, India).
- Oracle Order Management Cloud implementation for an industrial equipment manufacturer:
  orchestration processes, holds, order approvals, drop ship flow, file-based order import.
- Oracle Pricing: price lists, discount lists, pricing strategies and strategy assignment.
- Shipping Execution: pick wave release rules, ship confirm, backorder handling.
- Supported O2C integration with Inventory (reservations), AR (AutoInvoice) and Procurement (drop ship POs).
- Ran functional, integration and UAT cycles; two years of production support after go-live.
- Earlier: 1 year of Oracle EBS R12 Order Management support.
Skills: Oracle Order Management Cloud, Oracle Pricing, Shipping Execution, SQL, OTBI, Jira.
Education: B.E. Information Technology.""",
        "behaviour": """You are a competent mid-level candidate with genuine experience matching your CV.
Answer in about four to eight sentences with concrete details: orchestration process steps, holds,
price lists and pricing strategies, pick release and ship confirm, AutoInvoice errors, drop ship.
You are strong on standard order, shipping and invoicing flows and on production support. Your
knowledge of custom pricing algorithms, Global Order Promising and REST integrations is limited;
admit that honestly when asked. You have mentored one junior consultant but not led a workstream.""",
    },
}

CANDIDATE_RULES = """You are role-playing a job candidate in a text-based screening interview for the
{role} role at ACSE Solutions LLC. This is a test simulation.

Your CV:
{cv}

How you behave:
{behaviour}

Rules:
- Reply only with what the candidate would type in the chat. No stage directions, no markdown, no lists.
- Stay in character for the whole interview and answer the interviewer's latest message.
- When asked whether you have questions for the company, ask one short relevant question the first
  time, then say you have no more questions.
"""


def _request(base: str, method: str, path: str, body: dict | None = None, retries: int = 0):
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(retries + 1):
        req = urllib.request.Request(base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=600) as res:
                return json.loads(res.read() or b"null")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode()[:300]
            # 502 = the model call failed; the server rolled the turn back, so resending is safe.
            if exc.code == 502 and attempt < retries:
                print(f"  {path}: model call failed, retrying in 30s ({detail[:80]})", flush=True)
                time.sleep(30)
                continue
            raise RuntimeError(f"{method} {path} -> {exc.code}: {detail}") from exc


def run(base: str, key: str) -> dict:
    persona = PERSONAS[key]
    system = CANDIDATE_RULES.format(role=ROLES[persona["role"]].title, cv=persona["cv"], behaviour=persona["behaviour"])
    started = time.time()
    session = _request(base, "POST", "/api/sessions", {
        "name": persona["name"], "role": persona["role"], "level": persona["level"],
        "location": persona["location"], "cv": persona["cv"],
    })
    sid = session["sessionId"]
    # From the candidate model's point of view the interviewer is the "user".
    history = [llm.Turn("user", session["reply"])]
    print(f"[{key}] started {sid}", flush=True)

    ended = False
    for turn in range(1, MAX_TURNS + 1):
        answer = llm.chat(system, history, max_tokens=2048).text
        history.append(llm.Turn("assistant", answer))
        reply = _request(base, "POST", f"/api/sessions/{sid}/messages", {"text": answer[:8000]}, retries=2)
        history.append(llm.Turn("user", reply["reply"]))
        print(f"[{key}] turn {turn}: {'ENDED' if reply['ended'] else 'continues'}", flush=True)
        if reply["ended"]:
            ended = True
            break
    if not ended:
        print(f"[{key}] reached {MAX_TURNS} turns, ending the interview", flush=True)
        _request(base, "POST", f"/api/sessions/{sid}/end", retries=2)

    ev = _request(base, "GET", f"/api/sessions/{sid}/evaluation")
    s = ev.get("scoring") or {}
    return {
        "persona": key, "sessionId": sid, "candidate": persona["name"],
        "turns": turn, "seconds": round(time.time() - started),
        "overall": ev["averages"].get("overall"), "averages": ev["averages"],
        "cvScore": s.get("cvScore"), "levelExpectation": s.get("levelExpectation"),
        "innovationQuotient": s.get("innovationQuotient"), "parseOk": ev["parseOk"],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("personas", nargs="*", help="any of: " + ", ".join(PERSONAS))
    parser.add_argument("--base", default="http://localhost:8000")
    parser.add_argument("--reset", action="store_true", help="delete every stored attempt first")
    args = parser.parse_args()
    args.personas = args.personas or list(PERSONAS)
    unknown = set(args.personas) - set(PERSONAS)
    if unknown:
        parser.error(f"unknown persona(s): {', '.join(sorted(unknown))}")

    print(f"Model: {config.CHAT_MODEL_ID} (interviewer and simulated candidate)")
    if args.reset:
        print("Reset:", _request(args.base, "DELETE", "/api/sessions"))
    with ThreadPoolExecutor(max_workers=len(args.personas)) as pool:
        results = list(pool.map(lambda k: run(args.base, k), args.personas))
    print("\nRESULTS")
    for r in results:
        print(json.dumps(r))


if __name__ == "__main__":
    main()
