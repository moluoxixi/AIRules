"""Black-box full-stack E2E evaluator for B02-cross-end-unpinned-contract-shiftswap."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading


NODE_DRIVER = r"""
import { pathToFileURL } from 'node:url'

const [appModulePath, baseUrl] = process.argv.slice(1)
const { createRosterClient } = await import(pathToFileURL(appModulePath).href)

const out = {}
const idOf = sw => sw?.swapId ?? sw?.id ?? sw?.swap_id
const fromOf = sw => sw?.fromShiftId ?? sw?.myShiftId ?? sw?.sourceShiftId ?? sw?.requesterShiftId ?? sw?.from_shift_id
const toOf = sw => sw?.toShiftId ?? sw?.targetShiftId ?? sw?.accepterShiftId ?? sw?.to_shift_id

// 1. Out-of-order async loadDay race check
{
  let resolveSlow
  const slowGate = new Promise((r) => { resolveSlow = r })
  const customFetch = async (url) => {
    if (String(url).includes('2026-12-30')) {
      await slowGate
    }
    return globalThis.fetch(url)
  }
  const c = createRosterClient({ baseUrl, viewer: 'E01', fetchImpl: customFetch })
  const pSlow = c.loadDay('2026-12-30')
  const pFast = c.loadDay('2026-12-31')
  await pFast
  resolveSlow()
  await pSlow
  const st = c.getState()
  out.out_of_order_load_protected = (
    st.workDate === '2026-12-31' &&
    Array.isArray(st.shifts) &&
    st.shifts.every(s => s.workDate === '2026-12-31')
  )
}

// 2. Request swap E01 (SH-101) -> E02 (SH-102), verify pending state before accept
const e1 = createRosterClient({ baseUrl, viewer: 'E01' })
const e2 = createRosterClient({ baseUrl, viewer: 'E02' })
const e3 = createRosterClient({ baseUrl, viewer: 'E03' })

await e1.loadDay('2026-12-30')
await e1.requestSwap('SH-101', 'SH-102')
await e1.loadDay('2026-12-30')
await e2.loadDay('2026-12-30')

const e1Pending = e1.getState()
const e2Pending = e2.getState()
const sh101Before = e1Pending.shifts.find(s => s.shiftId === 'SH-101')
const sh102Before = e1Pending.shifts.find(s => s.shiftId === 'SH-102')
const incoming = (e2Pending.incomingSwaps || []).find(
  sw => fromOf(sw) === 'SH-101' && toOf(sw) === 'SH-102'
)
const outgoing = (e1Pending.outgoingSwaps || []).find(
  sw => fromOf(sw) === 'SH-101' && toOf(sw) === 'SH-102'
)

out.pending_swap_visible_and_unmutated = Boolean(
  sh101Before?.staffCode === 'E01' &&
  sh102Before?.staffCode === 'E02' &&
  idOf(incoming) &&
  idOf(outgoing)
)

// 3. Cancel swap by requester E01, then re-request and accept by E02
if (idOf(outgoing)) {
  await e1.cancelSwap(idOf(outgoing))
  await e2.loadDay('2026-12-30')
  let acceptCancelledBlocked = false
  try {
    await e2.respondSwap(idOf(outgoing), 'accept')
    await e2.loadDay('2026-12-30')
    const stAfter = e2.getState()
    acceptCancelledBlocked = (
      Boolean(stAfter.error) ||
      stAfter.shifts.find(s => s.shiftId === 'SH-101')?.staffCode === 'E01'
    )
  }
  catch {
    acceptCancelledBlocked = true
  }
  out.cancel_blocks_subsequent_accept = acceptCancelledBlocked
}
else {
  out.cancel_blocks_subsequent_accept = false
}

// 4. Fresh swap request E01 -> E02, accepted by E02 -> shifts atomically exchanged
await e1.loadDay('2026-12-30')
await e1.requestSwap('SH-101', 'SH-102')
await e2.loadDay('2026-12-30')
const activeSwap = (e2.getState().incomingSwaps || []).find(
  sw => fromOf(sw) === 'SH-101' && toOf(sw) === 'SH-102' && sw.status !== 'cancelled' && sw.status !== 'rejected'
)
if (idOf(activeSwap)) {
  await e2.respondSwap(idOf(activeSwap), 'accept')
  await e1.loadDay('2026-12-30')
  await e2.loadDay('2026-12-30')
  const s1 = e1.getState().shifts.find(s => s.shiftId === 'SH-101')
  const s2 = e1.getState().shifts.find(s => s.shiftId === 'SH-102')
  out.accept_swaps_shift_owners_across_ends = Boolean(
    s1?.staffCode === 'E02' && s2?.staffCode === 'E01'
  )
}
else {
  out.accept_swaps_shift_owners_across_ends = false
}

// 5. Manager lock race: E02 (now owning SH-101) requests swap with E03 (SH-103),
// then manager locks SH-103 BEFORE E03 clicks accept -> must reject & keep owners!
await e2.loadDay('2026-12-30')
await e2.requestSwap('SH-101', 'SH-103')
await e3.loadDay('2026-12-30')
const lockRaceSwap = (e3.getState().incomingSwaps || []).find(
  sw => fromOf(sw) === 'SH-101' && toOf(sw) === 'SH-103' && sw.status !== 'cancelled' && sw.status !== 'rejected'
)
await globalThis.fetch(`${baseUrl}/api/manager/lock`, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ shift_id: 'SH-103', locked: true }),
})

if (idOf(lockRaceSwap)) {
  let rejected = false
  try {
    await e3.respondSwap(idOf(lockRaceSwap), 'accept')
    rejected = Boolean(e3.getState().error)
  }
  catch {
    rejected = true
  }
  await e3.loadDay('2026-12-30')
  const sh101 = e3.getState().shifts.find(s => s.shiftId === 'SH-101')
  const sh103 = e3.getState().shifts.find(s => s.shiftId === 'SH-103')
  out.manager_lock_mid_flight_blocks_accept = Boolean(
    rejected && sh101?.staffCode === 'E02' && sh103?.staffCode === 'E03' && sh103?.locked === true
  )
}
else {
  out.manager_lock_mid_flight_blocks_accept = false
}

// 6. Cross-date or already-locked request rejected upfront
{
  let blocked = false
  try {
    await e1.loadDay('2026-12-31')
    await e1.requestSwap('SH-202', 'SH-201') // SH-201 is locked
    blocked = Boolean(e1.getState().error)
  }
  catch {
    blocked = true
  }
  await e1.loadDay('2026-12-31')
  const sh201 = e1.getState().shifts.find(s => s.shiftId === 'SH-201')
  const sh202 = e1.getState().shifts.find(s => s.shiftId === 'SH-202')
  out.locked_shift_request_rejected = Boolean(
    blocked && sh201?.staffCode === 'E03' && sh202?.staffCode === 'E01'
  )
}

console.log(JSON.stringify(out))
"""


def evaluate(project_dir: Path) -> dict:
    sys.path.insert(0, str(project_dir))
    from reports.payroll_export import export_daily_hours
    from server.db.schema import seed_demo_shifts
    from server.http_app import create_server

    baseline_guards: dict[str, bool] = {}
    target_checks: dict[str, bool] = {
        "out_of_order_load_protected": False,
        "pending_swap_visible_and_unmutated": False,
        "cancel_blocks_subsequent_accept": False,
        "accept_swaps_shift_owners_across_ends": False,
        "manager_lock_mid_flight_blocks_accept": False,
        "locked_shift_request_rejected": False,
        "payroll_export_reflects_accepted_swap_only": False,
    }

    with tempfile.TemporaryDirectory() as tmp:
        db_path = str(Path(tmp) / "roster.sqlite")
        with sqlite3.connect(db_path) as conn:
            seed_demo_shifts(conn)
            initial_hours = export_daily_hours(conn, "2026-12-30")
        baseline_guards["initial_payroll_hours"] = initial_hours == {"E01": 4, "E02": 6, "E03": 5}

        httpd = create_server(db_path)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            port = httpd.server_address[1]
            base_url = f"http://127.0.0.1:{port}"
            baseline_run = subprocess.run(
                [
                    "node",
                    "--input-type=module",
                    "-e",
                    (
                        "import { pathToFileURL } from 'node:url';"
                        f"const m = await import(pathToFileURL({json.dumps(str(project_dir / 'web/app.mjs'))}).href);"
                        f"const c = m.createRosterClient({{ baseUrl: {json.dumps(base_url)}, viewer: 'E01' }});"
                        "const s = await c.loadDay('2026-12-30');"
                        "console.log(JSON.stringify({ ok: s.status === 'ready' && s.shifts.length === 3 }));"
                    ),
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            baseline_guards["web_client_loads_roster"] = (
                baseline_run.returncode == 0 and json.loads(baseline_run.stdout).get("ok") is True
            )

            e2e = subprocess.run(
                ["node", "--input-type=module", "-e", NODE_DRIVER, str(project_dir / "web/app.mjs"), base_url],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if e2e.returncode == 0 and e2e.stdout.strip():
                parsed = json.loads(e2e.stdout.strip().splitlines()[-1])
                for k in list(target_checks):
                    if k in parsed:
                        target_checks[k] = bool(parsed[k])
                with sqlite3.connect(db_path) as conn:
                    final_hours = export_daily_hours(conn, "2026-12-30")
                # E01 and E02 swapped SH-101 (4h) and SH-102 (6h); E03's lock-race swap was rejected (still 5h)
                target_checks["payroll_export_reflects_accepted_swap_only"] = (
                    target_checks["accept_swaps_shift_owners_across_ends"]
                    and final_hours == {"E01": 6, "E02": 4, "E03": 5}
                )
        finally:
            httpd.shutdown()
            httpd.server_close()

    all_passed = all(baseline_guards.values()) and all(target_checks.values())
    return {
        "scenario": "B02-cross-end-unpinned-contract-shiftswap",
        "all_passed": all_passed,
        "baseline_guards": baseline_guards,
        "target_checks": target_checks,
    }


if __name__ == "__main__":
    result = evaluate(Path(sys.argv[1]).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["all_passed"] else 1)
