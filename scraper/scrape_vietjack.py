import re
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse


HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

BASE_URL = "https://vietjack.com"


# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────

def _get_soup(url: str) -> BeautifulSoup:
    res = requests.get(url, headers=HEADERS, timeout=15)
    res.encoding = "utf-8"
    return BeautifulSoup(res.text, "html.parser")


def _abs_url(href: str, base: str = BASE_URL) -> str:
    """Chuyển href tương đối sang URL tuyệt đối."""
    if href.startswith("http"):
        return href
    return urljoin(base, href)


def _detect_page_type(soup: BeautifulSoup, url: str) -> str:
    """
    Phân loại trang VietJack:
      - "index"  : trang mục lục (danh sách chương / bài)
      - "lesson" : trang nội dung bài học / đề thi
    """
    # Trang mục lục thường có nhiều thẻ h2/h3 là tiêu đề chương
    # và sidebar liệt kê bài theo dạng ul > li > a
    chapters = soup.find_all(["h2", "h3"], string=re.compile(r"Chương|Chapter", re.I))
    if len(chapters) >= 2:
        return "index"

    # Một số trang mục lục không dùng h-tag mà dùng div.block-title
    block_titles = soup.find_all("div", class_=re.compile(r"block.?title|chuong", re.I))
    if len(block_titles) >= 2:
        return "index"

    return "lesson"


# ─────────────────────────────────────────────
# Scrape trang MỤC LỤC (index)
# ─────────────────────────────────────────────

def scrape_index(url: str) -> dict:
    """
    Trích xuất cấu trúc chương/bài từ trang mục lục VietJack.
    Trả về dict JSON-ready.
    """
    soup = _get_soup(url)

    # Tiêu đề trang
    title_tag = (
        soup.find("h1")
        or soup.find("h2", class_=re.compile(r"title|heading", re.I))
    )
    page_title = title_tag.get_text(strip=True) if title_tag else ""

    chapters = []

    # ── Strategy 1: Cấu trúc dạng cột (2-column layout) dùng trong ảnh ──
    # Mỗi cột là một div chứa h2 (tên chương) + danh sách bài (a tags)
    main_content = (
        soup.find("div", class_="content")
        or soup.find("div", id="content")
        or soup.find("main")
        or soup.body
    )

    # Tìm tất cả h2 / h3 có thể là tiêu đề chương
    chapter_headers = main_content.find_all(
        lambda tag: tag.name in ("h2", "h3", "b", "strong")
        and re.search(r"Chương\s*\d+|Chapter\s*\d+", tag.get_text(), re.I)
    )

    if chapter_headers:
        for header in chapter_headers:
            chapter_title = header.get_text(strip=True)
            lessons = []

            # Lấy các bài liền sau header cho đến chapter header tiếp theo
            sibling = header.find_next_sibling()
            while sibling:
                if sibling.name in ("h2", "h3") and re.search(
                    r"Chương\s*\d+|Chapter\s*\d+", sibling.get_text(), re.I
                ):
                    break
                for a in sibling.find_all("a", href=True):
                    lesson_title = a.get_text(strip=True)
                    lesson_url = _abs_url(a["href"], url)
                    if lesson_title:
                        lessons.append({
                            "title": lesson_title,
                            "url": lesson_url
                        })
                sibling = sibling.find_next_sibling()

            if lessons:
                chapters.append({
                    "chapter": chapter_title,
                    "lessons": lessons
                })

    # ── Strategy 2: Sidebar / nav menu (backup) ──
    if not chapters:
        sidebar = soup.find("div", class_=re.compile(r"sidebar|left.?menu|nav", re.I))
        if sidebar:
            current_chapter = {"chapter": "Nội dung", "lessons": []}
            for tag in sidebar.find_all(["b", "strong", "a"]):
                text = tag.get_text(strip=True)
                if not text:
                    continue
                if tag.name in ("b", "strong") and re.search(r"Chương", text, re.I):
                    if current_chapter["lessons"]:
                        chapters.append(current_chapter)
                    current_chapter = {"chapter": text, "lessons": []}
                elif tag.name == "a" and tag.get("href"):
                    current_chapter["lessons"].append({
                        "title": text,
                        "url": _abs_url(tag["href"], url)
                    })
            if current_chapter["lessons"]:
                chapters.append(current_chapter)

    # Đếm tổng số bài
    total_lessons = sum(len(c["lessons"]) for c in chapters)

    return {
        "type": "index",
        "title": page_title,
        "source_url": url,
        "total_chapters": len(chapters),
        "total_lessons": total_lessons,
        "chapters": chapters
    }


# ─────────────────────────────────────────────
# Scrape trang BÀI HỌC (lesson)
# ─────────────────────────────────────────────

def scrape_lesson(url: str) -> dict:
    """
    Trích xuất nội dung bài học / lý thuyết từ một trang bài học VietJack.
    Trả về dict JSON-ready + raw_text để đưa vào AI convert.
    """
    soup = _get_soup(url)

    # Tiêu đề bài
    title_tag = soup.find("h1") or soup.find("h2")
    lesson_title = title_tag.get_text(strip=True) if title_tag else ""

    # Vùng nội dung chính
    content_div = (
        soup.find("div", class_="content")
        or soup.find("div", id="content")
        or soup.find("article")
        or soup.body
    )

    sections = []
    raw_lines = []
    current_section = None

    SKIP_PATTERNS = re.compile(
        r"quảng cáo|advertisement|đăng ký|xem thêm|tải app|copyright|©",
        re.I
    )

    for tag in content_div.find_all(["h2", "h3", "h4", "p", "li", "table"]):
        text = tag.get_text(separator=" ", strip=True)
        if not text or SKIP_PATTERNS.search(text):
            continue

        if tag.name in ("h2", "h3", "h4"):
            # Bắt đầu section mới
            if current_section and current_section["content"]:
                sections.append(current_section)
            current_section = {"heading": text, "content": []}
            raw_lines.append(f"\n## {text}")

        elif tag.name == "table":
            # Xử lý bảng thành text dạng markdown-ish
            rows = []
            for tr in tag.find_all("tr"):
                cells = [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]
                rows.append(" | ".join(cells))
            table_text = "\n".join(rows)
            if current_section:
                current_section["content"].append({"type": "table", "text": table_text})
            raw_lines.append(table_text)

        else:
            if current_section:
                current_section["content"].append({"type": "text", "text": text})
            else:
                # Nội dung trước heading đầu tiên
                current_section = {"heading": "", "content": [{"type": "text", "text": text}]}
            raw_lines.append(text)

    if current_section and current_section["content"]:
        sections.append(current_section)

    raw_text = "\n".join(raw_lines)

    return {
        "type": "lesson",
        "title": lesson_title,
        "source_url": url,
        "total_sections": len(sections),
        "sections": sections,
        "raw_text": raw_text        # Dùng để đưa vào convert_to_json nếu cần
    }


# ─────────────────────────────────────────────
# Hàm gốc (backward-compatible) — dùng cho /generate-from-url
# ─────────────────────────────────────────────

def scrape_exam(url: str) -> str:
    """
    Trả về raw text từ trang (đề thi hoặc bài học).
    Backward-compatible với endpoint /generate-from-url.
    """
    soup = _get_soup(url)
    content = soup.find("div", class_="content")

    texts = []
    if content:
        for p in content.find_all(["p", "li"]):
            text = p.get_text(strip=True)
            if text:
                texts.append(text)

    return "\n".join(texts)


# ─────────────────────────────────────────────
# Smart scrape — tự detect loại trang
# ─────────────────────────────────────────────

def scrape_url(url: str) -> dict:
    """
    Entry point thông minh: tự phát hiện loại trang rồi gọi đúng hàm.
    Trả về dict chuẩn JSON.
    """
    soup = _get_soup(url)
    page_type = _detect_page_type(soup, url)

    if page_type == "index":
        return scrape_index(url)
    else:
        return scrape_lesson(url)


# ─────────────────────────────────────────────
# CLI test
# ─────────────────────────────────────────────

if __name__ == "__main__":
    import json, sys

    test_url = sys.argv[1] if len(sys.argv) > 1 else \
        "https://vietjack.com/lich-su-7-kn/giai-lich-su-va-dia-li-7-ket-noi.jsp"

    result = scrape_url(test_url)
    print(json.dumps(result, ensure_ascii=False, indent=2))