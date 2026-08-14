#!/usr/bin/env python3
"""Drive an OpenBSD autoinstall over a QEMU serial socket.

OpenBSD publishes no cloud image, so a guest has to be installed once from
official install media. The installer is a fixed console conversation, which
this script answers; `vmctl bake` then keeps the installed result, so this
runs once per release rather than once per guest.

Two console details make it necessary rather than merely convenient:

  - The bootloader talks to VGA unless told otherwise, and its `boot>` prompt
    times out after about five seconds. Sleeping past that window boots a
    kernel whose console we cannot see, so the reply has to be driven by
    matching output, not by fixed delays.
  - The response file is fetched over HTTP by the guest, which reaches the
    host at 10.0.2.2 under QEMU user networking.
"""

import argparse
import socket
import sys
import time

# Ordered console exchange. Each step waits for a prompt, then sends a reply;
# a step with no reply is a checkpoint that only waits.
BOOT_PROMPT = "boot>"
INSTALL_PROMPT = "(I)nstall, (U)pgrade, (A)utoinstall or (S)hell?"
RESPONSE_PROMPT = "Response file location?"
DONE_MARKER = "CONGRATULATIONS"


class Console:
    def __init__(self, path, verbose):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(path)
        self.sock.settimeout(1.0)
        self.buf = ""
        self.verbose = verbose
        self.printed = 0

    def _drain(self):
        try:
            chunk = self.sock.recv(65536)
        except socket.timeout:
            return
        if not chunk:
            raise RuntimeError("serial console closed unexpectedly")
        self.buf += chunk.decode("utf-8", "replace")
        if self.verbose:
            # Echo whole lines only, so partial reads do not shred the output.
            tail = self.buf[self.printed:]
            if "\n" in tail:
                complete, _, _ = tail.rpartition("\n")
                for line in complete.splitlines():
                    line = line.rstrip("\r")
                    if line.strip():
                        print(f"  | {line}", flush=True)
                self.printed += len(complete) + 1

    def wait_for(self, needle, timeout):
        deadline = time.monotonic() + timeout
        start = len(self.buf)
        while time.monotonic() < deadline:
            if needle in self.buf[max(0, start - len(needle)):]:
                return
            self._drain()
        raise TimeoutError(f"timed out after {timeout}s waiting for {needle!r}")

    def send(self, text):
        # Serial consoles expect carriage return for Enter.
        self.sock.sendall((text + "\r").encode())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--socket", required=True, help="QEMU serial unix socket")
    ap.add_argument("--url", required=True, help="URL of the response file")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    console = Console(args.socket, verbose=not args.quiet)

    print("waiting for the bootloader prompt", flush=True)
    console.wait_for(BOOT_PROMPT, 120)
    # Redirect the kernel console before the prompt's short timeout expires.
    console.send("set tty com0")
    time.sleep(1)
    console.send("boot")

    print("waiting for the installer", flush=True)
    console.wait_for(INSTALL_PROMPT, 300)
    console.send("A")

    console.wait_for(RESPONSE_PROMPT, 120)
    print(f"pointing the installer at {args.url}", flush=True)
    console.send(args.url)

    print("installing (this takes a few minutes)", flush=True)
    console.wait_for(DONE_MARKER, 2400)
    print("install finished", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (TimeoutError, RuntimeError) as exc:
        print(f"autoinstall: {exc}", file=sys.stderr)
        sys.exit(1)
