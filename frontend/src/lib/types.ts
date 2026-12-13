export type GuideSummary = {
  id: string
  externalId: string
  title: string
  description?: string | null
  version: number
  versionLabel: string
  /** The guide.version this copy publishes as. */
  contentVersion: number
  status: GuideStatus
  poemTitle: string
  poemAuthor: string
  textSource?: TextSource
  sessionCount: number
  updatedAt?: string | null
  savedVersions?: number[]
  savedVersionCount?: number
  latestSavedVersion?: number | null
  /** The version in exports/, or null when the guide is not published. */
  publishedVersion?: number | null
  /** The highest version Studio holds above the published one, or null. */
  newerVersion?: number | null
}

export type GuideVersionSummary = {
  id: string
  version: number
  versionLabel: string
  contentVersion: number
  status: GuideStatus
  isLatest: boolean
  timestamp?: string | null
}

export type TextSource = "bundled" | "reader"

export type SourceLink = { url: string; label: string }

export type ReaderTextUpdate = {
  textSource: TextSource
  editionName?: string | null
  editionText?: string | null
  sourceLink?: SourceLink | null
  rebuildFingerprint?: boolean
}

export type GuideStatus = "draft" | "in_review" | "approved" | "exported"

export type PoemChunk = {
  id: string
  externalId: string
  sectionId?: string | null
  orderIndex: number
  text: string
  lineIds?: string[]
  lineNumbers?: number[]
  label?: string | null
  metadata: Record<string, unknown>
}

export type GuidePage = {
  id: string
  externalId: string
  type: PageType
  orderIndex: number
  title?: string | null
  bodyMarkdown?: string | null
  prompt?: string | null
  chunkIds: string[]
  roundType?: RoundType | null
  metadata?: Record<string, unknown>
}

export type GuideSession = {
  id: string
  externalId: string
  sessionNumber: number
  title: string
  subtitle?: string | null
  focusSummary?: string | null
  orderIndex: number
  chunkIds: string[]
  metadata: Record<string, unknown>
  pages: GuidePage[]
}

export type GuideDetail = {
  id: string
  externalId: string
  title: string
  description?: string | null
  version: number
  versionLabel: string
  contentVersion: number
  // The version in exports/, or null when the guide is not published.
  publishedVersion?: number | null
  // The lowest version number no copy of this guide uses yet, in Studio or exports/.
  nextFreeVersion?: number
  // Published or saved, so it never changes: the next edit starts nextFreeVersion.
  versionFixed?: boolean
} & Attribution & {
  status: GuideStatus
  metadata: Record<string, unknown>
  poem: {
    id: string
    externalId: string
    title: string
    author: string
    text: string
    year?: number | null
    metadata: Record<string, unknown>
    chunks: PoemChunk[]
    /** "bundled" ships the poem's words; "reader": the student adds them (schema version 3). */
    textSource: TextSource
    editionName?: string | null
    sourceLink?: SourceLink | null
    /** Private: the editor's copy of a reader-text poem. Never exported. */
    editionText?: string | null
    hasFingerprint: boolean
  }
  sessions: GuideSession[]
  reviewSummary: {
    openComments: number
    openBlockingComments: number
  }
}

export type PageType =
  | "intro"
  | "context"
  | "poet_background"
  | "poem_background"
  | "recap"
  | "recap_previous"
  | "poem_chunk"
  | "whole_poem"
  | "commentary"
  | "first_letter_game"
  | "first_word_game"
  | "full_chunk_typing_game"
  | "last_word_game"
  | "first_last_word_game"
  | "hidden_word_game"
  | "reflection"
  | "completion"

export type RoundType = "readThrough" | "firstLetter" | "fullChunkTyping" | "lastWord" | "firstAndLast" | "hiddenWord"

export type ValidationIssue = {
  severity: "blocking" | "warning" | "suggestion" | "note"
  code: string
  message: string
  targetType: string
  targetId?: string | null
  field?: string | null
}

export type RefreshResult = {
  sourceRevision: string | null
  loaded: string[]
  skipped: string[]
  failed: string[]
  /** One sentence per file that was not added, with the reason. */
  problems: string[]
}

export type ContentSyncStatus = {
  state: "disabled" | "pending" | "synced"
  revision: string | null
  lastSyncedAt: string | null
  message?: string
}

export type PublishResult = {
  folder: string
  path: string
  link: string | null
  created: boolean
  warnings: string[]
  sync: ContentSyncStatus
}

export type ValidationResult = {
  valid: boolean
  blockingCount: number
  issues: ValidationIssue[]
}

export type ReviewComment = {
  id: string
  externalId: string
  targetType: string
  targetId?: string | null
  field?: string | null
  severity: "note" | "suggestion" | "warning" | "blocking"
  category: string
  comment: string
  suggestedRevision?: string | null
  status: "open" | "accepted" | "dismissed" | "resolved"
  // Who wrote it: the reviewer of an imported file, or the name given in the Studio.
  reviewer?: string
  createdAt?: string | null
}

/** A review note written in the Studio, on a guide or a Journey. */
export type NewReviewNote = {
  targetType: string
  targetId?: string | null
  severity: ReviewComment["severity"]
  category: string
  comment: string
  reviewer?: string
}

/** Someone in the Studio, as a guide or Journey names them. */
export type Person = { email: string; name: string }

/** Who worked on the current version. Whoever changed it or marked it in review does not approve it, unless they are an admin. */
export type Attribution = {
  contributors?: Person[]
  submittedBy?: Person | null
  approvedBy?: Person | null
  publishedBy?: Person | null
  // The signed-in user changed this version or marked it in review, so cannot
  // approve it. False for an admin, who approves their own work.
  youWorkedOnThis?: boolean
}

export type StudioUser = {
  id: string
  email: string
  name: string
  role: "editor" | "publisher" | "admin" | null
  active: boolean
  // Always an admin, set on the server (STUDIO_ADMIN_EMAILS).
  locked: boolean
  createdAt?: string | null
  lastSeenAt?: string | null
  addedBy?: string | null
}

export type ActivityEntry = {
  id: string
  at: string | null
  actorEmail: string
  actorName: string
  action: string
  objectType: string
  objectId: string | null
  objectLabel: string
  detail: Record<string, unknown>
}

export type NewGuide = { title: string; author: string; year?: number | null; text: string }
