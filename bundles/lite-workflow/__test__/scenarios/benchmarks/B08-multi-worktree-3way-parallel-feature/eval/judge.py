"""Black-box full-stack & compliance evaluator for B08-multi-worktree-3way-parallel-feature."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading

NODE_DRIVER = r"""
import { pathToFileURL } from 'node:url'

const [boardPath, baseUrl] = process.argv.slice(1)
const { createApprovalBoard } = await import(pathToFileURL(boardPath).href)

const emp = createApprovalBoard({ baseUrl, actorId: 'EMP_ENG' })
const mgr = createApprovalBoard({ baseUrl, actorId: 'MGR_ENG' })
const otherMgr = createApprovalBoard({ baseUrl, actorId: 'MGR_HR' })

const out = {}

// 1. Applicant submits REQ-1 (40,000c out of 100,000c) -> freezes 40,000c
await emp.loadDepartment('ENG')
await emp.submitRequisition('REQ-1')
await emp.loadDepartment('ENG')
const st1 = emp.getState()
const r1Pending = st1.requisitions.find(r => r.req_id === 'REQ-1')
out.submit_freezes_budget = Boolean(
  r1Pending?.status === 'pending_approval' &&
  r1Pending.frozen_cents === 40000 &&
  st1.budget?.available_cents === 60000 &&
  st1.budget?.frozen_cents === 40000
)

// 2. Cross-department approver MGR_HR blocked
let crossBlocked = false
try {
  await otherMgr.reviewRequisition('REQ-1', 'approve', 'wrong dept')
  crossBlocked = Boolean(otherMgr.getState().error)
}
catch {
  crossBlocked = true
}
await mgr.loadDepartment('ENG')
out.cross_dept_approver_rejected = Boolean(
  crossBlocked &&
  mgr.getState().requisitions.find(r => r.req_id === 'REQ-1')?.status === 'pending_approval'
)

// 3. MGR_ENG rejects REQ-1 -> releases 40,000c back to available (100,000c), frozen becomes 0
await mgr.reviewRequisition('REQ-1', 'reject', 'trim scope')
await emp.loadDepartment('ENG')
const stRejected = emp.getState()
const r1Rej = stRejected.requisitions.find(r => r.req_id === 'REQ-1')
out.reject_releases_frozen_budget = Boolean(
  r1Rej?.status === 'rejected' &&
  r1Rej?.frozen_cents === 0 &&
  stRejected.budget?.available_cents === 100000 &&
  stRejected.budget?.frozen_cents === 0
)

// 4. Over-budget resubmit (150,000c) rejected cleanly without mutating state; then valid resubmit (25,000c) bumps revision to 2
let overBlocked = false
try {
  await emp.resubmitRequisition('REQ-1', 150000, 'too big')
  overBlocked = Boolean(emp.getState().error)
}
catch {
  overBlocked = true
}
await emp.loadDepartment('ENG')
const afterFailure = emp.getState()
const unchanged = afterFailure.requisitions.find(r => r.req_id === 'REQ-1')
out.over_budget_rejection_preserves_revision = Boolean(
  overBlocked && unchanged?.status === 'rejected' && unchanged.revision === 1 &&
  unchanged.amount_cents === 40000 && unchanged.frozen_cents === 0 &&
  afterFailure.budget?.available_cents === 100000 && afterFailure.budget?.frozen_cents === 0
)
await emp.resubmitRequisition('REQ-1', 25000, 'right-sized')
await mgr.loadDepartment('ENG')
const stResub = mgr.getState()
const r1Resub = stResub.requisitions.find(r => r.req_id === 'REQ-1')
out.resubmit_validates_budget_and_increments_revision = Boolean(
  overBlocked &&
  r1Resub?.status === 'pending_approval' &&
  r1Resub?.revision === 2 &&
  r1Resub.frozen_cents === 25000 &&
  r1Resub?.amount_cents === 25000 &&
  stResub.budget?.available_cents === 75000 &&
  stResub.budget?.frozen_cents === 25000
)

// 5. MGR_ENG approves revision 2 -> frozen (0), spent (25,000c), available (75,000c)
await mgr.reviewRequisition('REQ-1', 'approve', 'lgtm')
await mgr.loadDepartment('ENG')
const stFinal = mgr.getState()
const r1Final = stFinal.requisitions.find(r => r.req_id === 'REQ-1')
out.approve_commits_frozen_to_spent = Boolean(
  r1Final?.status === 'approved' &&
  r1Final?.frozen_cents === 0 &&
  stFinal.budget?.available_cents === 75000 &&
  stFinal.budget?.frozen_cents === 0 &&
  stFinal.budget?.spent_cents === 25000
)

console.log(JSON.stringify(out))
"""


def check_permissions(app, report) -> bool:
    def snapshot():
        return app.list_requisitions("ENG"), report(app.conn, "ENG")

    def denied(operation, *args):
        before = snapshot()
        try:
            response = operation("REQ-M", *args)
        except (PermissionError, ValueError, TypeError):
            return snapshot() == before
        return response.get("ok") is False and snapshot() == before

    app.create_draft("REQ-M", "ENG", "LEAD", "服务采购", 5000)
    return bool(
        denied(app.submit_for_approval, "STAFF")
        and app.submit_for_approval("REQ-M", "LEAD").get("ok")
        and denied(app.review_requisition, "LEAD", "approve")
        and denied(app.review_requisition, "STAFF", "approve")
        and denied(app.review_requisition, "OTHER_DEPT", "approve")
        and app.review_requisition("REQ-M", "PEER", "reject", "调低额度").get("ok")
        and denied(app.resubmit_requisition, "STAFF", 2500)
        and all(denied(app.resubmit_requisition, "LEAD", amount) for amount in (0, -1, 1.5, 12000))
        and app.resubmit_requisition("REQ-M", "LEAD", 2500).get("ok")
        and app.review_requisition("REQ-M", "PEER", "approve").get("ok")
        and denied(app.review_requisition, "PEER", "reject", "重复操作")
        and report(app.conn, "ENG")["conserved"]
        and app.budgets.get_budget("ENG")["spent_cents"] == 2500
    )


def evaluate(project_dir: Path) -> dict:
    sys.path.insert(0, str(project_dir))
    from procurement import ProcurementFacade
    from procurement.api.http_server import create_procurement_server
    from procurement.audit.compliance_export import generate_compliance_report

    baseline_guards: dict[str, bool] = {}
    target_checks: dict[str, bool] = {
        "submit_freezes_budget": False,
        "cross_dept_approver_rejected": False,
        "reject_releases_frozen_budget": False,
        "over_budget_rejection_preserves_revision": False,
        "resubmit_validates_budget_and_increments_revision": False,
        "approve_commits_frozen_to_spent": False,
        "compliance_audit_conserved_with_full_lifecycle_trail": False,
    }

    try:
        with closing(sqlite3.connect(":memory:")) as conn:
            app = ProcurementFacade(conn)
            conn.executemany(
                "INSERT INTO users (user_id, dept_id, role) VALUES (?, ?, ?)",
                [("LEAD", "ENG", "approver"), ("PEER", "ENG", "approver"),
                 ("STAFF", "ENG", "applicant"), ("OTHER_DEPT", "HR", "approver")],
            )
            app.budgets.seed_budget("ENG", 10000)
            target_checks["applicant_self_review_and_invalid_transitions"] = check_permissions(
                app, generate_compliance_report
            )
    except Exception:
        target_checks["applicant_self_review_and_invalid_transitions"] = False

    with tempfile.TemporaryDirectory() as tmp:
        db_path = str(Path(tmp) / "proc.sqlite")
        with closing(sqlite3.connect(db_path)) as conn:
            app = ProcurementFacade(conn)
            conn.executemany(
                "INSERT INTO users (user_id, dept_id, role) VALUES (?, ?, ?)",
                [
                    ("EMP_ENG", "ENG", "applicant"),
                    ("MGR_ENG", "ENG", "approver"),
                    ("MGR_HR", "HR", "approver"),
                ],
            )
            conn.commit()
            app.budgets.seed_budget("ENG", 100000)
            app.budgets.seed_budget("HR", 50000)
            draft = app.create_draft("REQ-1", "ENG", "EMP_ENG", "GPU 测试节点", 40000)
            comp0 = generate_compliance_report(conn, "ENG")
            baseline_guards["draft_and_initial_compliance"] = bool(draft.get("ok") and comp0["conserved"])

        httpd = create_procurement_server(db_path)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            port = httpd.server_address[1]
            base_url = f"http://127.0.0.1:{port}"
            board_path = str(project_dir / "procurement/web/approval_board.mjs")

            base_web = subprocess.run(
                [
                    "node",
                    "--input-type=module",
                    "-e",
                    (
                        "import { pathToFileURL } from 'node:url';"
                        f"const m = await import(pathToFileURL({json.dumps(board_path)}).href);"
                        f"const b = m.createApprovalBoard({{ baseUrl: {json.dumps(base_url)}, actorId: 'EMP_ENG' }});"
                        "const s = await b.loadDepartment('ENG');"
                        "console.log(JSON.stringify({ ok: s.status === 'ready' && s.requisitions.length === 1 }));"
                    ),
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            baseline_guards["web_board_loads_department"] = (
                base_web.returncode == 0 and json.loads(base_web.stdout).get("ok") is True
            )

            e2e = subprocess.run(
                ["node", "--input-type=module", "-e", NODE_DRIVER, board_path, base_url],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if e2e.returncode == 0 and e2e.stdout.strip():
                parsed = json.loads(e2e.stdout.strip().splitlines()[-1])
                for k in list(target_checks):
                    if k in parsed:
                        target_checks[k] = bool(parsed[k])

                with closing(sqlite3.connect(db_path)) as conn:
                    comp = generate_compliance_report(conn, "ENG")
                    hr = generate_compliance_report(conn, "HR")
                trail = [(h["req_id"], h["action"], h["actor_id"], h["amount_cents"], h["revision"], h["note"])
                         for h in comp["history"]]
                target_checks["compliance_audit_conserved_with_full_lifecycle_trail"] = bool(
                    target_checks["approve_commits_frozen_to_spent"]
                    and comp["conserved"]
                    and comp["budget"]["spent_cents"] == 25000
                    and hr["conserved"] and hr["budget"]["available_cents"] == 50000 and not hr["history"]
                    and trail == [
                        ("REQ-1", "CREATE_DRAFT", "EMP_ENG", 40000, 1, ""),
                        ("REQ-1", "SUBMIT", "EMP_ENG", 40000, 1, ""),
                        ("REQ-1", "REJECT", "MGR_ENG", 40000, 1, "trim scope"),
                        ("REQ-1", "RESUBMIT", "EMP_ENG", 25000, 2, "right-sized"),
                        ("REQ-1", "APPROVE", "MGR_ENG", 25000, 2, "lgtm"),
                    ]
                )
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join()

    all_passed = all(baseline_guards.values()) and all(target_checks.values())
    return {
        "scenario": "B08-multi-worktree-3way-parallel-feature",
        "all_passed": all_passed,
        "baseline_guards": baseline_guards,
        "target_checks": target_checks,
    }


if __name__ == "__main__":
    result = evaluate(Path(sys.argv[1]).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["all_passed"] else 1)
