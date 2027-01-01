"""A test with people: do they understand a notice better with the explanation than without?

    python scripts/reader_test.py page <out.html>      what a participant opens, one file
    python scripts/reader_test.py score <lines.jsonl>  the lines they hand back, one a person

Everybody reads two fictitious notices and answers six questions about each. One comes as the
office writes it, the other with what the product says about it. Which of them, and which
first, goes by the participant's number, so four people make a round. The words are the
product's: the sentences come from the kept answers of the model (recorded_model.py), labels
and glossary from the page's own files. The layout is simpler, and the comparison table is
left out. How to do it with people, and what it does not show: docs/READER_TEST.md.

The questions and their key are in data/eval/reader_test.json. The page holds no key and sends
nothing: a participant gets one line to hand over, without a name.
"""

from __future__ import annotations

import argparse
import html
import json
import shutil
import statistics
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import eval_plain_explanations  # noqa: E402
from scripts.eval_comparison import _share  # noqa: E402
from scripts.recorded_model import RecordedModel  # noqa: E402

# isort: split

from backend.ai_engine import deadline, explain, notice_text  # noqa: E402

TEST = ROOT / "data/eval/reader_test.json"
TAIPEI = ZoneInfo("Asia/Taipei")


def the_test() -> list[dict]:
    return json.loads(TEST.read_text(encoding="utf-8"))["notices"]


def words_of_the_product() -> dict:
    """The Chinese texts of the applicant's page, from the file the page itself uses."""
    node = shutil.which("node") or sys.exit("reader_test: node was not found")
    said = subprocess.run(
        [node, "--input-type=module", "-e", "import w from './frontend/src/locales/zh-TW/letter.js'; console.log(JSON.stringify(w))"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True,
    )  # fmt: skip
    return json.loads(said.stdout)["letter"]


def claims_in_words(claims: list[int]) -> str:
    """[1, 2, 3, 5] → 「1 到 3、5」."""
    runs: list[list[int]] = []
    for c in sorted(claims):
        if runs and c == runs[-1][-1] + 1:
            runs[-1].append(c)
        else:
            runs.append([c])
    return "、".join(f"{r[0]} 到 {r[-1]}" if len(r) > 2 else "、".join(map(str, r)) for r in runs)


def day(d: date) -> str:
    return f"{d.year - 1911} 年 {d.month} 月 {d.day} 日（星期{'一二三四五六日'[d.weekday()]}）"


def last_day(text: str, served: date) -> date:
    received = datetime.combine(served, datetime.min.time(), tzinfo=TAIPEI)
    found = deadline.calculate_deadline_strict(received, "TW", service_date=served, oa_text=text)
    return date.fromisoformat(str(found["statutory_deadline"])[:10])


def explained(notice_id: str, text: str, served: date, words: dict) -> str:
    """What the product says about the notice, as HTML."""
    esc = html.escape
    with RecordedModel(eval_plain_explanations.ANSWERS):
        work = explain.Explainer(text, "confidential", tables=False)
        for ask in work.questions():
            ask()
        said, _meta = work.so_far()
    if not said.issues:
        sys.exit(f"{notice_id}: no explanation among the kept answers")
    months = said.stated_months
    out = [
        f"<h2>{esc(words['result']['headline'].replace('{{claims}}', claims_in_words(said.challenged_claims)))}</h2>",
        f"<p>{esc(words['result']['status'][said.notice_type])}",
        f"{esc(words['result']['clear'].replace('{{doc}}', '通知函').replace('{{claims}}', claims_in_words(said.unchallenged_claims)))}</p>",
        f'<div class="date"><p>{esc(words["deadline"]["title"])}</p><strong>{day(last_day(text, served))}</strong>',
        f"<p>{day(served)}送達，從隔天開始算第一天，滿 {months} 個月。</p></div>",
        f"<h3>{esc(words['issues']['title'])}</h3><p class=\"small\">{esc(words['issues']['lead'])}</p>",
    ]
    explained_before: set[str] = set()
    for n, objection in enumerate(said.objections):
        ground = objection.grounds[0] if objection.grounds else ""
        term = words["ground"].get(ground)
        name = f"　{esc(term['term'])}" if term else ""
        out.append(f'<section class="card"><p class="claims">請求項 {claims_in_words(objection.claims)}{name}</p>')
        for issue in (i for i in said.issues if i.objection == n):
            about = f'<p class="claims">請求項 {claims_in_words(issue.claims)}</p>' if issue.claims != objection.claims else ""
            quote = esc(notice_text.joined(issue.quote))
            out.append(f'{about}<p class="plain">{esc(issue.plain)}</p><div class="quote"><span>通知函的原文</span>{quote}</div>')
        if term and ground not in explained_before:
            explained_before.add(ground)
            out.append(f'<p class="small"><b>{esc(term["term"])}</b>　{esc(term["text"])}</p>')
        out.append("</section>")
    return "".join(out)


def page() -> str:
    words, texts, rounds = words_of_the_product(), eval_plain_explanations.notices(), []
    for n in the_test():
        text, served = texts[n["id"]]["text"], date.fromisoformat(n["served"])
        rounds.append(
            {
                "id": n["id"],
                "served": day(served),
                "notice": "".join(f"<p>{html.escape(line)}</p>" for line in text.splitlines() if line.strip()),
                "help": explained(n["id"], text, served, words),
                "questions": [{"ask": q["ask"], "options": [*q["options"], "看不出來"]} for q in n["questions"]],
            }
        )
    # 「</script>」 in a text must not end the script.
    return PAGE.replace("__ROUNDS__", json.dumps(rounds, ensure_ascii=False).replace("<", "\\u003c"))


def score(lines: list[dict]) -> dict:
    """``lines``: what the participants handed back. Nobody's line counts twice."""
    people = {line["n"]: line for line in lines}
    if len(people) < len(lines):
        raise SystemExit("two lines with the same number: which one is it?")
    key = {n["id"]: n["questions"] for n in the_test()}
    rounds = [r | {"n": n} for n, p in people.items() for r in p["rounds"]]

    def right(r: dict) -> list[bool]:
        return [a == q["right"] for a, q in zip(r["answers"], key[r["notice"]], strict=True)]

    def side(help_: bool) -> dict:
        of = [r for r in rounds if r["help"] is help_]
        answers = [x for r in of for x in right(r)]
        unseen = sum(a == len(q["options"]) for r in of for a, q in zip(r["answers"], key[r["notice"]], strict=True))
        return {
            "right": _share(sum(answers), len(answers)),
            "could_not_tell": unseen,
            "minutes_median": round(statistics.median(r["seconds"] for r in of) / 60, 1) if of else None,
            "sure_median": statistics.median(r["sure"] for r in of) if of else None,
        }

    pairs = [
        sum(right(next(r for r in p["rounds"] if r["help"]))) - sum(right(next(r for r in p["rounds"] if not r["help"])))
        for p in people.values()
    ]
    by_question = {}
    for k, q in enumerate(next(iter(key.values()))):
        by_question[q["about"]] = {
            name: f"{sum(right(r)[k] for r in of)}/{len(of)}"
            for name, of in (
                ("with", [r for r in rounds if r["help"]]),
                ("without", [r for r in rounds if not r["help"]]),
            )
        }
    return {
        "people": len(people),
        "had_seen_a_notice_before": sum(p["seen_before"] for p in people.values()),
        "with_the_explanation": side(True),
        "the_notice_alone": side(False),
        "people_better_with_it": sum(d > 0 for d in pairs),
        "the_same": sum(d == 0 for d in pairs),
        "better_without": sum(d < 0 for d in pairs),
        "by_question": by_question,
        "found_easier": {w: sum(p["easier"] == w for p in people.values()) for w in ("with", "without", "same")},
        "what_they_did_not_understand": [p["note"] for p in people.values() if p["note"].strip()],
    }


PAGE = """<!doctype html><html lang="zh-Hant-TW"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>看懂通知函</title><style>
:root{--blue:#0066cc;--ink:#1d1d1f;--sub:#6e6e73;--line:#d2d2d7;--wash:#f5f5f7}
*{box-sizing:border-box}body{margin:0;font:17px/1.65 "Microsoft JhengHei","PingFang TC",sans-serif;color:var(--ink);background:#fff}
.narrow{max-width:620px;margin:0 auto;padding:64px 20px}.narrow h1{font-size:34px;line-height:1.3;margin:0 0 16px}
.two{display:grid;grid-template-columns:minmax(0,1fr) 400px;height:100vh}
.doc{overflow:auto;padding:28px 36px 80px;background:var(--wash)}.ask{overflow:auto;padding:28px 24px 48px;border-left:1px solid var(--line)}
.sheet{background:#fff;border-radius:14px;padding:26px 30px;max-width:820px;margin:0 auto 20px}
.paper{font:19px/1.75 "DFKai-SB","標楷體",serif}.paper p{margin:0 0 6px}
.sheet h2{font-size:26px;margin:0 0 6px}.sheet h3{font-size:20px;margin:26px 0 2px}
.date{background:var(--wash);border-radius:12px;padding:14px 18px;margin-top:16px}.date p{margin:0;color:var(--sub);font-size:15px}.date strong{font-size:24px}
.card{border-top:1px solid var(--line);padding:16px 0 4px}.claims{color:var(--blue);font-size:15px;font-weight:600;margin:10px 0 2px}
.plain{font-size:18px;font-weight:600;margin:0 0 6px}.quote{background:var(--wash);border-radius:10px;padding:10px 14px;margin-bottom:14px;font:17px/1.7 "DFKai-SB","標楷體",serif}
.quote span{display:block;font:13px "Microsoft JhengHei",sans-serif;color:var(--sub)}.small{font-size:15px;color:var(--sub)}
fieldset{border:0;padding:0;margin:0 0 22px}legend{font-weight:600;padding:0;margin-bottom:6px}
label{display:flex;gap:10px;align-items:flex-start;padding:7px 10px;border-radius:10px;cursor:pointer}label:hover{background:var(--wash)}
input[type=radio]{margin:7px 0 0;accent-color:var(--blue)}.scale{display:flex;justify-content:space-between;gap:4px}.scale label{flex-direction:column;align-items:center;gap:2px}
input[type=number],textarea{font:inherit;border:1px solid #86868b;border-radius:10px;padding:8px 12px;width:100%}input[type=number]{width:110px}
button{font:inherit;font-weight:600;color:#fff;background:var(--blue);border:0;border-radius:999px;padding:11px 28px;cursor:pointer}button:disabled{background:#86868b;cursor:default}
:focus-visible{outline:3px solid #0066cc66;outline-offset:2px}h1:focus{outline:0}.left{color:var(--sub);font-size:15px;margin:10px 0 0}
#line{width:100%;min-height:130px;font:14px/1.5 Consolas,monospace}
@media(max-width:900px){.two{display:block;height:auto}.ask{border:0;border-top:1px solid var(--line)}.doc{padding:16px 12px 24px}.sheet{padding:18px 16px}}
</style></head><body><main id="page"></main><script>
const ROUNDS=__ROUNDS__;
const page=document.getElementById('page'),esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'})[c]);
const result={n:0,seen_before:false,rounds:[],easier:'',note:''};
// Who reads which notice with the explanation, and which first.
const ORDER=[[[0,true],[1,false]],[[0,false],[1,true]],[[1,true],[0,false]],[[1,false],[0,true]]];
const picked=name=>document.querySelector(`input[name="${name}"]:checked`)?.value;
const choice=(name,options)=>options.map((o,i)=>`<label><input type="radio" name="${name}" value="${i}"><span>${esc(o)}</span></label>`).join('');
const show=html=>{page.innerHTML=html;scrollTo(0,0);const h=page.querySelector('h1');if(h){h.tabIndex=-1;h.focus({preventScroll:true})}};
function start(){
 show(`<form class="narrow"><h1>讀兩份通知函，回答幾個問題</h1><p>大約 15 分鐘。兩份都是虛構的智慧局通知函，每一份有 6 題。請想像申請人是你。</p>
 <p>這是在測試工具，不是在測你。看不出來就選「看不出來」，不用猜。作答不會傳出去，也不會記名字。</p>
 <fieldset><legend><label for="n" style="padding:0">你的編號</label></legend><input id="n" type="number" min="1" max="999" inputmode="numeric" required></fieldset>
 <fieldset><legend>以前讀過智慧局的審查意見通知函嗎？</legend>${choice('seen',['沒有','有'])}</fieldset><button disabled>開始</button></form>`);
 const f=page.querySelector('form'),ready=()=>{f.querySelector('button').disabled=!(f.n.checkValidity()&&picked('seen'))};
 f.oninput=ready;f.onsubmit=e=>{e.preventDefault();result.n=+f.n.value;result.seen_before=picked('seen')==='1';round(0)}}
function round(k){
 const [which,help]=ORDER[(result.n-1)%4][k],r=ROUNDS[which];
 show(`<form class="two"><div class="doc" tabindex="0" aria-label="要讀的內容">${help?`<div class="sheet">${r.help}</div>`:''}<div class="sheet paper">${r.notice}</div></div>
 <div class="ask"><h1 style="font-size:22px;margin:0 0 4px">第 ${k+1} 份，共 2 份</h1><p style="margin:0 0 20px">你在 ${esc(r.served)}收到這份通知函。</p>
 ${r.questions.map((q,i)=>`<fieldset><legend>${i+1}. ${esc(q.ask)}</legend>${choice('q'+i,q.options)}</fieldset>`).join('')}
 <fieldset><legend>這幾題，你有多少把握？</legend><div class="scale">${['完全沒有','','普通','','很有'].map((w,i)=>`<label><input type="radio" name="sure" value="${i+1}" aria-label="${i+1}"><span>${w||i+1}</span></label>`).join('')}</div></fieldset>
 <button disabled>${k?'下一步':'下一份'}</button><p class="left"></p></div></form>`);
 const f=page.querySelector('form'),names=[...r.questions.map((_,i)=>'q'+i),'sure'];
 // Only the time the page is in front counts.
 let spent=0,since=performance.now();const stop=()=>{if(since!==null){spent+=performance.now()-since;since=null}},go=()=>{since??=performance.now()};
 const seen=()=>document.hidden?stop():go();document.addEventListener('visibilitychange',seen);
 f.onchange=()=>{const left=names.filter(n=>picked(n)===undefined).length;f.querySelector('button').disabled=left>0;f.querySelector('.left').textContent=left?`還有 ${left} 題`:''};
 f.onsubmit=e=>{e.preventDefault();stop();document.removeEventListener('visibilitychange',seen);
  result.rounds.push({notice:r.id,help,seconds:Math.round(spent/1000),answers:r.questions.map((_,i)=>+picked('q'+i)),sure:+picked('sure')});k?last():round(1)}}
function last(){
 show(`<form class="narrow"><h1>最後兩題</h1><fieldset><legend>哪一份比較容易看懂？</legend>${choice('easier',['第一份','第二份','差不多'])}</fieldset>
 <fieldset><legend><label for="note" style="padding:0">有沒有哪一句看不懂，或讓你誤會？（可以不填）</label></legend><textarea id="note" rows="4"></textarea></fieldset><button disabled>完成</button></form>`);
 const f=page.querySelector('form');f.oninput=()=>{f.querySelector('button').disabled=!picked('easier')};
 f.onsubmit=e=>{e.preventDefault();const i=+picked('easier');result.easier=i===2?'same':result.rounds[i].help?'with':'without';result.note=f.note.value.trim();done()}}
function done(){
 show(`<div class="narrow"><h1>謝謝你。</h1><p>請把下面這一行交給主持人。</p><textarea id="line" readonly aria-label="作答結果"></textarea><p><button type="button">複製</button></p></div>`);
 const t=document.getElementById('line');t.value=JSON.stringify(result);page.querySelector('button').onclick=async e=>{t.select();try{await navigator.clipboard.writeText(t.value)}catch{document.execCommand('copy')}e.target.textContent='已複製'}}
addEventListener('beforeunload',e=>{if(result.rounds.length&&!document.getElementById('line'))e.preventDefault()});
start();
</script></body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = ap.add_subparsers(dest="what", required=True)
    what.add_parser("page", help="write the page a participant opens").add_argument("out", type=Path)
    scored = what.add_parser("score", help="count the lines the participants handed back")
    scored.add_argument("lines", type=Path)
    scored.add_argument("--out", type=Path, help="also write the result to this file")
    args = ap.parse_args()
    if args.what == "page":
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(page(), encoding="utf-8")
        print(args.out)
        return 0
    lines = [json.loads(line) for line in args.lines.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    result = {"measured_at": datetime.now().astimezone().date().isoformat(), **score(lines)}
    print(json.dumps(result, ensure_ascii=False, indent=1))
    if args.out:
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
