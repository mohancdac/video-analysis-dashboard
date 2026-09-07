/**
 * What an analyst sees when none of the ported screens are theirs to use.
 *
 * Today that is every ordinary analyst: Seeds and Analysts are both admin screens, because the
 * porting order was chosen by size — cheapest and most self-contained first — not by who
 * benefits. Saying so plainly is better than landing them on a refusal, which reads as the new
 * console being broken for them.
 */
import { Card, EmptyState, PageHeader } from "@/components";
import { SCREENS } from "@/lib/nav";
import { useAuth } from "@/lib/auth";

export function NothingPorted() {
  const { can } = useAuth();
  const theirs = SCREENS.filter((s) => s.action !== null && can(s.action));

  return (
    <>
      <PageHeader
        title="Nothing here for you yet"
        subtitle="The new console is being built one screen at a time. The screens you use are still on the old one, and nothing has been switched off."
      />
      <Card className="p-5">
        <EmptyState
          kind="not-searched"
          title="Your screens are still on the old console"
          detail={
            theirs.length > 0 ? (
              <>
                You have access to{" "}
                <span className="text-ink-body">{theirs.map((s) => s.label).join(", ")}</span>.
                None of them has been ported yet.
              </>
            ) : (
              "Your account has no screens assigned. An administrator can change your role."
            )
          }
          note="Seeds and Analysts were ported first because they are the smallest and most self-contained, not because they were the most useful. Both are admin screens."
        />
      </Card>
    </>
  );
}
