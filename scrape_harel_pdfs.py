"""
Harel Pension – Full PDF/File Scraper
=====================================
1) Uses Playwright once to get all investment track names + treasury codes.
2) Calls the Harel API for each track to get all files grouped by sub-section and year.
3) Also collects static PDFs from the page HTML (BeautifulSoup).
4) Outputs full hierarchy and saves JSON.

Hierarchy:  Track (section) → Sub-section (tab) → Year → File (PDF/Excel)
"""

import requests
import json
import sys
import time
from urllib.parse import unquote
from bs4 import BeautifulSoup

# Force UTF-8 output on Windows
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PAGE_URL = "https://www.harel-group.co.il/long-term-savings/pension/funds/harel-pension"
API_URL = "https://digital.harel-group.co.il/investment-routes-backend/investmentFiles"
PRODUCT_ID = 5924  # הראל פנסיה


TRACKS = [
    {"name": "אג\"ח סחיר", "treasuryCode": "15276"},
    {"name": "אשראי ואג\"ח", "treasuryCode": "2174"},
    {"name": "גילעד כללי", "treasuryCode": "2172"},
    {"name": "הלכה", "treasuryCode": "2173"},
    {"name": "כספי (שקלי)", "treasuryCode": "9097"},
    {"name": "מנוף כללי", "treasuryCode": "2177"},
    {"name": "מניות", "treasuryCode": "2175"},
    {"name": "מניות סחיר", "treasuryCode": "15277"},
    {"name": "גילאי 50 ומטה", "treasuryCode": "9823"},
    {"name": "גילאי 50 עד 60", "treasuryCode": "9827"},
    {"name": "גילאי 60 ומעלה", "treasuryCode": "9829"},
    {"name": "משולב סחיר", "treasuryCode": "14199"},
    {"name": "עוקב מדד S&P 500", "treasuryCode": "13415"},
    {"name": "עוקב מדדי אג\"ח", "treasuryCode": "15278"},
    {"name": "עוקב מדדי מניות", "treasuryCode": "15038"},
    {"name": "עוקב מדדים גמיש", "treasuryCode": "14198"},
    {"name": "קיימות", "treasuryCode": "14200"},
    {"name": "זכאים קיימים לקצבה", "treasuryCode": "8588"},
    {"name": "בסיסי למקבלי קצבה קיימים", "treasuryCode": "2203"},
    {"name": "בסיסי למקבלי קצבה", "treasuryCode": "12027"},
    {"name": "הלכה למקבלי קצבה", "treasuryCode": "12028"},
    {"name": "הלכה למקבלי קצבה קיימים", "treasuryCode": "8806"},
]


def get_static_pdfs():
    """Get the static PDFs from the page HTML (sections like מסמכים וטפסים)."""
    resp = requests.get(PAGE_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    resp.encoding = "utf-8"
    soup = BeautifulSoup(resp.text, "html.parser")
    pdfs = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if not href.lower().endswith(".pdf"):
            continue
        text = a.get_text(strip=True)
        # Walk up to find parent section heading
        section = "Unknown"
        node = a
        while node:
            node = node.parent
            if node is None:
                break
            h = node.find(["h2", "h3"], recursive=False)
            if h:
                t = h.get_text(strip=True)
                if t and len(t) > 1:
                    section = t
                    break
        full_url = href if href.startswith("http") else f"https://www.harel-group.co.il{href}"
        pdfs.append({
            "section": section,
            "subsection": "N/A",
            "year": "N/A",
            "file_name": text,
            "file_url": full_url,
            "file_type": "PDF",
        })
    return pdfs


def get_track_files(track_name, treasury_code):
    """Call the API for one track and return list of file dicts."""
    resp = requests.get(API_URL, params={"id": PRODUCT_ID, "treasuryCode": treasury_code}, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    files = []
    for tag in data.get("productFilesAndTags", []):
        tab_name = tag["tagName"]
        # Single files (not inside a year folder)
        for f in tag.get("singleFiles", []):
            ext = f["fileUrl"].rsplit(".", 1)[-1].upper()
            files.append({
                "section": track_name,
                "subsection": tab_name,
                "year": "N/A",
                "file_name": f["fileName"].strip(),
                "file_url": f["fileUrl"],
                "file_type": ext,
            })
        # Files grouped by year
        for folder in tag.get("foldersWithFiles", []):
            year = folder["folderTitle"]
            for f in folder["folderFiles"]:
                ext = f["fileUrl"].rsplit(".", 1)[-1].upper()
                files.append({
                    "section": track_name,
                    "subsection": tab_name,
                    "year": year,
                    "file_name": f["fileName"].strip(),
                    "file_url": f["fileUrl"],
                    "file_type": ext,
                })
    return files


def log(msg="", **kwargs):
    """Print progress to stderr so stdout stays clean for JSON."""
    print(msg, file=sys.stderr, **kwargs)


def main():
    all_files = []

    # --- Static PDFs ---
    log("Collecting static page PDFs ...")
    static = get_static_pdfs()
    all_files.extend(static)
    log(f"  Found {len(static)} static PDFs")

    # --- Track treasury codes ---
    tracks = TRACKS
    log(f"Processing {len(tracks)} investment tracks\n")

    # --- API calls per track ---
    for i, track in enumerate(tracks, 1):
        name = track["name"]
        code = track["treasuryCode"]
        log(f"[{i}/{len(tracks)}] {name} (code {code}) ... ", end="", flush=True)
        try:
            files = get_track_files(name, code)
            all_files.extend(files)
            log(f"{len(files)} files")
        except Exception as e:
            log(f"ERROR: {e}")

    # --- Deduplicate ---
    seen = set()
    unique = []
    for f in all_files:
        key = (f["section"], f["subsection"], f["year"], f["file_url"])
        if key not in seen:
            seen.add(key)
            unique.append(f)

    log(f"\nTotal unique files: {len(unique)}")

    # --- Output JSON to stdout and save to file ---
    output = {"url": PAGE_URL, "total_files": len(unique), "files": unique}
    json_str = json.dumps(output, ensure_ascii=False, indent=2)
    print(json_str)

    with open("harel_pension_pdfs.json", "w", encoding="utf-8") as fp:
        fp.write(json_str)
    log(f"Saved to harel_pension_pdfs.json")


if __name__ == "__main__":
    main()
