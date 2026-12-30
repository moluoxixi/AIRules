// Procurement approval & resubmit board state controller.

export function createApprovalBoard({ baseUrl, actorId, fetchImpl = globalThis.fetch }) {
  let state = {
    deptId: '',
    actorId,
    status: 'idle',
    error: '',
    budget: null,
    requisitions: [],
  }

  async function loadDepartment(deptId) {
    state = { ...state, deptId, status: 'loading', error: '' }
    const res = await fetchImpl(`${baseUrl}/api/department?dept=${encodeURIComponent(deptId)}`)
    const data = await res.json()
    if (!res.ok || !data.ok) {
      state = { ...state, status: 'error', error: data.error || 'load_failed' }
      return getState()
    }
    state = {
      ...state,
      status: 'ready',
      error: '',
      budget: data.budget,
      requisitions: data.requisitions,
    }
    return getState()
  }

  async function submitRequisition(_reqId) {
    throw new Error('submitRequisition is not implemented')
  }

  async function reviewRequisition(_reqId, _decision, _note = '') {
    // _decision: 'approve' | 'reject'
    throw new Error('reviewRequisition is not implemented')
  }

  async function resubmitRequisition(_reqId, _newAmountCents, _note = '') {
    throw new Error('resubmitRequisition is not implemented')
  }

  function getState() {
    return structuredClone(state)
  }

  return {
    loadDepartment,
    submitRequisition,
    reviewRequisition,
    resubmitRequisition,
    getState,
  }
}
