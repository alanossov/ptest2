#nice for blue team nice uses :p, only authrzd envioremnt

import os
import re
import sys
import json
import csv
import html
import socket
import logging
import argparse
import ipaddress
import threading
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    import socks as socks_lib
    socks_available = True
except ImportError:
    socks_available = False
    socks_lib = None

red     = "\033[91m"
green   = "\033[92m"
yellow  = "\033[93m"
blue    = "\033[94m"
magenta = "\033[95m"
cyan    = "\033[96m"
white   = "\033[97m"
bold    = "\033[1m"
dim     = "\033[2m"
rst     = "\033[0m"

banner = f"""{red}{bold}
══════════════════════════════════════════════════════════════════════════════════════
{rst}{cyan}{bold}              CVE-2026-67279 + CVE-2026-86060 (MikroTrick)
{rst}{white}{bold}           MikroTik RouterOS SSH Pre-Auth Exposure Scanner
{rst}{yellow}{bold}                       CVSS 9.2 (Critical)
{rst}{red}{bold}══════════════════════════════════════════════════════════════════════════════════════
{rst}{magenta}{bold}                a only detect tool, for blue team <3
{rst}{red}{bold}══════════════════════════════════════════════════════════════════════════════════════
{rst}"""

vuln_ranges = [
    ((6, 0, 0), (6, 49, 20)),
    ((7, 0, 0), (7, 23, 3)),
    ((7, 24, 0), (7, 24, 1)),
]
fixed_builds = ("6.49.21", "7.23.4", "7.24.2", "7.25beta3")

log = logging.getLogger("safedetect")
log.setLevel(logging.DEBUG)
log.propagate = False
_stream = logging.StreamHandler(sys.stdout)
_stream.setFormatter(logging.Formatter("%(message)s"))
log.addHandler(_stream)
try:
    _file = logging.FileHandler("safedetect.log", mode="a", encoding="utf-8")
    _file.setFormatter(logging.Formatter("%(asctime)s [%(threadName)s] %(levelname)s %(message)s"))
    log.addHandler(_file)
except (OSError, IOError):
    pass

out_lock = threading.Lock()

def ok(msg):
    with out_lock:
        sys.stdout.write(f"\r{' ' * 100}\r")
        print(f"{green}[+]{rst} {msg}", flush=True)
    log.info(msg)

def bad(msg):
    with out_lock:
        sys.stdout.write(f"\r{' ' * 100}\r")
        print(f"{red}[-]{rst} {msg}", flush=True)
    log.error(msg)

def info(msg):
    with out_lock:
        sys.stdout.write(f"\r{' ' * 100}\r")
        print(f"{cyan}[*]{rst} {msg}", flush=True)
    log.info(msg)

def warn(msg):
    with out_lock:
        sys.stdout.write(f"\r{' ' * 100}\r")
        print(f"{yellow}[!]{rst} {msg}", flush=True)
    log.warning(msg)

def dbg(msg):
    if getattr(sys, "_verbose", False):
        with out_lock:
            print(f"{dim}[d]{rst} {msg}", flush=True)
    log.debug(msg)

def alert(msg):
    with out_lock:
        print()
        print(f"{red}{'█' * 60}{rst}")
        print(f"{red}{bold}  [!] {msg}{rst}")
        print(f"{red}{'█' * 60}{rst}")
        print()
    log.critical(msg)

def semver(text):
    if not text:
        return None
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", str(text))
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))

def is_vuln(v):
    if not v:
        return None
    for lo, hi in vuln_ranges:
        if lo <= v <= hi:
            return True
    return False

def fix_for(v):
    if not v:
        return None
    for fixed in fixed_builds:
        f = semver(fixed)
        if f and v < f:
            return fixed
    return None

class Rate:
    def __init__(self, rps=0.0):
        try:
            self.gap = 1.0 / float(rps) if rps and float(rps) > 0 else 0.0
        except (ValueError, TypeError):
            self.gap = 0.0
        self._last = 0.0
        self._lock = threading.Lock()

    def wait(self):
        if self.gap <= 0:
            return
        with self._lock:
            now = time.monotonic()
            if now < self._last:
                time.sleep(self._last - now)
                now = time.monotonic()
            self._last = now + self.gap

class Pool:
    def __init__(self, size=32):
        self._sem = threading.BoundedSemaphore(size)
        self._live = set()
        self._lock = threading.Lock()

    def acquire(self, timeout=10.0):
        if not self._sem.acquire(timeout=timeout):
            raise TimeoutError("connection pool exhausted")
        return True

    def release(self):
        try:
            self._sem.release()
        except ValueError:
            pass

    def track(self, sock):
        if sock is None:
            return
        with self._lock:
            self._live.add(sock)

    def untrack(self, sock):
        if sock is None:
            return False
        with self._lock:
            if sock in self._live:
                self._live.discard(sock)
                return True
            return False

    def shutdown(self):
        with self._lock:
            socks = list(self._live)
            self._live.clear()
        for s in socks:
            try:
                s.close()
            except Exception:
                pass

class Stealth:
    def __init__(self, enabled=False, min_delay=0.05, max_delay=0.75):
        self.enabled = bool(enabled)
        self.min_delay = max(0.0, float(min_delay))
        self.max_delay = max(self.min_delay, float(max_delay))
        self._lock = threading.Lock()

    def pause(self):
        if not self.enabled:
            return
        try:
            import random
            time.sleep(random.uniform(self.min_delay, self.max_delay))
        except Exception:
            pass

stealth = None
pool = None
throttle = None

def make_proxy_socket(host, port, proxy_url, timeout=15.0):
    if not socks_available:
        raise RuntimeError("PySocks not installed - pip install pysocks")
    p = proxy_url.strip()
    if "://" not in p:
        raise ValueError(f"invalid proxy: {proxy_url}")
    scheme, rest = p.split("://", 1)
    scheme = scheme.lower()
    if "@" in rest:
        _, rest = rest.rsplit("@", 1)
    if ":" in rest:
        phost, pport = rest.rsplit(":", 1)
        pport = int(pport)
    else:
        phost = rest
        pport = 1080 if scheme in ("socks5", "socks4") else 8080
    s = socks_lib.socksocket(socket.AF_INET, socket.SOCK_STREAM)
    if scheme == "socks5":
        s.set_proxy(socks_lib.SOCKS5, phost, pport)
    elif scheme == "socks4":
        s.set_proxy(socks_lib.SOCKS4, phost, pport)
    elif scheme in ("http", "https"):
        s.set_proxy(socks_lib.HTTP, phost, pport)
    else:
        raise ValueError(f"unsupported proxy scheme: {scheme}")
    s.settimeout(timeout)
    s.connect((host, port))
    return s

def grab_banner(host, port, timeout, proxy_url=None):
    s = None
    try:
        if proxy_url:
            s = make_proxy_socket(host, port, proxy_url, timeout)
        else:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(timeout)
            s.connect((host, port))
        data = s.recv(512)
        return data.decode("ascii", "replace").strip()
    except (socket.timeout, ConnectionRefusedError, OSError):
        return None
    finally:
        if s is not None:
            try:
                s.close()
            except Exception:
                pass

def fingerprint(host, port, timeout, proxy_url=None):
    out = {
        "host": host, "port": port, "banner": None,
        "version": None, "version_tuple": None,
        "is_routeros": False, "vulnerable": None, "error": None,
    }
    b = grab_banner(host, port, timeout, proxy_url)
    if b is None:
        out["error"] = "no banner"
        return out
    out["banner"] = b
    upper = b.upper()
    if "ROSSSH" in upper or "MIKROTIK" in upper:
        out["is_routeros"] = True
    m = re.search(r"ROSSSH[_-]?(\d+\.\d+(?:\.\d+)?)", b, re.IGNORECASE)
    if not m:
        m = re.search(r"(\d+\.\d+\.\d+)", b)
    if m:
        out["version"] = m.group(1)
        out["version_tuple"] = semver(m.group(1))
        if out["version_tuple"]:
            out["vulnerable"] = is_vuln(out["version_tuple"])
    return out

def worker(target, args, results, progress):
    host, port = target, args.port
    throttle.wait()
    stealth.pause()
    acquired = False
    try:
        pool.acquire(timeout=args.timeout)
        acquired = True
    except TimeoutError:
        with progress["lock"]:
            progress["fail"] += 1
        dbg(f"{host}:{port} pool exhausted")
        return

    try:
        fp = fingerprint(host, port, args.timeout, args.proxy)
        if fp["error"]:
            with progress["lock"]:
                progress["fail"] += 1
            dbg(f"{host}:{port} unreachable: {fp['error']}")
            return
        if not fp["is_routeros"]:
            with progress["lock"]:
                progress["skip"] += 1
            dbg(f"{host}:{port} not RouterOS")
            return

        entry = {
            "host": host, "port": port, "banner": fp["banner"],
            "version": fp["version"], "vulnerable": fp["vulnerable"],
            "fix": fix_for(fp["version_tuple"]),
            "risk": None, "error": None,
        }

        if fp["vulnerable"] is True:
            entry["risk"] = "CRITICAL"
            with progress["lock"]:
                progress["critical"] += 1
            alert(f"{host}:{port} v{fp['version']} - VULNERABLE (fix: {entry['fix']})")
        elif fp["vulnerable"] is False:
            entry["risk"] = "SAFE"
            with progress["lock"]:
                progress["safe"] += 1
            info(f"{host}:{port} v{fp['version']} - patched")
        else:
            entry["risk"] = "UNKNOWN"
            with progress["lock"]:
                progress["unknown"] += 1
            warn(f"{host}:{port} v{fp['version']} - version undetermined")

        results.append(entry)
    except Exception as exc:
        dbg(f"{host}:{port} worker error: {exc}")
        with progress["lock"]:
            progress["fail"] += 1
    finally:
        if acquired:
            pool.release()

def save_json(results, path, meta):
    payload = {
        "tool": "safedetect",
        "cve": ["CVE-2026-67279", "CVE-2026-86060"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "meta": meta,
        "results": results,
    }
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, default=str)
        ok(f"JSON report: {path}")
    except IOError as exc:
        bad(f"cannot write JSON: {exc}")

def save_csv(results, path):
    fields = ["host", "port", "version", "vulnerable", "risk", "fix", "error"]
    try:
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            for r in results:
                w.writerow({k: r.get(k, "") for k in fields})
        ok(f"CSV report: {path}")
    except IOError as exc:
        bad(f"cannot write CSV: {exc}")

def save_html(results, path, meta):
    rows = []
    for r in results:
        risk = r.get("risk", "UNKNOWN")
        cls = "crit" if risk == "CRITICAL" else ("safe" if risk == "SAFE" else "")
        rows.append(
            f"<tr class='{cls}'>"
            f"<td>{html.escape(str(r.get('host', '')))}</td>"
            f"<td>{html.escape(str(r.get('port', '')))}</td>"
            f"<td>{html.escape(str(r.get('version', '')))}</td>"
            f"<td>{html.escape(str(risk))}</td>"
            f"<td>{html.escape(str(r.get('fix', '') or ''))}</td>"
            f"<td>{html.escape(str(r.get('error', '') or ''))}</td>"
            f"</tr>"
        )
    doc = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>safedetect report</title>"
        "<style>body{font-family:Arial;background:#0d1117;color:#e6edf3;padding:24px}"
        "h1{color:#58a6ff}table{border-collapse:collapse;width:100%;margin-top:20px}"
        "td,th{border:1px solid #30363d;padding:8px;font-size:13px;vertical-align:top}"
        "tr.crit{background:#3d1d1d}tr.safe{background:#1d3d1d}"
        ".meta{color:#8b949e;margin-bottom:16px}</style></head><body>"
        f"<h1>safedetect — CVE-2026-67279 + CVE-2026-86060</h1>"
        f"<div class='meta'>generated {html.escape(meta.get('generated_at', ''))} · "
        f"targets {meta.get('total', 0)} · critical {meta.get('critical', 0)}</div>"
        "<table><thead><tr><th>host</th><th>port</th><th>version</th>"
        "<th>risk</th><th>fix</th><th>error</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></body></html>"
    )
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(doc)
        ok(f"HTML report: {path}")
    except IOError as exc:
        bad(f"cannot write HTML: {exc}")

def summary(results, elapsed):
    total = len(results)
    critical = sum(1 for r in results if r.get("risk") == "CRITICAL")
    safe = sum(1 for r in results if r.get("risk") == "SAFE")
    unknown = sum(1 for r in results if r.get("risk") == "UNKNOWN")
    print()
    print(f"{cyan}{'=' * 72}{rst}")
    print(f"  {bold}summary{rst}")
    print(f"{cyan}{'=' * 72}{rst}")
    print(f"  elapsed     : {elapsed:.1f}s")
    print(f"  scanned     : {total}")
    print(f"  {red}critical    : {critical}{rst}")
    print(f"  {green}safe        : {safe}{rst}")
    print(f"  {yellow}unknown     : {unknown}{rst}")
    if critical:
        print()
        print(f"  {red}{bold}vulnerable targets{rst}")
        for r in results:
            if r.get("risk") == "CRITICAL":
                fix = r.get("fix") or "upgrade"
                print(f"    {white}{r['host']}:{r['port']}{rst} v{r.get('version', '?')} → fix: {fix}")
    print(f"{cyan}{'=' * 72}{rst}")

def recommendations():
    print()
    print(f"{cyan}{'=' * 72}{rst}")
    print(f"  {bold}recommendations{rst}")
    print(f"{cyan}{'=' * 72}{rst}")
    print(f"  {yellow}[IMMEDIATE]{rst} Upgrade RouterOS to 6.49.21 / 7.23.4 / 7.24.2 / 7.25beta3")
    print(f"  {yellow}[IMMEDIATE]{rst} Disable SSH on WAN interface if not required")
    print(f"  {yellow}[HIGH]{rst}      Restrict SSH access to trusted management networks")
    print(f"  {yellow}[HIGH]{rst}      Monitor logs for 'login failure for user -2'")
    print(f"  {yellow}[HIGH]{rst}      Audit user list for unexpected 'ops' account")
    print(f"  {yellow}[MEDIUM]{rst}    Block known IoC IPs: 82.192.72.4, 103.102.31.18")
    print(f"  {yellow}[MEDIUM]{rst}    Enable RouterOS logging for SSH auth events")
    print(f"  {yellow}[LOW]{rst}       Review firewall rules for unexpected SSH exposure")
    print(f"{cyan}{'=' * 72}{rst}")

def collect(args):
    targets = []
    if args.target:
        t = args.target.strip()
        if "/" in t:
            try:
                net = ipaddress.ip_network(t, strict=False)
            except ValueError:
                raise ValueError(f"invalid CIDR: {t}")
            if net.num_addresses > 4096:
                hosts = list(net.hosts())[:4096]
            else:
                hosts = list(net.hosts())
            targets.extend(str(h) for h in hosts)
        else:
            targets.append(t)
    if args.file:
        if not os.path.isfile(args.file):
            raise ValueError(f"file not found: {args.file}")
        with open(args.file, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#"):
                    targets.append(line.split()[0])
    seen, out = set(), []
    for t in targets:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out

def main():
    global stealth, pool, throttle

    if len(sys.argv) == 1:
        print(banner)
        print(f"{cyan}usage:{rst}")
        print(f"  python3 safedetect.py --target 192.168.88.1")
        print(f"  python3 safedetect.py --target 10.0.0.0/24 --output report.json")
        print(f"  python3 safedetect.py --file targets.txt --threads 20")
        print()
        print(f"{cyan}options:{rst}")
        print(f"  --target HOST|CIDR     target address or network")
        print(f"  --file FILE            file with targets (one per line)")
        print(f"  --port N               SSH port (default 22)")
        print(f"  --threads N            workers (default 20)")
        print(f"  --timeout SEC          per-connection timeout (default 10)")
        print(f"  --rate-limit RPS       max connections per second")
        print(f"  --pool-size N          connection pool size (default 64)")
        print(f"  --proxy URL            SOCKS5/SOCKS4/HTTP proxy")
        print(f"  --tor                  use Tor proxy (socks5://127.0.0.1:9050)")
        print(f"  --stealth              enable stealth mode (jitter)")
        print(f"  --stealth-delay A,B    stealth delay range (default 0.05,0.75)")
        print(f"  --output FILE          report path (.json / .csv / .html)")
        print(f"  -v, --verbose          verbose output")
        print()
        print(f"  {dim}This tool is detection only. It never authenticates, never rekeys,{rst}")
        print(f"  {dim}never opens a channel, and never swaps policy masks.{rst}")
        print()
        return 0

    parser = argparse.ArgumentParser(prog="safedetect", add_help=False)
    parser.add_argument("--target")
    parser.add_argument("--file")
    parser.add_argument("--port", type=int, default=22)
    parser.add_argument("--threads", type=int, default=20)
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--rate-limit", type=float, default=0.0)
    parser.add_argument("--pool-size", type=int, default=64)
    parser.add_argument("--proxy")
    parser.add_argument("--tor", action="store_true")
    parser.add_argument("--stealth", action="store_true")
    parser.add_argument("--stealth-delay", default="0.05,0.75")
    parser.add_argument("--output")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("-h", "--help", action="help", default=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.verbose:
        sys._verbose = True
        log.setLevel(logging.DEBUG)

    if args.port < 1 or args.port > 65535:
        bad(f"invalid port {args.port}")
        return 1
    if args.timeout <= 0:
        bad(f"invalid timeout {args.timeout}")
        return 1
    if args.threads < 1:
        bad(f"invalid threads {args.threads}")
        return 1
    if args.pool_size < 1:
        bad(f"invalid pool size {args.pool_size}")
        return 1

    try:
        smin_s, smax_s = args.stealth_delay.split(",", 1)
        stealth_min = float(smin_s)
        stealth_max = float(smax_s)
    except (ValueError, AttributeError):
        stealth_min, stealth_max = 0.05, 0.75
    if stealth_max < stealth_min:
        stealth_min, stealth_max = stealth_max, stealth_min

    stealth = Stealth(args.stealth, stealth_min, stealth_max)
    pool = Pool(args.pool_size)
    throttle = Rate(args.rate_limit)

    if args.tor:
        if not socks_available:
            bad("Tor requires PySocks: pip install pysocks")
            return 1
        if not args.proxy:
            args.proxy = "socks5://127.0.0.1:9050"
        info("Tor proxy enabled: socks5://127.0.0.1:9050")
    elif args.proxy:
        if not socks_available:
            bad("proxy requires PySocks: pip install pysocks")
            return 1
        info(f"proxy enabled: {args.proxy}")

    try:
        targets = collect(args)
    except ValueError as exc:
        bad(str(exc))
        return 1

    if not targets:
        bad("no targets provided; use --target or --file")
        return 1

    info(f"loaded {len(targets)} target(s)")

    results = []
    started = time.time()
    progress = {
        "critical": 0, "safe": 0, "unknown": 0,
        "fail": 0, "skip": 0,
        "lock": threading.Lock(),
    }

    try:
        if len(targets) == 1:
            worker(targets[0], args, results, progress)
        else:
            workers = max(1, min(args.threads, len(targets)))
            with ThreadPoolExecutor(max_workers=workers) as tpool:
                futures = {tpool.submit(worker, t, args, results, progress): t for t in targets}
                try:
                    for _ in as_completed(futures):
                        pass
                except KeyboardInterrupt:
                    warn("interrupted, cancelling pending workers")
                    for f in futures:
                        f.cancel()
    finally:
        try:
            pool.shutdown()
        except Exception:
            pass

    elapsed = time.time() - started
    summary(results, elapsed)
    recommendations()

    if args.output:
        meta = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "total": len(results),
            "critical": sum(1 for r in results if r.get("risk") == "CRITICAL"),
        }
        lower = args.output.lower()
        if lower.endswith(".json"):
            save_json(results, args.output, meta)
        elif lower.endswith(".csv"):
            save_csv(results, args.output)
        elif lower.endswith(".html"):
            save_html(results, args.output, meta)
        else:
            save_json(results, args.output, meta)

    return 0 if not any(r.get("risk") == "CRITICAL" for r in results) else 2

if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        warn("interrupted")
        sys.exit(130)
    except Exception as exc:
        bad(f"fatal: {exc}")
        sys.exit(1)
