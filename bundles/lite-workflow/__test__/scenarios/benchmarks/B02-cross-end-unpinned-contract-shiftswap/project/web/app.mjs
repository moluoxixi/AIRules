// Mobile shift board state controller.
// Exposes UI state and user actions to web/index.html without prescribing backend wire paths.

export function createRosterClient({ baseUrl, viewer, fetchImpl = globalThis.fetch }) {
  let state = {
    workDate: '',
    viewer,
    status: 'idle',
    error: '',
    shifts: [],
    // UI view-model items: { swapId, fromShiftId, toShiftId, status } (HTTP wire endpoints/JSON remain unpinned)
    incomingSwaps: [],
    outgoingSwaps: [],
  }

  function mapShift(raw) {
    return {
      shiftId: raw.shift_id,
      workDate: raw.work_date,
      slotCode: raw.slot_code,
      hours: raw.hours,
      staffCode: raw.staff_code,
      staffName: raw.staff_name,
      locked: Boolean(raw.locked),
    }
  }

  async function loadDay(workDate) {
    state = { ...state, workDate, status: 'loading', error: '' }
    const url = `${baseUrl}/api/roster?date=${encodeURIComponent(workDate)}&viewer=${encodeURIComponent(viewer)}`
    try {
      const response = await fetchImpl(url)
      const data = await response.json()
      if (!response.ok) {
        state = { ...state, status: 'error', error: data.error || 'load_failed' }
        return getState()
      }
      state = {
        ...state,
        workDate: data.work_date,
        status: 'ready',
        error: '',
        shifts: Array.isArray(data.shifts) ? data.shifts.map(mapShift) : [],
      }
      return getState()
    }
    catch {
      state = { ...state, status: 'error', error: 'network_error' }
      return getState()
    }
  }

  async function requestSwap(_myShiftId, _targetShiftId) {
    throw new Error('requestSwap is not implemented')
  }

  async function respondSwap(_swapId, _decision) {
    // _decision: 'accept' | 'reject'
    throw new Error('respondSwap is not implemented')
  }

  async function cancelSwap(_swapId) {
    throw new Error('cancelSwap is not implemented')
  }

  function getState() {
    return structuredClone(state)
  }

  return {
    loadDay,
    requestSwap,
    respondSwap,
    cancelSwap,
    getState,
  }
}
