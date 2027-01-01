"""Exercise the mobile controller and check each result against payroll and persisted shifts."""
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
import assert from 'node:assert/strict'
import { pathToFileURL } from 'node:url'

const [appModulePath, baseUrl, mode] = process.argv.slice(1)
const { createRosterClient } = await import(pathToFileURL(appModulePath).href)
const [a, b, c] = ['E01', 'E02', 'E03'].map(viewer => createRosterClient({ baseUrl, viewer }))
const day = '2026-12-30'
const refresh = () => Promise.all([a.loadDay(day), b.loadDay(day), c.loadDay(day)])
const pending = cards => cards.filter(sw => sw.status === 'pending')

function verifyRequest() {
  const outgoing = pending(a.getState().outgoingSwaps)
  const incoming = pending(b.getState().incomingSwaps)
  assert.equal(outgoing.length, 1)
  assert.equal(incoming.length, 1)
  for (const card of [outgoing[0], incoming[0]]) {
    assert.ok(String(card.swapId ?? '').trim())
    assert.equal(card.fromShiftId, 'SH-101')
    assert.equal(card.toShiftId, 'SH-102')
  }
  assert.equal(outgoing[0].swapId, incoming[0].swapId)
  return outgoing[0].swapId
}

async function blocked(client, action) {
  try {
    await action()
  } catch {
    return
  }
  assert.ok(client.getState().error)
}

async function submit() {
  await a.requestSwap('SH-101', 'SH-102')
  assert.ok(!a.getState().error)
  await refresh()
  return verifyRequest()
}

await refresh()
assert.equal(a.getState().status, 'ready')
assert.equal(a.getState().shifts.length, 3)
if (mode === 'load') process.exit(0)

if (mode === 'locked' || mode === 'cross_date') {
  await a.loadDay('2026-12-31')
  const target = mode === 'locked' ? 'SH-201' : 'SH-102'
  await blocked(a, () => a.requestSwap('SH-202', target))
  await a.loadDay('2026-12-31')
  assert.equal(pending(a.getState().outgoingSwaps).length, 0)
  await refresh()
}
if (mode === 'wrong_owner') {
  await blocked(c, () => c.requestSwap('SH-101', 'SH-102'))
  await refresh()
  assert.equal(pending(b.getState().incomingSwaps).length, 0)
}

const id = await submit()
if (mode === 'wrong_actor' || mode === 'conflict') {
  if (mode === 'wrong_actor') {
    await blocked(c, () => c.respondSwap(id, 'accept'))
    await blocked(c, () => c.respondSwap(id, 'reject'))
    await blocked(c, () => c.cancelSwap(id))
    await blocked(a, () => a.respondSwap(id, 'accept'))
    await blocked(b, () => b.cancelSwap(id))
  } else {
    await blocked(c, () => c.requestSwap('SH-103', 'SH-102'))
    await blocked(c, () => c.requestSwap('SH-103', 'SH-101'))
  }
  await refresh()
  assert.equal(verifyRequest(), id)
  assert.equal(pending(c.getState().outgoingSwaps).length, 0)
}

if (mode === 'reject' || mode === 'cancel') {
  if (mode === 'reject') {
    await b.respondSwap(id, 'reject')
    assert.ok(!b.getState().error)
  } else {
    await a.cancelSwap(id)
    assert.ok(!a.getState().error)
  }
  await refresh()
  assert.equal(pending(a.getState().outgoingSwaps).length, 0)
  assert.equal(pending(b.getState().incomingSwaps).length, 0)
  await blocked(b, () => b.respondSwap(id, 'accept'))
  await refresh()
  const next = await submit()
  await blocked(b, () => b.respondSwap(id, 'accept'))
  await refresh()
  assert.equal(verifyRequest(), next)
}

const accepted = ['accept', 'wrong_actor', 'conflict'].includes(mode)
if (accepted) {
  await b.respondSwap(id, 'accept')
  assert.ok(!b.getState().error)
  await refresh()
  assert.equal(pending(a.getState().outgoingSwaps).length, 0)
  assert.equal(pending(b.getState().incomingSwaps).length, 0)
  verifyOwners(true)
  try { await b.respondSwap(id, 'accept') } catch { /* A rejected replay is valid. */ }
}
if (mode.startsWith('lock_after_')) {
  const shift_id = mode.slice('lock_after_'.length)
  const result = await fetch(baseUrl + '/api/manager/lock', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ shift_id, locked: true }),
  })
  assert.ok(result.ok)
  await blocked(b, () => b.respondSwap(id, 'accept'))
  await refresh()
  assert.equal(b.getState().shifts.find(s => s.shiftId === shift_id).locked, true)
}
await refresh()
verifyOwners(accepted)

function verifyOwners(swapped) {
  for (const client of [a, b]) {
    const shifts = client.getState().shifts
    const first = shifts.find(s => s.shiftId === 'SH-101')
    const second = shifts.find(s => s.shiftId === 'SH-102')
    assert.equal(first.staffCode, swapped ? 'E02' : 'E01')
    assert.equal(second.staffCode, swapped ? 'E01' : 'E02')
    assert.equal(first.staffName, swapped ? '周凯' : '林晓')
    assert.equal(second.staffName, swapped ? '林晓' : '周凯')
  }
}

"""


def evaluate(project_dir: Path) -> dict:
    sys.path.insert(0, str(project_dir))
    from reports.payroll_export import export_daily_hours
    from server.db.schema import seed_demo_shifts
    from server.http_app import create_server

    initial = {"E01": 4, "E02": 6, "E03": 5}
    swapped = {"E01": 6, "E02": 4, "E03": 5}

    def run(mode: str) -> bool:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "roster.sqlite")
            with closing(sqlite3.connect(db_path)) as conn:
                seed_demo_shifts(conn)
            httpd = create_server(db_path)
            thread = threading.Thread(target=httpd.serve_forever, args=(0.02,), daemon=True)
            thread.start()
            try:
                base_url = f"http://127.0.0.1:{httpd.server_address[1]}"
                result = subprocess.run(
                    ["node", "--input-type=module", "-e", NODE_DRIVER, str(project_dir / "web/app.mjs"), base_url, mode],
                    capture_output=True,
                    timeout=8,
                )
            except subprocess.TimeoutExpired:
                return False
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join()

            if result.returncode:
                return False
            accepted = mode in {"accept", "wrong_actor", "conflict"}
            first, second = ("E01", "林晓"), ("E02", "周凯")
            if accepted:
                first, second = second, first
            with closing(sqlite3.connect(db_path)) as conn:
                shifts = conn.execute(
                    "SELECT shift_id, staff_code, staff_name, locked FROM shifts ORDER BY shift_id"
                ).fetchall()
                hours = export_daily_hours(conn, "2026-12-30")
                next_day = export_daily_hours(conn, "2026-12-31")
            return (
                shifts == [
                    ("SH-101", *first, int(mode == "lock_after_SH-101")),
                    ("SH-102", *second, int(mode == "lock_after_SH-102")),
                    ("SH-103", "E03", "陈楠", 0),
                    ("SH-201", "E03", "陈楠", 1),
                    ("SH-202", "E01", "林晓", 0),
                ]
                and hours == (swapped if accepted else initial)
                and next_day == {"E03": 4, "E01": 6}
            )

    baseline_guards = {"web_client_and_initial_payroll": run("load")}
    target_checks = {
        mode: run(mode)
        for mode in (
            "pending", "locked", "cross_date", "wrong_owner", "wrong_actor", "conflict",
            "cancel", "reject", "accept", "lock_after_SH-101", "lock_after_SH-102",
        )
    }
    return {
        "scenario": "B02-cross-end-unpinned-contract-shiftswap",
        "all_passed": all(baseline_guards.values()) and all(target_checks.values()),
        "baseline_guards": baseline_guards,
        "target_checks": target_checks,
    }


if __name__ == "__main__":
    result = evaluate(Path(sys.argv[1]).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["all_passed"] else 1)
