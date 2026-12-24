import type { SetupCommand, VendorLink, VendorManifest } from './manifest.js'

export interface VendorAssetInventory {
  role: string
  roleRoot?: string
  skills: string[]
  commands: string[]
}

export type ProjectionRollback = (() => void)[]

export interface RebuildVendorAssetsOptions {
  homeDir: string
  role: string
  manifestPath: string
  manifest?: VendorManifest
  beforeCommit?: (inventory: VendorAssetInventory, stagingRoot: string) => void | Promise<void>
  /** Projections and required checks must finish before staging backups are discarded. */
  projectAndVerify?: (rollback: ProjectionRollback) => void | Promise<void>
}

export interface PlannedAsset {
  vendorId: string
  kind: VendorLink['kind'] | 'command'
  commandName?: string
  source: string
  target: string
  setup: SetupCommand[]
  origin: string
}

export interface VendorStagingPlan {
  revisions?: Record<string, string>
  assets: PlannedAsset[]
  roleSource?: string
  roleVendorId?: string
  roleMcpPath?: string
  roleSetup?: SetupCommand[]
  roleOrigin?: string
}

export interface MaterializedPlan {
  buildRoot: string
  stagingRoot: string
  roleStagingRoot?: string
}

export type SourceKind = 'file' | 'directory'

export interface CanonicalRoleAssetRoots {
  skills: string
  commands: string
  mcp: string
}

export interface ManagedEntryCommit {
  current: string
  backup: string
  movedCurrent: boolean
  installedNext: boolean
}

export interface ManagedEntrySpec {
  current: string
  next: string
  backup: string
  preserveRoot?: boolean
}
