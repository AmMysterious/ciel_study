# -*- coding: utf-8 -*-
"""guide_pages.py - the "Crack MCQs" guide on the website: one hub page + one page per lesson.  0.2.1

18 Dec 2026 (Nawar: "incorporate this guide ... and optimise so it picks up on the internet"; he chose
website + bot, hub + one page per lesson). The lessons are the Telegram group posts in
ciel_study_bot/marketing/crack_mcqs/NN_*.txt - ONE source: edit the post, rebuild, and the page follows.
Each lesson page aims at its own search ("MCQ elimination technique", "how to answer EXCEPT questions", ...),
shows its real past question with the answer behind a tap, and links on to the next lesson and into the bot.

    python guide_pages.py            build every lesson listed in LESSONS whose file exists
    python guide_pages.py --check    say what would change, write nothing

A lesson goes public only when it has an entry in LESSONS below (title + description written by the lead),
so a draft sitting in the folder is never published by accident.
A picture question (20 Dec): NN_*.png beside NN_*.txt is shown under the stem; its alt text goes in PICS.
Public-text rules: no source names (never "Ed8", no coaching names), no counts of payers or money.
"""
from __future__ import annotations
import datetime, html, json, re, shutil, struct, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "ciel_study_bot" / "marketing" / "crack_mcqs"
BASE = "https://ammysterious.github.io/ciel_study"
BOT = "https://t.me/Ciel_Study_bot"
HUB = "crack-mcqs.html"
CHECK = "--check" in sys.argv
e = lambda s: html.escape(str(s), quote=True)

# n -> (slug, page title = the search it aims at, meta description). Order = lesson order.
LESSONS = {
    0: ("why-more-mcqs-is-not-enough", "Why doing more MCQs isn't enough for FMGE and NEET-PG",
        "Doing hundreds of MCQs builds false confidence. The two ways to get an MCQ right, and the 50-question "
        "method that actually raises FMGE and NEET-PG scores."),
    1: ("practise-like-the-real-exam", "How to practise MCQs like the real FMGE / NEET-PG exam",
        "Timed sets, no peeking, one sitting: how to make MCQ practice feel like the real FMGE, NEET-PG or "
        "INI-CET paper, and the one number that tells you the truth."),
    2: ("how-to-review-mcqs", "How to review MCQs: the wrong-answer review loop",
        "The review is where the marks are made. A step-by-step loop for every wrong (and lucky) answer, with "
        "spaced repetition so it sticks for FMGE and NEET-PG."),
    3: ("revise-a-subject-without-forgetting", "How to revise each subject so you don't forget it",
        "A fixed routine after every subject: one mixed timed set, a one-page mistake sheet, and spaced "
        "revisits at 1 week and 1 month, for FMGE and NEET-PG prep."),
    4: ("sleep-food-and-breaks", "Sleep, food and breaks: don't lose marks you already earned",
        "A tired, hungry brain misreads the stem and skips the NOT. Simple sleep, food and break rules for "
        "long FMGE and NEET-PG study days."),
    5: ("read-the-last-line-first", "MCQ trick: read the last line of a clinical question first",
        "Long clinical stems are built to drown you in detail. Read the last line first, with a real INI-CET "
        "2022 ventilator question worked step by step."),
    6: ("mcq-clue-words", "MCQ clue words: most common, investigation of choice, first line, gold standard",
        "One small word decides which correct-looking option they want. The clue words to circle, with a real "
        "FMGE breast-lump question: first investigation vs gold standard."),
    7: ("except-not-false-questions", "How to answer EXCEPT / NOT / FALSE MCQs without losing marks",
        "EXCEPT and NOT questions are the easiest marks to throw away. The True/False marking trick, worked on "
        "a real FMGE ritodrine question."),
    8: ("mcq-elimination-technique", "MCQ elimination technique: four options down to two",
        "You won't know every answer, and you don't need to. How to cut four options to two and let one clue "
        "decide, on a real FMGE forensic medicine question."),
    9: ("clinical-case-questions", "How to solve clinical case MCQs: age, sex, setting, timing",
        "Long clinical cases give the answer away early. Read age, sex, setting and timing first, worked step "
        "by step on a real FMGE 2021 paediatrics question."),
    10: ("image-based-questions", "How to answer image-based MCQs in FMGE and NEET-PG",
         "Look at the picture before the options. A five-step way to read any X-ray, slide or ECG in the exam, "
         "worked on a real FMGE 2025 hip X-ray question."),
    11: ("two-answers-look-right", "Two MCQ options look right? How to pick the best answer",
         "Stuck between two options that are both true? Next step vs best test, what comes first, which is more "
         "specific, on a real FMGE stroke question."),
    12: ("guess-or-skip-negative-marking", "Guess or skip? Negative marking in FMGE, NEET-PG and INI-CET",
         "FMGE has no negative marking, NEET-PG cuts 1 and INI-CET cuts a third. When a guess is worth it in each "
         "exam, worked on a real NEET-PG 2021 question."),
    13: ("time-management-in-the-exam", "Time management in FMGE, NEET-PG and INI-CET: seconds per question",
         "How many seconds you really get per question in each exam, how to run a timed section, and how to finish a "
         "long FMGE question in seconds."),
}
# lesson -> alt text of its picture. The alt says what the picture is, never what the answer is.
PICS = {10: "X-ray of the pelvis and both hips from the front, with an R marker on the patient's right side"}
KEYCAP = re.compile(r"^([0-9])\ufe0f?\u20e3\s*")
OPT = re.compile(r"^([A-D])\.\s+(.*)")


def lesson_file(n):
    hits = sorted(SRC.glob(f"{n:02d}_*.txt"))
    return hits[0] if hits else None


def pic_src(n):
    return lesson_file(n).with_suffix(".png")


def pic_name(n):
    return f"crack-mcqs-{LESSONS[n][0]}.png"


def url_of(n):
    return f"crack-mcqs-{LESSONS[n][0]}.html"


def inline(s: str) -> str:
    """escape, then link "Part N" mentions to that lesson's page."""
    out = e(s)
    return re.sub(r"\bPart (\d+)\b",
                  lambda m: (f'<a href="{url_of(int(m.group(1)))}">Lesson {m.group(1)}</a>'
                             if int(m.group(1)) in LESSONS else f"Lesson {m.group(1)}"), out)


def block_html(lines: list[str]) -> str:
    """one blank-line-separated block of a post -> html."""
    first = lines[0]
    m = KEYCAP.match(first)
    if m:                                       # a numbered step, its sub-lines as a list
        items = [KEYCAP.sub("", x) for x in lines]
        if all(KEYCAP.match(x) for x in lines):  # a run of steps: one ordered list
            return (f'<ol class="cmsteps" start="{m.group(1)}">' + "".join(f"<li>{inline(i)}</li>" for i in items)
                    + "</ol>")
        sub = "".join(f"<li>{inline(x.lstrip('• ').strip())}</li>" for x in lines[1:])
        return (f'<div class="step"><span class="num">{m.group(1)}</span><div><p>{inline(items[0])}</p>'
                + (f'<ul>{sub}</ul>' if sub else "") + "</div></div>")
    if first.startswith("✅ Answer"):
        return f'<p class="ans">{inline(first[1:].strip())}</p>' + "".join(f"<p>{inline(x)}</p>" for x in lines[1:])
    if len(lines) == 1:
        return f"<p>{inline(first)}</p>"
    lead, rest = (first, lines[1:]) if first.rstrip().endswith(":") or not first.startswith(("•", "✅")) else ("", lines)
    lead_html = f'<p class="lead">{inline(lead)}</p>' if lead else ""
    if rest and all(KEYCAP.match(x) for x in rest):     # "How to practise it:" + 1️⃣ 2️⃣ 3️⃣ -> a numbered list
        return lead_html + '<ol class="cmsteps">' + "".join(f"<li>{inline(KEYCAP.sub('', x))}</li>" for x in rest) + "</ol>"
    lis = "".join(f"<li>{inline(x[1:].strip() if x.startswith('•') else x)}</li>" for x in rest)
    return lead_html + f'<ul class="pts">{lis}</ul>'


def parse(n: int):
    raw = lesson_file(n).read_text(encoding="utf-8").replace("\r\n", "\n").strip().split("\n")
    title_line, lines = raw[0], raw[1:]
    while lines and (not lines[-1].strip() or lines[-1].startswith("Next:")):
        lines.pop()
    blocks, cur = [], []
    for ln in lines:
        if ln.strip():
            cur.append(ln.rstrip())
        elif cur:
            blocks.append(cur); cur = []
    if cur:
        blocks.append(cur)

    body, quiz, i = [], None, 0
    while i < len(blocks):
        b = blocks[i]
        if re.match(r"^Try (this one|it on this one)", b[0]):
            exam = re.search(r"\(([^)]+)\)", b[0])
            stem = " ".join(blocks[i + 1])
            opts = [OPT.match(x).groups() for x in blocks[i + 2] if OPT.match(x)]
            j, reveal, key = i + 3, [], None
            while j < len(blocks):
                reveal.append(blocks[j])
                a = re.match(r"✅ Answer:\s*([A-D])\.", blocks[j][0])
                j += 1
                if a:
                    key = a.group(1); break
            fig = ""
            if pic_src(n).exists():
                w, h = struct.unpack(">II", pic_src(n).read_bytes()[16:24])     # PNG header
                fig = f'<img class="fig" src="{pic_name(n)}" alt="{e(PICS[n])}" width="{w}" height="{h}">'
            label = f"A real past question ({e(exam.group(1))})" if exam else "A real past question"
            lis = "".join(f'<li data-k="{k}"><b>{k}.</b> {e(t)}</li>' for k, t in opts)
            body.append(f'<section class="pq"><h2>{label}</h2><p class="stem">{e(stem)}</p>{fig}'
                        f'<ol class="opts">{lis}</ol><details><summary>Show the answer and how to get there</summary>'
                        + "".join(block_html(r) for r in reveal) + "</details></section>")
            if key:
                quiz = {"@type": "Question", "name": stem, "eduQuestionType": "Multiple choice",
                        "suggestedAnswer": [{"@type": "Answer", "text": t} for k, t in opts if k != key],
                        "acceptedAnswer": {"@type": "Answer", "text": dict(opts)[key]}}
            i = j
            continue
        body.append(block_html(b))
        i += 1
    short = re.sub(r"^.*?Part \d+:\s*", "", title_line).strip()
    return short, "\n".join(body), quiz


STYLE = """<style>
.doc.guide { padding-top: 22px; }
.cm .crumb { font-size: .85rem; margin: 0 0 6px; }
.cm h1 { margin: 0 0 6px; }
.cm .kicker { font-size: .8rem; font-weight: 700; letter-spacing: .04em; text-transform: uppercase; color: var(--amber); margin: 0 0 4px; }
.cm .lead { margin: 14px 0 6px; color: var(--text); font-weight: 600; }
.cm ul.pts, .cm ol.cmsteps { margin: 0 0 10px; padding-left: 1.2em; }
.cm ul.pts li, .cm ol.cmsteps li { margin: 0 0 5px; }
.cm .step { display: flex; gap: 10px; margin: 12px 0; }
.cm .step .num { flex: none; width: 26px; height: 26px; border-radius: 50%; background: var(--surface); border: 1px solid var(--line); display: grid; place-items: center; font-weight: 700; font-size: .85rem; color: var(--amber); }
.cm .step p { margin: 2px 0 4px; }
.cm .step ul { margin: 0; padding-left: 1.1em; }
.cm .pq { margin: 18px 0; padding: 14px 16px; border: 1px solid var(--line); border-left: 3px solid var(--amber); border-radius: var(--radius-sm); background: var(--surface); }
.cm .pq h2 { margin: 0 0 8px; font-size: 1rem; }
.cm .stem { color: var(--text); margin: 0 0 8px; }
.cm .fig { display: block; width: 100%; max-width: 520px; height: auto; margin: 0 0 12px; border-radius: var(--radius-sm); }
.cm .opts { list-style: none; margin: 0 0 10px; padding: 0; }
.cm .opts li { margin: 0 0 4px; }
.cm .pq details summary { cursor: pointer; font-weight: 700; color: var(--text); }
.cm .pq details[open] summary { margin-bottom: 8px; }
.cm .ans { color: var(--text); font-weight: 700; margin: 10px 0 4px; }
.cm .pager { display: flex; justify-content: space-between; gap: 10px; margin: 26px 0 0; flex-wrap: wrap; }
.cm .pager a { font-weight: 700; font-size: .92rem; }
.cm .cta { margin: 22px 0 0; padding: 14px 16px; border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface); }
.cm .cta p { margin: 0 0 10px; }
.cm .lessons { list-style: none; margin: 14px 0 0; padding: 0; counter-reset: l; }
.cm .lessons li { margin: 0 0 8px; padding: 10px 14px; border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface); }
.cm .lessons a { font-weight: 700; color: var(--text); }
.cm .lessons span { display: block; font-size: .86rem; color: var(--text-dim); margin-top: 2px; }
.cm .lessons small { color: var(--amber); font-weight: 700; margin-right: 6px; }
.cm .part { margin: 22px 0 4px; font-size: 1.1rem; }
</style>
"""


def shell_parts(title, desc, url, ld):
    shell = (HERE / "fmge-previous-year-questions.html").read_text(encoding="utf-8")
    head = shell[:shell.index("<style>")]
    head = re.sub(r"<title>.*?</title>", f"<title>{e(title)} — Ciel Study</title>", head, flags=re.S)
    head = re.sub(r'(<meta property="og:title" content=")[^"]*', lambda m: m.group(1) + e(title), head)
    head = re.sub(r'(<meta (?:property="og:description"|name="description") content=")[^"]*',
                  lambda m: m.group(1) + e(desc), head)
    top = shell[shell.index("</head>"):shell.index('<main id="main"')]
    top = top.replace(' class="on">Topics<', '>Topics<').replace('href="notes.html">Notes<', 'href="notes.html" class="on">Notes<', 1)
    foot = shell[shell.index("</main>"):]
    head += (STYLE + f'<!--SEO:start-->\n<link rel="canonical" href="{url}">\n<meta property="og:url" content="{url}">\n\n<!--SEO:end-->\n'
             + "\n".join('<script type="application/ld+json">\n' + json.dumps(x, ensure_ascii=False, indent=1)
                         + "\n</script>" for x in ld) + "\n")
    return head, top, foot


ORG = {"@type": "Organization", "name": "Ciel Study", "url": f"{BASE}/"}


def build_lesson(n, parsed, today):
    slug, title, desc = LESSONS[n]
    short, body, quiz = parsed[n]
    url = f"{BASE}/{url_of(n)}"
    ld = [{"@context": "https://schema.org", "@type": "Article", "headline": title, "description": desc,
           "author": ORG, "publisher": ORG, "dateModified": today.isoformat(), "inLanguage": "en-IN",
           "isPartOf": {"@type": "CreativeWorkSeries", "name": "Crack MCQs: how to answer FMGE and NEET-PG MCQs",
                        "url": f"{BASE}/{HUB}"},
           "about": ["FMGE", "NEET-PG", "INI-CET", "MCQ exam technique"], "mainEntityOfPage": url},
          {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
              {"@type": "ListItem", "position": 1, "name": "Ciel Study", "item": f"{BASE}/"},
              {"@type": "ListItem", "position": 2, "name": "Notes", "item": f"{BASE}/notes.html"},
              {"@type": "ListItem", "position": 3, "name": "Crack MCQs", "item": f"{BASE}/{HUB}"},
              {"@type": "ListItem", "position": 4, "name": short, "item": url}]}]
    if quiz:
        ld.append({"@context": "https://schema.org", "@type": "Quiz", "name": title,
                   "educationalLevel": "Medical licensing exam (FMGE, NEET-PG, INI-CET)", "hasPart": [quiz]})
    head, top, foot = shell_parts(title, desc, url, ld)
    keys = sorted(LESSONS)
    k = keys.index(n)
    prev = (f'<a href="{url_of(keys[k-1])}">&larr; Lesson {keys[k-1]}: {e(parsed[keys[k-1]][0])}</a>'
            if k > 0 else f'<a href="{HUB}">&larr; All lessons</a>')
    nxt = (f'<a href="{url_of(keys[k+1])}">Lesson {keys[k+1]}: {e(parsed[keys[k+1]][0])} &rarr;</a>'
           if k + 1 < len(keys) else f'<a href="{HUB}">All lessons &rarr;</a>')
    page = (head + top +
            f'<main id="main" class="wrap doc guide cm">\n'
            f'<p class="crumb"><a href="notes.html">Notes</a> &rsaquo; <a href="{HUB}">Crack MCQs</a> &rsaquo; Lesson {n}</p>\n'
            f'<p class="kicker">Crack MCQs · Lesson {n}</p>\n<h1>{e(short)}</h1>\n{body}\n'
            f'<div class="cta"><p>Practise it on real past questions: FMGE, NEET-PG and INI-CET, every answer '
            f'explained. Free to start, no sign-up.</p><a class="btn btn-primary" href="{BOT}?start=crack_{n}" '
            f'rel="noopener">Practise free on Telegram</a></div>\n'
            f'<nav class="pager" aria-label="Lessons">{prev}{nxt}</nav>\n' + foot)
    return url_of(n), page


PART1 = "How to practise"
PART2 = "How to answer"


def build_hub(parsed, today):
    title = "How to crack FMGE and NEET-PG MCQs: a free step-by-step guide"
    desc = ("A free lesson-by-lesson guide to MCQ technique for FMGE, NEET-PG and INI-CET: how to practise, how to "
            "review, and how to answer, each technique worked on a real past question.")
    url = f"{BASE}/{HUB}"
    ld = [{"@context": "https://schema.org", "@type": "CollectionPage", "name": title, "description": desc,
           "url": url, "publisher": ORG, "dateModified": today.isoformat(), "inLanguage": "en-IN",
           "mainEntity": {"@type": "ItemList", "itemListElement": [
               {"@type": "ListItem", "position": i + 1, "name": LESSONS[n][1], "url": f"{BASE}/{url_of(n)}"}
               for i, n in enumerate(sorted(LESSONS))]}},
          {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
              {"@type": "ListItem", "position": 1, "name": "Ciel Study", "item": f"{BASE}/"},
              {"@type": "ListItem", "position": 2, "name": "Notes", "item": f"{BASE}/notes.html"},
              {"@type": "ListItem", "position": 3, "name": "Crack MCQs", "item": url}]}]
    head, top, foot = shell_parts(title, desc, url, ld)

    def item(n):
        return (f'<li><small>{n}</small><a href="{url_of(n)}">{e(parsed[n][0])}</a>'
                f'<span>{e(LESSONS[n][2])}</span></li>')
    p1 = [n for n in sorted(LESSONS) if n <= 4]
    p2 = [n for n in sorted(LESSONS) if n > 4]
    page = (head + top +
            f'<main id="main" class="wrap doc guide cm">\n'
            f'<p class="crumb"><a href="notes.html">Notes</a> &rsaquo; Crack MCQs</p>\n<p class="kicker">Free guide</p>\n<h1>How to crack FMGE and NEET-PG MCQs</h1>\n'
            f'<p>There are only two ways to get an MCQ right: you know the concept, or you eliminate the wrong '
            f'options until the right one is left. This guide trains both, one short lesson at a time. Every '
            f'technique is shown on a real past question from FMGE, NEET-PG or INI-CET.</p>\n'
            f'<h2 class="part">Part 1 · {PART1}</h2>\n<ol class="lessons">{"".join(item(n) for n in p1)}</ol>\n'
            + (f'<h2 class="part">Part 2 · {PART2}</h2>\n<ol class="lessons">{"".join(item(n) for n in p2)}</ol>\n'
               if p2 else "")
            + f'<p class="fine">All 14 lessons are here. Updated {today.day} {today:%b %Y}.</p>\n'
            f'<div class="cta"><p>Put each lesson to work on real past questions, with every answer explained. '
            f'Free to start on Telegram, no sign-up.</p><a class="btn btn-primary" href="{BOT}?start=crack_hub" '
            f'rel="noopener">Practise free on Telegram</a></div>\n' + foot)
    return HUB, page


def main():
    today = datetime.date.today()
    nums = [n for n in sorted(LESSONS) if lesson_file(n)]
    missing = [n for n in LESSONS if n not in nums]
    if missing:
        sys.exit(f"LESSONS lists {missing} but no file exists for them in {SRC}")
    parsed = {n: parse(n) for n in nums}
    pages = [build_lesson(n, parsed, today) for n in nums] + [build_hub(parsed, today)]
    strip = lambda s: re.sub(r"Updated \d+ \w+ \d{4}|\"dateModified\": \"[\d-]+\"", "", s)
    changed = []
    for name, page in pages:
        f = HERE / name
        old = f.read_text(encoding="utf-8") if f.exists() else ""
        if strip(old) != strip(page):
            changed.append(name)
            if not CHECK:
                f.write_text(page, encoding="utf-8", newline="\n")
    for n in nums:
        src, dst = pic_src(n), HERE / pic_name(n)
        if src.exists() and (not dst.exists() or dst.read_bytes() != src.read_bytes()):
            changed.append(dst.name)
            if not CHECK:
                shutil.copyfile(src, dst)
    # 19 Dec (Nawar): the guide is reached from the Notes page, not the menu - its lesson list, between markers
    notes = HERE / "notes.html"
    lst = ('<ul class="glist">' + "".join(f'<li><small>{n}</small><a href="{url_of(n)}">{e(parsed[n][0])}</a></li>'
                                          for n in nums) + "</ul>")
    h = notes.read_text(encoding="utf-8")
    h2 = re.sub(r"<!--GUIDE:list-->.*?<!--/GUIDE-->", lambda _: f"<!--GUIDE:list-->{lst}<!--/GUIDE-->", h, flags=re.S)
    if h2 != h:
        changed.append(notes.name)
        if not CHECK:
            notes.write_text(h2, encoding="utf-8", newline="\n")
    bad = [n for n, p in pages if re.search(r"\bEd8\b|Marrow|PrepLadder|DAMS|Cerebellum", p)]
    if bad:
        sys.exit(f"STOP: a source / coaching name in {bad}")
    print(("would change: " if CHECK else "written: ") + (", ".join(changed) or "nothing"))


if __name__ == "__main__":
    main()
