"""One-time Cloudflare setup with an API token: zone, Pages project, custom domains, DNS records.
Writes tools/cloudflare_status.json. With --account-id it only prints the account id (used by the deploy step)."""
import json, os, sys, urllib.request, urllib.error
from pathlib import Path

API = "https://api.cloudflare.com/client/v4"
TOKEN = os.environ.get("CLOUDFLARE_API_TOKEN", "")
DOMAIN, PROJECT = "zeshave.co.il", "zeshave"
OUT = Path(__file__).resolve().parent / "cloudflare_status.json"


def cf(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read())
        except Exception:
            return {"success": False, "errors": [{"code": e.code, "message": "http error"}]}


def account_id():
    if os.environ.get("CLOUDFLARE_ACCOUNT_ID"):
        return os.environ["CLOUDFLARE_ACCOUNT_ID"]
    res = cf("GET", "/accounts?per_page=5")
    accts = res.get("result") or []
    return accts[0]["id"] if accts else ""


def main():
    st = {"steps": []}
    def note(name, res):
        st["steps"].append({"step": name, "ok": res.get("success"), "errors": res.get("errors")})
    acc = account_id()
    st["account_found"] = bool(acc)
    if not acc:
        OUT.write_text(json.dumps(st, indent=1)); return
    # zone
    z = cf("GET", f"/zones?name={DOMAIN}")
    zone = (z.get("result") or [None])[0]
    if not zone:
        res = cf("POST", "/zones", {"name": DOMAIN, "account": {"id": acc}, "type": "full"})
        note("create zone", res)
        zone = res.get("result")
    if zone:
        st["zone_status"] = zone.get("status")
        st["name_servers"] = zone.get("name_servers")
    # pages project
    p = cf("GET", f"/accounts/{acc}/pages/projects/{PROJECT}")
    if not p.get("success"):
        note("create pages project", cf("POST", f"/accounts/{acc}/pages/projects", {"name": PROJECT, "production_branch": "main"}))
    # custom domains on the project
    have = {d.get("name"): d.get("status") for d in (cf("GET", f"/accounts/{acc}/pages/projects/{PROJECT}/domains").get("result") or [])}
    for name in (DOMAIN, "www." + DOMAIN):
        if name not in have:
            note(f"add domain {name}", cf("POST", f"/accounts/{acc}/pages/projects/{PROJECT}/domains", {"name": name}))
    st["domains"] = {d.get("name"): d.get("status") for d in (cf("GET", f"/accounts/{acc}/pages/projects/{PROJECT}/domains").get("result") or [])}
    # DNS: both names point at the Pages project
    if zone:
        recs = cf("GET", f"/zones/{zone['id']}/dns_records?per_page=100").get("result") or []
        names = {r["name"] for r in recs}
        for name in (DOMAIN, "www." + DOMAIN):
            if name not in names:
                note(f"dns {name}", cf("POST", f"/zones/{zone['id']}/dns_records",
                                      {"type": "CNAME", "name": name, "content": f"{PROJECT}.pages.dev", "proxied": True}))
        st["dns"] = sorted(r["name"] + " " + r["type"] for r in (cf("GET", f"/zones/{zone['id']}/dns_records?per_page=100").get("result") or []))
    OUT.write_text(json.dumps(st, indent=1, ensure_ascii=False))
    print(json.dumps(st, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    if "--account-id" in sys.argv:
        print(account_id())
    else:
        main()
