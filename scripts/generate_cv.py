#!/usr/bin/env python3
"""Generate an ATS-friendly PDF CV directly from index.html.

Uses only the Python standard library and headless Microsoft Edge/Chrome.
Run from the repository root:
    python scripts/generate_cv.py
"""

from __future__ import annotations

import html
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX_HTML = ROOT / "index.html"
OUTPUT_PDF = ROOT / "assets" / "cv" / "Mohammed-Al-Hajj-CV.pdf"

PLACEHOLDER_SNIPPETS = (
    "i am alone, and feel the charm of existence",
    "a beautiful place full of life that makes you feel like family",
)

EDGE_CANDIDATES = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
)


def strip_comments(raw: str) -> str:
    return re.sub(r"<!--.*?-->", "", raw, flags=re.S)


def clean_text(raw: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.;:)])", r"\1", text)
    text = re.sub(r"\(\s+", "(", text)
    return text


def is_placeholder(text: str) -> bool:
    low = text.lower()
    return any(snippet in low for snippet in PLACEHOLDER_SNIPPETS)


def extract_section(doc: str, section_id: str) -> str:
    match = re.search(
        rf'<section[^>]*id="{re.escape(section_id)}"[^>]*>(.*?)</section>',
        doc,
        flags=re.S | re.I,
    )
    return match.group(1) if match else ""


def extract_list_after_h3(block: str, heading: str) -> list[str]:
    pattern = rf"<h3>\s*{re.escape(heading)}\s*</h3>(?:\s*<p>.*?</p>)?\s*<ul[^>]*>(.*?)</ul>"
    match = re.search(pattern, block, flags=re.S | re.I)
    if not match:
        return []
    return [clean_text(li) for li in re.findall(r"<li[^>]*>(.*?)</li>", match.group(1), flags=re.S | re.I)]


def extract_links_from_li_block(block: str, heading: str) -> list[tuple[str, list[tuple[str, str]]]]:
    pattern = rf"<h3>\s*{re.escape(heading)}\s*</h3>(?:\s*<p>.*?</p>)?\s*<ul[^>]*>(.*?)</ul>"
    match = re.search(pattern, block, flags=re.S | re.I)
    if not match:
        return []
    items: list[tuple[str, list[tuple[str, str]]]] = []
    for li in re.findall(r"<li[^>]*>(.*?)</li>", match.group(1), flags=re.S | re.I):
        links = [
            (html.unescape(href), clean_text(label))
            for href, label in re.findall(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', li, flags=re.S | re.I)
        ]
        items.append((clean_text(li), links))
    return items


def parse_portfolio(raw_html: str) -> dict:
    doc = strip_comments(raw_html)
    home = extract_section(doc, "home")
    about = extract_section(doc, "about")
    resume = extract_section(doc, "resume")
    skills_sec = extract_section(doc, "skills")
    works = extract_section(doc, "works")

    # Identity & contact from .biography
    bio: dict[str, str] = {}
    bio_match = re.search(r'<div class="biography">(.*?)</ul>', about, flags=re.S | re.I)
    if bio_match:
        for li in re.findall(r"<li[^>]*>(.*?)</li>", bio_match.group(1), flags=re.S | re.I):
            m = re.search(r"<strong>([^<:]+):?</strong>\s*(.*)", li, flags=re.S | re.I)
            if m:
                bio[clean_text(m.group(1)).lower()] = clean_text(m.group(2))

    # Focus subtitle
    focus_match = re.search(r'<p class="intro-focus">(.*?)</p>', home, flags=re.S | re.I)
    focus = clean_text(focus_match.group(1)) if focus_match else ""

    # Social links
    linkedin_m = re.search(r'href="(https://www\.linkedin\.com/[^"]+)"', home)
    github_m = re.search(r'href="(https://github\.com/[^"]+)"', home)

    # Profile paragraphs
    profile_m = re.search(r"<h3>\s*Profile\s*</h3>(.*?)</div>", about, flags=re.S | re.I)
    profile_paragraphs = (
        [clean_text(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", profile_m.group(1), flags=re.S | re.I)]
        if profile_m
        else []
    )

    # Resume Education & Experience timelines
    def parse_timeline(heading: str) -> list[dict[str, str]]:
        m = re.search(
            rf"<h3>\s*{re.escape(heading)}\s*</h3>.*?<ul class=\"timeline\"[^>]*>(.*?)</ul>",
            resume,
            flags=re.S | re.I,
        )
        if not m:
            return []
        entries: list[dict[str, str]] = []
        for li in re.findall(r"<li[^>]*>(.*?)</li>", m.group(1), flags=re.S | re.I):
            date_m = re.search(r'<span class="month">(.*?)</span>', li, flags=re.S | re.I)
            title_m = re.search(r"<h3>(.*?)</h3>", li, flags=re.S | re.I)
            heading_m = re.search(r'<div class="timeline-heading">(.*?)</div>', li, flags=re.S | re.I)
            spans = (
                [clean_text(s) for s in re.findall(r"<span[^>]*>(.*?)</span>", heading_m.group(1), flags=re.S | re.I)]
                if heading_m
                else []
            )
            body_m = re.search(r'<div class="timeline-body">(.*?)</div>', li, flags=re.S | re.I)
            body = clean_text(body_m.group(1)) if body_m else ""
            if is_placeholder(body):
                body = ""
            entries.append(
                {
                    "date": clean_text(date_m.group(1)) if date_m else "",
                    "title": clean_text(title_m.group(1)) if title_m else "",
                    "subtitle": spans[0] if spans else "",
                    "meta": spans[1] if len(spans) > 1 else "",
                    "body": body,
                }
            )
        return entries

    # Core rated skills from #skills progress bars
    core_skills: list[tuple[str, str]] = []
    for block in re.findall(r'<div class="skill-progress">(.*?)</div>\s*<!--\s*/\.progress\s*-->', skills_sec, flags=re.S | re.I):
        name_m = re.search(r"<h3>(.*?)</h3>", block, flags=re.S | re.I)
        level_m = re.search(r"<span>(.*?)</span>", block, flags=re.S | re.I)
        if name_m and level_m:
            core_skills.append((clean_text(name_m.group(1)), clean_text(level_m.group(1))))

    # Fallback if HTML comments were stripped before matching
    if not core_skills:
        for name, level in re.findall(
            r'<div class="skill-title">\s*<h3>(.*?)</h3>\s*</div>.*?<div class="progress-bar[^"]*"[^>]*>\s*<span>(.*?)</span>',
            skills_sec,
            flags=re.S | re.I,
        ):
            core_skills.append((clean_text(name), clean_text(level)))

    # Additional skills grouped under h4
    additional_groups: list[tuple[str, list[str]]] = []
    add_m = re.search(r'<div class="additional-skills[^"]*">(.*?)</div>\s*</div>\s*$', skills_sec, flags=re.S | re.I)
    add_block = add_m.group(1) if add_m else skills_sec
    for heading, tags_html in re.findall(
        r"<h4>(.*?)</h4>\s*<div class=\"skill-tags\">(.*?)</div>",
        add_block,
        flags=re.S | re.I,
    ):
        tags = [clean_text(t) for t in re.findall(r'<span class="skill-tag">(.*?)</span>', tags_html, flags=re.S | re.I)]
        additional_groups.append((clean_text(heading), tags))

    # Featured project detail cards
    featured: list[dict] = []
    fp_m = re.search(r'<div id="featured-projects"[^>]*>(.*)', works, flags=re.S | re.I)
    if fp_m:
        for chunk in fp_m.group(1).split('<div class="project-detail-card">')[1:]:
            title_m = re.search(r"<h4>(.*?)</h4>", chunk, flags=re.S | re.I)
            meta_m = re.search(r'<div class="project-detail-meta">(.*?)</div>', chunk, flags=re.S | re.I)
            desc_m = re.search(r"<p>(.*?)</p>", chunk, flags=re.S | re.I)
            tags_m = re.search(r'<div class="project-detail-tags">(.*?)</div>', chunk, flags=re.S | re.I)
            links_m = re.search(r'<div class="project-detail-links">(.*?)</div>', chunk, flags=re.S | re.I)
            links = (
                [
                    (html.unescape(href), clean_text(label))
                    for href, label in re.findall(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', links_m.group(1), flags=re.S | re.I)
                ]
                if links_m
                else []
            )
            featured.append(
                {
                    "title": clean_text(title_m.group(1)) if title_m else "",
                    "meta": clean_text(meta_m.group(1)) if meta_m else "",
                    "desc": clean_text(desc_m.group(1)) if desc_m else "",
                    "tags": clean_text(tags_m.group(1)) if tags_m else "",
                    "links": links,
                }
            )

    # Extra project links from #grid for additional projects
    grid_links: dict[str, str] = {}
    for item in re.findall(r'<div class="portfolio-item[^>]*>(.*?)<!--\s*/\.portfolio-item\s*-->', strip_comments(raw_html), flags=re.S | re.I):
        pass
    for block in re.findall(r'<div class="portfolio">(.*?)<div class="portfolio-info', works, flags=re.S | re.I):
        hrefs = re.findall(r'<a[^>]*href="(https?://[^"]+)"', block)
        if hrefs:
            for h in hrefs:
                if "fimy.nl" in h:
                    grid_links["international federation"] = h
                elif "toBabk" in h:
                    grid_links["tobabak"] = h
                elif "karend" in h:
                    grid_links["karend"] = h
                elif "drop_off" in h:
                    grid_links["dropoff"] = h

    all_about_projects = extract_links_from_li_block(about, "Projects")
    featured_keys = ("detect_unused_code", "easy wallet", "easy agent")
    additional_projects: list[tuple[str, str | None]] = []
    for text, _ in all_about_projects:
        low = text.lower()
        if any(k in low for k in featured_keys):
            continue
        url = None
        for key, href in grid_links.items():
            if key in low:
                url = href
                break
        if "mdalhagg.github.io" in low:
            url = "https://mdalhagg.github.io/"
        additional_projects.append((text, url))

    return {
        "name": bio.get("name", "Mohammed Al-hajj"),
        "focus": focus,
        "location": bio.get("address", "Sana'a, Yemen"),
        "phone": bio.get("phone", ""),
        "email": bio.get("email", ""),
        "linkedin": linkedin_m.group(1) if linkedin_m else "",
        "github": github_m.group(1) if github_m else "",
        "portfolio": "https://mdalhagg.github.io/",
        "profile": profile_paragraphs,
        "experience": parse_timeline("Experience"),
        "education": parse_timeline("Education"),
        "featured_projects": featured,
        "additional_projects": additional_projects,
        "core_skills": core_skills,
        "additional_skills": additional_groups,
        "services": extract_list_after_h3(about, "Services"),
        "languages": extract_list_after_h3(about, "Languages"),
        "personal_skills": extract_list_after_h3(about, "Personal Skills"),
    }


def e(val: str) -> str:
    return html.escape(val, quote=True)


def short_edu_body(text: str, title: str) -> str:
    if not text:
        return ""
    if "sana'a community college" in text.lower():
        return "Studied Information Technology (2015–2019), graduating with a grade of 87%."
    if len(text) > 190:
        first_sentence = text.split(". ")[0].strip()
        return first_sentence + ("." if not first_sentence.endswith(".") else "")
    return text


def render_cv_html(data: dict) -> str:
    # Build contact line
    contact_parts = []
    if data["location"]:
        contact_parts.append(e(data["location"]))
    if data["phone"]:
        phone_display = data["phone"].replace("(967) ", "+967 ")
        contact_parts.append(f'<a href="tel:{e(re.sub(r"[^+0-9]", "", phone_display))}">{e(phone_display)}</a>')
    if data["email"]:
        contact_parts.append(f'<a href="mailto:{e(data["email"])}">{e(data["email"])}</a>')
    if data["portfolio"]:
        contact_parts.append(f'<a href="{e(data["portfolio"])}">mdalhagg.github.io</a>')

    link_parts = []
    if data["linkedin"]:
        link_parts.append(f'<a href="{e(data["linkedin"])}">linkedin.com/in/mohammed-al-hagg-8a49aa213</a>')
    if data["github"]:
        link_parts.append(f'<a href="{e(data["github"])}">github.com/mdalhagg</a>')
    link_parts.append('<a href="https://pub.dev/packages/detect_unused_code">pub.dev/packages/detect_unused_code</a>')

    # Experience HTML
    exp_html = []
    for item in data["experience"]:
        sub_parts = [p for p in (item["subtitle"], item["meta"]) if p]
        subtitle = " · ".join(sub_parts)
        body_html = f'<p class="entry-desc">{e(item["body"])}</p>' if item["body"] else ""
        exp_html.append(
            f"""<article class="entry">
              <div class="entry-head">
                <div>
                  <span class="entry-title">{e(item["title"])}</span>
                  {f'<div class="entry-sub">{e(subtitle)}</div>' if subtitle else ''}
                </div>
                <span class="entry-date">{e(item["date"])}</span>
              </div>
              {body_html}
            </article>"""
        )

    # Featured Projects HTML
    fp_html = []
    for p in data["featured_projects"]:
        links_markup = " | ".join(
            f'<a href="{e(href)}">{e(label)}</a>' for href, label in p["links"]
        )
        if not links_markup:
            links_markup = '<span class="muted">Private / Confidential</span>'
        fp_html.append(
            f"""<article class="entry project-entry">
              <div class="entry-head">
                <span class="entry-title">{e(p["title"])}</span>
                <span class="entry-date">{e(p["meta"])}</span>
              </div>
              <p class="entry-desc">{e(p["desc"])}</p>
              <div class="project-foot">
                <span>{e(p["tags"])}</span>
                <span>{links_markup}</span>
              </div>
            </article>"""
        )

    # Additional Projects HTML
    ap_html = []
    for text, url in data["additional_projects"]:
        if url:
            if "play.google.com" in url:
                label = "Google Play"
            else:
                label = re.sub(r"^https?://", "", url).rstrip("/")
            ap_html.append(f'<li>{e(text)} (<a href="{e(url)}">{e(label)}</a>)</li>')
        else:
            ap_html.append(f"<li>{e(text)}</li>")

    # Skills HTML
    core_skill_pills = "".join(
        f'<span class="pill pill-core"><strong>{e(name)}</strong> · {e(level)}</span>'
        for name, level in data["core_skills"]
    )
    add_groups_html = []
    for heading, tags in data["additional_skills"]:
        pills = "".join(f'<span class="pill">{e(t)}</span>' for t in tags)
        add_groups_html.append(
            f'<div class="skill-group"><div class="skill-group-title">{e(heading)}</div><div class="pill-wrap">{pills}</div></div>'
        )

    # Education HTML
    edu_html = []
    for item in data["education"]:
        desc = short_edu_body(item["body"], item["title"])
        edu_html.append(
            f"""<article class="entry edu-entry">
              <div class="entry-head">
                <div>
                  <span class="entry-title">{e(item["title"])}</span>
                  <div class="entry-sub">{e(item["subtitle"])}</div>
                </div>
                <span class="entry-date">{e(item["date"])}</span>
              </div>
              {f'<p class="entry-desc">{e(desc)}</p>' if desc else ''}
            </article>"""
        )

    services_html = "".join(f'<span class="pill pill-service">{e(s)}</span>' for s in data["services"])
    langs_html = "".join(f"<li>{e(l)}</li>" for l in data["languages"])
    personal_html = "".join(f"<li>{e(p)}</li>" for p in data["personal_skills"])
    summary_html = "".join(f"<p>{e(p)}</p>" for p in data["profile"])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>{e(data["name"])} — CV</title>
<style>
  @page {{
    size: A4;
    margin: 8.5mm 11mm 8.5mm 11mm;
  }}
  * {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }}
  body {{
    font-family: "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    color: #1f2933;
    font-size: 8.1pt;
    line-height: 1.3;
    background: #fff;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}
  a {{
    color: #2f7d65;
    text-decoration: none;
  }}
  .cv-header {{
    border-bottom: 2.5px solid #68c3a3;
    padding-bottom: 6px;
    margin-bottom: 8px;
  }}
  .cv-name {{
    font-size: 19.5pt;
    font-weight: 700;
    color: #1a2430;
    letter-spacing: 0.3px;
    line-height: 1.08;
  }}
  .cv-headline {{
    font-size: 9.2pt;
    font-weight: 600;
    color: #2f7d65;
    margin-top: 2px;
    letter-spacing: 0.2px;
  }}
  .cv-contact {{
    margin-top: 3.5px;
    font-size: 7.7pt;
    color: #4b5563;
  }}
  .cv-contact span {{
    white-space: nowrap;
  }}
  .sep {{
    color: #9ca3af;
    margin: 0 4.5px;
  }}
  section {{
    margin-bottom: 7.5px;
  }}
  h2 {{
    font-size: 8.9pt;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.7px;
    color: #1a2430;
    border-bottom: 1px solid #d1d5db;
    padding-bottom: 1.5px;
    margin-bottom: 4.5px;
    break-after: avoid;
    page-break-after: avoid;
  }}
  h2::before {{
    content: "";
    display: inline-block;
    width: 3.5px;
    height: 9px;
    background: #68c3a3;
    margin-right: 5px;
    vertical-align: -1px;
  }}
  .summary p {{
    margin-bottom: 3px;
    font-size: 7.9pt;
    color: #374151;
    text-align: left;
  }}
  .summary p:last-child {{
    margin-bottom: 0;
  }}
  .entry {{
    margin-bottom: 4.5px;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  .entry:last-child {{
    margin-bottom: 0;
  }}
  .entry-head {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 8px;
  }}
  .entry-title {{
    font-size: 8.4pt;
    font-weight: 700;
    color: #1a2430;
  }}
  .entry-sub {{
    font-size: 7.5pt;
    font-weight: 600;
    color: #2f7d65;
  }}
  .entry-date {{
    font-size: 7.4pt;
    font-weight: 600;
    color: #4b5563;
    white-space: nowrap;
    flex-shrink: 0;
  }}
  .entry-desc {{
    font-size: 7.6pt;
    color: #374151;
    margin-top: 1.5px;
    line-height: 1.28;
  }}
  .project-entry {{
    padding: 4px 7px;
    border-left: 2.5px solid #68c3a3;
    background: #f8fbfa;
    margin-bottom: 4px;
  }}
  .project-foot {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 8px;
    font-size: 7.3pt;
    color: #374151;
    margin-top: 2px;
  }}
  .muted {{
    color: #6b7280;
    font-style: italic;
  }}
  .compact-list {{
    padding-left: 13px;
    font-size: 7.45pt;
    color: #374151;
  }}
  .compact-list li {{
    margin-bottom: 1.5px;
  }}
  .projects-two-col {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    column-gap: 16px;
    list-style-position: inside;
    padding-left: 0;
  }}
  .pill-wrap {{
    display: flex;
    flex-wrap: wrap;
    gap: 3px 4px;
  }}
  .pill {{
    display: inline-block;
    padding: 1.2px 5.5px;
    font-size: 7.15pt;
    background: #f1f5f9;
    border: 1px solid #d7e2df;
    border-radius: 2px;
    color: #1f2933;
  }}
  .pill-core {{
    background: #eef8f4;
    border-color: #b7e1d1;
  }}
  .pill-service {{
    background: #f8fafc;
    border-color: #cbd5e1;
  }}
  .skill-group {{
    margin-top: 4px;
  }}
  .skill-group-title {{
    font-size: 7.2pt;
    font-weight: 700;
    color: #2f7d65;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    margin-bottom: 2px;
  }}
  .two-col {{
    display: grid;
    grid-template-columns: 1fr 1.8fr;
    gap: 14px;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  .footer-note {{
    margin-top: 6px;
    padding-top: 3px;
    border-top: 1px solid #e5e7eb;
    font-size: 7pt;
    color: #6b7280;
    text-align: center;
  }}
</style>
</head>
<body>
  <header class="cv-header">
    <div class="cv-name">{e(data["name"])}</div>
    <div class="cv-headline">{e(data["focus"])}</div>
    <div class="cv-contact">{"<span class='sep'>|</span>".join(contact_parts)}</div>
    <div class="cv-contact">{"<span class='sep'>|</span>".join(link_parts)}</div>
  </header>

  <section class="summary">
    <h2>Profile</h2>
    {summary_html}
  </section>

  <section>
    <h2>Featured Fintech &amp; Open-Source Projects</h2>
    {"".join(fp_html)}
  </section>

  <section>
    <h2>Experience</h2>
    {"".join(exp_html)}
  </section>

  <section>
    <h2>Additional Projects</h2>
    <ul class="compact-list projects-two-col">
      {"".join(ap_html)}
    </ul>
  </section>

  <section>
    <h2>Technical Skills</h2>
    <div class="pill-wrap">{core_skill_pills}</div>
    {"".join(add_groups_html)}
  </section>

  <section>
    <h2>Education</h2>
    {"".join(edu_html)}
  </section>

  <section>
    <h2>Services</h2>
    <div class="pill-wrap">{services_html}</div>
  </section>

  <div class="two-col">
    <section>
      <h2>Languages</h2>
      <ul class="compact-list">{langs_html}</ul>
    </section>
    <section>
      <h2>Personal Skills</h2>
      <ul class="compact-list">{personal_html}</ul>
    </section>
  </div>

  <div class="footer-note">
    Generated directly from portfolio data · <a href="{e(data["portfolio"])}">https://mdalhagg.github.io/</a>
  </div>
</body>
</html>
"""


def find_browser() -> Path:
    for path in EDGE_CANDIDATES:
        if path.exists():
            return path
    raise FileNotFoundError("Microsoft Edge or Google Chrome executable was not found.")


def main() -> int:
    if not INDEX_HTML.exists():
        print(f"Missing {INDEX_HTML}", file=sys.stderr)
        return 1

    raw = INDEX_HTML.read_text(encoding="utf-8")
    data = parse_portfolio(raw)
    cv_html = render_cv_html(data)

    OUTPUT_PDF.parent.mkdir(parents=True, exist_ok=True)
    browser = find_browser()

    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / "cv.html"
        html_path.write_text(cv_html, encoding="utf-8")
        # Also allow saving preview HTML if --dump-html is passed
        if "--dump-html" in sys.argv:
            dump = ROOT / "assets" / "cv" / "cv-preview.html"
            dump.write_text(cv_html, encoding="utf-8")

        cmd = [
            str(browser),
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={OUTPUT_PDF}",
            html_path.as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if res.returncode != 0 or not OUTPUT_PDF.exists():
            print("PDF generation failed:", res.stderr or res.stdout, file=sys.stderr)
            return 1

    size_kb = OUTPUT_PDF.stat().st_size / 1024
    print(f"Generated {OUTPUT_PDF} ({size_kb:.1f} KB)")
    print(
        f"Parsed: {len(data['experience'])} experience, "
        f"{len(data['featured_projects'])} featured projects, "
        f"{len(data['additional_projects'])} additional projects, "
        f"{len(data['core_skills'])} core skills, "
        f"{len(data['education'])} education, "
        f"{len(data['services'])} services, "
        f"{len(data['languages'])} languages."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
