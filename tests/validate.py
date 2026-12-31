#!/usr/bin/env python3
"""Static consistency checks for index.html.

Guards against the drift that previously broke this site: hard-coded
chapter/scene metadata disagreeing with the story text, duplicated scene
numbers, and Yuki using stone-powered threads after Rensai muffled her
stone with lead in chapter 5.

Run:  python3 tests/validate.py
"""
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "index.html").read_text(encoding="utf-8")

failures = []


def check(cond, message):
    if not cond:
        failures.append(message)


def plain(fragment):
    text = re.sub(r"<[^>]+>", " ", fragment).replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", text).strip()


def word_count(fragment):
    text = plain(fragment)
    return len(text.split()) if text else 0


# --- document basics -------------------------------------------------------
check(re.search(r'<html[^>]*\blang="ru"', HTML) is not None, 'missing lang="ru" on <html>')
head_end = HTML.index("</head>")
check(HTML.index("<title>") < head_end, "<title> is not inside <head>")
check('name="description"' in HTML, "missing meta description")
check("claude:" not in HTML, "non-standard claude:* meta tags still present")
style_positions = [m.start() for m in re.finditer(r"<style", HTML)]
check(all(p < head_end for p in style_positions), "some <style> blocks are outside <head>")
check("atob(" not in HTML, "story is still obfuscated with atob/XOR blob")

# --- duplicate ids / anchor targets ---------------------------------------
ids = re.findall(r'\bid="([^"]+)"', HTML)
dupes = [i for i, c in Counter(ids).items() if c > 1]
check(not dupes, f"duplicate ids in document: {dupes}")
id_set = set(ids)
for href in re.findall(r'href="#([^"]+)"', HTML):
    check(href in id_set, f"anchor #{href} has no target element")

# --- story structure --------------------------------------------------------
main_m = re.search(r'<main class="wrap" id="story">(.*?)</main>', HTML, re.S)
check(main_m is not None, 'missing <main id="story">')
story = main_m.group(1) if main_m else ""
check("<p" in story, "story text is not present as plain HTML (no-JS fallback broken)")

sections = re.findall(r'<section class="chapter scene"[^>]*>.*?</section>', story, re.S)
check(len(sections) == 29, f"expected 29 scene sections, found {len(sections)}")

scene_numbers = [int(n) for n in re.findall(r'data-scene="(\d+)"', story)]
check(scene_numbers == list(range(1, 30)),
      f"data-scene sequence is not 1..29 contiguous: {scene_numbers}")

chapters = []  # (number, title, words)
current = None
for sec in sections:
    m = re.search(r'data-ch="(\d+)" data-title="([^"]+)"', sec)
    if m:
        current = [int(m.group(1)), m.group(2), 0]
        chapters.append(current)
    if current is not None:
        current[2] += word_count(sec)
check([c[0] for c in chapters] == [1, 2, 3, 4, 5],
      f"chapter data-ch sequence is not 1..5: {[c[0] for c in chapters]}")
for n, _title, _w in chapters:
    check(f'id="ch{n}"' in HTML, f"chapter section #ch{n} missing")

# reading-time formula shared with the page metadata
minutes = [int(w / 190 + 0.5) for _n, _t, w in chapters]
total_words = sum(w for _n, _t, w in chapters)
total_min = sum(minutes)

# both chapter lists (nav drawer + hero) must agree with the computed times
nav_mins = [int(x) for x in re.findall(r"<small>≈ (\d+) мин чтения</small>", HTML)]
hero_mins = [int(x) for x in re.findall(r'<span class="m">≈ (\d+) мин</span>', HTML)]
check(nav_mins == minutes, f"nav TOC minutes {nav_mins} != computed {minutes}")
check(hero_mins == minutes, f"hero chapter minutes {hero_mins} != computed {minutes}")

nav_hrefs = re.findall(r'href="(#ch\d)" data-n="\d+"', HTML)
hero_block_m = re.search(r'<ol class="herochs".*?</ol>', HTML, re.S)
hero_hrefs = re.findall(r'href="(#ch\d)"', hero_block_m.group(0)) if hero_block_m else []
expected_hrefs = [f"#ch{i}" for i in range(1, 6)]
check(nav_hrefs == expected_hrefs, f"nav TOC hrefs wrong: {nav_hrefs}")
check(hero_hrefs == expected_hrefs, f"hero chapter hrefs wrong: {hero_hrefs}")

# hero metadata must match the actual text
check("пять глав" in HTML and "четыре главы" not in HTML,
      "hero still says the wrong number of chapters")
meta_m = re.search(r"<span>([\d ]+) слов</span><span>≈ (\d+) мин чтения</span>", HTML)
check(meta_m is not None, "hero word/time meta not found")
if meta_m:
    hero_words = int(meta_m.group(1).replace(" ", ""))
    hero_total_min = int(meta_m.group(2))
    check(hero_words == total_words,
          f"hero word count {hero_words} != actual {total_words}")
    check(hero_total_min == total_min,
          f"hero reading time {hero_total_min} != sum of chapters {total_min}")
total_m = re.search(r"TOTAL=(\d+)", HTML)
check(total_m is not None and int(total_m.group(1)) == total_min,
      f"JS TOTAL != {total_min}")

# --- paragraph ids (stable bookmark anchors) -------------------------------
para_tags = re.findall(r"<p\b[^>]*>", story)
check(len(para_tags) >= 800, f"suspiciously few story paragraphs: {len(para_tags)}")
pids = []
for tag in para_tags:
    m = re.search(r'\bid="(p\d+)"', tag)
    check(m is not None, f"story paragraph without id: {tag[:80]}")
    if m:
        pids.append(m.group(1))
check(len(pids) == len(set(pids)), "duplicate paragraph ids in story")

# --- lore guard: no stone-powered weaving by Yuki after the lead ---------
paras_plain = [plain(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", story, re.S)]
lead_idx = next((i for i, t in enumerate(paras_plain) if "Свинец глухой" in t), None)
check(lead_idx is not None, "lead-on-stone scene not found in chapter 5")
check("Юки уже вязала" not in story, "old thread-weaving paragraph still present")
check("Юки натянула завесу" not in story, "old veil paragraph still present")
if lead_idx is not None:
    bad_pattern = re.compile(
        r"Юки (уже )?(вязала|накинула нить|обвела нитью|натянула завесу)", re.I)
    for i, text in enumerate(paras_plain):
        if i > lead_idx:
            check(not bad_pattern.search(text),
                  f"Yuki uses stone power after lead was applied (paragraph {i}): {text[:100]}")

# --- final battle (scene 29) must stay a real fight, not a walkover -------
battle_m = re.search(
    r'<section class="chapter scene"[^>]*data-scene="29"[^>]*>(.*?)</section>',
    story, re.S)
check(battle_m is not None, "final battle scene (29) not found")
if battle_m:
    battle_plain = plain(battle_m.group(1))
    battle_words = len(battle_plain.split())
    check(battle_words >= 1100,
          f"final battle scene too short/easy ({battle_words} words, expected >= 1100)")
    for beat in ("клещи", "зубами", "Третий камень"):
        check(beat in battle_plain, f"final battle missing beat: {beat}")

# --- Ayame one-hand choreography + canonical name spellings ----------------
# Ayame has only one functional hand by the finale (right hand severed,
# left regrowing): she must release Akoy's knife handle before catching
# Toya, and withdraw her thumb from Akoy's shoulder before that same left
# hand tears at the needle. See docs/consistency-audit.md.
story_plain = plain(story)
check("нож сам провернулся в боку" in story_plain,
      "p792: knife must turn from Akoy's struggle, not Ayame's second action")
check("Левая рука, стиснутая им, стала как железная" in story_plain,
      "p792: stone-strengthened hand must be Ayame's left hand gripped by Akoy")
release_idx = next((i for i, t in enumerate(paras_plain)
                    if "отпустила рукоять ножа" in t), None)
thumb_para_idx = next((i for i, t in enumerate(paras_plain)
                       if "большой палец левой руки" in t), None)
check(release_idx is not None and thumb_para_idx is not None
      and release_idx < thumb_para_idx,
      "Ayame must release the knife handle before thumbing Akoy's shoulder")
if thumb_para_idx is not None:
    battle_para = paras_plain[thumb_para_idx]
    thumb_at = battle_para.find("большой палец левой руки")
    withdraw_at = battle_para.find("Выдернув палец")
    needle_at = battle_para.find("дёрнула иглу левой рукой")
    check(0 <= thumb_at < withdraw_at < needle_at,
          "p801: Ayame must withdraw her thumb before the same left hand grabs the needle")
for variant in ("Аяме", "Аомэ", "Ренсай", "Сейдзи"):
    check(variant not in story_plain,
          f"non-canonical name spelling still present: {variant}")
check(re.search(r"\bрванула\b", story_plain, re.I) is None,
      "author style rule violated: the word «рванула» must not appear in the story")

# --- story-fx hooks must still match the text ------------------------------
for phrase in ("ударил колокол", "Свеча дрогнула", "КЛЯНУСЬ", "Рычаг опустился",
               "надрезал палец", "меня видишь"):
    check(phrase in plain(story), f"story-fx trigger phrase missing from text: {phrase}")

tense_m = re.search(r"var TENSE=\{([^}]*)\}", HTML)
check(tense_m is not None, "TENSE map not found in story-fx script")
if tense_m:
    scene_paras = {}
    for num, body in re.findall(
            r'<section class="chapter scene"[^>]*data-scene="(\d+)"[^>]*>(.*?)</section>',
            story, re.S):
        scene_paras[int(num)] = body.count("<p")
    for key, start, _end in re.findall(r"(\d+):\[(\d+),(\d+)\]", tense_m.group(1)):
        check(int(key) in scene_paras and int(start) < scene_paras[int(key)],
              f"TENSE[{key}] start {start} out of range for scene {key}")

# --- tint coverage for every scene -----------------------------------------
tint_values = {int(x) for x in re.findall(r'\.tint\[data-s="(\d+)"\]', HTML)}
check(tint_values == set(range(2, 30)),
      f"tint CSS covers {sorted(tint_values)}, expected 2..29")

# --- accessibility / print artefacts ---------------------------------------
check("prefers-reduced-motion:reduce" in HTML and "animation-duration:.01ms" in HTML,
      "global reduced-motion CSS missing")
check(".chapter[data-ch]{break-before:page}" in HTML, "print chapter page-break missing")
check("label.btn[for]" in HTML, "keyboard support for label-buttons missing")
check("eye-mute" in HTML, "eye overlay mute control missing")

# --- dead code --------------------------------------------------------------
check('id="embers"' not in HTML, "dead #embers canvas still present")
check("if(false)" not in HTML, "dead if(false) block still present")
check("body::after{" not in HTML, "duplicate CSS scroll-progress bar still present")

if failures:
    print(f"FAILED ({len(failures)} problem(s)):")
    for f in failures:
        print(" -", f)
    sys.exit(1)
print(f"OK: {len(chapters)} chapters, {total_words} words, {total_min} min total, "
      f"{len(sections)} scenes, {len(para_tags)} paragraphs — all consistent.")
