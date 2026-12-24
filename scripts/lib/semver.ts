export const semverPattern = /^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$/u

function comparePrerelease(left: string | undefined, right: string | undefined): number {
  if (left === right)
    return 0
  if (left === undefined)
    return 1
  if (right === undefined)
    return -1
  const leftParts = left.split('.')
  const rightParts = right.split('.')
  for (let index = 0; index < Math.max(leftParts.length, rightParts.length); index += 1) {
    const leftPart = leftParts[index]
    const rightPart = rightParts[index]
    if (leftPart === rightPart)
      continue
    if (leftPart === undefined)
      return -1
    if (rightPart === undefined)
      return 1
    const leftNumeric = /^\d+$/u.test(leftPart)
    const rightNumeric = /^\d+$/u.test(rightPart)
    if (leftNumeric && rightNumeric)
      return Number(leftPart) - Number(rightPart)
    if (leftNumeric !== rightNumeric)
      return leftNumeric ? -1 : 1
    return leftPart.localeCompare(rightPart)
  }
  return 0
}

export function compareSemver(left: string, right: string): number {
  if (!semverPattern.test(left) || !semverPattern.test(right))
    throw new Error(`Cannot compare invalid semver values: ${left}, ${right}`)
  const [leftCore, leftPrerelease] = left.split('+', 1)[0].split('-', 2)
  const [rightCore, rightPrerelease] = right.split('+', 1)[0].split('-', 2)
  const leftNumbers = leftCore.split('.').map(Number)
  const rightNumbers = rightCore.split('.').map(Number)
  for (let index = 0; index < 3; index += 1) {
    if (leftNumbers[index] !== rightNumbers[index])
      return leftNumbers[index] - rightNumbers[index]
  }
  return comparePrerelease(leftPrerelease, rightPrerelease)
}
