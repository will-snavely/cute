import type { ApiIssue } from "../types";

/** What an issue is about, for people: the cue as the list shows it, else the server's name for it, else where it is. */
export function issueSubject(issue: ApiIssue, labels: ReadonlyMap<string, string>): string {
  const cue = (issue.cue_id && labels.get(issue.cue_id)) || issue.cue;
  if (cue) return issue.field ? `${cue} · ${issue.field}` : cue;
  return issue.path.length ? issue.path.join(".") : "Show";
}

/** One problem or warning: which cue it's about (a link to it), then the message. */
export function IssueLine({
  issue,
  labels,
  onGoTo,
}: {
  issue: ApiIssue;
  labels: ReadonlyMap<string, string>;
  onGoTo?: (issue: ApiIssue) => void;
}) {
  const subject = issueSubject(issue, labels);
  return (
    <>
      {onGoTo ? (
        <button className="link" onClick={() => onGoTo(issue)} title="Show in the cue list">
          {subject}
        </button>
      ) : (
        <strong>{subject}</strong>
      )}
      : {issue.message}
    </>
  );
}
