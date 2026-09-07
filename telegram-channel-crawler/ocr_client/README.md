# OCR desktop client

Reads images for the Telegram channel crawler. This machine pulls work from the server
whenever it is switched on, so there is nothing to schedule and nothing to coordinate — add
more desktops and the queue drains faster.

## Install (Ubuntu / Debian)

```bash
sudo apt install tesseract-ocr python3-venv unzip
unzip crawler-ocr-client.zip && cd crawler-ocr

export OCR_API='https://cdac-Latitude-5430/ocr'
export OCR_TOKEN='paste-the-token-between-these-quotes'
./ocr_client/run.sh --once
```

`--once` does a single batch and exits — use it to confirm the machine works before leaving it
running. Drop it to run continuously.

**Put the token in `OCR_TOKEN`, not on the command line.** An argument is visible in `ps` to
every user on that machine and lands in `~/.bash_history`; an exported variable is neither.
`--token` still exists for quick testing.

> Do not type angle brackets. `--token <abc>` is not a placeholder to bash — `<` and `>` are
> redirection operators, so the shell tries to open a file called `abc` and reports
> `No such file or directory` before the client ever runs. Paste the token between the quotes
> above instead.

`run.sh` creates a virtual environment beside itself on first run and installs the one
dependency (`requests`). Nothing is installed system-wide, and deleting the folder removes the
client entirely.

Get the token from an admin: **Control Center → 🔤 OCR → Add an OCR desktop**. It is shown
once. If it is lost, remove the desktop there and add it again.

## Running it continuously

```bash
sudo cp ocr-desktop.service /etc/systemd/system/
sudo systemctl edit --full ocr-desktop     # set the token, the URL and the user
sudo systemctl enable --now ocr-desktop
journalctl -u ocr-desktop -f
```

## Options

| | |
|---|---|
| `--api` / `OCR_API` | Server base URL, e.g. `https://cdac-Latitude-5430/ocr`. Use the **hostname**, not an IP — see below |
| `--token` / `OCR_TOKEN` | This desktop's token |
| `--batch` / `OCR_BATCH` | Images per claim (default 20; the server caps it) |
| `--langs` / `OCR_LANGS` | Tesseract languages, default `eng` |
| `--idle` / `OCR_IDLE` | Seconds to wait when the queue is empty, default 20 |
| `--once` | Do one batch and stop. Use this to test a new desktop |
| `--ca` / `OCR_CA` | Certificate to trust. Defaults to the bundled one |

`--langs eng` is the default because the target content is India-facing gambling promo, which
is overwhelmingly English and Hinglish in Latin script even when the audience is
Hindi-speaking.

Ubuntu's `tesseract-ocr` package ships **English only** — every other language is a separate
package, and `osd` in `tesseract --list-langs` is not a language but orientation/script
detection. For Devanagari creatives:

```bash
sudo apt install tesseract-ocr-hin
./run.sh --langs eng+hin ...
```

Adding a language is not free. Measured on this content: `eng` 79ms per image, `eng+hin`
131ms — 66% slower for identical output on Latin-script text, because tesseract runs both
models and arbitrates. Add `hin` when Devanagari actually appears, not pre-emptively.

Which languages are worth having is answerable from the crawl rather than guessed. Across all
stored message text the non-Latin scripts present are Cyrillic (5,116 messages — crypto
channels, not the niche), CJK (1,267), **Devanagari (153)**, Arabic (159) and Bengali (10). So
Hindi is the only one earning its place today.

## About the certificate

`crawler-console.crt` ships in this directory and the client verifies the server against it.
That is deliberate and it is **stronger** than trusting a public certificate authority: this
client will talk to your server and nothing else, and no CA anywhere can produce a certificate
that would fool it.

There is no option to disable verification. The client sends its token on every claim, and a
flag that would send it to anything answering on that address is not worth having. If the
server is later given a properly issued certificate, pass `--ca system`.

## What it does, and what it does not

It claims a batch, fetches each image, runs OCR, and reports the text. It keeps **no local
state** — no queue file, no database. If this machine is switched off mid-batch, the server's
leases expire and that work is handed to another desktop. Nothing is lost and nothing needs
cleaning up, so it is safe to stop at any time (Ctrl-C, or `systemctl stop`).

An image containing no text is a *result*, not a failure — it is reported as read, so no other
desktop repeats it.


## If the client stops, and the server address changed

This happened on 2026-08-11. The client worked until 14:15 and then stopped completely. The
address of the server is a DHCP lease, and at 14:24 the lease moved from `10.244.0.203` to
`10.244.1.96`. Worse: the DHCP server gave the old address to a different machine, so the
requests went to a stranger's box and not to nothing.

**To change the URL to the new IP does not repair it.** The client checks TLS against
`crawler-console.crt`, which is beside it, and there is no option to stop that check — the
client sends a bearer token with each claim, and an option to send that token to anything that
answers is not an option to have. The names in the certificate are `cdac-Latitude-5430`,
`localhost`, `127.0.0.1` and the **old** address. Thus a URL with the new IP fails:

```
SSLCertVerificationError: IP address mismatch, certificate is not valid for '10.244.1.96'
```

### The repair, on the Ubuntu OCR machine

Use the **hostname**. The certificate has that name, so it stays correct at each address the
server moves to.

```bash
# 1. Let this machine find the server by name.
echo '10.244.1.96   cdac-Latitude-5430' | sudo tee -a /etc/hosts

# 2. Point the client at the name instead of the address.
sudo systemctl edit --full ocr-desktop
#      Environment=OCR_API=https://cdac-Latitude-5430/ocr
sudo systemctl restart ocr-desktop

# 3. Look at it.
systemctl status ocr-desktop --no-pager
journalctl -u ocr-desktop -f
```

Test before you wait, from the directory that holds the certificate:

```bash
curl --cacert crawler-console.crt https://cdac-Latitude-5430/ocr/status
#   {"pending":6476,"leased":0,"done":142003,...}
```

`/ocr/status` needs no token. Thus it separates a network problem from a token problem: an
answer means the address and the certificate are correct, and a `401` on `/ocr/claim` after
that is about the token alone.

If the server moves again, change only the one line in `/etc/hosts`.

### Ubuntu can do better than a hosts line, with one change on the server

Ubuntu resolves `.local` names with **no configuration**: `libnss-mdns` and `avahi-daemon` are
installed by default, and `/etc/nsswitch.conf` has `mdns4_minimal` in its `hosts` line. Thus
`cdac-Latitude-5430.local` already gives the correct address, and it follows the server through
each IP change with no file to correct.

The one thing that stops it is the certificate: `.local` is not in the names, so TLS refuses.

```bash
getent hosts cdac-Latitude-5430.local    # -> the current address, with no hosts line
```

Make the certificate again with that name in it (`deploy/README.md` has the command) and this
machine needs **nothing**: no `/etc/hosts` line, and no correction when the server moves. It is
one change on the server, and it removes the maintenance from each desktop permanently.

The other half of the permanent repair is a DHCP reservation for the server, so that the
address stops moving. That is for the person who operates the network.
