import sys, json, subprocess
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
from ali import Ali
a = Ali()
res = a.search("vegetable chopper", page_size=50)
urls = [r.get("product_video_url") for r in res if r.get("product_video_url")]
print("RESULT found", len(urls))
for u in urls[:4]:
    print("RESULT url", u)
    u2 = "https:" + u if u.startswith("//") else u
    r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code} %{size_download} %{time_total}", "--max-time", "20", "-A", "Mozilla/5.0", u2], capture_output=True, text=True)
    print("RESULT get", r.stdout, r.returncode)
