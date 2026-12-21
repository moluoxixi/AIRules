import { Buffer } from 'node:buffer'
import { sha256 } from './extension-transaction.mjs'

// JSON.parse validates the document. Locate only the direct children of the
// three containers we edit so unrelated text, numbers and whitespace survive.
function children(text, open) {
  const tokens = /"(?:\\.|[^"\\])*"|[{}[\],:]|[^\s{}[\],:"]+/gu
  tokens.lastIndex = open + 1
  const fields = []
  let depth = 0
  let field
  for (const { 0: token, index } of text.matchAll(tokens)) {
    if (!depth && [',', '}', ']'].includes(token)) {
      if (field)
        fields.push(field)
      if (token !== ',')
        return fields
      field = undefined
      continue
    }
    field ??= { start: index, key: text[open] === '{' ? JSON.parse(token) : undefined }
    if (!depth && token === ':')
      field.value = undefined
    else
      field.value ??= index
    if (token === '{' || token === '[')
      depth++
    if (token === '}' || token === ']')
      depth--
    field.end = index + token.length
  }
  throw new SyntaxError('Invalid settings')
}

function object(value) {
  return !!value && typeof value === 'object' && !Array.isArray(value)
}

function validHook(value) {
  return object(value) && !Object.hasOwn(value, 'hooks')
}

function validEvent(value) {
  return validHook(value) || (object(value) && Array.isArray(value.hooks) && value.hooks.every(validHook))
}

function locate(text, settings, keys) {
  const path = []
  let open = text.search(/\S/u)
  let value = settings
  for (const key of keys) {
    if (!object(value))
      return
    const fields = children(text, open)
    const matches = fields.filter(field => field.key === key)
    if (matches.length > 1)
      return
    path.push({ open, fields, target: matches[0] })
    if (!matches.length)
      return path
    open = matches[0].value
    value = value[key]
  }
  if (Array.isArray(value) && value.every(validEvent))
    return [...path, { open, fields: children(text, open), values: value }]
}

function removeField(text, { fields, target }) {
  const index = fields.indexOf(target)
  const start = index ? fields[index - 1].end : target.start
  const end = !index && fields.length > 1 ? fields[1].start : target.end
  return text.slice(0, start) + text.slice(end)
}

// Old installers reformatted the whole document. A matching file hash alone
// is insufficient: an old re-install may already have incorporated user edits.
function matchesLegacyHook(current, original, entry, marker) {
  if (!current || sha256(current) !== entry.ownership.restoreHash)
    return false
  let before
  let after
  try {
    before = JSON.parse(original.toString('utf8'))
    after = JSON.parse(current.toString('utf8'))
  }
  catch {
    return false
  }
  const events = after?.hooks?.UserPromptSubmit
  if (!object(before) || !Array.isArray(events) || !events.length || sha256(JSON.stringify(events.at(-1))) !== entry.sourceHash)
    return false
  if (!object(before.hooks))
    before.hooks = {}
  const prior = before.hooks.UserPromptSubmit
  // Version 1.0 filtered both direct commands and children of hook groups,
  // dropping a group only if it lost its last child. Replay it for comparison only.
  const marked = value => ['command', 'bash', 'powershell'].some(key => typeof value?.[key] === 'string' && value[key].includes(marker))
  const kept = (Array.isArray(prior) ? prior : []).flatMap((value) => {
    if (marked(value))
      return []
    if (!Array.isArray(value?.hooks) || !value.hooks.length)
      return [value]
    const hooks = value.hooks.filter(child => !marked(child))
    return hooks.length ? [{ ...value, hooks }] : []
  })
  before.hooks.UserPromptSubmit = [...kept, events.at(-1)]
  return current.equals(Buffer.from(`${JSON.stringify(before, null, 2)}\n`))
}

// A marker alone never authorizes replacing a user's command or hook group.
export function editHook(current, item, marker, entry, original, remove = false) {
  if (entry?.ownership.backup === 'legacy') {
    const verified = matchesLegacyHook(current, original, entry, marker)
    if (verified && remove)
      return { desired: original }
    const migrated = editHook(original, item, marker)
    if (verified)
      return { ...migrated, migrated: true }
    // A local edit of the current file cannot recover a command discarded by
    // the old installer. Keep the receipt and original for manual resolution.
    if (migrated.conflict || migrated.preserved)
      return { conflict: true }
  }

  const text = current?.toString('utf8') ?? '{}\n'
  if (current && !current.equals(Buffer.from(text)))
    return { conflict: true }
  let path
  try {
    path = locate(text, JSON.parse(text), item.objectPath)
  }
  catch (error) {
    if (!(error instanceof SyntaxError))
      throw error
  }
  if (!path)
    return { conflict: true }

  const leaf = path.at(-1)
  const marked = (leaf.values ?? []).flatMap((value, index) => {
    const content = JSON.stringify(value)
    return content.includes(marker) || content.includes(item.script) ? [index] : []
  })
  const encoded = JSON.stringify(item.hook)
  const existing = marked.length ? JSON.stringify(leaf.values[marked[0]]) : undefined
  if (marked.length > 1 || (existing && sha256(existing) !== entry?.sourceHash))
    return !entry && marked.length === 1 && existing === encoded ? { preserved: true } : { conflict: true }

  if (remove) {
    if (!existing)
      return { preserved: true }
    leaf.target = leaf.fields[marked[0]]
    let depth = path.length - 1
    while (depth > entry.ownership.depth && path[depth].fields.length === 1)
      depth--
    const desired = removeField(text, path[depth])
    if (entry.ownership.type === 'created' && !Object.keys(JSON.parse(desired)).length)
      return { desired: undefined }
    return { desired: Buffer.from(desired) }
  }

  if (existing) {
    const { start, end } = leaf.fields[marked[0]]
    const desired = existing === encoded ? current : Buffer.from(text.slice(0, start) + encoded + text.slice(end))
    return { desired, depth: entry.ownership.depth }
  }
  const depth = path.length - 1
  let addition = encoded
  for (let i = item.objectPath.length - 1; i >= depth; i--) {
    const inner = i === item.objectPath.length - 1 ? `[${addition}]` : `{${addition}}`
    addition = `"${item.objectPath[i]}":${inner}`
  }
  const offset = leaf.fields.at(-1)?.end ?? leaf.open + 1
  const desired = text.slice(0, offset) + (leaf.fields.length ? ',' : '') + addition + text.slice(offset)
  return { desired: Buffer.from(desired), depth }
}
