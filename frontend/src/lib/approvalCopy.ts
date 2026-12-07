/**
 * How the Studio talks about approval.
 *
 * One editor writes and hands the work over; a second editor approves it. An
 * admin is outside that rule and approves their own work, so the copy says so
 * rather than naming a second editor. Mirrors `may_approve_own_work` in the
 * backend: keep the two in step.
 */
export type ApprovalCopy = {
  /** "Mark in review" in the actions menu. */
  handOver: string
  /** What is left to do, while the work is in review. */
  inReviewNext: string
  /** What is left to do, while the work is still a draft. */
  draftNext: string
  /** The line above the Approve button on the publish sheet. */
  fromMenu: string
  /** "Approve" in a Journey's actions menu. */
  journeyApprove: string
}

export function approvalCopy(approvesOwnWork: boolean): ApprovalCopy {
  return approvesOwnWork
    ? {
        handOver: "The step before you approve it",
        inReviewNext: "Approve it when the rest is settled",
        draftNext: "Mark it in review, then approve it",
        fromMenu: "Mark the guide in review from the actions menu, then approve it.",
        journeyApprove: "Approve the Journey once it is in review",
      }
    : {
        handOver: "Hand it over: a second editor approves it",
        inReviewNext: "A second editor approves it when the rest is settled",
        draftNext: "Mark it in review, then a second editor approves it",
        fromMenu: "Mark the guide in review from the actions menu. A second editor then approves it.",
        journeyApprove: "A second editor approves the Journey once it is in review",
      }
}
