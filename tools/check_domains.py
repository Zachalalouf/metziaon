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


ERR = {}
_il_rdap = None


def il_rdap_base():
    """RDAP server for .il from the IANA bootstrap list (None if .il has none)."""
    global _il_rdap
    if _il_rdap is None:
        _il_rdap = ""
        try:
            data = json.loads(urllib.request.urlopen("https://data.iana.org/rdap/dns.json", timeout=20).read())
            for tlds, urls in data.get("services", []):
                if "il" in tlds:
                    _il_rdap = urls[0].rstrip("/") + "/"
        except Exception as e:
            ERR["bootstrap"] = repr(e)[:200]
    return _il_rdap


def il_whois(d):
    for attempt in range(3):
        try:
            s = socket.create_connection(("whois.isoc.org.il", 43), timeout=30)
            s.sendall((d + "\r\n").encode())
            out = b""
            while True:
                b = s.recv(4096)
                if not b:
                    break
                out += b
            s.close()
            t = out.decode("utf-8", "replace").lower()
            if "no data was found" in t or "no match" in t or "not found" in t:
                return True
            if "domain:" in t:
                return False
            ERR[d] = t[:200]
        except Exception as e:
            ERR[d] = repr(e)[:200]
        time.sleep(5 * (attempt + 1))
    return None


def il_free(d):
    base = il_rdap_base()
    if base:
        try:
            urllib.request.urlopen(base + "domain/" + d, timeout=20)
            return False
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return True
            ERR[d + " rdap"] = f"http {e.code}"
        except Exception as e:
            ERR[d + " rdap"] = repr(e)[:200]
    return il_whois(d)


res = {}
for n in names:
    res[n] = {"co.il": il_free(n + ".co.il"), "com": com_free(n + ".com")}
    time.sleep(1.5)
res["_errors"] = ERR
res["_il_rdap"] = _il_rdap
(HERE / "domains_result.json").write_text(json.dumps(res, indent=1), "utf-8")
print(json.dumps(res, indent=1))
