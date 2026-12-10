"""
Kinh Dịch Service – Rút quẻ Kinh Dịch và luận giải bằng AI
============================================================
Dữ liệu 64 quẻ dịch lấy từ nguồn: https://dich.kabala.vn/kinh-dich/
Mỗi quẻ gồm: số, tên đầy đủ, tên ngắn, Hán tự, ngoại quái, nội quái,
nhóm tượng, ngũ hành, mức cát/hung, và triệu (lời đoán).
"""

import logging
import random
import re

import httpx

from app.core.gemini import GeminiService
from app.features.kinhdich.hexagrams import HEXAGRAMS, MUC_EMOJI, NGU_HANH_EMOJI


class KinhDichService(GeminiService):
    """Xử lý rút quẻ Kinh Dịch và luận giải bằng Gemini API."""

    DETAIL_URL = "https://dich.kabala.vn/kinh-dich/{slug}"
    log = logging.getLogger("bot.kinhdich")

    _EMPTY = "Quẻ dịch đang ẩn mình, xin hãy thử lại sau..."
    _ERROR = "Đã có lỗi xảy ra khi luận giải quẻ dịch (Lỗi AI). Xin hãy thử lại sau."

    def __init__(self) -> None:
        super().__init__()
        self.http_client = httpx.Client(timeout=10, follow_redirects=True)

    def fetch_detail(self, slug: str) -> str:
        """Fetch trang chi tiết quẻ từ kabala.vn và trích phần nội dung chính."""
        try:
            resp = self.http_client.get(self.DETAIL_URL.format(slug=slug))
            resp.raise_for_status()
        except Exception as error:
            self.log.warning("Không thể fetch chi tiết quẻ %s: %s", slug, error)
            return ""

        text = re.sub(r"<[^>]+>", "\n", resp.text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"[ \t]+", " ", text)

        start = text.find("Tổng quan quẻ")
        if start == -1:
            return ""
        end = text.find("Danh sách 64 quẻ dịch")
        content = text[start:end] if end != -1 else text[start : start + 5000]
        content = content.strip()
        # Giới hạn độ dài để không vượt context window
        return content[:4000] + "..." if len(content) > 4000 else content

    def _detail_section(self, hexagram: dict) -> str:
        slug = hexagram.get("slug", "")
        detail_text = self.fetch_detail(slug) if slug else ""
        if not detail_text:
            return ""
        return (
            "\n=== THÔNG TIN CHI TIẾT TỪ KINH DỊCH CỔ ĐIỂN ===\n"
            f"{detail_text}\n"
            "=== HẾT THÔNG TIN CHI TIẾT ===\n\n"
        )

    def draw_hexagram(self, question: str) -> dict:
        """Rút ngẫu nhiên 1 trong 64 quẻ."""
        return random.SystemRandom().choice(HEXAGRAMS)

    def format_hexagram_text(self, h: dict) -> str:
        """Render thông tin quẻ dưới dạng text đẹp cho Discord."""
        muc_icon = MUC_EMOJI.get(h["muc"], "")
        hanh_icon = NGU_HANH_EMOJI.get(h["ngu_hanh"], "")

        return (
            f"## ☰ Quẻ {h['so']} · **{h['ten']}** ({h['han_tu']})\n"
            f"> *「{h['trieu']}」*\n\n"
            f"{muc_icon} {h['muc']}  ꞏ  {hanh_icon} {h['ngu_hanh']}  ꞏ  {h['nhom_tuong']}\n"
            f"┌  {h['ngoai_quai']}\n"
            f"└  {h['noi_quai']}\n"
        )

    def generate_reading(self, question: str, hexagram: dict, user_name: str) -> str:
        """Luận giải quẻ dịch theo câu hỏi."""
        h = hexagram
        detail_section = self._detail_section(h)
        prompt = (
            f"Bạn là một bậc thầy Kinh Dịch uyên bác, am hiểu sâu sắc triết học Đông phương, "
            f"64 quẻ dịch, bát quái, ngũ hành và lý thuyết âm dương.\n\n"
            f"Người dùng '{user_name}' hỏi: \"{question}\"\n\n"
            f"Quẻ đã rút:\n"
            f"- Quẻ số: {h['so']}\n"
            f"- Tên quẻ: {h['ten']} ({h['ten_ngan']} - {h['han_tu']})\n"
            f"- Ngoại quái: {h['ngoai_quai']}\n"
            f"- Nội quái: {h['noi_quai']}\n"
            f"- Nhóm tượng: {h['nhom_tuong']}\n"
            f"- Ngũ hành: {h['ngu_hanh']}\n"
            f"- Mức: {h['muc']}\n"
            f"- Triệu: {h['trieu']}\n"
            f"{detail_section}"
            f"Hãy luận giải theo các nguyên tắc sau:\n"
            f"- Sử dụng Thoán từ, Tượng quẻ, ý nghĩa chiêm bốc, tích xưa và lời đoán quẻ (nếu có) để luận giải sâu sắc.\n"
            f"- Giải thích ý nghĩa cốt lõi dựa trên tượng quái (ngoại quái + nội quái), "
            f"ngũ hành tương sinh/tương khắc, và triệu quẻ.\n"
            f"- Liên hệ trực tiếp với câu hỏi cụ thể của người dùng.\n"
            f"- Nêu cả mặt tích cực và thách thức.\n"
            f"- Văn phong trang trọng, sâu sắc nhưng dễ hiểu.\n"
            f"- Không mê tín tuyệt đối, trình bày như góc nhìn tham khảo.\n\n"
            f"Trả lời cực kỳ ngắn gọn theo đúng định dạng sau:\n\n"
            f"**Tổng quan:**\n"
            f"(1-2 câu tóm tắt ý nghĩa quẻ và kết luận chính)\n\n"
            f"**Phân tích quẻ:**\n"
            f"(Giải thích tượng quái, thoán từ, mối quan hệ ngoại/nội quái, ngũ hành, "
            f"và cách nó áp dụng vào tình huống của người hỏi)\n\n"
            f"**Lời khuyên:**\n"
            f"(1-2 câu ngắn gọn, thực tế, có thể hành động được)\n\n"
            f"Yêu cầu đặc biệt: Trả lời hoàn toàn bằng tiếng Việt."
        )

        return self._generate_or(prompt, fallback=self._EMPTY, error_fallback=self._ERROR)

    def generate_choice_reading(
        self, question_and_choices: str, hexagram: dict, user_name: str
    ) -> str:
        """Dựa vào quẻ dịch để chọn đúng một lựa chọn."""
        h = hexagram
        detail_section = self._detail_section(h)
        prompt = (
            f"Bạn là một bậc thầy Kinh Dịch uyên bác. "
            f"Người dùng '{user_name}' đang phân vân và đưa ra câu hỏi cùng các lựa chọn sau: \"{question_and_choices}\"\n\n"
            f"Quẻ đã rút:\n"
            f"- Quẻ số: {h['so']} - {h['ten']} ({h['ten_ngan']} - {h['han_tu']})\n"
            f"- Tượng quẻ: {h['ngoai_quai']} / {h['noi_quai']}\n"
            f"- Ngũ hành: {h['ngu_hanh']}, Mức: {h['muc']}\n"
            f"- Triệu: {h['trieu']}\n"
            f"{detail_section}"
            f"Dựa vào triết lý của quẻ dịch này, ngũ hành tương sinh/tương khắc và tình huống của người dùng, "
            f"bạn BẮT BUỘC PHẢI CHỌN ĐÚNG MỘT (1) lựa chọn tốt nhất trong số các lựa chọn mà người dùng đưa ra.\n\n"
            f"Trả lời cực kỳ ngắn gọn theo đúng định dạng sau:\n\n"
            f"**Lựa chọn:**\n"
            f"(Chỉ ghi rõ ràng MỘT lựa chọn mà bạn quyết định chọn)\n\n"
            f"**Lý giải từ quẻ dịch:**\n"
            f"(Giải thích tại sao lựa chọn đó là phù hợp nhất, dựa vào ý nghĩa của quẻ {h['ten']} và hoàn cảnh của người hỏi)\n\n"
            f"Yêu cầu đặc biệt: Trả lời hoàn toàn bằng tiếng Việt, tuyệt đối không được nói nước đôi hay né tránh việc chọn."
        )

        return self._generate_or(prompt, fallback=self._EMPTY, error_fallback=self._ERROR)

    def generate_thongke(self, user_name: str, history_texts: list[str]) -> str:
        """Tổng hợp và luận giải các lần gieo quẻ trong ngày của user."""
        prompt = (
            f"Bạn là một bậc thầy Kinh Dịch. Dưới đây là lịch sử gieo quẻ/vận may hôm nay của '{user_name}':\n"
            f"{chr(10).join(history_texts)}\n\n"
            f"Nhiệm vụ: Thống kê và luận giải vận trình theo ĐÚNG FORMAT CỐ ĐỊNH dưới đây.\n"
            f"Yêu cầu: CỰC KỲ NGẮN GỌN (mỗi mục 1-2 câu), đủ ý, KHÔNG dông dài, khoảng cách giữa các dòng nhỏ, dùng emoji.\n\n"
            f"**Thống kê nhanh:** (gạch dòng siêu ngắn: quẻ gì, tier gì, hỏi gì)\n"
            f'**🔮 Luận giải tổng quan:** "[1 câu chốt]" - [1-2 câu giải thích]\n'
            f"**💼 Công việc & Dự án:** [1 câu]\n"
            f"**❤️ Tình cảm & Nhân duyên:** [1 câu]\n"
            f"**🧘 Nội tâm:** [1 câu]\n"
            f"**🍀 Vận may:** [1 câu]\n\n"
            f"**💡 Lời khuyên cốt lõi:**\n"
            f"*[1 câu châm ngôn Kinh Dịch]*\n"
            f"✅ **Hãy làm:** [1 câu]\n"
            f"❌ **Hãy bỏ:** [1 câu]\n\n"
            f"Tuyệt đối tuân thủ cấu trúc này, không tự bịa thêm tiêu đề, trả lời bằng tiếng Việt."
        )

        return self._generate_or(
            prompt,
            fallback="Các tinh tú đang che mờ thiên cơ, xin hãy thử lại sau...",
            error_fallback="Đã có lỗi xảy ra khi thống kê (Lỗi AI). Xin hãy thử lại sau.",
        )
