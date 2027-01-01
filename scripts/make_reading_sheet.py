"""A page for a human to judge every plain sentence against the notice it came from.

"Traceable" is checked by code. "Right" needs a reader: this page shows each
sentence beside the paragraph it explains, takes one verdict per sentence
(對 / 不精確 / 講錯), keeps the answers in the browser, and gives the totals to
paste back. One self-contained file, nothing is sent anywhere. For real notices,
where the claims and the deadline have to be judged too: read_real_notices.py.

    python scripts/make_reading_sheet.py <plain_explanations_*.json> <out.html> [flags.json]

``flags.json``: {"<number>": "what to look at"} — a second opinion, folded away
until the reader has given a verdict of their own.
"""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.eval_plain_explanations import notices  # noqa: E402

# isort: split

from backend.ai_engine import notice_text  # noqa: E402

PAGE = """<!doctype html><html lang="zh-Hant-TW"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>逐句閱讀</title><style>
:root{--blue:#0071e3;--ink:#1d1d1f;--sub:#6e6e73;--line:#d2d2d7;--wash:#f5f5f7}
*{box-sizing:border-box}body{margin:0;font:17px/1.65 "Microsoft JhengHei","PingFang TC",sans-serif;color:var(--ink);background:var(--wash)}
header{position:sticky;top:0;background:#fffffff2;border-bottom:1px solid var(--line);padding:12px 20px;display:flex;gap:18px;align-items:center;flex-wrap:wrap;z-index:2}
header b{font-size:19px}progress{flex:1;min-width:140px;height:8px;accent-color:var(--blue)}
main{max-width:1060px;margin:0 auto;padding:22px 16px 120px}
.c{background:#fff;border-radius:14px;padding:20px 22px;margin:0 0 14px;scroll-margin-top:80px}
.c.now{box-shadow:0 0 0 3px #0071e355}.c.done{opacity:.72}
.k{color:var(--sub);font-size:14px}.p{font-size:20px;font-weight:600;margin:4px 0 12px}
.o{font-family:"DFKai-SB","標楷體",serif;font-size:18px;background:var(--wash);border-radius:10px;padding:12px 14px}
mark{background:#cfe6ff;color:inherit;border-radius:3px}
.b{display:flex;gap:10px;margin-top:14px;flex-wrap:wrap}button{font:inherit;border:1px solid var(--line);background:#fff;border-radius:999px;padding:7px 18px;cursor:pointer}
button:focus-visible{outline:3px solid #0071e355}button[aria-pressed=true]{color:#fff;border-color:transparent}
button[data-v=ok][aria-pressed=true]{background:#1d7a33}button[data-v=meh][aria-pressed=true]{background:#b25000}button[data-v=bad][aria-pressed=true]{background:#d70015}
input{font:inherit;flex:1;min-width:200px;border:1px solid var(--line);border-radius:10px;padding:6px 12px}
.f{color:#b25000;font-size:15px;margin:10px 0 0;display:none}.done .f{display:block}
#out{white-space:pre-wrap;background:#fff;border-radius:14px;padding:18px 22px}</style>
<header><b id="n"></b><progress id="bar" max="__TOTAL__"></progress><span class="k">按 1 對　2 不精確　3 講錯　↓ 下一句</span><button id="copy">複製結果</button></header>
<main><p>每一格只看一件事：<strong>照著它去理解，會不會誤會審查委員的意思？</strong><br>
對：意思正確，用詞怪一點沒關係。　不精確：大方向對，但漏了重點或用詞會讓人想偏。　講錯：照著做會改錯地方。</p>__CARDS__
<h2>結果</h2><div id="out"></div></main>
<script>
const KEY='pm.reading.__STAMP__';let a={};try{a=JSON.parse(localStorage.getItem(KEY)||'{}')}catch{}
const cards=[...document.querySelectorAll('.c')];let now=0;
const save=()=>{try{localStorage.setItem(KEY,JSON.stringify(a))}catch{}};
function report(){const by={},rows=[];
 cards.forEach(el=>{const c=by[el.dataset.kind]??={all:0,ok:0,meh:0,bad:0};c.all++;const r=a[el.id];if(!r||!r.v)return;c[r.v]++;if(r.v!=='ok'||r.note)rows.push(`#${el.id} ${el.dataset.case} ${el.dataset.kind} ${{ok:'對',meh:'不精確',bad:'講錯'}[r.v]}${r.note?'：'+r.note:''}`)});
 return [...Object.entries(by).map(([k,c])=>`${k}：讀了 ${c.ok+c.meh+c.bad} / ${c.all}，對 ${c.ok}、不精確 ${c.meh}、講錯 ${c.bad}`),...rows].join('\\n')}
function draw(){cards.forEach((el,i)=>{const r=a[el.id]||{};el.classList.toggle('done',!!r.v);el.classList.toggle('now',i===now);
 el.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.v===r.v)));const t=el.querySelector('input');if(document.activeElement!==t)t.value=r.note||''});
 const n=cards.filter(el=>a[el.id]?.v).length;document.getElementById('n').textContent=`${n} / ${cards.length}`;document.getElementById('bar').value=n;document.getElementById('out').textContent=report()}
function go(i){now=Math.max(0,Math.min(cards.length-1,i));draw();cards[now].scrollIntoView({block:'center',behavior:'smooth'})}
function set(i,v){a[cards[i].id]={...a[cards[i].id],v};save();go(i+1)}
cards.forEach((el,i)=>{el.querySelectorAll('button').forEach(b=>b.onclick=()=>set(i,b.dataset.v));
 el.querySelector('input').oninput=e=>{a[el.id]={...a[el.id],note:e.target.value};save();document.getElementById('out').textContent=report()};el.onclick=e=>{if(e.target===el){now=i;draw()}}});
addEventListener('keydown',e=>{if(e.target.tagName==='INPUT')return;const v={1:'ok',2:'meh',3:'bad'}[e.key];if(v)set(now,v);else if(e.key==='ArrowDown'){e.preventDefault();go(now+1)}else if(e.key==='ArrowUp'){e.preventDefault();go(now-1)}});
document.getElementById('copy').onclick=async e=>{try{await navigator.clipboard.writeText(report());e.target.textContent='已複製'}catch{getSelection().selectAllChildren(document.getElementById('out'))}};
now=Math.max(0,cards.findIndex(el=>!a[el.id]?.v));draw();
</script></html>"""



class Card(NamedTuple):
    """One thing to judge. ``original`` is HTML, the rest plain text."""

    kind: str
    notice: str
    about: str
    said: str
    original: str
    hint: str = ""


def tidy(text: str) -> str:
    return html.escape(" ".join(text.split()))


def marked(text: str, quote: str) -> str:
    """The paragraph around ``quote``, which stands in ``text``, with the quote marked."""
    start, end = notice_text.NoticeIndex(text).locate(quote)
    around = notice_text.paragraph_around(text, start, end)
    at = around.index(text[start:end])
    return f"{tidy(around[:at])}<mark>{tidy(text[start:end])}</mark>{tidy(around[at + end - start :])}"


def page(cards: list[Card], stamp: str) -> str:
    """``stamp``: the verdicts are kept in the browser under this name."""
    out = []
    for n, c in enumerate(cards, 1):
        hint = f'<p class="f">{html.escape(c.hint)}</p>' if c.hint else ""
        out.append(
            f'<section class="c" id="{n}" data-case="{html.escape(c.notice)}" data-kind="{html.escape(c.kind)}">'
            f'<div class="k">#{n}　{html.escape(c.notice)}　{html.escape(c.about)}</div>'
            f'<p class="p">{html.escape(c.said)}</p><div class="o">{c.original}</div>'
            '<div class="b"><button data-v="ok">1 對</button><button data-v="meh">2 不精確</button><button data-v="bad">3 講錯</button>'
            f'<input placeholder="哪裡不對（可不填）" aria-label="第 {n} 格的備註"></div>{hint}</section>'
        )
    return PAGE.replace("__TOTAL__", str(len(out))).replace("__STAMP__", html.escape(stamp)).replace("__CARDS__", "".join(out))


def main() -> int:
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    flags = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8")) if len(sys.argv) > 3 else {}
    exam, cards = notices(), []
    for case in data["cases"]:
        for i in case["issues"]:
            about = f"請求項 {'、'.join(map(str, i['claims']))}　{i['law'] or ''}"
            hint = flags.get(str(len(cards) + 1), "")
            original = marked(exam[case["case_id"]]["text"], i["quote"])
            cards.append(Card("句子", case["case_id"], about, i["plain"], original, hint and f"Claude 的意見：{hint}"))
    Path(sys.argv[2]).write_text(page(cards, data["summary"]["measured_at"]), encoding="utf-8")
    print(len(cards), "sentences ->", sys.argv[2])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
