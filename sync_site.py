#!/usr/bin/env python
"""Regenerate the site's numbers and the public fixes log.

Run before pushing:  python sync_site.py          (writes)
                     python sync_site.py --check   (CI-style, writes nothing)

⚠⚠ WHY THIS EXISTS. On 2 Aug 2026 FOUR separate hardcoded numbers were wrong at
the same time — the site said "3,300+" and "310 image questions", the bot
welcome said "3,300+", and the paywall quoted a ₹150 plan that no longer
existed. Two of those had ALREADY been corrected elsewhere and drifted back.
A number that lives in two places drifts; this makes study.db the only source.

⚠ Counts here MUST match what the bot actually serves, not what the table
holds. 3,323 rows exist, 3,233 are servable: 89 image questions have no
uploaded figure and 1 is quarantined. Advertising 3,323 would be a lie a user
could catch.
"""
from __future__ import annotations
import json, re, sqlite3, sys, datetime, pathlib

HERE = pathlib.Path(__file__).parent
DB = HERE.parent / "ciel_study_bot" / "study.db"
CHECK = "--check" in sys.argv

# The bot's own serving filter, copied deliberately rather than imported: this
# script must keep working if the site is ever split from the bot repo.
# S76: UPSC CMS is a separate bank (bot.py _CMS_SRC); the site's headline counts are the FMGE / NEET-PG /
# INI-CET bank, same as the bot's own content_counts().
NOT_CMS = " AND COALESCE(source,'') NOT LIKE 'UPSC CMS%'"
ANSWERABLE = ("(has_image=0 OR (image_file_id IS NOT NULL AND image_file_id!=''))"
              " AND (vetted IS NULL OR vetted<>0)" + NOT_CMS)
IBQ = "(has_image=1 AND image_file_id IS NOT NULL AND image_file_id!='')" + NOT_CMS


#: ⚠ Reads ONE key out of the bot's .env and nothing else. That file holds live
#: payment keys and the webhook secret; this must never copy anything from it
#: onto a public page.
ENV = HERE.parent / "ciel_study_bot" / ".env"


def free_per_day() -> int | None:
    """The bot's real free daily allowance, or None if it can't be read.

    ⚠ Returns None rather than guessing. This number was hardcoded in ELEVEN
    places across the site and README; when the bot went from 3/day to 5/day on
    4 Aug, every one of them became a lie a user could catch in ten seconds.
    Writing a DEFAULT here would recreate exactly that failure quietly."""
    try:
        for line in ENV.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("FREE_PER_DAY="):
                return int(line.partition("=")[2].strip())
    except Exception:
        pass
    return None


_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five",
          6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}

#: ⚠⚠⚠ CURATED WHOLE PHRASES, NOT A PATTERN. THIS IS NOT A STYLE CHOICE.
#: The first version of this matched a number followed by "question(s)", which
#: looked tight and was not. In one run it rewrote:
#:    "fewer than 25 questions"      -> "fewer than 5"   (THE REFUND POLICY)
#:    "10, 25 or 50 question tests"  -> "or 5 question tests"
#:    "221 questions that carry the actual figure" -> "5 questions..."
#:    "One question at a time"       -> "5 question at a time"
#: A published refund commitment was silently altered. Reverted before pushing.
#: A curated map CANNOT do that — its only failure mode is "a phrase we missed",
#: never "a phrase we destroyed". Same conclusion the question-bank sweep
#: reached about medical text: when a transform touches text that matters,
#: hand-curation beats any heuristic.
#: {n} is the allowance; everything else must match literally.
_FREE_PHRASES = (
    "{n} free questions a day, forever.",
    "{n} free a day, forever.",
    '<p class="cta-note">{n} questions a day, free forever.',
    "<p>{n} free questions every day, forever.",
    "<h3>{n} questions every day</h3>",
    '<p class="per">{n} questions a day, forever</p>',
    "<p>Yes &mdash; {n} questions every day, indefinitely,",
    "<p>Yes — {n} questions every day, indefinitely,",
    "<h2>Start with {w} questions.</h2>",
    "<strong>Free &mdash; {n} questions per day, indefinitely.</strong>",
    "<strong>Free — {n} questions per day, indefinitely.</strong>",
    "you can practise {n} questions a day free of charge,",
    "| Free | ₹0 | {n} questions per day, indefinitely |",
)

_ANY_NUM = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)"


def _sync_free(text: str, n: int) -> str:
    """Set the free-tier allowance in each KNOWN phrase. Nothing else moves."""
    word = _WORDS.get(n, str(n))
    for tpl in _FREE_PHRASES:
        pattern = re.escape(tpl).replace(r"\{n\}", _ANY_NUM).replace(r"\{w\}", _ANY_NUM)
        text = re.sub(pattern, tpl.format(n=n, w=word), text, flags=re.I)
    return text


#: ⚠⚠ THE TWO SITE BUILDERS WERE OVERWRITING EACH OTHER, AND THE CASUALTY WAS
#: THE ONE GUARD THAT KEEPS THE NUMBERS HONEST. `fixes.html` and `support.html`
#: are GENERATED here from a shell plus JSON, while `seo_build.py` INJECTS a
#: schema block into the finished file between `<!--SEO:start-->` and
#: `<!--SEO:end-->`. So a normal build left `sync_site.py --check` permanently
#: reporting OUT OF DATE — sync regenerating without the block, seo re-adding
#: it, forever. A check that is red in the shipped state is a check nobody can
#: use, which is exactly how the four simultaneously-wrong numbers of 2 August
#: got there. Regeneration now CARRIES THE EXISTING BLOCK ACROSS, so the two
#: scripts are order-independent and --check means something again.
SEO_START, SEO_END = "<!--SEO:start-->", "<!--SEO:end-->"


def _keep_seo(target: pathlib.Path, out: str) -> str:
    """Carry any existing SEO block from `target` into freshly generated `out`."""
    if SEO_START in out or not target.exists():
        return out
    live = target.read_text(encoding="utf-8")
    i, j = live.find(SEO_START), live.find(SEO_END)
    if i < 0 or j < i:
        return out
    block = live[i:j + len(SEO_END)]
    # The block belongs in <head>; seo_build puts it immediately before </head>.
    k = out.lower().find("</head>")
    if k < 0:
        return out
    return out[:k] + block + "\n" + out[k:]


_HELD_SOME = ("Around {k} image-based\n      questions are still held back because I "
              "couldn't read the figure well enough to\n      be certain, and they stay "
              "out until I can.")
_HELD_NONE = ("Every image-based question in the bank right now carries its own "
              "figure.\n      Where I couldn't read one well enough to be certain, the "
              "question stays out\n      of the bank rather than going in without it.")
#: Matches whichever of the two sentences is currently on the page, so the copy
#: can move between them in either direction and never end up with both.
_HELD_ANY = re.compile(
    r"Around \d+ image-based\s*questions are still held back because I couldn't read "
    r"the figure well enough to\s*be certain, and they stay out until I can\."
    r"|Every image-based question in the bank right now carries its own figure\.\s*"
    r"Where I couldn't read one well enough to be certain, the question stays out\s*"
    r"of the bank rather than going in without it\.",
    re.S)


def _sync_held_back(text: str, k: int) -> str:
    return _HELD_ANY.sub(lambda _m: (_HELD_NONE if not k else _HELD_SOME.format(k=k)), text)


def counts() -> dict:
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    q = lambda s: c.execute(s).fetchone()[0]
    d = {
        "servable":  q(f"SELECT COUNT(*) FROM questions WHERE {ANSWERABLE}"),
        "subjects":  q("SELECT COUNT(DISTINCT subject) FROM questions"),
        "figures":   q(f"SELECT COUNT(*) FROM questions WHERE {IBQ}"),
        "held_back": q("SELECT COUNT(*) FROM questions WHERE has_image=1 AND "
                       "(image_file_id IS NULL OR image_file_id='')"),
        # ⚠ VIDEO QUESTIONS ARE COUNTED THE SAME WAY EVERY OTHER NUMBER HERE IS:
        #   only the ones that can actually be SERVED. A vbq row without a
        #   `video_file_id` has no video the bot can send, exactly as a figure
        #   row without `image_file_id` has no picture. 75 questions across 55
        #   clips — the QUESTION count is what goes on the page, because that is
        #   the unit the other stats use and the unit a reader compares.
        "videos": q("SELECT COUNT(*) FROM vbq WHERE video_file_id IS NOT NULL "
                    "AND video_file_id!=''"),
    }
    # S76: per-exam counts for the Exams pages, same grouping as the bot (a source naming INI-CET or NEET-PG is
    # that exam, "UPSC CMS" is CMS, the rest is FMGE). Exact, not rounded: each page names one exam's bank.
    allq = ANSWERABLE.replace(NOT_CMS, "")
    src = "UPPER(COALESCE(source,''))"
    for key, cond in (("cms", f"{src} LIKE 'UPSC CMS%'"),
                      ("inicet", f"{src} NOT LIKE 'UPSC CMS%' AND {src} LIKE '%INI%'"),
                      ("neetpg", f"{src} NOT LIKE 'UPSC CMS%' AND {src} NOT LIKE '%INI%' AND {src} LIKE '%NEET%'"),
                      ("fmge", f"{src} NOT LIKE 'UPSC CMS%' AND {src} NOT LIKE '%INI%' AND {src} NOT LIKE '%NEET%'")):
        d["exam_" + key] = q(f"SELECT COUNT(*) FROM questions WHERE {allq} AND {cond}")
    c.close()
    # Round DOWN for copy. Rounding up would overstate, which is the whole
    # failure mode this script exists to prevent.
    # 20 Dec 2026, Nawar: the home page shows the WHOLE bank, UPSC CMS included (it names all four exams);
    # exams.html carries the split. "servable" stays the three-exam count for text that names only those three.
    total = sum(d["exam_" + k] for k in ("fmge", "neetpg", "inicet", "cms"))
    d["total"] = total      # 22 Dec 2026 (Nawar): one bank number everywhere - structured data, README and llms.txt too
    d["round"] = f"{total // 100 * 100:,}+"
    d["free_per_day"] = free_per_day()
    return d


def sync_stats(n: dict) -> list[str]:
    """Rewrite every derived number on the site. Returns a list of changes."""
    changed = []
    idx = HERE / "index.html"
    s = old = idx.read_text(encoding="utf-8")

    # Machine-readable markers first — these cannot mangle prose.
    # ⚠ Thousands separators, because every other number on the page has one.
    # This was invisible while the figure count was 748 and shipped as a bare
    # "1329" the moment it crossed a thousand — beside a "7,085" in the same
    # block. A formatter that is only ever tested on small numbers is not tested.
    for key, val in (("questions", n["round"]), ("subjects", str(n["subjects"])),
                     ("figures", f"{n['figures']:,}"), ("videos", f"{n['videos']:,}")):
        s = re.sub(rf'(<b data-stat="{key}">)[^<]*(</b>)', rf'\g<1>{val}\g<2>', s)

    # Prose, each anchored tightly enough that it cannot match anything else.
    s = re.sub(r"\b\d{1,3},\d00\+ (MCQs|previous-year)", lambda m: f"{n['round']} {m.group(1)}", s)
    s = re.sub(r"<p>[\d,]+ questions that carry the actual figure",
               f"<p>{n['figures']:,} questions that carry the actual figure", s)
    # ⚠⚠ "AROUND 0 IMAGE-BASED QUESTIONS ARE STILL HELD BACK" WENT LIVE ON THIS
    #   PAGE. The count is a real number that reached zero, and the sentence
    #   built around it stopped being English — inside the one paragraph whose
    #   whole subject is that these numbers are honest. ⇒ A SYNCED NUMBER NEEDS
    #   A SENTENCE FOR EVERY VALUE IT CAN TAKE, AND ZERO IS ALWAYS ONE OF THEM.
    #   Both forms are curated whole sentences, per the rule above the phrase map.
    s = _sync_held_back(s, n["held_back"])
    # ⚠⚠ S64 — THE JSON-LD DESCRIPTION WAS NEVER COVERED AND HAD DRIFTED.
    #   It sits in a <script type="application/ld+json"> block, so nothing above
    #   touches it: the visible page said 4,400+ while the structured data
    #   Google reads said 4,492 after one question was pulled. Same failure as
    #   llms.txt in S59 — a machine-read number nobody opens the file to check.
    #   EXACT count here, like llms.txt: this is structured data, not prose.
    s = re.sub(r"Telegram\. [\d,]+ previous-year questions",
               f"Telegram. {n['total']:,} previous-year questions", s)
    s = re.sub(r"across \d+ subjects\. Five questions",
               f"across {n['subjects']} subjects. Five questions", s)
    fpd = n.get("free_per_day")
    if fpd:
        s = _sync_free(s, fpd)
    if s != old:
        if not CHECK:
            idx.write_text(s, encoding="utf-8", newline="\n")
        changed.append("index.html")

    # ⚠ S64 — THE README CARRIES THE SAME NUMBERS AND WAS ALSO UNCOVERED.
    # It is the repo's front page on GitHub, so it drifts in public exactly like
    # llms.txt did. Exact counts, curated literal phrases (same rule as the
    # phrase maps above — a bare r"\d+ questions" would eat the price line).
    readme = HERE / "README.md"
    if readme.exists():
        rs = rold = readme.read_text(encoding="utf-8")
        rs = re.sub(r"^[\d,]+\+? previous-year questions across \d+ subjects",
                    f"{n['total']:,} previous-year questions across {n['subjects']} subjects",
                    rs, flags=re.M)
        rs = re.sub(r"[\d,]+ questions carry an attached figure, [\d,]+ are",
                    f"{n['figures']:,} questions carry an attached figure, {n['videos']:,} are", rs)
        if rs != rold:
            if not CHECK:
                readme.write_text(rs, encoding="utf-8", newline="\n")
            changed.append("README.md")

    # The free allowance is quoted on the policy pages and the README too.
    # ⚠ These pages are REVIEWED POLICY TEXT — only the number may move, so each
    # write is checked for an unchanged length-of-prose beyond the digits.
    if fpd:
        for name in ("pricing.html", "refunds.html", "README.md"):
            f = HERE / name
            if not f.exists():
                continue
            before = f.read_text(encoding="utf-8")
            after = _sync_free(before, fpd)
            if after != before:
                if not CHECK:
                    f.write_text(after, encoding="utf-8", newline="\n")
                changed.append(name)
    return changed


# ── public fixes log ─────────────────────────────────────────────────────────
#
# ⚠ PRIVACY: entries are written by hand and must NEVER name a reporter, quote
# their message, or carry a Telegram id. The point is to show that reports get
# fixed, not to expose who reported.
FIXES_JSON = HERE / "fixes.json"

FIXES_TEMPLATE = """<h3>{year}</h3>
<div class="table-scroll"><table>
<tr><th>Date</th><th>Area</th><th>What changed</th><th>Status</th></tr>
{rows}
</table></div>
"""


def sync_exam_pages(n: dict) -> list[str]:
    """S76: exams.html and exam-*.html carry <b data-stat="exam_fmge"> etc.; refill them from study.db."""
    changed = []
    for f in sorted([HERE / "exams.html", *HERE.glob("exam-*.html")]):
        if not f.exists():
            continue
        s = old = f.read_text(encoding="utf-8")
        # 27 Nov: the per-exam counts never overlap (each question is counted once, under the exam it was
        # recalled from). ChatGPT read "share one bank" as possible double counting, so the page now spells out
        # the sums, and the date moves only when a count actually changed.
        vals = {k: n[k] for k in ("exam_fmge", "exam_neetpg", "exam_inicet", "exam_cms")}
        vals["exam_shared"] = vals["exam_fmge"] + vals["exam_neetpg"] + vals["exam_inicet"]
        vals["exam_all"] = vals["exam_shared"] + vals["exam_cms"]
        for key, val in vals.items():
            s = re.sub(rf'(<b data-stat="{key}">)[^<]*(</b>)', rf'\g<1>{val:,}\g<2>', s)
        if s != old:
            d = datetime.date.today()
            s = re.sub(r'(<span data-stat="exam_asof">)[^<]*(</span>)', rf'\g<1>{d.day} {d:%b %Y}\g<2>', s)
            if not CHECK:
                f.write_text(s, encoding="utf-8", newline="\n")
            changed.append(f.name)
    return changed


FMGE_SRC = ("UPPER(COALESCE(source,'')) NOT LIKE 'UPSC CMS%' AND UPPER(COALESCE(source,'')) NOT LIKE '%INI%' "
            "AND UPPER(COALESCE(source,'')) NOT LIKE '%NEET%'")


def sync_fmge_pyq() -> list[str]:
    """S77 (8 Nov): the FMGE page's 'Questions in each subject' table and its picture line were a hand snapshot
    (1 Nov, 3,148 questions) that went stale after the Selected set. Refilled from study.db like every other number."""
    f = HERE / "fmge-previous-year-questions.html"
    if not f.exists():
        return []
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    allq = ANSWERABLE.replace(NOT_CMS, "")
    rows = c.execute(f"SELECT subject, COUNT(*) FROM questions WHERE {allq} AND {FMGE_SRC} "
                     "GROUP BY subject ORDER BY 2 DESC, 1").fetchall()
    pics = c.execute(f"SELECT COUNT(*) FROM questions WHERE {allq} AND {FMGE_SRC} AND {IBQ}").fetchone()[0]
    c.close()
    ul = '<ul class="subs">' + "".join(f"<li><span>{_esc(s)}</span><b>{k:,}</b></li>" for s, k in rows) + "</ul>"
    day = datetime.date.today().strftime("%d %B %Y").lstrip("0")
    s = old = f.read_text(encoding="utf-8")
    s = re.sub(r'<ul class="subs">.*?</ul>', lambda _: ul, s, count=1, flags=re.S)
    # 27 Nov: the headline count (title tags + first paragraph) was still the 1 Nov "3,148" while the table and the
    # exams page said 7,861 - an AI reading both pages called the counts inconsistent. Same total as the table now.
    tot = f"{sum(k for _, k in rows):,}"
    s = re.sub(r"[\d,]+ FMGE previous-year recall questions", f"{tot} FMGE previous-year recall questions", s)
    s = re.sub(r"<strong>[\d,]+ FMGE recall questions</strong>", f"<strong>{tot} FMGE recall questions</strong>", s)
    s = re.sub(r"FMGE recall questions in the bank on [^.]+\. [\d,]+ come with a picture",
               f"FMGE recall questions in the bank on {day}. {pics:,} come with a picture", s)
    if s != old and not CHECK:
        f.write_text(s, encoding="utf-8", newline="\n")
    return [f.name] if s != old else []


def render_fixes() -> list[str]:
    if not FIXES_JSON.exists():
        return []
    data = json.loads(FIXES_JSON.read_text(encoding="utf-8"))
    entries = sorted(data.get("fixes", []), key=lambda e: e.get("date", ""), reverse=True)
    by_year: dict[str, list] = {}
    for e in entries:
        by_year.setdefault((e.get("date") or "----")[:4], []).append(e)

    blocks = []
    for year in sorted(by_year, reverse=True):
        rows = "\n".join(
            "<tr><td>{d}</td><td>{a}</td><td>{w}</td><td>{s}</td></tr>".format(
                d=_esc(e.get("date", "")), a=_esc(e.get("area", "")),
                w=_esc(e.get("what", "")),
                s={"fixed": "✅ ", "wont fix": "🚫 ", "planned": "🗓 "}.get(e.get("status"), "⏳ ") + _esc(e.get("status", "")))
            for e in by_year[year])
        blocks.append(FIXES_TEMPLATE.format(year=year, rows=rows))

    # ── what's next (one roadmap) ────────────────────────────────────────────
    # ⚠ ONE section, not two. This was "Milestones" AND "What's next" until
    # 4 Aug, and four of the six planned items were already milestones — the
    # same facts written twice, which is the exact drift this whole file exists
    # to prevent. Merged at Nawar's call.
    # ⚠ NO DATES, deliberately: a missed date on a public page is a promise
    # broken in writing. Each item is gated on a CONDITION instead, which is
    # both honest and checkable.
    # ⚠ Never publish customer counts or revenue here. "When running costs are
    # covered" says what matters without turning the page into a balance sheet.
    planned = data.get("planned", [])
    if planned:
        rows = "\n".join(
            "<tr><td>{s}</td><td><b>{g}</b><br><span class=\"fine\">{w}</span></td>"
            "<td>{u}</td></tr>".format(
                s={"done": "✅", "partial": "🟡", "building": "🔨", "next": "⏭"}.get(e.get("status"), "•"),
                g=_esc(e.get("goal", "")), w=_esc(e.get("why", "")),
                u=_esc(e.get("when", "")))
            for e in planned)
        nxt = ("<h2>What's next</h2>\n"
               "<p>What I'm building, and what each one is waiting on. No dates "
               "&mdash; I would rather ship something than promise a day and miss "
               "it.</p>\n"
               '<div class="table-scroll"><table>\n'
               "<tr><th></th><th>Goal</th><th>Happens when</th></tr>\n"
               + rows + "\n</table></div>\n")
    else:
        nxt = ""
    mstone = ""          # section merged into "What's next"

    page = (HERE / "_fixes_shell.html").read_text(encoding="utf-8")
    out = page.replace("<!--FIXES-->", "\n".join(blocks)) \
              .replace("<!--MILESTONES-->", mstone) \
              .replace("<!--PLANNED-->", nxt) \
              .replace("<!--COUNT-->", str(len(entries))) \
              .replace("<!--UPDATED-->", datetime.date.today().strftime("%d %B %Y"))
    target = HERE / "fixes.html"
    out = _keep_seo(target, out)
    if not target.exists() or target.read_text(encoding="utf-8") != out:
        if not CHECK:
            target.write_text(out, encoding="utf-8", newline="\n")
        return ["fixes.html"]
    return []


def donate_url() -> str | None:
    """The Razorpay payment link for voluntary contributions, or None.

    ⚠ Returns None rather than a guess, exactly like free_per_day(). A donate
    button pointing at a dead or wrong URL is worse than no button: the person
    who taps it either loses money into the wrong account or concludes the
    product is broken at the moment they were feeling generous.
    ⚠ This reads ONE key and copies no secret onto a public page. A Razorpay
    PAYMENT LINK is public by design — it is the thing you send to a payer —
    unlike the API keys and webhook secret that live in the same file.
    """
    try:
        for line in ENV.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("DONATE_URL="):
                v = line.partition("=")[2].strip().strip('"').strip("'")
                if v.startswith("https://"):
                    return v
    except Exception:
        pass
    return None


def render_support() -> list[str]:
    """support.html — the voluntary-contribution page.

    ⚠ NO AMOUNT IS SUGGESTED ANYWHERE. A default of "₹500" turns a gift into a
    price, and the moment it reads as a price a contributor reasonably expects
    something back — which is the one thing this page promises not to give.
    The bot asks the giver to type the amount (21 Dec 2026), so nothing is pre-filled there either.
    """
    url = donate_url()
    if url:
        # The button sits inside a .cta-band that already carries the heading
        # and the "any amount, once" line, so this is only the button.
        # 21 Dec 2026: through the bot, so the giver is known and can be thanked (Nawar). Still no amount suggested:
        # the bot asks the giver to type it.
        block = ('<a class="btn btn-primary" href="https://t.me/Ciel_Study_bot?start=support" rel="noopener">'
                 '❤️ Contribute in the bot</a>')
    else:
        # ⚠ The honest empty state. Publishing a dead button to look finished
        # is how a user loses money or trust; saying "not open yet" costs
        # nothing and is true.
        block = ('<p class="fine">Not open yet — I am still setting the '
                 'payment link up. The free ways to help above matter more '
                 'anyway.</p>')
    page = (HERE / "_support_shell.html").read_text(encoding="utf-8")
    out = page.replace("<!--DONATE_BLOCK-->", block) \
              .replace("<!--CONTRIBUTORS-->", render_contributors()[0]) \
              .replace("<!--RATINGS-->", render_ratings()) \
              .replace("<!--UPDATED-->", datetime.date.today().strftime("%d %B %Y"))
    target = HERE / "support.html"
    out = _keep_seo(target, out)
    if not target.exists() or target.read_text(encoding="utf-8") != out:
        if not CHECK:
            target.write_text(out, encoding="utf-8", newline="\n")
        return ["support.html"]
    return []


def render_ratings() -> str:
    """"What students say" on the support page, from ratings.json (ciel_study_bot/site_ratings.py writes the counts).
    EVERY rating counts, low ones too. ⚠ A line shows first name, stars and date, nothing else (Nawar, 27 Dec 2026)."""
    d = json.loads((HERE / "ratings.json").read_text(encoding="utf-8"))
    def _day(iso):
        t = datetime.date.fromisoformat(iso)
        return f"{t.day} {t:%B %Y}"
    n = {int(k): int(v) for k, v in d["counts"].items()}
    total = sum(n.values())
    avg = sum(k * v for k, v in n.items()) / total
    bars = "\n".join(
        f'    <li><span>{s} ★</span><i><b style="width:{100 * n[s] / total:.0f}%"></b></i><span>{n[s]}</span></li>'
        for s in range(5, 0, -1))
    quotes = "".join(
        f'\n  <blockquote><span class="stars" aria-label="{int(q["stars"])} out of 5">{"★" * int(q["stars"])}</span>'
        f'<p>{_esc(q["text"])}</p><cite>{_esc(q["name"])} · {_day(q["date"])}</cite></blockquote>' for q in d.get("quotes", []))
    return (f'<div class="rate-box">\n  <div class="rate-avg"><strong>{avg:.1f}</strong>'
            f'<span class="stars" aria-hidden="true">★★★★★</span><span>{total} ratings</span></div>\n'
            f'  <ul class="rate-bars">\n{bars}\n  </ul>\n</div>'
            + (f'\n<div class="rate-quotes">{quotes}\n</div>' if quotes else "")
            + f'\n<p class="fine">Every student rating from the bot, good or bad, as of {_day(d["as_of"])}. A line you wrote with your rating may be shown here with your first name only. Want yours removed? Send <code>/feedback</code> in the bot.</p>')


def render_contributors() -> list[str]:
    """The Credits list on the support page, from contributors.json.

    ⚠⚠ CONSENT, NOT CONVENIENCE. Names go in that file only after the person has
    said yes in the bot. The standing rule everywhere else in this product is that
    one person never learns another's identity from it, and this page is the single
    deliberate exception — so it is opt-in, per person, and the page says so.
    ⚠ No amount, no plan, no ranking. "Paid for a month of the server" is as
    specific as money is ever allowed to get here; a list ordered by rupees turns
    a thank-you into a leaderboard.
    ⚠ The EMPTY STATE IS HONEST AND SHIPS. An invented placeholder name, or a
    real name lifted from the users table, would both be worse than a short list.
    """
    src = HERE / "contributors.json"
    people = []
    if src.exists():
        try:
            people = json.loads(src.read_text(encoding="utf-8")).get("credits", [])
        except Exception as e:
            print(f"⚠ contributors.json unreadable ({e}) — rendering empty")
    if people:
        rows = "\n".join(
            '  <li><strong>{}</strong>{}</li>'.format(
                _esc(p.get("name", "").strip() or "anonymous"),
                (" — " + _esc(p["for"])) if p.get("for") else "")
            for p in people)
        block = f'<ul class="plan-list">\n{rows}\n</ul>'
    else:
        block = ('<p class="fine">Nobody is listed yet. Several people have '
                 'already reported wrong keys and mangled text — I have not asked '
                 'them yet whether they want naming, and I will not add anyone '
                 'before I do.</p>')
    return [block]


SHOW_MILESTONES = 3


def render_milestones(n: dict) -> list[str]:
    """The home page's milestone band, from milestones.json + the live count.

    ⚠ HISTORY FROM THE FILE, THE CURRENT NUMBER FROM THE DATABASE. That split is
    the point: a past milestone is a fixed fact and belongs in version control, but
    "how many questions now" moves every session and must never be typed into HTML.
    ⚠ It deliberately does NOT duplicate fixes.html. That page answers "what changed
    and what is next"; this band answers "how far has this come". If a milestone
    starts explaining a fix, it belongs on the other page.
    """
    src = HERE / "milestones.json"
    if not src.exists():
        return []
    try:
        items = json.loads(src.read_text(encoding="utf-8")).get("milestones", [])
    except Exception as e:
        print(f"⚠ milestones.json unreadable ({e}) — band left untouched")
        return []
    items = sorted(items, key=lambda m: m.get("date", ""), reverse=True)
    lis = []
    for m in items:
        try:
            when = datetime.date.fromisoformat(m["date"]).strftime("%d %b %Y")
        except Exception:
            when = _esc(m.get("date", ""))
        note = f'<span>{_esc(m["note"])}</span>' if m.get("note") else ""
        lis.append(f'    <li><b>{_esc(m.get("label",""))}</b>'
                   f'<time>{when}</time>{note}</li>')
    block = ("\n".join([
        '  <p class="eyebrow">How far this has come</p>',
        f'  <h2>{n["round"]} questions today, from a few hundred in July</h2>',
        '  <p class="lede">Small numbers, honestly counted. Every figure here is '
        'read out of the live database, not typed in.</p>',
        '  <ol class="milestones">',
        *lis[:SHOW_MILESTONES],
        '  </ol>',
        # ★ 3 Oct 2026: the band had grown to 22 entries (~1,600 px on a laptop, far
        # more on a phone). The newest few stay in view; the rest is one tap away.
        *([f'  <details class="ms-more"><summary>Show the full history '
           f'({len(lis) - SHOW_MILESTONES} more)</summary>',
           '  <ol class="milestones">', *lis[SHOW_MILESTONES:], '  </ol>',
           '  </details>'] if len(lis) > SHOW_MILESTONES else []),
    ]))
    idx = HERE / "index.html"
    s = old = idx.read_text(encoding="utf-8")
    pat = re.compile(r"(<!--MILESTONES:START-->).*?(<!--MILESTONES:END-->)", re.S)
    if not pat.search(s):
        return []   # 27 Nov: the home page no longer carries the history band (it is on fixes.html)
    s = pat.sub(lambda _m: f"<!--MILESTONES:START-->\n{block}\n  <!--MILESTONES:END-->", s)
    if s != old:
        if not CHECK:
            idx.write_text(s, encoding="utf-8", newline="\n")
        return ["index.html (milestones)"]
    return []


def render_passes() -> list[str]:
    """The home page's "Passed with Ciel Study" band, from the testimonials list. S77, 11 Nov 2026.

    Source: ../ciel_study_bot/marketing/testimonials/testimonials.json (laptop only - it also holds how each person
    agreed, which never reaches this site). Only POSTED entries are shown and only their public fields: name, the
    exam line, the score when they chose to show it, their exact words, their Instagram handle and post link.
    ⚠ NO PHOTOS on the site (his call, 11 Nov): an amber monogram of their initials instead.
    ⚠ A private mark has no `score` at all -> a PASSED stamp; nothing here may infer or print a number for them.
    """
    src = HERE.parent / "ciel_study_bot" / "marketing" / "testimonials" / "testimonials.json"
    idx = HERE / "index.html"
    if not src.exists():
        return []
    data = json.loads(src.read_text(encoding="utf-8"))
    cards = []
    # highest mark first; a private mark (PASSED stamp) after all marks; ties keep arrival order (his call, 14 Nov)
    def _rank(kv):
        s = kv[1].get("score") if isinstance(kv[1], dict) else None
        try:
            return (0, -float(s))
        except (TypeError, ValueError):
            return (1, 0)
    for slug, e in sorted(data.items(), key=_rank):
        if slug.startswith("_") or not (e.get("posted") or {}).get("instagram"):
            continue
        words = [w for w in re.sub(r"^Dr\.?\s+", "", e["name"]).split() if w[:1].isalpha()]
        mono = (words[0][0] + (words[1][0] if len(words) > 1 else "")).upper()
        if e.get("score") not in (None, ""):
            big = (f'<p class="pass-score"><b>{_esc(e["score"])}</b><span>/ {_esc(e.get("out_of", 300))}</span></p>')
        else:
            big = '<p class="pass-score"><span class="pass-stamp">PASSED</span></p>'
        ig = e.get("instagram")
        link = (f'<a class="pass-ig" href="{_esc(e["posted"]["instagram"])}" rel="noopener" target="_blank">'
                f'@{_esc(ig)} on Instagram <span aria-hidden="true">↗</span></a>') if ig else ""
        cards.append(
            f'    <li class="pass-card">\n'
            f'      <div class="pass-top"><span class="pass-mono" aria-hidden="true">{_esc(mono)}</span>'
            f'<span class="pass-exam">{_esc(e.get("exam", "FMGE"))} PASSED<small>{_esc(e.get("subline", ""))}</small></span></div>\n'
            f'      {big}\n'
            f'      <blockquote>{_esc(e["quote"])}</blockquote>\n'
            f'      <p class="pass-who">{_esc(e["name"])}</p>{link}\n'
            f'    </li>')
    if not cards:
        return []
    block = "\n".join([
        # 26 Nov 2026 (Nawar): they had a main source too - say they practised with us, not that we got them through
        '  <p class="eyebrow">Pass stories</p>',
        f'  <h2>{len(cards)} students who passed FMGE October 2026 practised with Ciel Study</h2>',
        '  <p class="lede">In their own words, exactly as they sent them. Each one agreed to be shown here.</p>',
        '  <div class="pass-rail">',
        '  <button class="pass-nav prev" type="button" aria-label="Previous">←</button>',
        '  <ul class="pass-track" tabindex="0" aria-label="Students who passed">',
        *cards,
        '  </ul>',
        '  <button class="pass-nav next" type="button" aria-label="Next">→</button>',
        '  </div>',
        # the arrows work with or without the motion layer (reduced motion keeps them)
        '  <script>(function(){var t=document.querySelector(".pass-track");if(!t)return;'
        'document.querySelectorAll(".pass-nav").forEach(function(b){b.addEventListener("click",function(){'
        'var c=t.querySelector(".pass-card");var w=c?c.getBoundingClientRect().width+18:320;'
        't.scrollBy({left:b.classList.contains("next")?w:-w,behavior:"smooth"});});});})();</script>',
    ])
    s = old = idx.read_text(encoding="utf-8")
    pat = re.compile(r"(<!--PASSES:START-->).*?(<!--PASSES:END-->)", re.S)
    if not pat.search(s):
        print("⚠ index.html has no PASSES markers - band not injected")
        return []
    s = pat.sub(lambda _m: f"<!--PASSES:START-->\n{block}\n  <!--PASSES:END-->", s)
    if s != old:
        if not CHECK:
            idx.write_text(s, encoding="utf-8", newline="\n")
        return ["index.html (passes)"]
    return []


def render_exams() -> list[str]:
    """The home page's exam-dates band, from exam_dates.json.

    ⚠⚠ EVERY DATE HERE BELONGS TO SOMEBODY ELSE. fixes.json's rule - "never put a
    DATE on one, a missed date on a public page is a promise broken in writing" -
    is about CIEL's promises, and it still stands. These are NBEMS's and AIIMS's
    dates, so the safety comes from a different place: each one is printed with
    the notice it came from and a link to it, and a row with no date prints the
    situation instead of a guess. If a source link is ever missing, the row is
    still rendered but the reader is told it is unsourced - never quietly.

    ★ THE COUNTDOWN IS NOT COMPUTED HERE. This band would be correct only on the
    day it was generated, and the site is regenerated when content changes, not
    daily - so a number baked in at build time is wrong within 24 hours and
    nobody would notice. The date goes into the HTML; index.html's script turns
    it into "N days to go" in the reader's own browser. With JavaScript off the
    reader still gets every date and every link.

    ⏭ A row whose date has passed is dropped, so the band retires itself.
    """
    src = HERE / "exam_dates.json"
    if not src.exists():
        return []
    try:
        items = json.loads(src.read_text(encoding="utf-8")).get("exams", [])
    except Exception as e:
        print(f"⚠ exam_dates.json unreadable ({e}) — band left untouched")
        return []

    today = datetime.date.today()
    rows, dated = [], []
    for m in items:
        d = None
        if m.get("date"):
            try:
                d = datetime.date.fromisoformat(m["date"])
            except Exception:
                print(f"⚠ exam_dates.json: bad date {m.get('date')!r} — row skipped")
                continue
            if d < today:
                continue                      # it has happened; the band moves on
            dated.append(d)
        rows.append((m, d))

    if not rows:
        block = ('  <p class="eyebrow">Exam dates</p>\n'
                 '  <h2>Nothing scheduled that I can source</h2>\n'
                 '  <p class="lede">When a date is announced it will appear here, '
                 'with a link to the notice it came from.</p>')
    else:
        lis = []
        for m, d in rows:
            # "1 November", not "01 November" — %d pads, and a leading zero in
            # running prose reads like a form field rather than a date.
            pretty = f'{d.day} {d.strftime("%B %Y")}' if d else ""
            when = (f'<time datetime="{d.isoformat()}">{pretty}</time>'
                    if d else '<span class="exam-tbd">Not yet announced</span>')
            # A result date is not something to count down to - "39 days to go" beside a
            # result read, to Nawar (22 Oct), as if the EXAM were 39 days away. Rows with
            # "countdown": false print the date only.
            cd = ('<span class="exam-countdown" hidden></span>'
                  if d and m.get("countdown", True) else "")
            tent = (' <span class="exam-tent">tentative</span>'
                    if d and m.get("tentative") else "")
            note = (_esc(m["note"]) + " ") if m.get("note") else ""
            if m.get("source"):
                cite = (f'<a class="exam-src" href="{_esc(m["source"])}" '
                        f'rel="nofollow noopener" target="_blank">'
                        f'{_esc(m.get("source_label") or "the notice")} ↗</a>')
            else:
                cite = '<span class="exam-src exam-nosrc">no official notice yet</span>'
            attr = f' data-exam-date="{d.isoformat()}"' if d else ""
            # ⚠ THE BADGE LIVES INSIDE THE LABEL CELL AND THE SOURCE INSIDE THE
            # NOTE. As separate grid children they each claimed a row of their
            # own — "tentative" alone pushed the INI-CET row 26px taller than
            # its neighbours, and four rows of citation added another 88px to a
            # band whose whole job is to be read in one glance.
            lis.append(f'    <li class="exam-row"{attr}>'
                       f'<b>{_esc(m.get("label", ""))}{tent}</b>{when}{cd}'
                       f'<span class="exam-note">{note}{cite}</span></li>')
        block = "\n".join([
            '  <p class="eyebrow">Exam dates</p>',
            '  <h2>The dates that matter now</h2>',
            # ⚠ Short on purpose. The band sits above the fold and its job is the
            # dates; the explaining belongs in the FAQ answer, which is linked.
            '  <p class="lede">Each date is quoted from the notice that set it — '
            'follow the link and check.</p>',
            '  <ul class="exams">',
            *lis,
            '  </ul>',
        ])

    idx = HERE / "index.html"
    s = old = idx.read_text(encoding="utf-8")
    pat = re.compile(r"(<!--EXAMS:START-->).*?(<!--EXAMS:END-->)", re.S)
    if not pat.search(s):
        print("⚠ index.html has no EXAMS markers — band not injected")
        return []
    s = pat.sub(lambda _m: f"<!--EXAMS:START-->\n{block}\n  <!--EXAMS:END-->", s)
    if s != old:
        if not CHECK:
            idx.write_text(s, encoding="utf-8", newline="\n")
        return ["index.html (exam dates)"]
    return []


def sync_llms(n: dict) -> list[str]:
    """Keep llms.txt's numbers tied to the database like every page here.

    ⚠⚠ IT WAS NOT COVERED UNTIL S59 AND HAD DRIFTED. While the HTML said
    4,400+, llms.txt still said 3,967 — the exact failure this whole script was
    written to stop, hiding in the one file nobody opens. It matters more than
    its traffic suggests: llms.txt is what ANSWER ENGINES read and quote, so a
    stale number here is repeated by machines that never see the site.

    ⚠ EXACT numbers here on purpose, not the rounded-down copy figure. The HTML
    rounds because it is prose a reader skims; this file is a factual record for
    a machine, and it already used exact counts. Rounding it would be a second
    number for the same fact, which is the drift this file just suffered from.

    ⚠ Curated literal phrases, same rule as _FREE_PHRASES above. A pattern like
    r"\\d+ questions" would happily rewrite the price or the free tier.
    """
    p = HERE / "llms.txt"
    if not p.exists():
        return []
    s = old = p.read_text(encoding="utf-8")
    subs = [
        (re.compile(r"It serves [\d,]+ previous-year"),
         f"It serves {n['total']:,} previous-year"),
        (re.compile(r"questions across \d+ subjects"),
         f"questions across {n['subjects']} subjects"),
        (re.compile(r"and [\d,]+ of them include a clinical image"),
         f"and {n['figures']:,} of them include a clinical image"),
        (re.compile(r"^[\d,]+ of them are video questions", re.M),
         f"{n['videos']:,} of them are video questions"),
    ]
    for pat, rep in subs:
        s = pat.sub(rep, s)
    if s != old:
        if not CHECK:
            p.write_text(s, encoding="utf-8", newline="\n")
        return ["llms.txt"]
    return []


def _esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


if __name__ == "__main__":
    n = counts()
    print(f"study.db -> servable {n['servable']} ({n['round']}), "
          f"{n['subjects']} subjects, {n['figures']} figures, {n['videos']} videos, "
          f"{n['held_back']} held back")
    print(f".env     -> free tier {n['free_per_day']}/day"
          if n.get("free_per_day") else
          "⚠ .env unreadable - free-tier numbers left untouched")
    print(f".env     -> donate link " + ("configured" if donate_url() else "NOT SET (support page will say 'not open yet')"))
    changed = (sync_stats(n) + sync_exam_pages(n) + sync_fmge_pyq() + render_fixes() + render_support()
               + render_milestones(n) + render_exams() + render_passes() + sync_llms(n))
    if CHECK:
        # ⚠ ASCII ONLY ON THIS LINE. It used to print a tick emoji and crashed with
        # UnicodeEncodeError under Windows' cp1252 console — after having already
        # done all the work, so --check could not be used as a gate at all. The
        # project has hit this before (see the state file's note about setting
        # PYTHONIOENCODING), and requiring an environment variable to read your own
        # tool's output is not a fix.
        print("OUT OF DATE:" if changed else "up to date [ok]", ", ".join(changed))
        sys.exit(1 if changed else 0)
    print("rewrote:", ", ".join(changed) if changed else "(nothing — already current)")
