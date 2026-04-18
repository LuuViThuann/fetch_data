import os
import json
import uuid
from groq import Groq
from dotenv import load_dotenv

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))


def chunk_text(text, max_chars=4000):
    lines = text.split("\n")
    chunks = []
    current = []
    current_len = 0

    for line in lines:
        if current_len + len(line) > max_chars:
            chunks.append("\n".join(current))
            current = [line]
            current_len = len(line)
        else:
            current.append(line)
            current_len += len(line)

    if current:
        chunks.append("\n".join(current))

    return chunks


def clean_option_text(option: str) -> str:
    """Loại bỏ prefix A. B. C. D. thừa nếu có."""
    import re
    return re.sub(r"^[A-D][.\)]\s*", "", option).strip()


def clean_answer(answer: str) -> str:
    """Chuẩn hóa answer về dạng 'A', 'B', 'C', 'D'."""
    if not answer:
        return ""
    # Lấy ký tự đầu tiên là A/B/C/D
    import re
    match = re.search(r"[A-D]", answer.upper())
    return match.group(0) if match else answer.strip()


def convert_chunk(text: str, start_index: int = 1) -> list:
    prompt = f"""Chỉ trả về JSON hợp lệ, KHÔNG giải thích, KHÔNG markdown, KHÔNG dấu ```json.

Format bắt buộc — mỗi câu hỏi gồm:
- "question": chuỗi nội dung câu hỏi (string)
- "options": mảng đúng 4 phần tử ["A. ...", "B. ...", "C. ...", "D. ..."]
- "answer": chỉ 1 ký tự "A", "B", "C" hoặc "D"

{{
  "questions": [
    {{
      "question": "Nội dung câu hỏi?",
      "options": ["A. ...", "B. ...", "C. ...", "D. ..."],
      "answer": "A"
    }}
  ]
}}

Nội dung đề:
{text}"""

    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {
                "role": "system",
                "content": (
                    "Bạn là AI chuyên chuẩn hóa đề thi thành JSON. "
                    "Chỉ trả về JSON thuần túy, không có bất kỳ text nào khác. "
                    "Đảm bảo options luôn có đúng 4 phần tử, answer chỉ là 1 ký tự A/B/C/D."
                )
            },
            {"role": "user", "content": prompt}
        ],
        temperature=0.1,
        max_tokens=4000,
    )

    content = response.choices[0].message.content.strip()

    # Strip markdown nếu AI vẫn trả về
    if content.startswith("```"):
        content = content.split("```")[1]
        if content.startswith("json"):
            content = content[4:]
        content = content.strip()

    try:
        parsed = json.loads(content)
        raw_questions = parsed.get("questions", [])
    except json.JSONDecodeError as e:
        print(f"⚠️ JSON parse lỗi: {e}")
        return []

    # Chuẩn hóa + gán ID
    cleaned = []
    for i, q in enumerate(raw_questions):
        question_text = q.get("question", "").strip()
        options = q.get("options", [])
        answer = clean_answer(q.get("answer", ""))

        # Bỏ qua câu thiếu dữ liệu
        if not question_text or len(options) != 4 or not answer:
            print(f"⚠️ Bỏ qua câu thiếu dữ liệu: {question_text[:50]}...")
            continue

        cleaned.append({
            "id": start_index + len(cleaned),         # Số thứ tự liên tục toàn bộ đề
            "uuid": str(uuid.uuid4()),                  # ID duy nhất, dùng cho DB
            "question": question_text,
            "options": {
                "A": clean_option_text(options[0]),
                "B": clean_option_text(options[1]),
                "C": clean_option_text(options[2]),
                "D": clean_option_text(options[3]),
            },
            "answer": answer                            # "A" | "B" | "C" | "D"
        })

    return cleaned


def convert_to_json(text: str, source_url: str = "") -> dict:
    from datetime import datetime, timezone

    chunks = chunk_text(text, max_chars=4000)
    print(f"📦 Chia thành {len(chunks)} chunk(s)")

    all_questions = []
    for i, chunk in enumerate(chunks):
        print(f"🔄 Xử lý chunk {i+1}/{len(chunks)}...")
        questions = convert_chunk(chunk, start_index=len(all_questions) + 1)
        all_questions.extend(questions)
        print(f"   ✅ +{len(questions)} câu hỏi (tổng: {len(all_questions)})")

    return {
        "meta": {
            "total": len(all_questions),
            "source_url": source_url,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        },
        "questions": all_questions
    }


if __name__ == "__main__":
    with open("../data/raw.txt", "r", encoding="utf-8") as f:
        raw = f.read()

    result = convert_to_json(raw)

    with open("../data/questions.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"✅ Đã convert: {result['meta']['total']} câu hỏi")