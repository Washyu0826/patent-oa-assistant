"""Is this installation as closed as it should be, and does it work?

Run it on the host after installing and after every update (ops/README.md):

    python3 scripts/check_installation.py [--out result.json]

It asks from outside, like a visitor and like somebody who means harm, and it looks into the
containers of compose.onehost.yml. It opens an account of its own for this and disables it at
the end. Needs Python 3.9 and nothing else. Exit code 0: everything passed.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import secrets
import socket
import ssl
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import warnings
import zlib

CANARY = "檢查用發明" + secrets.token_hex(6)  # stands in the notice, and afterwards nowhere
NOTICE = f"""經濟部智慧財產局　審查意見通知函
受文者：林大川　君
發文日期：中華民國 116 年 3 月 2 日
主旨：第 115999042 號專利申請案經審查有說明一所述情事，請於文到次日起 3 個月內提出申復說明或修正。
說明：
一、本案發明名稱為「{CANARY}」，經審查有下列不予專利之情事：
(一) 本案請求項 1 有不符專利法第 22 條第 2 項之情形。
引證一已揭露請求項 1 之殼體與感測模組；引證二已揭露無線傳輸模組。該發明所屬技術領域中具有通常知識者依引證一及引證二之組合即可輕易完成請求項 1 之發明，不具進步性。
(二) 本案請求項 2 之記載不明確，不符專利法第 26 條第 2 項之規定。
"""

results: list[dict] = []


def check(what: str, ok: bool | None, detail: str = "") -> None:
    results.append({"what": what, "ok": ok, "detail": detail})
    print({True: "  通過  ", False: "✗ 沒過  ", None: "  略過  "}[ok] + what + (f"（{detail}）" if detail else ""))


# --- the containers -------------------------------------------------------------


def compose(*words: str, stdin: str | None = None, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", "compose", *words],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def inside(service: str, code: str, *args: str, timeout: int = 120) -> str:
    """What a piece of Python prints in the container of ``service``."""
    done = compose("exec", "-T", service, "python", "-c", code, *args, timeout=timeout)
    return done.stdout.strip() if done.returncode == 0 else f"error: {done.stderr.strip()[-200:]}"


CONNECT = """
import socket, sys
for place in sys.argv[1:]:
    host, port = place.rsplit(":", 1)
    try: socket.create_connection((host, int(port)), 4); print("open"); break
    except OSError: pass
else: print("closed")
"""
OUTSIDE = ("1.1.1.1:443", "8.8.8.8:53", "9.9.9.9:53")
RESOLVE = """
import socket
try: socket.getaddrinfo("example.com", 443); print("open")
except OSError: print("closed")
"""
WRITE = """
import os
def can(path):
    try: open(path, "w").close(); os.remove(path); return True
    except OSError: return False
print(os.getuid(), can("/app/x"), can("/app/backend/x"), can("/usr/local/bin/x"))
"""
FIND = """
import pathlib, sys
said = sys.argv[1].encode()
for root in sys.argv[2:]:
    for p in pathlib.Path(root).rglob("*"):
        try:
            if p.is_file() and said in p.read_bytes(): print(p)
        except OSError: pass
"""
SEES_NOTICES = ("gateway", "ai_engine", "reader")
KEYS = ("JWT_SECRET", "AUDIT_HMAC_KEY", "MAPPING_ENCRYPTION_KEY", "INTERNAL_TOKEN", "METRICS_TOKEN")


def the_way_out() -> None:
    if inside("caretaker", CONNECT, *OUTSIDE) != "open":
        check("看得到通知函的程式連不到外面", None, "這台主機自己也沒有連外，無法分辨")
        return
    for service in SEES_NOTICES:
        said = inside(service, CONNECT, *OUTSIDE), inside(service, RESOLVE)
        check(f"{service} 連不到外面，也查不到外面的名字", said == ("closed", "closed"), "" if said == ("closed", "closed") else str(said))
    any_way = " || ".join(f"timeout 5 bash -c '</dev/tcp/{place.replace(':', '/')}'" for place in OUTSIDE)
    check("模型連不到外面", compose("exec", "-T", "ollama", "sh", "-c", f"{any_way} || echo closed").stdout.strip() == "closed")


def the_walls_inside() -> None:
    address = {"gateway": inside("gateway", "import socket; print(socket.gethostbyname(socket.gethostname()))")}
    others = inside("reader", CONNECT, "gateway:8010", f"{address['gateway']}:8010", "ollama:11434", "web:8080")
    check("讀檔程式碰不到閘道、模型和網頁伺服器", others == "closed")
    check("只有 AI 引擎碰得到讀檔程式", inside("ai_engine", CONNECT, "reader:8012") == "open" and inside("gateway", CONNECT, "reader:8012") == "closed")
    env = {s: inside(s, "import json, os; print(json.dumps(dict(os.environ)))") for s in SEES_NOTICES}
    env = {s: json.loads(text) for s, text in env.items()}
    has = {s: [k for k in KEYS if env["gateway"][k] in env[s].values()] for s in ("ai_engine", "reader")}
    check("登入、稽核和遮蔽對照的金鑰，AI 引擎拿不到", not set(has["ai_engine"]) & set(KEYS[:3]), " ".join(has["ai_engine"]))
    check("讀檔程式一把金鑰都沒有", not has["reader"], " ".join(has["reader"]))
    for service in (*SEES_NOTICES, "caretaker"):
        said = inside(service, WRITE).split()
        check(f"{service} 不是管理者，也改不了自己的程式", said[0] != "0" and said[1:] == ["False"] * 3, "" if said[1:] == ["False"] * 3 else " ".join(said))


def the_open_ports() -> str:
    """Returns the address of the site."""
    rows = [json.loads(line) for line in compose("ps", "--format", "json").stdout.splitlines() if line.startswith("{")]
    ports = {(r["Service"], p["URL"], p["PublishedPort"]) for r in rows for p in r.get("Publishers") or [] if p["PublishedPort"]}
    others = sorted({s for s, _, _ in ports} - {"web", "web-tls"})
    check("只有網頁伺服器開埠", bool(ports) and not others, " ".join(others))
    check("沒加密的埠只有這台主機自己連得到", all(url in ("127.0.0.1", "::1") for s, url, _ in ports if s == "web"))
    local = next(port for s, _, port in ports if s == "web")
    tls = {target["TargetPort"]: target["PublishedPort"] for r in rows if r["Service"] == "web-tls" for target in r["Publishers"] or [] if target["PublishedPort"]}
    if tls:
        the_encryption(tls[8443], tls[8081])
    else:
        check("其他電腦用加密連線進來", None, "還沒放憑證，現在只有這台主機進得來")
    return f"http://127.0.0.1:{local}"


def the_encryption(https: int, http: int) -> None:
    any_name = ssl.create_default_context()
    any_name.check_hostname, any_name.verify_mode = False, ssl.CERT_NONE
    with urllib.request.urlopen(f"https://127.0.0.1:{https}/", timeout=10, context=any_name) as page:
        check("加密連線可用，並要求瀏覽器以後都加密", page.status == 200 and "max-age" in (page.headers["Strict-Transport-Security"] or ""))
    old = ssl.create_default_context()
    old.check_hostname, old.verify_mode = False, ssl.CERT_NONE
    old.set_ciphers("ALL:@SECLEVEL=0")
    with warnings.catch_warnings():  # old is the point here
        warnings.simplefilter("ignore", DeprecationWarning)
        old.minimum_version, old.maximum_version = ssl.TLSVersion.TLSv1, ssl.TLSVersion.TLSv1_1
    try:
        old.wrap_socket(socket.create_connection(("127.0.0.1", https), 10)).close()
        refused, why = False, ""
    except ssl.SSLError as e:  # anything else: this computer itself cannot speak it any more
        refused, why = (True, "") if "PROTOCOL_VERSION" in (e.reason or "") else (None, str(e.reason))
    check("舊的加密方式（TLS 1.1）進不來", refused, why)
    status, _, headers = ask(f"http://127.0.0.1:{http}/letter")
    check("沒加密的網址會轉到加密的", status == 301 and headers["Location"].startswith("https://"))


# --- the site ---------------------------------------------------------------------


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


_open = urllib.request.build_opener(_Stay).open


def ask(url: str, body=None, token: str = "", **headers: str):
    """Status, body and headers of one request; ``body`` is JSON unless it is bytes."""
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None and not isinstance(body, bytes):
        body = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers={k.replace("_", "-"): v for k, v in headers.items()})
    try:
        with _open(req, timeout=600) as r:
            return r.status, r.read().decode("utf-8", "replace"), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), e.headers
    except (ConnectionError, urllib.error.URLError) as e:  # cut off while still sending
        return 0, repr(e), {}


def form(name: str, data: bytes, kind: str) -> tuple[bytes, dict]:
    line = secrets.token_hex(16)
    head = f'--{line}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: {kind}\r\n\r\n'
    return head.encode() + data + f"\r\n--{line}--\r\n".encode(), {"Content_Type": f"multipart/form-data; boundary={line}"}


def pdf(text: str) -> bytes:
    """A PDF with one page of text."""
    to_unicode = b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapType 2 def 1 begincodespacerange <0000> <FFFF> endcodespacerange 1 beginbfrange <0000> <FFFF> <0000> endbfrange endcmap end end"
    rows = "".join(f"<{row.encode('utf-16-be').hex()}> Tj T* " for row in text.splitlines())
    page = f"BT /F 10 Tf 40 800 Td 16 TL {rows}ET".encode()
    parts = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 2400 842]/Contents 4 0 R/Resources<</Font<</F 5 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(page), page),
        b"<</Type/Font/Subtype/Type0/BaseFont/X/Encoding/Identity-H/DescendantFonts[6 0 R]/ToUnicode 7 0 R>>",
        b"<</Type/Font/Subtype/CIDFontType2/BaseFont/X/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>/FontDescriptor 8 0 R/DW 1000>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(to_unicode), to_unicode),
        b"<</Type/FontDescriptor/FontName/X/Flags 4/FontBBox[0 0 1000 1000]/ItalicAngle 0/Ascent 800/Descent -200/CapHeight 700/StemV 80>>",
    ]
    out, places = b"%PDF-1.7\n", []
    for number, part in enumerate(parts, 1):
        places.append(len(out))
        out += b"%d 0 obj%s\nendobj\n" % (number, part)
    table = b"".join(b"%010d 00000 n \n" % place for place in places)
    return out + b"xref\n0 %d\n0000000000 65535 f \n%strailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(parts) + 1, table, len(parts) + 1, len(out))


# A picture of one line of print: 請求項 1 不具進步性
PHOTO = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAcwAAABkAQAAAAAjmD0cAAADQElEQVR42u2Yv4skRRTHP9XbOoO3u7NG3okwDcaChgtCj5gYXmAo"
    "smJieIGBgdK1YnDhhpftguaK3B/QAwe7wcIMB8bXp3KjoDDjLlzPXE1/Dbp7pmemx2AvMeiK6sf71ve9b716XbQRN2wTjxu3BtpA"
    "G2gDbaANtIE20JeGzl6GVT3gLK41ybgeAv8AQ/5Yg5Zvp7swN+YgfxYZY3yMMcGL/2L1i8GX5ex11cS318CQ9dByh7/x+gHwKce3"
    "smgMJ9BRFjpCCS8m3cr63f188GYxObUA9PKRSZKgNE83WHeyMAF8vk6BQoustLnXBpAJ1s5SkqQslAW6Tk5S8rkkOUmh1NUTy44G"
    "Y7oaXI1UtvF6Ssg3ljcsgAP6xkDurlFSd67y+r1Ip+ViO494YXR67opQ/77jb0/EKKsuhRKTVjkzdxus/dezcDOTxst0KprLRiNX"
    "w5ousypvZWidxa5G7XXWcAz8BTNbhcalTP5nh+3Jex3j0d6Uaer1gz1ILRwv/NgrO78srF+Ja+9r244nKw5bm8vEt93ztKOJMryT"
    "DWhLSvyYZ1WF9fZZ0amkYbCh8AGwk6QfrVzT3r2i16t4sumwMRY7f7cKdfbj6tlkkHjVXSoK03PVBf5kL1fYWYAX8FNtgQkzCIyl"
    "ovAzdgv32k8P20zhYJfjO+26RHQHK5te4MW5wpCXJru1mKatlRw+weRFpZV0z1N+RwFEo3Rd4b4HQ7+67TyAryoZebGi9BrrIy9m"
    "WSxdDJ8s76BOyOoc7sRhBg9MAmflwhTYX9rNjnBbPxwK+ALulwp7wGuTvjG/EgOprVz9deisx/u4RVbsLuvzwdND/1Ze/mugfY+p"
    "5R0u+s9VCakjKcMCPvs/bGV9DO3eOZfDlSrHEIjkQA9qoQozLuHV5DaPHlaXZ/ZnlKs+C9YrkCTF+1EWnepUp8q6iTSmJelKUqIk"
    "ch9IkmJJA9XW4SPgiCy4XT2+73nrzP0YAJMPqWMdXEYuUtKVNFbWXbK6jtSaODAZoaQB7CxYC6islISS+lKnWLuSxpH025VidtRS"
    "PXSuuJgYSU+W0Kmkq+eL8DRYdjU22/+GXO/e+G/IbvNaa6ANtIE20P819F93kOEAYaqSZwAAAABJRU5ErkJggg=="
)


def giant_png(side: int = 30_000) -> bytes:
    """A small file that says it is a picture of ``side`` by ``side`` dots."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    pack = zlib.compressobj(9)
    dots = b"".join(pack.compress(bytes(side + 1)) for _ in range(side)) + pack.flush()
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 0, 0, 0, 0)) + chunk(b"IDAT", dots) + chunk(b"IEND", b"")


def forged_token(key: str, algorithm: str) -> str:
    def part(x) -> str:
        return base64.urlsafe_b64encode(json.dumps(x).encode()).rstrip(b"=").decode()

    now = int(time.time())
    head = part({"alg": algorithm, "typ": "JWT"}) + "." + part({"sub": "admin", "role": "it_admin", "tenant_id": "tenant_org", "typ": "session", "iss": "patentmind-gateway", "aud": "patentmind-api", "iat": now, "nbf": now, "exp": now + 900, "jti": "x"})
    sign = hmac.new(key.encode(), head.encode(), hashlib.sha256).digest() if algorithm != "none" else b""
    return head + "." + base64.urlsafe_b64encode(sign).rstrip(b"=").decode()


def nobody_comes_in(site: str, guests: bool) -> None:
    api = f"{site}/api/v1"
    demo = [ask(f"{api}/auth/login", {"user_id": u, "password": f"demo-{u}"})[0] for u in ("alice", "carol", "audit_dave")]
    check("印在原始碼裡的示範帳號進不來", demo == [401] * 3, "" if demo == [401] * 3 else str(demo))
    status = ask(f"{api}/auth/guest", {})[0]
    check("沒有帳號進不來" if not guests else "免帳號進來（設定裡打開的）", status == (200 if guests else 404), "" if status in (200, 404) else str(status))
    word = [
        ask(f"{api}/quota", X_User_Id="admin", X_Tenant_Id="tenant_org", X_User_Role="it_admin")[0],
        ask(f"{api}/quota", token=forged_token("", "none"))[0],
        ask(f"{api}/quota", token=forged_token("changeme-generate-with-openssl-rand-hex-32", "HS256"))[0],
    ]
    check("自稱是別人、偽造的登入都不算數", word == [401] * 3, "" if word == [401] * 3 else str(word))
    status = ask(f"{site}/api/metrics")[0]
    check("使用數字不對外", status in (401, 403), str(status))
    _, _, headers = ask(site)
    said = headers.get("Content-Security-Policy", ""), headers.get("X-Frame-Options"), headers.get("X-Content-Type-Options")
    check("網頁不執行外來的程式，也不能被別的網站包起來", "script-src 'self'" in said[0] and "unsafe-inline'; img" not in said[0].split("script-src")[1].split(";")[0] and said[1:] == ("DENY", "nosniff"))


def an_applicant(site: str, token: str) -> None:
    api = f"{site}/api/v1"
    limits = {
        "看別人的案件": ask(f"{api}/cases", token=token, X_Case_Id="CASE-2025-001")[0],
        "看稽核紀錄": ask(f"{api}/audit/recent", token=token)[0],
        "要律師用的草稿": ask(f"{api}/oa/analyze", {"oa_text": NOTICE, "case_id": "CASE-MY-001", "target_patent_no": "x", "audience": "attorney"}, token=token)[0],
    }
    check("申請人只能看自己的通知函", set(limits.values()) == {403}, "" if set(limits.values()) == {403} else str(limits))

    def upload(name: str, data: bytes, kind: str) -> tuple[int, str, float]:
        body, headers = form(name, data, kind)
        began = time.monotonic()
        status, answer, _ = ask(f"{api}/oa/upload", body, token=token, X_Case_Id="CASE-MY-001", **headers)
        return status, answer, time.monotonic() - began

    status, answer, took = upload("notice.pdf", pdf(NOTICE), "application/pdf")
    check("PDF 讀得到字", status == 200 and CANARY in answer, f"{took:.1f} 秒" if status == 200 else f"{status} {answer[:120]}")
    status, answer, took = upload("photo.png", PHOTO, "image/png")
    seen = status == 200 and "請求項" in answer
    check("照片讀得到字", seen, f"{took:.1f} 秒" if seen else f"{status} {answer[:200]}")
    bomb = giant_png()
    status, answer, took = upload("photo.png", bomb, "image/png")
    check(f"{len(bomb) / 1e6:.1f} MB 的檔案自稱是 9 億像素的照片，被擋下", 400 <= status < 500, f"{status}，{took:.1f} 秒")
    check("之後還是讀得了檔", upload("notice.pdf", pdf(NOTICE), "application/pdf")[0] == 200)
    status = ask(f"{api}/oa/upload", b"x" * (30 << 20), token=token, Content_Type="multipart/form-data; boundary=x")[0]
    check("過大的上傳被擋下", status in (0, 413), str(status))

    began = time.monotonic()
    ask_for = {"oa_text": NOTICE, "case_id": "CASE-MY-001", "target_patent_no": "TW115999042", "audience": "inventor"}
    status, answer, _ = ask(f"{api}/oa/explain", ask_for, token=token)
    took = f"{time.monotonic() - began:.0f} 秒"
    lines = [json.loads(line) for line in answer.splitlines()] if status == 200 else [{}]
    last_day = (lines[0].get("deadline_summary") or {}).get("statutory_deadline") or ""
    check("算出最後一天", last_day[:10] == "2027-06-02", last_day[:10] or f"{status} {answer[:200]}")
    said = [i["plain"] for line in lines for i in (line.get("plain_explanation") or {}).get("issues", ())]
    check("AI 寫出白話，並且讀到最後", bool(said) and lines[-1] == {"done": True}, took if said else "沒有白話，模型沒有回答")


def nothing_stays() -> None:
    backed_up = compose("exec", "-T", "caretaker", "python", "-m", "backend.gateway.caretaker", "--backup", timeout=600)
    check("備份一次，並且讀得回來", backed_up.returncode == 0, "" if backed_up.returncode == 0 else backed_up.stderr[-200:])
    kept = inside("caretaker", FIND, CANARY, "/app/data", "/backups", timeout=600)
    kept += inside("ai_engine", FIND, CANARY, "/app/data", "/tmp") + inside("gateway", FIND, CANARY, "/tmp") + inside("reader", FIND, CANARY, "/tmp")
    said = compose("logs", "--no-color").stdout
    check("看完不留：硬碟、備份、暫存和日誌都找不到通知函的字", not kept and CANARY not in said, kept or ("日誌裡有" if CANARY in said else ""))
    chain = inside("caretaker", "from backend.gateway import audit; r = audit.writer.verify_global_chain(); print(len(r['broken']), r['verified'])").splitlines()[-1].split()
    check("稽核紀錄沒有被改過", chain[0] == "0", f"{chain[-1]} 列")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", help="also write the results to this JSON file")
    args = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")

    print("埠和加密")
    site = the_open_ports()
    print("容器")
    the_way_out()
    the_walls_inside()
    print("從外面進來")
    guests = inside("gateway", "import os; print(os.environ.get('GUEST_ACCESS_ENABLED', ''))").lower() in ("1", "true", "yes")
    nobody_comes_in(site, guests)
    name = "check-" + secrets.token_hex(3)
    accounts = ("exec", "-T", "gateway", "python", "-m", "backend.gateway.accounts")
    opened = compose(*accounts, "add", name, "--name", "安裝檢查").stdout
    password = opened.split("密碼  ")[1].split()[0]
    print("一位申請人")
    try:
        status, answer, _ = ask(f"{site}/api/v1/auth/login", {"user_id": name, "password": password})
        check("新帳號用拿到的密碼登入", status == 200, "" if status == 200 else answer[:120])
        token = json.loads(answer)["token"]
        an_applicant(site, token)
    finally:
        compose(*accounts, "disable", name)
    check("停用帳號，正在用的登入立刻失效", ask(f"{site}/api/v1/quota", token=token)[0] == 401)
    print("之後")
    looked = compose("exec", "-T", "caretaker", "python", "-m", "backend.gateway.caretaker", "--once")
    check("值班程式看過一遍，一切正常", looked.returncode == 0, "" if looked.returncode == 0 else looked.stderr[-300:].strip())
    nothing_stays()

    failed = [r["what"] for r in results if r["ok"] is False]
    print(f"\n{sum(r['ok'] is True for r in results)} 項通過，{len(failed)} 項沒過，{sum(r['ok'] is None for r in results)} 項略過")
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"date": time.strftime("%Y-%m-%d"), "results": results}, f, ensure_ascii=False, indent=1)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
