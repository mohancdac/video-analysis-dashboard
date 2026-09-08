/**
 * Which screens exist, and what each one needs.
 *
 * Hiding a screen an analyst may not use is a **courtesy**, exactly as `nav.specs_for` is in
 * the console. It is not the boundary: `require()` inside each use case is, and every screen
 * must still handle a 403 it did not expect, because the server re-reads the analyst on every
 * request and can refuse one mid-session.
 */
export interface Screen {
  path: string;
  label: string;
  /** The Action the API guards this screen's work with, or null for anything signed-in. */
  action: string | null;
  /** False while the screen is still served by Streamlit. */
  ported: boolean;
  /**
   * Built, reachable by URL, and deliberately not offered in the navigation.
   *
   * Distinct from an unported or a forbidden screen: the work is finished and the people who
   * need it can be sent the link. It is off the bar because opening it is a decision about
   * somebody's time, not because they may not use it.
   */
  hidden?: boolean;
}

export const SCREENS: Screen[] = [
  { path: "/dashboard", label: "Dashboard", action: "view_dashboard", ported: true },
  { path: "/lookup", label: "Reverse Lookup", action: "website_reverse_lookup", ported: true },
  { path: "/fetch", label: "Fetch", action: "crawl_request", ported: true },
  { path: "/investigation", label: "Investigation", action: "view_investigation", ported: true },
  // Analysts take their channels from the complaint-tracking tool, so this is where a day
  // starts rather than a reporting sidebar.
  { path: "/complaints", label: "Complaints", action: "view_complaints", ported: true },
  { path: "/seeds", label: "Seeds", action: "seed_add", ported: true },
  { path: "/analysts", label: "Analysts", action: "analyst_manage", ported: true },
  { path: "/control", label: "Control Center", action: "view_control_center", ported: true },
  // Null, so every signed-in analyst reaches it. The people who answer a sister project's
  // integration questions are the ones sitting in the console, and the page states each
  // endpoint's own permission rather than hiding the ones this reader cannot call.
  { path: "/api-reference", label: "API", action: null, ported: true },
  // Temporary, and hidden until labelling sessions are scheduled. Judging 292 channels is
  // several hours of somebody's day, so it is offered when an analyst has been given the time
  // for it rather than sitting on the bar inviting a half-finished pass. Still reachable at
  // /labelling, and the permission still gates it. Drop `hidden` to put it back.
  //
  // Remove this line, the route, the page and `routes/research.py` together when the study
  // is finished.
  { path: "/labelling", label: "Labelling", action: "channel_label", ported: true,
    hidden: true },
];

export function visibleTo(can: (action: string) => boolean): Screen[] {
  return SCREENS.filter((s) => !s.hidden && (s.action === null || can(s.action)));
}

/**
 * Where this analyst should land, or null when nothing ported is theirs to use.
 *
 * Null is the ordinary case today rather than an edge one: both screens ported so far are
 * admin screens, so an ordinary analyst's entire working day is still on the old console.
 * Landing them on a refusal would read as the new console being broken for them.
 */
export function homeFor(can: (action: string) => boolean): string | null {
  const first = visibleTo(can).find((s) => s.ported);
  return first ? first.path : null;
}
