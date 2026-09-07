"""Whether a channel's name is worth crawling, asked without naming a model.

The crawl reaches a channel it has never read and knows only what it is called — a title, an
`@handle`, or both. Deciding from that alone is a judgement, and the two ways of making it are
not comparable: a keyword list is instant, exact and blind to anything not on it; a language
model reads intent and is slow, remote and occasionally silent. Both are `NameJudge`.

**A judge may decline.** `None` is a first-class answer and means "no opinion", which a remote
judge gives whenever it is unreachable, slow, or replies with something that is not a verdict.
It is deliberately not `False`: a judge that is switched off would otherwise reject every
channel it was asked about, the crawl would stop expanding, and nothing anywhere would say
why. What to do with `None` is the caller's decision — see `frontier.decide_niche`.

Implementations never raise. A judge that throws would abort a crawl over a service that was
never load-bearing, so the contract is that failure arrives as `None`.
"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class NameJudge(Protocol):
    """Reads a channel name and says whether it is in the crawl's scope."""

    def judge(self, name: str) -> bool | None:
        """True to crawl, False to skip, None for no opinion.

        `name` is whatever is known — a title, an `@handle`, or the two joined. It may be
        empty, in any script, and stylised (`𝐌𝐀𝐇𝐀𝐃𝐄𝐕 𝐁𝐎𝐎𝐊`), so an implementation that
        compares text has to fold it first.
        """
        ...
