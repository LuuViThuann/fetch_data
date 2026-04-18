from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel

# Import từ module scraper
from scraper.scrape_vietjack import scrape_exam, scrape_url, scrape_index, scrape_lesson
from ai.convert_to_json import convert_to_json

app = FastAPI(
    title="History AI API",
    description="API scrape & chuyển nội dung VietJack thành JSON cho website học Lịch Sử",
    version="2.0.0"
)


# ─────────────────────────────────────────────────────────
# Models
# ─────────────────────────────────────────────────────────

class UrlRequest(BaseModel):
    url: str


# ─────────────────────────────────────────────────────────
# Health check
# ─────────────────────────────────────────────────────────

@app.get("/", tags=["Health"])
def home():
    return {"message": "History AI API v2.0 running ✅"}


# ─────────────────────────────────────────────────────────
# ENDPOINT 1 (cũ): Scrape đề thi → AI parse → JSON câu hỏi
# ─────────────────────────────────────────────────────────

@app.post("/generate-from-url", tags=["Đề thi"])
def generate_from_url(url: str = Query(..., description="URL trang đề thi VietJack")):
    """
    Scrape đề thi từ URL → AI chuyển thành danh sách câu hỏi JSON.
    Dùng cho các trang dạng: vietjack.com/.../de-thi-...
    """
    raw = scrape_exam(url)
    if not raw or len(raw.strip()) < 50:
        raise HTTPException(status_code=400, detail="Không scrape được nội dung từ URL này.")

    result = convert_to_json(raw, source_url=url)

    if not result["questions"]:
        raise HTTPException(status_code=500, detail="AI không parse được câu hỏi nào.")

    return JSONResponse(content={
        "status": "success",
        "meta": result["meta"],
        "data": result["questions"]
    })


# ─────────────────────────────────────────────────────────
# ENDPOINT 2 (mới): Scrape thông minh — tự detect loại trang
# ─────────────────────────────────────────────────────────

@app.post("/scrape-content", tags=["Nội dung"])
def scrape_content(body: UrlRequest):
    """
    Tự động phát hiện loại trang VietJack:
    - Trang **mục lục** → trả về danh sách chương/bài (dùng để build menu website)
    - Trang **bài học** → trả về nội dung lý thuyết theo section

    Ví dụ URL mục lục:
      https://vietjack.com/lich-su-7-kn/giai-lich-su-va-dia-li-7-ket-noi.jsp

    Ví dụ URL bài học:
      https://vietjack.com/lich-su-7-kn/bai-1-qua-trinh-hinh-thanh-che-do-phong-kien-tay-au.jsp
    """
    try:
        result = scrape_url(body.url)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi scrape: {str(e)}")

    if result["type"] == "index" and result["total_lessons"] == 0:
        raise HTTPException(status_code=400, detail="Không tìm thấy chương/bài nào từ URL này.")

    if result["type"] == "lesson" and not result["sections"]:
        raise HTTPException(status_code=400, detail="Không scrape được nội dung bài học.")

    return JSONResponse(content={"status": "success", "data": result})


# ─────────────────────────────────────────────────────────
# ENDPOINT 3 (mới): Scrape mục lục cụ thể
# ─────────────────────────────────────────────────────────

@app.post("/scrape-index", tags=["Nội dung"])
def scrape_index_endpoint(body: UrlRequest):
    """
    Scrape trang mục lục VietJack → JSON cấu trúc chương/bài.

    Response mẫu:
    ```json
    {
      "type": "index",
      "title": "Giải Lịch Sử lớp 7 - Kết nối tri thức",
      "total_chapters": 6,
      "total_lessons": 18,
      "chapters": [
        {
          "chapter": "Chương 1: Tây Âu từ thế kỉ V...",
          "lessons": [
            { "title": "Bài 1: Quá trình hình thành...", "url": "https://..." },
            ...
          ]
        }
      ]
    }
    ```
    Dùng để build **sidebar / menu chương-bài** cho website.
    """
    try:
        result = scrape_index(body.url)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi scrape index: {str(e)}")

    if result["total_lessons"] == 0:
        raise HTTPException(status_code=400, detail="Không tìm thấy bài học nào từ URL này.")

    return JSONResponse(content={"status": "success", "data": result})


# ─────────────────────────────────────────────────────────
# ENDPOINT 4 (mới): Scrape bài học cụ thể
# ─────────────────────────────────────────────────────────

@app.post("/scrape-lesson", tags=["Nội dung"])
def scrape_lesson_endpoint(body: UrlRequest):
    """
    Scrape trang bài học VietJack → JSON nội dung lý thuyết.

    Response mẫu:
    ```json
    {
      "type": "lesson",
      "title": "Bài 1: Quá trình hình thành chế độ phong kiến Tây Âu",
      "total_sections": 4,
      "sections": [
        {
          "heading": "I. Sự hình thành các vương quốc phong kiến",
          "content": [
            { "type": "text", "text": "Vào thế kỷ V, các bộ tộc..." },
            { "type": "table", "text": "Thế kỷ | Sự kiện | ..." }
          ]
        }
      ],
      "raw_text": "..."
    }
    ```
    Dùng để hiển thị **lý thuyết bài học** trên website.
    """
    try:
        result = scrape_lesson(body.url)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi scrape lesson: {str(e)}")

    if not result["sections"]:
        raise HTTPException(status_code=400, detail="Không scrape được nội dung bài học.")

    # Loại bỏ raw_text khỏi response (chỉ dùng nội bộ)
    result_clean = {k: v for k, v in result.items() if k != "raw_text"}

    return JSONResponse(content={"status": "success", "data": result_clean})


# ─────────────────────────────────────────────────────────
# ENDPOINT 5 (mới): Scrape bài học → AI tạo câu hỏi tự động
# ─────────────────────────────────────────────────────────

@app.post("/lesson-to-quiz", tags=["Đề thi"])
def lesson_to_quiz(body: UrlRequest):
    """
    Scrape nội dung bài học → AI tự **tạo câu hỏi trắc nghiệm** từ lý thuyết.

    Khác với `/generate-from-url` (scrape đề có sẵn),
    endpoint này **sinh câu hỏi mới** từ nội dung bài học.
    """
    try:
        lesson = scrape_lesson(body.url)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi scrape: {str(e)}")

    raw_text = lesson.get("raw_text", "")
    if not raw_text or len(raw_text.strip()) < 100:
        raise HTTPException(status_code=400, detail="Nội dung bài học quá ngắn để tạo câu hỏi.")

    result = convert_to_json(raw_text, source_url=body.url)

    if not result["questions"]:
        raise HTTPException(status_code=500, detail="AI không tạo được câu hỏi nào.")

    return JSONResponse(content={
        "status": "success",
        "lesson_title": lesson["title"],
        "meta": result["meta"],
        "data": result["questions"]
    })