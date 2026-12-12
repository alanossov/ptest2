#!/usr/bin/env python3
"""Read-only inspection of RouterOS user groups, ip service, addresses, firewall."""
import re
import socket
import sys
import time

import paramiko

HOST, PORT = "10.5.0.1", 2222
identity, mask, veof = b"0", b"4294967295", b"\x04"


def main(cmds):
    s = socket.create_connection((HOST, PORT), timeout=10)
    t = paramiko.Transport(s)
    t.banner_timeout = t.auth_timeout = t.channel_timeout = 10
    t.completion_event = None
    t.start_client(timeout=10)
    try:
        t.auth_password("-2", "x")
    except Exception:
        pass
    t.renegotiate_keys()
    try:
        t.is_authenticated = lambda: True
    except Exception:
        pass
    chan = t.open_session(timeout=10)
    chan.get_pty(term="vt100", width=200, height=50)
    chan.invoke_shell()
    time.sleep(0.6)
    chan.send(identity + b"\x00" + mask + b"\x00" + veof + veof)
    buf = b""
    end = time.time() + 12
    while time.time() < end:
        if chan.recv_ready():
            buf += chan.recv(65536)
            if b"\x1b[6n" in buf:
                chan.send(b"\x1b[24;80R")
                buf = buf.replace(b"\x1b[6n", b"", 1)
            if b"] >" in buf:
                break
        time.sleep(0.02)

    def run(cmd, settle=1.2, tmo=18):
        chan.send(cmd.encode() + b"\r")
        b = b""
        end = time.time() + tmo
        while time.time() < end:
            if chan.recv_ready():
                b += chan.recv(65536)
                if b"[Q quit" in b:  # RouterOS pager -> quit it
                    chan.send(b"q")
                    b = b.replace(b"[Q quit", b"")
                if b"] >" in b:
                    break
            time.sleep(0.02)
        time.sleep(settle)
        while chan.recv_ready():
            b += chan.recv(65536)
        x = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]|\x1bZ", "", b.decode(errors="replace"))
        print("\n$ %s\n%s" % (cmd, x))

    for c in cmds:
        run(c)
    t.close()


if __name__ == "__main__":
    main(sys.argv[1:] or [
        "/ip service print",
        "/user group print",
        "/user print detail",
        "/ip address print",
        "/ip firewall filter print where chain=input",
    ])
