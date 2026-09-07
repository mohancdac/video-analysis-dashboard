/**
 * The posts a labeller reads to decide.
 *
 * On the progressive pass these are the **most recent N**, newest first — exactly what the
 * crawler reads at that budget. A reader shown a spread across the whole history would be
 * answering a different question from the classifier being compared with them.
 *
 * The first pass used a spread across the whole window instead, which was right for its own
 * question ("what is this channel") and wrong for this one ("how far in was the answer").
 */
import type { LabelPost } from "@/lib/api";
import { EmptyState, PANEL_HEIGHT, ScrollArea } from "@/components";

function when(at: string | null) {
  if (!at) return "";
  return new Date(at).toLocaleDateString(undefined,
    { year: "numeric", month: "short", day: "2-digit" });
}

export function PostList({ posts, total }: { posts: LabelPost[]; total: number }) {
  if (posts.length === 0) {
    return (
      <EmptyState
        kind="crawl"
        title="No posts are stored for this channel"
        detail="Nothing was collected, so there is nothing here to read. That is what 'unsure' is for."
      />
    );
  }
  return (
    <ScrollArea height={PANEL_HEIGHT}>
      <div className="flex flex-col gap-2 pr-1">
        {posts.map((post) => (
          <div key={post.message_id}
               className="rounded border border-surface-line bg-surface-page p-2.5">
            <div className="mb-1 flex items-center gap-2 text-xs text-ink-faint">
              <span>{when(post.at)}</span>
              {post.has_media && <span className="text-ink-muted">attachment</span>}
            </div>
            {post.text ? (
              <div className="whitespace-pre-wrap break-words text-md text-ink-body">
                {post.text}
              </div>
            ) : (
              /* An empty post is evidence too. A channel of 300 wordless images is exactly
                 the case the study is about, and hiding these would make it look sparse
                 rather than pictorial. */
              <div className="text-md italic text-ink-faint">no text, attachment only</div>
            )}
          </div>
        ))}
        <div className="py-1 text-center text-xs text-ink-faint">
          the {posts.length} most recent of {total.toLocaleString()} stored posts
        </div>
      </div>
    </ScrollArea>
  );
}
