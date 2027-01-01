# PatentMind

Explains a notice from the Taiwanese patent office to the person who filed the application. Under every sentence the AI writes stand the original words of the notice; a sentence that does not pass the check is not shown.

**[▶ Try it in the browser](https://washyu0826.github.io/patent-oa-assistant/)**: fictitious notices, answers written by the real model and recorded. No account, nothing to install.

[繁體中文](README.md) | [Measurements (Chinese)](docs/evaluation/README.md) | [Apache-2.0](LICENSE)

![The explanation and the deadline on the left, the notice on the right with every quoted passage marked](docs/images/letter-en.png)

People who file a patent without an attorney get an examination notice (審查意見通知函, an Office Action) and have to answer it in time. It is written for professionals. PatentMind reads it and tells them three things:

- **What it says.** Each point the examiner makes, in one plain sentence, with the original under it.
- **By when to reply.** The date, and every step that leads to it.
- **Where to start.** A table of what the examiner finds in which cited document, and what the examiner concedes is missing there; questions to ask on the phone; how to send the reply. The applicant writes the argument.

The invention is not public yet, so everything runs on the reader's own computer, the model included (Gemma 4 12B on an RTX 3060).

## How do we know the AI is not making things up?

The model understands the notice, and it also invents. So the work is divided: **code reads the facts, the model only rephrases, and code decides what is shown.**

```mermaid
flowchart LR
  N[Notice] --> M[Mask names,<br/>addresses, phones]
  M --> R[Code reads the facts:<br/>deadline, claims, articles, documents]
  R -- 0.1 s --> P[Page]
  R --> L[Model writes a plain sentence<br/>and points to its passage]
  L --> C{Code checks it}
  C -- original cut out by code --> S{Read again against<br/>that passage alone}
  S -- passes --> P
  C -- does not match --> X[Removed, with the reason]
  S -- does not match --> X
  X --> P
```

| What can go wrong | What stops it | Measured |
|---|---|---|
| It states something the notice does not say | Claims, documents and numbers are looked up one by one; the article is read by rules, never asked of the model; the quote is cut from the notice by code | All 22,082 sentences with a fact changed on purpose stopped, all 731 unchanged ones kept (notices of our own exam) |
| Every fact is right and the relation is the wrong way round | Rules read which document has it and which lacks it; then the same model reads the sentence again next to that one passage. It can only remove, never add | On notices never seen before: 201 of 208 reversed sentences stopped, 15 of 208 correct ones removed |
| A claim is overlooked | The claims are counted. If they do not add up to the number in the notice, the page names the missing ones | Of seven notices first read wrongly, six pointed out |
| The table says a document has what it lacks | Rules read the verb of the examiner's sentence: which document, has or lacks. As long as one word of denial beside it has not been understood, or the sentence only names the feature, the cell gives the sentence and no verdict | 414 concessions written by other AIs, in hard wordings on purpose. At first sight the rules read 29 as the opposite, the model none. It takes both to be wrong, so none reached the page. The weakest spot is a concession without any word of denial ("X is left to later hands"): of 62, the rules read 8 wrongly, the model 4, and 1 reached the page |
| A wrong deadline | The period printed in the notice goes first; holidays come from official calendars | 2,004 dates equal to the statute's arithmetic, 35 of 35 equal to dates published in official decisions |
| The model does not answer | The page says so. No template takes its place | Rehearsed with the model stopped: the deadline and the original after 0.08 s, no plain sentence |

### Notices it has never seen

The rules are frozen, then AI agents that have not seen them write new notices. Each batch is measured once. Only then are its mistakes opened and fixed, and the next batch is written. The table has the results from before.

| Notices read without a mistake | 1st batch | 2nd | 3rd | 4th |
|---|---|---|---|---|
| Which claims are objected to | 4 of 8 | 7 of 8 | 9 of 10 | 9 of 10 |
| For which reason each of them | 3 of 8 | 4 of 8 | 3 of 10 | 4 of 10 |

Of the 440 plain sentences the model wrote about unseen text, 19 had the wrong meaning (4%; read by another AI, not by a person).

How each number was measured, and what it does not show, is in [docs/evaluation](docs/evaluation/README.md) (Chinese).

## How do we know a change does not make it worse, and that it comes back after a bad day?

- **A changed prompt sits an exam first.** 108 fictitious notices, 75 passages of real examiners' wording, 24 error rates. The model's answers are kept, so the tests mark them again on every change; a prompt that has not sat the exam does not pass. [The exam](scripts/quality_gate.py)
- **The list of attacks is a set of tests.** 108 of them, `python -m pytest -m attack`. [Threat model](docs/THREAT_MODEL.md) (Chinese)
- **A backup counts once it has been restored.** Every night it is restored elsewhere and read. Rehearsal with the whole computer replaced: restored in 0.7 s, sign-in works, the audit trail continues. [Record](docs/evaluation/rehearsal_disk_2027-01-01.json)
- **Somebody is told when it breaks.** Rehearsal with the model stopped: an e-mail after 4 min 37 s. [Record](docs/evaluation/rehearsal_model_2027-01-01.json)
- **Speed on one RTX 3060.** Eight people using it all the time: 904 short notices an hour, 25 s to the first plain sentence. One person: 3.3 s to the first sentence, 54 s for a long notice with 18 claims. The version of 31 December: 447 an hour, 40 s, 5.5 s and 99 s. [How](docs/reports/CASE_STUDY_latency_2027-01.md) (Chinese)

## What is not proven

- No whole real notice has been measured yet. What is real are 75 passages quoted in published decisions.
- With a layout it has not seen, a claim often ends up under one reason too many (second row of the table above).
- Nobody has tested with real readers whether they understand the sentences. [How to, and the bar](docs/READER_TEST.md) (Chinese), are set.
- The deadline rules have not been reviewed by a patent attorney.
- The installation for one organisation ([`compose.onehost.yml`](compose.onehost.yml)) has not been set up on a real Linux host yet.

## Run it

Python 3.13 and Node 24.

```bash
# The pages with canned answers: no model, no keys
bash scripts/start_demo.sh            # http://localhost:5173

# The real thing: install Ollama, then fetch the model (7.2 GB; a card with 12 GB is best)
ollama pull gemma4:12b-it-qat
LLM_MODE=local LLM_MODEL_LOCAL=gemma4:12b-it-qat bash scripts/start_demo.sh

# Tests (.venv was made by the first run of the command above)
source .venv/bin/activate             # Git Bash on Windows: source .venv/Scripts/activate
pip install -r requirements-dev.txt
python -m pytest
cd frontend && npm run lint && npm run test:unit && npx playwright test
```

Without a graphics card use `gemma4:e2b-it-qat`; its sentences are rougher.

## The system

```mermaid
flowchart LR
  B[Browser<br/>React] --> G[Gateway, FastAPI<br/>sign-in, access, masking, audit]
  G --> E[AI engine, FastAPI<br/>rules, checks, deadlines]
  E --> O[(Local model<br/>Ollama)]
  G --> D[(Audit chain<br/>SQLite or Postgres)]
```

Three rules are kept by tests: the gateway never calls a model itself; text is masked before a model sees it; every request writes one audit row, in a chain that shows tampering.

| To see | Look at |
|---|---|
| How the examiner's points and their claims are read | [`notice_text.py`](backend/ai_engine/notice_text.py) |
| How one sentence is checked | [`source_check.py`](backend/ai_engine/source_check.py), the very file the browser trial runs |
| How 「有」 (has) and 「沒有」 (lacks) are read | [`statements.py`](backend/ai_engine/statements.py), [`compare.py`](backend/ai_engine/compare.py) |
| Deadlines | [`deadline.py`](backend/ai_engine/deadline.py), [`tw_notice.py`](backend/ai_engine/tw_notice.py) |
| Prompts | [`prompts/`](backend/ai_engine/prompts) |
| The measuring programs | [`scripts/eval_*.py`](scripts) |
| What went wrong and how it was fixed | [`docs/reports/`](docs/reports) |
| A Windows zip for one person, nothing to install | [`packaging/README.md`](packaging/README.md) (Chinese) |
| One computer for one organisation | [`ops/README.md`](ops/README.md) (Chinese) |
| Official rules, similar products, research | [`docs/SOURCES.md`](docs/SOURCES.md) (Chinese) |

## The earlier version

From April to October 2026 this was a drafting tool for patent attorneys: retrieval of prior art, drafts, sign-off sentence by sentence. It is frozen; its code and tests are still here. See [`docs/ATTORNEY_VERSION.en.md`](docs/ATTORNEY_VERSION.en.md).

## License

[Apache License 2.0](LICENSE). Security: [SECURITY.md](SECURITY.md). Contributing: [CONTRIBUTING.md](CONTRIBUTING.md).

Every case and notice in `data/` is fictitious; none is a document of a patent office. Only [`real_wording.json`](data/eval/real_wording.json) is real: passages quoted in published decisions, each with its source. Please never add real, unpublished cases or personal data.
