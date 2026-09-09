# Hosting the console on the LAN

Everything here assumes the repository at
`/home/cdac/Desktop/Vedant-Cdac/telegram-channel-crawler` and Postgres on `localhost`. Change
the paths in the unit file together if any of that moves.

Analysts need nothing installed. They open a browser at the box's address and sign in. Plain
`http://` redirects to `https://`. **Today that address is `https://10.244.1.96`** — read the
next section before writing it down anywhere.

`<box>` below stands for whatever the address is when you read this. It is a placeholder on
purpose: the previous version of this file spelled one out in ten places and every one of them
became wrong on the afternoon of 2026-08-11.

## CAUTION: the address is not permanent

**The box gets its address from DHCP (`ipv4.method: auto`), and the address has moved.** On
2026-08-11 the lease changed from `10.244.0.203` to `10.244.1.96` at 14:24, and every
bookmark stopped working. This document said `10.244.0.203` in ten places and was wrong in all
of them within the hour.

Worse than a dead link: **something else answers on the old address now.** The DHCP server
handed `10.244.0.203` to a different machine, so an old bookmark reaches a stranger's box
rather than failing cleanly, and the failure looks like the console being broken.

Find the current address on the box:

```bash
ip -4 -o addr show scope global | awk '{print $4}'      # e.g. 10.244.1.96/23
curl -sk -o /dev/null -w '%{http_code}\n' https://$(hostname -I | awk '{print $1}')/_stcore/health
```

**The durable fix is a DHCP reservation or a static address**, from whoever runs the network.
Until then the address is whatever the lease says today, and this file will keep going stale.

`cdac-Latitude-5430.local` resolves by mDNS (`avahi-daemon` is running) and follows the box
wherever it moves, so it is the better thing to give an analyst — but the certificate does not
carry that name yet, so it adds a name-mismatch warning on top of the self-signed one. To fix
both at once, reissue the certificate with the hostname *and* `.local` in its SAN, so it stops
being tied to an address that changes:

```bash
# on the box, replacing the existing pair; keep the old files until this is verified
sudo openssl req -x509 -newkey rsa:2048 -nodes -days 825 \
  -keyout /etc/ssl/private/crawler-console.key \
  -out    /etc/ssl/certs/crawler-console.crt \
  -subj "/C=IN/O=CDAC/OU=Telegram Channel Crawler/CN=cdac-Latitude-5430" \
  -addext "subjectAltName=DNS:cdac-Latitude-5430,DNS:cdac-Latitude-5430.local,DNS:localhost,IP:127.0.0.1,IP:$(hostname -I | awk '{print $1}')"
sudo systemctl reload nginx
```

Every analyst sees a new fingerprint after that, and anyone who installed the old certificate
has to install the new one — so do it once, deliberately, not as routine maintenance. The
fingerprint below belongs to the **old** certificate and must be re-read after any reissue.

## The console on the LAN is now React, not Streamlit

Since 2026-09-03 nginx proxies the LAN to **one uvicorn on 127.0.0.1:8601**, which serves both
the built React console at `/` and the API under `/api/`. Streamlit is **still running on
127.0.0.1:8501** and is reachable from this host only — it was taken off the network by
deleting a proxy block, not by being stopped.

That distinction is the whole point of doing it in this order. Falling back is putting the
block back and reloading nginx; nothing has to be reinstalled, no process has to be started,
and no data moves.

### Cutting over

```bash
cd /home/vedant/Desktop/gaming-analysis/gaming-app-analysis/telegram-channel-crawler

# 1. The console+API as a service. It was a hand-started uvicorn until now, which meant a
#    reboot left the LAN with no console at all.
sudo cp deploy/telegram-crawler-api.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now telegram-crawler-api
systemctl is-active telegram-crawler-api        # expect: active

# 2. nginx sends / and /api/ to it.
sudo cp deploy/nginx-crawler-console.conf /etc/nginx/sites-available/crawler-console
sudo nginx -t                                    # MUST pass before the reload
sudo systemctl reload nginx
```

Kill the hand-started uvicorn first if one is running, or the service will fail to bind:

```bash
ss -ltnp | grep 8601                             # find it
kill <pid>
```

### Checking it, from another machine

```bash
curl -k https://10.244.0.203/api/health          # {"ok":true,...}
curl -k -o /dev/null -w '%{http_code}\n' https://10.244.0.203/          # 200
curl -k -o /dev/null -w '%{http_code}\n' https://10.244.0.203/dashboard # 200, the SPA route
```

The third one matters most. React routes on the client, so `/dashboard` has to return the
same HTML shell as `/` — if it 404s, the catch-all is not reaching uvicorn and every link
an analyst pastes to a colleague will break while the home page looks fine.

### Rolling back

```bash
sudo nano /etc/nginx/sites-available/crawler-console   # point location / at 127.0.0.1:8501,
                                                       # and restore the Upgrade headers
sudo nginx -t && sudo systemctl reload nginx
```

Streamlit needs the `Upgrade` and `Connection: upgrade` headers or it loads once and then sits
on "Connecting…" forever, which reads as the app being broken rather than as a proxy problem.
The removed block is in this file's git history.

**Do not delete `crawler/presentation/streamlit/` while it is the rollback.**

## What runs, where, and what starts itself

Four processes serve this system. Two are systemd services; the other two were hand-started
in a terminal and **do not survive a reboot** until the units below are installed.

| Port | What | Unit | Autostarts today |
|---|---|---|---|
| 443 / 80 | nginx — TLS, the only thing on the network | `nginx` | yes |
| 5432 | PostgreSQL | `postgresql` | yes |
| 8601 | **the console + API** (React bundle at `/`, endpoints at `/api/`) | `telegram-crawler-api` | **no — install it** |
| 8600 | the OCR pull API, where desktops claim work | `telegram-crawler-ocr-api` | **no — install it** |
| 8501 | Streamlit, the old console | `telegram-crawler-ui` | yes (off the LAN, see above) |

Crawl workers are **not** services. They are tracked by pidfile in `run/` and started from the
Control Center, deliberately: a worker is a job somebody starts, not a daemon, and systemd
restarting one mid-flood-wait would be worse than leaving it stopped.

### Check what is up, in one command

```bash
for u in nginx postgresql telegram-crawler-api telegram-crawler-ocr-api telegram-crawler-ui; do
  printf '%-28s %s / %s\n' "$u" "$(systemctl is-active $u)" "$(systemctl is-enabled $u)"
done
ss -ltnp | grep -E ':(80|443|8501|8600|8601) '
```

`active / enabled` is the pair that matters. **`active` means it is running now; `enabled`
means it comes back after a reboot.** A service can be one without the other, and
`active / disabled` is the state that looks fine all week and then loses the console on the
first power cut.

## Installing the two missing services

```bash
cd /home/vedant/Desktop/gaming-analysis/gaming-app-analysis/telegram-channel-crawler

# Anything hand-started on these ports must go first, or the service cannot bind.
ss -ltnp | grep -E ':(8600|8601) '        # note the pids
kill <pid> ...

sudo cp deploy/telegram-crawler-api.service deploy/telegram-crawler-ocr-api.service \
        /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now telegram-crawler-api telegram-crawler-ocr-api

sudo cp deploy/nginx-crawler-console.conf /etc/nginx/sites-available/crawler-console
sudo nginx -t                              # MUST pass before the reload
sudo systemctl reload nginx
```

`nginx -t` is not a formality. A bad config file **reloads without error into a running nginx
that keeps serving the old one**, so the failure surfaces at the next restart or reboot —
long after the change, with nothing connecting the two.

## Checking it actually works

From this machine:

```bash
curl -s localhost:8601/api/health                          # {"ok":true,...}
curl -s -o /dev/null -w '%{http_code}\n' localhost:8601/     # 200, the React shell
curl -s -o /dev/null -w '%{http_code}\n' localhost:8600/ocr/status   # 200 — the OCR API
```

The OCR API has **no `/health`**; its liveness path is `/ocr/status`. `curl localhost:8600/health`
returns 404 from a perfectly healthy service, which reads as "it is down" and is not.

From **another machine on the LAN** — this is the test that counts:

```bash
curl -k https://10.244.0.203/api/health
curl -k -o /dev/null -w '%{http_code}\n' https://10.244.0.203/
curl -k -o /dev/null -w '%{http_code}\n' https://10.244.0.203/dashboard
```

**The third one is the one people forget.** React routes in the browser, so `/dashboard` must
return the same HTML shell as `/`. If it 404s, the catch-all is not reaching uvicorn: the home
page works, sign-in works, and every link an analyst pastes to a colleague is dead. `-k` is
needed because the certificate is self-signed.

## The name gate can run on another machine

The gate that decides whether a discovered channel is in scope is an LM Studio server speaking
the OpenAI API. It does not have to be this box:

```bash
# in .env, then restart the workers -- config is read once at startup
NAME_GATE_URL=http://10.244.1.54:1234
```

Two things have to be true of that machine, and both are checkable in one request:

```bash
curl -s http://10.244.1.54:1234/v1/models     # must list NAME_GATE_MODEL exactly
```

The model id must match `NAME_GATE_MODEL` (`google/gemma-4-e4b`), and the machine must stay
reachable while the crawl runs. Measured across the LAN on 2026-09-08: **6.5 s for the first
call** while it caches the ~1,700-token prompt prefix, then **0.8 s per name** -- faster than
the same model on the crawler box, which was 2-3 s.

**The prompt is still sent from this repository on every call**, never read from a preset on
that machine. A preset is invisible state, and editing it in the GUI would change what the
crawl considers in scope with nothing recording that it happened.

**If that machine goes away, the crawl says so rather than quietly narrowing.** No opinion
means skip, so an unreachable gate would otherwise look exactly like a crawl finding nothing
of interest -- the worker counts every give-up, prints it, and raises `NameGateUnavailable`
past `NAME_GATE_UNDECIDED_LIMIT` instead of returning another False.

## Following the logs from the console

The Control Center has a **Terminal** tab, admin only (`view_diagnostics`). It follows four
logs this box already keeps, live:

| Pane | Source | The question it answers |
|---|---|---|
| API traffic | `/var/log/nginx/access.log` | who called what, and what came back |
| API faults | `journalctl -u telegram-crawler-api` | what broke, with the traceback |
| Result delivery | `journalctl -u complaint-dispatch` | did a finished channel reach the tracking tool |
| Console | `journalctl -u telegram-crawler-ui` | what Streamlit raised; the browser shows none of it |

**Nothing there is a log the console writes.** Every pane reads what nginx or systemd already
keeps, so there is no second rotation policy to get wrong and nothing new on disk.

**No request or response bodies, at any level.** They carry bearer tokens, session cookies,
login codes, 2FA passwords and the evidence itself. What is recorded is metadata: address,
method, path, status, bytes, and whatever the process said.

Two things make it work, and both are easy to undo by accident:

- `--log-level info` on `telegram-crawler-api`. At `warning` uvicorn suppresses its access log,
  and the unit journal held 26 lines a day with not one request among them.
- The service account is in the **`adm`** group, which is what makes nginx's log readable. If
  that changes, add the group back -- never a sudo rule for a log reader.

Every response now carries **`X-Request-Id`**, and an audit row written while serving a request
carries the same id in its `detail`. A caller's own id is honoured when it sends one, so a
sister project's id and ours can name the same exchange. That is what ties a line in the nginx
log to a traceback in the journal to a row in the audit log.

## Where to look when something is wrong

Work outward from the browser. Each layer has its own log and they say different things.

```bash
# The console + API — tracebacks, request failures, startup errors
journalctl -u telegram-crawler-api -f
journalctl -u telegram-crawler-api --since '10 min ago' --no-pager

# nginx — proxy errors, TLS problems, 502s
sudo tail -f /var/log/nginx/error.log
sudo tail -f /var/log/nginx/access.log

# The OCR pull API
journalctl -u telegram-crawler-ocr-api -f

# Crawl workers are NOT in journalctl. They log to files.
tail -f run/crawler_worker_<session>.log
```

**The browser shows no tracebacks.** A 500 in the console is a blank panel or a red banner;
the reason is in `journalctl -u telegram-crawler-api`. That is the first place to look, every
time, and it is where this section starts for a reason.

### What each failure looks like

| Symptom | Almost always | Check |
|---|---|---|
| **502 Bad Gateway** on everything | uvicorn is down | `systemctl status telegram-crawler-api` |
| Home page fine, `/dashboard` 404s | nginx catch-all not reaching uvicorn | the `location /` block |
| Every `/api/` call 404s but the page loads | a trailing slash on `proxy_pass` stripped the prefix | `location /api/`, see the comment in the conf |
| Console loads, sign-in fails silently | Postgres down, or the registry schema is unreachable | `journalctl -u telegram-crawler-api` |
| "Connecting…" forever | you rolled back to Streamlit and dropped the `Upgrade` headers | the proxy block |
| Certificate warning | expected — the certificate is self-signed | nothing to fix |
| Worker says `running: True` but nothing happens | it has hung; the claim is still held | Control Center → Executing now → **Last update** |

### After a reboot

```bash
systemctl is-active telegram-crawler-api telegram-crawler-ocr-api nginx postgresql
```

All four should say `active`. Workers will **not** come back — start them from the Control
Center. That is deliberate, not an oversight: a worker restarted automatically into an
unexpired flood wait spends the ban again.

If a service is `active` but the console is unreachable, it is nginx or the network, not the
app — `curl localhost:8601/api/health` separates the two in one command.

### Restarting safely

```bash
sudo systemctl restart telegram-crawler-api      # ~2s, drops in-flight requests only
sudo systemctl reload nginx                      # no dropped connections
```

Restarting the API does **not** touch crawl workers — they are separate processes holding
their own database claims. It does drop any in-flight report render, and it clears the
in-memory state of a half-finished Telegram account login, which has to be started again.

## Read this first

**The certificate is self-signed, so browsers warn once.** Every analyst sees "Your
connection is not private" the first time and has to click through *Advanced → Proceed*. The
traffic is encrypted either way — the warning is about identity, not secrecy: a self-signed
certificate proves nothing about *who* `<box>` is, so a browser cannot tell it apart
from an impostor.

Two ways to remove the warning, in order of preference:

1. **Install the certificate** on each analyst machine. `deploy/cert/crawler-console.crt` is
   the public half — safe to email or copy to a share. On Windows: double-click → *Install
   Certificate* → *Local Machine* → *Trusted Root Certification Authorities*. On Ubuntu:
   `sudo cp crawler-console.crt /usr/local/share/ca-certificates/ && sudo update-ca-certificates`.
   Verify it is the right file first — SHA-256 fingerprint:
   `88:85:97:C9:D5:D0:36:68:E1:8F:E1:87:91:64:3C:66:BB:18:CE:35:2D:D7:96:5A:8D:92:F1:BF:B8:BC:01:E0`
2. **Replace it with a CDAC-issued certificate** when one is available. Drop the new pair at
   the same two paths, `sudo systemctl reload nginx`, and nothing else changes.

Do not tell analysts to "just click through the warning" as standing advice. Getting used to
dismissing certificate warnings is how the next one — the one that matters — gets dismissed
too.

**Sign-ins survive a refresh.** A session cookie backed by `registry.analyst_sessions`
keeps an analyst signed in across F5, a laptop waking, and a wifi drop. It lapses after 12
hours idle and 7 days regardless, and *Sign out* revokes it server-side rather than only
forgetting it in that browser — so signing out actually ends the session for anyone holding a
copy of the cookie.

Deactivating an analyst takes effect on their **next page load**: the restore re-reads the
account every time rather than trusting what the session recorded at sign-in.

## 1. Install the service

```bash
sudo cp deploy/telegram-crawler-ui.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now telegram-crawler-ui
systemctl status telegram-crawler-ui --no-pager
```

Errors go to the journal, never to the browser (`--client.showErrorDetails none`), so this is
where you look when an analyst reports something odd:

```bash
journalctl -u telegram-crawler-ui -f
```

## 2. Open the port to the LAN only

```bash
sudo ufw allow from 10.244.0.0/23 to any port 443 proto tcp comment 'crawler console (TLS, LAN)'
sudo ufw allow from 10.244.0.0/23 to any port 80  proto tcp comment 'crawler console (redirect to TLS)'
sudo ufw enable          # <- rules do NOTHING until this runs; ufw ships inactive
sudo ufw status numbered
```

> `ufw allow` on an **inactive** firewall stores the rule and enforces nothing. Until
> `ufw enable` runs, ports 443 and 80 accept connections from anywhere that can route to this
> host, not just from `10.244.0.0/23`. Safe to enable here: everything else on the box listens
> on loopback only (Postgres included) and there is no sshd, so there is no remote session to
> lock yourself out of.

Scoped to the subnet rather than a bare `ufw allow 443` on purpose: the bare form accepts
connections from anywhere the box is routable from, which on a network with a VPN or a second
uplink is more than you meant. Postgres needs **no** rule — the app talks to it over
localhost; only browsers come from the network.

> **Ignore the "External URL" Streamlit prints on startup.** It reports
> `http://210.212.200.62:8501` — a public address. That address is *not* bound to this
> machine (the only local address is `<box>/23`); Streamlit looks up the NAT gateway's
> public IP and prints it regardless of whether anything forwards to you. So the console is
> not currently internet-facing. It is one port-forward away from being so, though, and with
> passwords in clear text — which is the second reason the ufw rule names the subnet
> explicitly rather than opening the port to all comers.

## 3. Check it from another machine

From a colleague's laptop, not from the server:

```bash
curl -sk -o /dev/null -w '%{http_code}\n' https://<box>/_stcore/health   # 200
```

Then open `https://<box>` and sign in. If the page loads but stays "Connecting…", the
HTTPS port is open and the websocket is not. Check `proxy_set_header Upgrade` / `Connection`
in the nginx config, and confirm HTTP/2 is still off — see the comment on the `listen`
directive, which is the non-obvious cause.

## 4. Give people accounts

Sign in as an admin → **Analysts** → *Add an analyst*. The temporary password is shown once,
at that moment, and never again; the analyst must change it before they can reach any page.
Do not hand out a shared login — every audit entry, every re-fetch request and every
suppressed domain is attributed to whoever was signed in, and a shared account makes the audit
trail useless exactly when it matters.

`bootstrap_admin` refuses to run once any analyst exists, so it is not the route for a second
account.

## How TLS is wired

Already deployed; this is the map, not a to-do list.

```
browser --HTTPS/443--> nginx --HTTP--> 127.0.0.1:8501 (Streamlit)
        --HTTP/80----> 301 redirect to HTTPS
```

| | |
|---|---|
| nginx site | `/etc/nginx/sites-available/crawler-console`, from `deploy/nginx-crawler-console.conf` |
| certificate | `/etc/ssl/certs/crawler-console.crt` (public copy in `deploy/cert/`) |
| private key | `/etc/ssl/private/crawler-console.key`, root-only, **never** in the repository |
| Streamlit | `127.0.0.1:8501` — loopback only, so TLS cannot be bypassed by hitting the port directly |

Streamlit *can* terminate TLS itself with `server.sslCertFile`, and its own configuration text
says not to: *"DO NOT USE THIS OPTION IN A PRODUCTION ENVIRONMENT. It has not gone through
security audits or performance tests. For a production environment, we recommend performing
SSL termination through a load balancer or reverse proxy."* Hence nginx.

Verified after deployment: `https://…/` 200, `https://…/reverse-lookup` 200, websocket
handshake 101 over HTTP/1.1, `http://…/` 301 to HTTPS, TLS 1.3 / `TLS_AES_256_GCM_SHA384`, and
`http://<box>:8501` refusing connections.

**To swap in a CDAC-issued certificate**, replace those two files and reload — nothing else
changes:

```bash
sudo cp new.crt /etc/ssl/certs/crawler-console.crt
sudo cp new.key /etc/ssl/private/crawler-console.key
sudo chmod 640 /etc/ssl/private/crawler-console.key
sudo nginx -t && sudo systemctl reload nginx
```

The certificate expires **15 November 2028** (825 days from the last reissue, 2026-08-13).
Renewing is the same two commands.

## OCR desktops

Images are read on other machines. Each desktop pulls from a shared queue, so adding one adds
throughput — there is nothing to configure centrally beyond issuing it a token.

```bash
sudo cp deploy/telegram-crawler-ocr-api.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now telegram-crawler-ocr-api
```

The API binds `127.0.0.1:8600` and nginx proxies it at `/ocr/`, so it inherits the console's
TLS. That is not decoration: a claim carries a bearer token and a blob fetch returns an
evidence image, and both would be readable on the segment over plain HTTP. Verified after
deployment — `https://<box>/ocr/status` answers, `/ocr/claim` without a token is 401,
and `http://<box>:8600` is unreachable from the network.

**To add a desktop:** Control Center → **🔤 OCR** → *Add an OCR desktop*. The token is shown
once; it is stored hashed and cannot be recovered, only replaced by removing the machine and
adding it again. On that desktop, set `OCR_TOKEN` to the token and `OCR_API` to
`https://<box>/ocr`.

**To cut a machine off**, disable it on the same tab. Its token stops authenticating on the
very next claim — `authenticate_worker` re-reads `is_active` every time rather than trusting
anything cached.

The OCR tab is the one part of the Control Center that is **not** scoped to the run selector
above it: a blob's text does not depend on which run downloaded it, so the queue is global.

## What several people at once actually costs

One Python process serves every analyst, so:

- **Caches are shared, not per-user.** `st.cache_data` is keyed by run, so ten analysts on
  `default` share one copy. Measured: the `default` run costs ~480 MB resident and ~1.9 s to
  load cold; the other four runs are rounding errors. Peak is roughly "500 MB plus small
  change", not 500 MB per person.
- **Postgres is nowhere near its limit.** Connections are opened and closed per query
  (`db_pg.get_db`), `max_connections` is 100 and about 6 are in use at rest.
- **Each analyst has their own selected run and their own sign-in.** That is what
  `presentation/streamlit/context.py` exists for; it is per-session state, not module globals.
- **Crawl tuning is not per-analyst.** The 11 values in the Control Center are process-wide
  and only take effect for *newly started* workers — see *Known gaps* in `CLAUDE.md`. An admin
  retuning mid-shift does not change what the running workers are doing.

## Restarting without killing crawls

`KillMode=process` in the unit file means restarting the console leaves running workers alone.
That is deliberate — `process_manager` starts each worker in its own session with `os.setsid`,
and a dashboard restart should not abandon a crawl mid-channel. The corollary is that
`systemctl stop` does **not** stop crawling; use **Stop all** in the Control Center for that.

```bash
sudo systemctl restart telegram-crawler-ui   # safe with crawls running
```

---

## The media store

64 GB across 557,988 blobs, and it does **not** live in the repository. Today:

    /home/vedant/Documents/crawler/telegram-channel-crawler/media

`MEDIA_ROOT` in `.env` points at it. Without that line it defaults beside `config.py`, which
after the move is an empty directory — and the failure is silent: the database still holds
every row, so the app believes the images exist while every lookup misses. Reports come out
with no contact sheet and image search returns nothing, with no error anywhere.

### Why moving it is a copy and a config change, and nothing else

The store is content-addressed. A blob is at `ab/cd/<sha256>.<ext>`, derived from its own
hash, 256 top-level shards. **No path is stored anywhere** — `media.objects` holds the hash,
the size and the format, never a location. So the tree can move to any filesystem and the
only thing that has to change is where the root points.

### Moving it to a NAS or a dedicated server

    # 1. Copy. Runs while everything is live: content-addressed writes are atomic and
    #    idempotent, so a blob written mid-copy is either absent or complete, never partial.
    rsync -aH --info=progress2 /home/vedant/Documents/crawler/telegram-channel-crawler/media/ \
                               /mnt/nas/crawler-media/

    # 2. Repeat until it reports nothing new. The first pass is hours; the last is seconds.
    rsync -aH --delete-after ...same paths...

    # 3. Point at the new root and restart. Workers read config once at startup.
    #    MEDIA_ROOT=/mnt/nas/crawler-media   in .env
    sudo systemctl restart telegram-crawler-api telegram-crawler-ocr-api

    # 4. Check before deleting anything.
    .venv/bin/python -c "import config, os; \
      print(config.MEDIA_ROOT, len(os.listdir(config.MEDIA_ROOT)), 'shards')"

Then open a channel with images on the Investigation page and generate a PDF report. If the
contact sheet renders, the store is reachable. Keep the old copy until it has.

**Mount it before the services start.** A NAS mounted late leaves `MEDIA_ROOT` pointing at an
empty mountpoint directory, which is the silent-miss failure above rather than a crash. In
`/etc/fstab` give it `x-systemd.before=telegram-crawler-api.service` and `nofail`.

**A dedicated server rather than a mount** means replacing `FilesystemMediaStore` — S3, MinIO,
whatever it is — and nothing else. That is what the `MediaStore` port in
`crawler/domain/ports/media_store.py` is for: `put` / `get` by hash, no paths in the
interface. `crawler/adapters/storage/filesystem.py` is the one implementation today.

# Looking at the database with pgAdmin

pgAdmin is for **reading**. The console is where a person changes things, because the console
audits what it does and pgAdmin does not.

## Connect

**Both servers are registered already** on the console box, under **Servers** in the browser
tree. Open pgAdmin and double-click **Telegram Crawler (read-only)**. It connects with no
password prompt.

The read-only entry gets its password from a command, `passexec_cmd`, which reads
`~/.pgadmin/crawler_ro.pw` (mode 600). This is why there is no prompt and why no password is
stored in pgAdmin's own database. The read-write entry has no such command on purpose: you
should have to type a password to get an account that can delete evidence.

### To register them on a different machine

`deploy/pgadmin-servers.json` holds both entries. In pgAdmin, right-click **Servers** and
select **Register → Import Servers…**. Some builds put this under *Tools → Import/Export
Servers*, and some builds do not show it at all — in that case, type the connection by hand:

| Field | Value |
|---|---|
| Host | `localhost` |
| Port | `5432` |
| Maintenance database | `telegram_crawler` |
| Username | `crawler_ro` |
| Password | ask the administrator. It is not in this repository. |

To register them by writing pgAdmin's configuration directly, **close pgAdmin first**. It
reads `~/.pgadmin/pgadmin4.db` at start and writes it at exit, so an edit made while it runs
is lost. Back the file up before you touch it.

## Use the read-only account

`crawler_ro` reads each of the five schemas and can write nothing. `DELETE`, `UPDATE`,
`INSERT` and `DROP` all fail with `InsufficientPrivilege`.

> **WARNING: the database is the evidence.** It holds more than 550,000 messages and 130,000
> stored files. There is no undo, and nothing takes a backup. A mistyped `DELETE` in a query
> tab destroys case material. This is the reason for a second account.

The `crawler` account can change everything, because the crawler and the console need to.
The import file registers it as **READ-WRITE, careful**. Open it only when you have a reason
to write, and prefer the console.

## What you will see

| Schema | Contents |
|---|---|
| `public` | The dataset: `channels`, `message_evidence`, `crawl_tasks`, the indicator tables. |
| `crawl` | `seeds`, the permanent seed registry. |
| `intel` | The search index: `selectors`, `entities`, `observations`. |
| `media` | `objects`, one row for each stored file, keyed by the content hash. |
| `registry` | The analysts, the sign-in sessions, the audit log. |

`README.md` in the repository root explains what each schema is for.

## To make the password again

The role exists already. To give it a new password, as an administrator on the box:

```bash
sudo -u postgres psql -d telegram_crawler \
  -c "ALTER ROLE crawler_ro PASSWORD 'the-new-password'"
```

A table that the crawler makes later is readable without a further grant:
`ALTER DEFAULT PRIVILEGES` covers it.
