"""Real notices, read by the product and judged by a person, on this computer only.

Everything measured so far was written for the purpose (docs/evaluation/README.md). This is
for the real thing: put the files as the office sends them (PDF, photo, or the text as .txt)
into a folder outside the repository, start the product with the model, and

    LLM_MODE=local LLM_MODEL_LOCAL=gemma4:12b-it-qat bash scripts/start_demo.sh
    python scripts/read_real_notices.py <folder>

It sends each file the way an applicant would and writes two files into the same folder:
``對照.html``, a page that shows each thing the product says beside the notice and asks
whether it is right (the period, which claims, each reason, each plain sentence, each sentence
it took away), and ``讀到的內容.json``. 「複製結果」 on the page gives the counts without a word
of the notice; those may leave the folder, the rest should not.

Only a gateway on this computer is accepted. A real notice may be about an invention that
nobody knows yet.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.load_notices import sign_in  # noqa: E402
from scripts.make_reading_sheet import Card, marked, page, tidy  # noqa: E402

CASE = "CASE-MY-001"
KINDS = (".pdf", ".jpg", ".jpeg", ".png", ".txt")
_NOTICE = {
    "office_action": "審查意見通知函",
    "rejection_decision": "核駁審定書",
    "reexam_decision": "再審查核駁審定書",
    "unknown": "讀不出是哪一種公文",
}


def text_of(client: httpx.Client, auth: dict, file: Path) -> tuple[str, list[str]]:
    if file.suffix.lower() == ".txt":
        return file.read_text(encoding="utf-8-sig"), []
    mime = mimetypes.guess_type(file.name)[0] or ""
    reply = client.post(
        "/v1/oa/upload", headers={**auth, "X-Case-Id": CASE}, files={"file": (file.name, file.read_bytes(), mime)}
    )
    if reply.status_code != 200:
        raise RuntimeError(f"{reply.status_code} {reply.text[:300]}")
    said = reply.json()
    return said["extracted_text"], said["warnings"]


def explained(client: httpx.Client, auth: dict, text: str) -> dict:
    """The whole answer: the first line, and over it what the later ones carry."""
    body = {"oa_text": text, "case_id": CASE, "target_patent_no": "TW000000000", "audience": "inventor"}
    answer: dict = {}
    with client.stream("POST", "/v1/oa/explain", json=body, headers=auth) as reply:
        if reply.status_code != 200:
            raise RuntimeError(f"{reply.status_code} {reply.read().decode()[:300]}")
        for line in reply.iter_lines():
            step = json.loads(line)
            if "error" in step:
                raise RuntimeError(step["error"])
            if "done" in step:
                return answer
            plain = {**answer.get("plain_explanation", {}), **step.pop("plain_explanation", {})}
            answer = {**answer, **step, "plain_explanation": plain}
    raise RuntimeError("the answer broke off")


def _claims(numbers: list[int]) -> str:
    return "、".join(map(str, numbers)) or "沒有"


def cards(name: str, text: str, answer: dict) -> list[Card]:
    """What a person has to judge, the facts first."""
    said, due = answer["plain_explanation"], answer.get("deadline_summary") or {}
    whole = f"<details><summary>整份原文</summary>{'<br>'.join(map(tidy, text.splitlines()))}</details>"
    period = f"{said['stated_months']} 個月" if said.get("stated_months") else ""
    period = period or (f"{said['stated_days']} 日" if said.get("stated_days") else "沒有讀到")
    sent = due.get("mailing_date") or "沒有讀到"
    out = [
        Card(
            "期限",
            name,
            "哪一種公文、幾個月內要回、哪一天發的",
            f"{_NOTICE[said['notice_type']]}。期間：{period}。發文日：{sent}。",
            (tidy(said["period_quote"]) if said.get("period_quote") else "") + whole,
        ),
        Card(
            "請求項",
            name,
            "被質疑的是哪幾項",
            f"一共 {said.get('total_claims') or '（沒讀到）'} 項。有意見的：{_claims(said['challenged_claims'])}。"
            f"說沒問題的：{_claims(said['unchallenged_claims'])}。提醒沒讀到的：{_claims(said.get('unread_claims') or [])}。",
            whole,
        ),
    ]
    objections = said["objections"]
    for n, o in enumerate(objections, 1):
        laws = "、".join(o["laws"]) or "沒有讀到法條"
        out.append(Card("理由", name, f"第 {n} 點意見", f"請求項 {_claims(o['claims'])}：{laws}", tidy(o["text"])))
    for i in said["issues"]:
        out.append(Card("句子", name, f"請求項 {_claims(i['claims'])}", i["plain"], marked(text, i["quote"])))
    for r in said["removed"]:
        at = r.get("objection")
        original = tidy(objections[at]["text"]) if at is not None else whole
        out.append(Card("刪掉的", name, f"程式把這一句刪了（{r['reason']}）。刪得對嗎？", r["plain"], original))
    return out


def read_folder(client: httpx.Client, folder: Path) -> tuple[list[dict], list[Card]]:
    rows, sheet = [], []
    files = sorted(f for f in folder.iterdir() if f.suffix.lower() in KINDS)
    for file in files:
        auth = {"Authorization": f"Bearer {sign_in(client)}"}
        started = time.monotonic()
        try:
            text, warnings = text_of(client, auth, file)
            answer = explained(client, auth, text)
        except (httpx.HTTPError, RuntimeError, UnicodeError) as exc:
            rows.append({"file": file.name, "failed": str(exc)[:300]})
            print(f"{file.name}: {exc}", flush=True)
            continue
        said = answer["plain_explanation"]
        seconds = round(time.monotonic() - started, 1)
        rows.append({"file": file.name, "seconds": seconds, "warnings": warnings, "text": text, "answer": answer})
        sheet += cards(file.stem, text, answer)
        print(
            f"{file.name}: {len(said['objections'])} 點意見，{len(said['issues'])} 句，刪掉 {len(said['removed'])} 句，{seconds} 秒",
            flush=True,
        )
    return rows, sheet


def _allowed(folder: Path, gateway: str) -> None:
    if folder.resolve().is_relative_to(ROOT):
        sys.exit("請把真實的通知函放在專案資料夾外面，免得被一起上傳。")
    if urlsplit(gateway).hostname not in ("127.0.0.1", "localhost", "::1"):
        sys.exit("只能用這台電腦上的服務：通知函裡可能是還沒公開的發明。")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--gateway", default="http://127.0.0.1:8010")
    args = ap.parse_args(argv)
    _allowed(args.folder, args.gateway)
    with httpx.Client(base_url=args.gateway, timeout=httpx.Timeout(1800, connect=10)) as client:
        rows, sheet = read_folder(client, args.folder)
    if not rows:
        sys.exit(f"{args.folder} 裡沒有通知函（{'、'.join(KINDS)}）")
    (args.folder / "讀到的內容.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (args.folder / "對照.html").write_text(page(sheet, args.folder.name), encoding="utf-8")
    print(f"{len(sheet)} 格要看：{args.folder / '對照.html'}")
    return 1 if any("failed" in r for r in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
