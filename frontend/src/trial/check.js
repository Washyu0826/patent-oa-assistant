/**
 * Runs the product's own check of a sentence in the visitor's browser: the very Python
 * files the server runs (standard library only), on Pyodide. It is several megabytes, so
 * nothing is fetched before somebody tries it.
 */
import citation_patterns from '../../../backend/ai_engine/citation_patterns.py?raw';
import notice_text from '../../../backend/ai_engine/notice_text.py?raw';
import source_check from '../../../backend/ai_engine/source_check.py?raw';
import statements from '../../../backend/ai_engine/statements.py?raw';
import tw_notice from '../../../backend/ai_engine/tw_notice.py?raw';

const PYODIDE = 'https://cdn.jsdelivr.net/pyodide/v314.0.8/full/';
const FILES = { citation_patterns, notice_text, source_check, statements, tw_notice };

const PROGRAM = `
import json
from backend.ai_engine import notice_text, source_check

def check(notice, sentence):
    """As explain.check_issue calls it: within the part of the notice the model was given."""
    said = json.loads(sentence)
    index = notice_text.NoticeIndex(notice)
    parts = [part for o in notice_text.objections_in(notice) for part in o.parts]
    part = next(p for p in parts if index.locate(said["quote"], p.span))
    kept, reason = source_check.check(said, index, part)
    return json.dumps({"plain": kept and kept.plain, "reason": reason})

check
`;

let starting;

async function start() {
  const { loadPyodide } = await import(/* @vite-ignore */ `${PYODIDE}pyodide.mjs`);
  const python = await loadPyodide({ indexURL: PYODIDE });
  python.FS.mkdirTree('backend/ai_engine');
  for (const [name, code] of Object.entries(FILES)) {
    python.FS.writeFile(`backend/ai_engine/${name}.py`, code);
  }
  return python.runPython(PROGRAM);
}

/**
 * `{ plain, reason }`: the sentence as it would be shown, or why it would not be.
 * `issue` is one the model wrote for `notice`, its `plain` perhaps changed.
 */
export async function check(notice, { claims, plain, quote }) {
  starting ??= start().catch((e) => {
    starting = undefined; // so that trying again fetches again
    throw e;
  });
  const run = await starting;
  return JSON.parse(run(notice, JSON.stringify({ claims, plain, quote })));
}
