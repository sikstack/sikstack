// Authenticated app-shell copy (P12.S2). The shell is the light "workspace"
// console chrome S3–S6 render inside; this is the single source for its labels.

/** The Review pill: `counts.due`, "99+" above 99, nothing at 0 (`06-library` §1). */
export function dueText(due: number): string {
  if (!(due > 0)) return "";
  return due > 99 ? "99+" : String(Math.floor(due));
}

export const APP_SHELL = {
  /**
   * Accessible name for the phone/tablet navbar's <nav> landmark (round 03 §4.1
   * and §4.3). Both navs are always in the DOM — only one is ever visible — so
   * they must carry DIFFERENT names; the rail uses `railNavLabel` below.
   */
  navLabel: "Primary",
  /** Accessible name for the rail's <nav> landmark (round 03 §4.1). */
  railNavLabel: "Sections",
  /** Accessible name for the phone topbar's account disclosure (round 03 §4.2). */
  accountMenuLabel: "Account menu",
  /**
   * Accessible name for the org menu (a user in more than one org): the rail's and
   * the navbar's disclosure, whose summary shows the active org's name.
   */
  orgMenuLabel: "Switch org",
  /** Mono-uppercase eyebrow heading over the rail's nav section. */
  railHeading: "Org",
  /** The rail's second eyebrow (P30.S22): the first group, above `railHeading`. */
  railReadingHeading: "Reading",
  /**
   * Prefix before the org (tenant) name in the topbar identity. Key name kept
   * (`workspaceLabel`) — code identifiers are not renamed in the P18 copy pass; only
   * the user-facing value moves Workspace → Org.
   */
  workspaceLabel: "Org",
  soonTag: "Soon",
  /**
   * The topbar rail-fold control. The accessible NAME is constant and the state rides
   * on `aria-expanded`; the two `*Title` strings are mouse-only tooltips (`aria-label`
   * wins the name computation, so `title` never reaches the accessibility tree).
   */
  railToggleLabel: "Navigation",
  railShowTitle: "Show navigation",
  railHideTitle: "Hide navigation",
  logoutLabel: "Sign out",
  logoutPendingLabel: "Signing out…",
  /** Fallback when a user somehow has no tenant (signup always provisions one). */
  noTenant: "—",
} as const;

/**
 * The sikstack Shell's words (P58: job 01 round 03-instrument `Shell.dc.html`, the org rail as job 03
 * round 02 revised it, F320; Workspace's `Coming` badge, operator D1), verbatim. Imported by path
 * (`@/content/app`) by `src/sikstack/shell/`; the barrel's keys above stay for the files that still read them.
 */
export const SHELL = {
  wordmark: "sikstack",
  homeLabel: (org: string) => `sikstack, ${org} overview`,
  orgLabel: (org: string) => `Org: ${org}. Switch org`,
  switchOrg: "Switch org",
  noPublicUrl: "No public URL",
  project: "project",
  selectProject: "Select project",
  projectLabel: (project: string) => `Project: ${project}. Switch project`,
  selectProjectIn: (org: string) => `Select project in ${org}`,
  projects: "Projects",
  findProject: "Find a project",
  noMatch: (q: string) => `No project name contains “${q}”.`,
  visibility: { public: "Public", private: "Private" },
  accountLabel: (email: string) => `Account: ${email}`,
  account: "Account",
  signOut: "Sign out",
  sections: "Sections",
  rail: {
    overview: "Overview",
    workspace: "Workspace",
    library: "Library",
    feedback: "Feedback",
    design: "Design",
    review: "Review",
  },
  card: "card",
  reviewDueLabel: (cards: string) => `Review, ${cards} due`,
} as const;
