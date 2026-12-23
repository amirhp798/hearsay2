"""Mutation check: plant one bug at a time in the contract and demand that the suite notices.

    python tests/mutate.py            # all mutants
    python tests/mutate.py 0 20       # a slice
"""

import concurrent.futures as futures
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "contracts" / "hearsay.py").read_text(encoding="utf-8")

# (name, original, mutated) - every original must occur exactly once
MUTANTS = [
    ("stake rate", "STAKE_BPS = 2_000", "STAKE_BPS = 1_000"),
    ("reward rate", "REWARD_BPS = 6_000", "REWARD_BPS = 10_000"),
    ("zero deposit", 'value > 0, "Attach', 'value >= 0, "Attach'),
    ("withdraw keeps credit", "self.credits[key] = gl.u256(0)", "self.credits[key] = gl.u256(amount)"),
    ("withdraw not counted", "self.withdrawn = gl.u256(int(self.withdrawn) + amount)", "pass"),
    ("lock without funds", "_require(have >= amount", "_require(have >= 0"),
    ("lock keeps owed", "self.owed = gl.u256(int(self.owed) - amount)\n        self.locked", "self.locked"),
    ("short claim", "MIN_CLAIM <= len(text)", "0 <= len(text)"),
    ("steering claim", "_require(not _steers(text), ", "_require(True, "),
    ("duplicate sources", "len({_page_key(x) for x in links}) == len(links)", "True"),
    ("any url", "_require(_public_url(link)", "_require(True"),
    ("short notice", "MIN_NOTICE <= notice <= MAX_NOTICE", "0 <= notice <= MAX_NOTICE"),
    ("tiny bond", "MIN_BOND <= bond <= MAX_BOND", "0 <= bond <= MAX_BOND"),
    ("ip hosts", "if any(all(x.isdigit()", "if False and any(all(x.isdigit()"),
    ("admit not author", 'c = self._claim(claim_id)\n        self._author_only(c)\n        _require(c.state == DRAFT, "Only a draft can be admitted.")',
     'c = self._claim(claim_id)\n        _require(c.state == DRAFT, "Only a draft can be admitted.")'),
    ("admit twice", '_require(c.state == DRAFT, "Only a draft can be admitted.")', "pass"),
    ("cancel live", '_require(c.state == DRAFT, "Only a draft can be cancelled.")', "pass"),
    ("chain unchecked", "if _page_key(sources[i + 1]) not in pages[i][1]:", "if False:"),
    ("opinions admitted", 'elif not found["checkable"]:', "elif False:"),
    ("steered source admitted", "if _steers(page[0]):", "if False:"),
    ("release early", "_now() >= int(c.retire_at)", "True"),
    ("release with hearings", "int(c.open_hearings) == 0", "True"),
    ("release twice", '_require(c.state == RETIRING, "The claim is not retiring.")', "pass"),
    ("challenge after notice", "c.state == RETIRING and now < int(c.retire_at)", "c.state == RETIRING"),
    ("self challenge", '_require(skeptic != c.author', '_require(True'),
    ("root severed", "charge != SEVERED or node < len(c.sources) - 1", "True"),
    ("double filing", "int(docket.open_ref) == 0", "True"),
    ("closed docket ignored", "_require(not docket.closed", "_require(True"),
    ("hear twice", 'h = self._hearing(hearing_id)\n        _require(h.status == OPEN, "This hearing is closed.")\n        c = self.claims[int(h.claim_id)]\n        now = _now()\n        if c.state == BROKEN:\n            return self._settle(hearing_id, MOOT, "", "Another charge broke the claim first.", now)\n        _require(now < int(h.expires)',
     'h = self._hearing(hearing_id)\n        c = self.claims[int(h.claim_id)]\n        now = _now()\n        if c.state == BROKEN:\n            return self._settle(hearing_id, MOOT, "", "Another charge broke the claim first.", now)\n        _require(now < int(h.expires)'),
    ("hear expired", "_require(now < int(h.expires)", "_require(True"),
    ("expire early", "_require(now >= int(h.expires)", "_require(True"),
    ("first dark slashes", "if int(h.dark_at) == 0:", "if False:"),
    ("no dark floor", "max(int(c.notice), MIN_DARK_GAP)", "int(c.notice)"),
    ("dark never resets", 'h.dark_at = gl.u64(0)\n        if kind == "LINK":', 'if kind == "LINK":'),
    ("linked slashes", 'if found["linked"]:', 'if not found["linked"]:'),
    ("revised denial forgotten", "docket.answered.append(seal)", "pass"),
    ("fidelity denial forgotten", "docket.closed = True", "docket.closed = False"),
    ("unclear never closes", "MAX_UNCLEAR = 3", "MAX_UNCLEAR = 99"),
    ("absence from excerpt", 'if not job["whole"]:', "if False:"),
    ("unchanged page judged", 'if after == job["before"] or seal in job["answered"]:', 'if seal in job["answered"]:'),
    ("revision unanchored", "if finding == UPHELD and not _marks_change(quote, *texts):", "if False:"),
    ("vanished ignored", "return (q in before and q not in page) or (q in after and q not in before)",
     "return (q in after and q not in before)"),
    ("unchanged counts as change", "return (q in before and q not in page) or (q in after and q not in before)",
     "return q in before or q in after"),
    ("validator: any quote", 'return _anchor(theirs["quote"], job["passage"]) != ""', "return True"),
    ("validator: any seal", 'return theirs["quote"] == "" and seal == mine["seal"]', 'return theirs["quote"] == ""'),
    ("validator: any revision quote", 'return _marks_change(theirs["quote"], *texts)', "return True"),
    ("review ignored", '.get("faithful")) is True', '.get("faithful")) is not None'),
    ("invented figures", "and _numbers(text) <= _numbers(sentence)", ""),
    ("restate twice", '_require(c.restatement == "", ', "_require(True, "),
    ("survived not counted", "c.survived = gl.u32(int(c.survived) + 1)", "pass"),
    ("denied pays skeptic", "self._unlock(c.author, stake)", "self._unlock(h.skeptic, stake)"),
    ("burn not booked", "self.burned = gl.u256(int(self.burned) + (bond - reward))", "pass"),
    ("broken stays live", "c.state = BROKEN", "c.state = c.state"),
    ("open count kept", "c.open_hearings = gl.u32(int(c.open_hearings) - 1)", "pass"),
    ("docket stays busy", ".open_ref = gl.u32(0)", ".open_ref = gl.u32(hearing_id + 1)"),
    ("moot skipped", 'if c.state == BROKEN:\n            return self._settle(hearing_id, MOOT, "", "Another charge broke the claim first.", now)\n        _require(now < int(h.expires)',
     '_require(now < int(h.expires)'),
    ("render drops links", "page = (text, page[1] | rendered[1])", "page = (text, rendered[1])"),
    ("plain-text viewer trusted", "if _TEXT_VIEWER.search(shown[:_VIEWER_SCAN]) is None:", "if True:"),
    ("fragment stored", "evidence = _anchor(evidence, str(c.passages[node]))", "pass"),
    ("review sees only the sentence", "_review_prompt(job, text)", "_review_prompt({**job, \"passage\": sentence}, text)"),
    ("revision restatable", "str(h.charge) in FIDELITY and h.quote != \"\"", "h.quote != \"\""),
    ("denial without evidence", 'elif finding != UNCLEAR and _anchor(quote, job["passage"]) == "":', 'elif finding == UPHELD and _anchor(quote, job["passage"]) == "":'),
    ("revision denial unanchored", 'elif finding == DENIED and (not _still_says(quote, job["before"], texts[1]) or _steers(text)):', 'elif finding == DENIED and _steers(text):'),
    ("validator: revision denial any quote", 'return seal == mine["seal"] and _still_says(theirs["quote"], job["before"], texts[1])', 'return seal == mine["seal"]'),
    ("extra keys: admission", "    if set(theirs) != set(mine):\n        return False\n    if mine[\"kind\"] != \"CHECKED\":", "    if mine[\"kind\"] != \"CHECKED\":"),
    ("extra keys: reading", 'if not isinstance(theirs, dict) or set(theirs) != set(mine) or theirs.get("kind") != "READ":', 'if not isinstance(theirs, dict) or theirs.get("kind") != "READ":'),
    ("extra keys: visit", 'or theirs.get("kind") != mine["kind"] or set(theirs) != set(mine):', 'or theirs.get("kind") != mine["kind"]:'),
    ("denial evidence cut", "if evidence and not (charge == REVISED and finding == UPHELD):", "if evidence and finding == UPHELD and not (charge == REVISED and finding == UPHELD):"),
    ("huge claim cleaned", '_require(len(str(text)) <= 4 * MAX_CLAIM, "A claim needs 12 to 280 characters.")', "pass"),
    ("unverified quote", 'elif finding != UNCLEAR and _anchor(quote, job["passage"]) == "":', "elif False:"),
    ("steered revision denial", "or _steers(text)):", "):"),
    ("validator: any finding", 'if theirs["finding"] != mine["finding"]:', "if False:"),
    ("validator: quote on unclear", 'return theirs["quote"] == ""\n    return _anchor(theirs["quote"], job["passage"]) != ""', 'return True\n    return _anchor(theirs["quote"], job["passage"]) != ""'),
    ("validator: any passages", "all(theirs[k] == mine[k] for k in mine)", 'all(theirs[k] == mine[k] for k in mine if k != "passages")'),
    ("validator: any checkable", 'return isinstance(theirs["checkable"], bool) and all(theirs[k] == mine[k] for k in mine)', 'return all(theirs[k] == mine[k] for k in mine if k != "checkable")'),
    ("validator: any node", 'return theirs["node"] == mine["node"]', "return True"),
    ("validator: any link", 'return theirs["linked"] is mine["linked"]', "return True"),
    ("validator: any kind", 'if not isinstance(theirs, dict) or theirs.get("kind") != mine["kind"] or set(theirs) != set(mine):', 'if not isinstance(theirs, dict) or set(theirs) != set(mine):'),
    ("excerpt gaps joined", 'return "\\n".join(pieces), False', 'return " ".join(pieces), False'),
    ("quote may span sentences", "holding = {part for part in _split_sentences(passage) if wanted in _fold(part)}", "holding = {part for part in [passage] if wanted in _fold(part)}"),
    ("long sentence stored", "return sentence if len(sentence) <= MAX_SENTENCE else \"\"", "return sentence"),
    ("qualifiers may be dropped", "and _keeps_qualifiers(sentence, text)", "and True"),
    ("hedges may be dropped", "    if _HEDGE.search(before):", "    if False:"),
    ("negation lexicon shrunk", "|nowhere|unable|ineffective", "|nowhere"),
    ("splits before lowercase", "if not following or following.islower():", "if not following:"),
    ("abbreviations ignored", "if _ABBREVIATION.search(line[max(start, m.start() - 12):m.start() + 1]):", "if False:"),
    ("ambiguous fragment chosen", "if len(holding) != 1:", "if not holding:"),
    ("identical sentences ambiguous", "holding = {part for part in _split_sentences(passage)", "holding = [part for part in _split_sentences(passage)"),
    ("passage cut mid-sentence", 'return "\\n".join(pieces), False', 'return _clip("\\n".join(pieces) or text, PASSAGE), False'),
    ("unsealable admitted", "        if not passage:\n            return {\"kind\": \"UNSEALABLE\"", "        if False:\n            return {\"kind\": \"UNSEALABLE\""),
    ("still-says by fragment", 'return sentence != "" and _fold(sentence) in page', 'return sentence != "" and quote.lower() in page'),
    ("comments read", 'if raw.startswith("<!--", j):', "if False:"),
    ("scripts read", "name in _SKIP_BLOCKS", "name in ()"),
    ("quoted bracket ends tag", 'if raw[k] != "=":', "if True:"),
    ("error page read", "if not 200 <= int(res.status) < 300:", "if False:"),
    ("angle brackets kept", '"<": "(", ">": ")",', ""),
]


# quick, targeted files first: -x stops at the first failure, the slow fuzzer runs last
ORDER = [f"tests/direct/test_{n}.py" for n in ("hearing", "consensus", "lifecycle", "text", "fuzz")]


def run(item):
    name, original, mutated = item
    if SOURCE.count(original) != 1:
        return name, f"BAD MUTANT ({SOURCE.count(original)} matches)"
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "hearsay.py"
        target.write_text(SOURCE.replace(original, mutated), encoding="utf-8")
        done = subprocess.run(
            [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *ORDER],
            cwd=ROOT, env={**os.environ, "CONTRACT_PATH": str(target)}, capture_output=True, text=True,
            timeout=280,
        )
    return name, "caught" if done.returncode != 0 else "SURVIVED"


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:  # every mutant must still point at exactly one place
        bad = [x[0] for x in MUTANTS if SOURCE.count(x[1]) != 1]
        print("all mutants well-formed" if not bad else f"stale mutants: {bad}")
        sys.exit(1 if bad else 0)
    if len(sys.argv) > 1 and not sys.argv[1].isdigit():  # python tests/mutate.py "fragment" "negation"
        chosen = [x for x in MUTANTS if any(word in x[0] for word in sys.argv[1:])]
    else:
        lo, hi = (int(x) for x in sys.argv[1:3]) if len(sys.argv) > 2 else (0, len(MUTANTS))
        chosen = MUTANTS[lo:hi]
    results = []
    with futures.ThreadPoolExecutor(max_workers=os.cpu_count() or 1) as pool:
        for name, verdict in pool.map(run, chosen):
            results.append((name, verdict))
            print(f"{verdict:10} {name}", flush=True)
    print(f"{sum(v == 'caught' for _n, v in results)}/{len(results)} mutants caught")
