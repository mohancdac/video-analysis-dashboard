"""What a view may ask for, stated once, independently of how it is answered.

Every method here is served two ways — in process by `LocalClient`, over HTTP by
`HttpClient` — and a view cannot tell which it holds. That is what makes replacing Streamlit
a transport change rather than a rewrite: the operations already exist and are already
exercised over the wire.

Adding a method here without adding it to both backends is the mistake this file exists to
make obvious; `tests/test_client_parity.py` walks both classes and fails on a gap.
"""


class Client:
    """The read surface. Subclasses implement every method."""

    def stats(self):
        """Corpus denominators: how much of each kind exists."""
        raise NotImplementedError

    def find_channels(self, query):
        """Channels matching a handle, alias, id or title fragment."""
        raise NotImplementedError

    def channel(self, channel_id):
        """One channel with its risk provenance, or None."""
        raise NotImplementedError

    def channel_evidence(self, channel_id):
        """Websites, financial and contact identifiers, images."""
        raise NotImplementedError

    def channel_messages(self, channel_id, *, limit=100, offset=0):
        """Stored posts, newest first, as `(rows, total)`."""
        raise NotImplementedError

    def channel_network(self, channel_id, *, include_bots=False):
        """What the channel points at, who points back, and the nodes to label them."""
        raise NotImplementedError

    def iocs(self, kind, *, limit=100, offset=0, search=None):
        """One identifier kind across the corpus, as `(rows, total)`."""
        raise NotImplementedError

    def search(self, actor, text, *, kind=None, include_subdomains=True,
               include_message_text=False):
        """The reverse lookup. Returns a `UniversalSearch`.

        `actor` is passed because the local path authorises with it. The HTTP path
        authorises with the credential instead and ignores it — which is the one asymmetry
        in this interface, and it is stated rather than hidden.
        """
        raise NotImplementedError
