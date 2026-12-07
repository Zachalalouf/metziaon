"""Checks whether domains are free: RDAP for .com, the ISOC-IL whois for .co.il. Writes tools/domains_result.json."""
import json, socket, time, urllib.request, urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent
names = [l.strip().lower() for l in (HERE / "domains.txt").read_text().splitlines() if l.strip()]


def com_free(d):
    try:
        urllib.request.urlopen(f"https://rdap.verisign.com/com/v1/domain/{d}", timeout=20)
        return False
    except urllib.error.HTTPError as e:
        return True if e.code == 404 else None
    except Exception:
        return None


def il_free(d):
    try:
        s = socket.create_connection(("whois.isoc.org.il", 43), timeout=20)
        s.sendall((d + "\r\n").encode())
        out = b""
        while True:
            b = s.recv(4096)
            if not b:
                break
            out += b
        s.close()
        t = out.decode("utf-8", "replace").lower()
        if "no data was found" in t or "not found" in t:
            return True
        if "domain:" in t:
            return False
        return None
    except Exception:
        return None


res = {}
for n in names:
    res[n] = {"co.il": il_free(n + ".co.il"), "com": com_free(n + ".com")}
    time.sleep(1.5)
(HERE / "domains_result.json").write_text(json.dumps(res, indent=1), "utf-8")
print(json.dumps(res, indent=1))
