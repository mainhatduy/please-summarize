"""
Xin Keo Service – Mô phỏng nghi lễ xin keo truyền thống
======================================================
Mỗi đồng keo có 2 mặt:
  - Mặt ngửa (âm) = 0 → icon: :white_circle:
  - Mặt sấp (dương) = 1 → icon: :black_circle:

Bảng kết quả:
  - [0, 0] → "Keo Âm"       — Chưa được, thần linh chưa chứng giám
  - [1, 1] → "Keo Dương"    — Chưa được, thần linh chưa đồng ý
  - [0, 1], [1, 0] → "Keo Âm Dương" — Được, thần linh đã chứng giám và đồng ý
"""

import logging
import random

from app.core.gemini import GeminiService

_ICONS = (":white_circle:", ":black_circle:")

_FALLBACK_READINGS = {
    "Keo Âm": (
        "Thần linh chưa chứng giám cho lời khấn nguyện này của bạn. Hãy bình tâm, "
        "gột rửa mọi tạp niệm và thành kính xin cầu lại để tỏ rõ tấm lòng thành."
    ),
    "Keo Dương": (
        "Thần linh chưa đồng ý với tâm nguyện hiện tại. Có thể thời điểm chưa chín muồi "
        "hoặc ước nguyện chưa thích hợp, bạn nên suy xét kỹ lại và kiên nhẫn chờ đợi."
    ),
    "Keo Âm Dương": (
        "Nguyện vọng của bạn đã được thần linh chứng giám và đồng ý. Hãy tiếp tục giữ "
        "tâm thành ý thiện, nỗ lực hết mình để mong ước sớm ngày thành hiện thực."
    ),
}


class XinKeoService(GeminiService):
    """Xử lý logic xin keo và luận giải tâm nguyện bằng Gemini API."""

    log = logging.getLogger("bot.xinkeo")

    def roll(self) -> dict:
        """Sinh ngẫu nhiên độc lập 2 đồng keo (0 hoặc 1) với xác suất 50/50."""
        rng = random.SystemRandom()
        keo1, keo2 = rng.choice([0, 1]), rng.choice([0, 1])
        if keo1 != keo2:
            result = "Keo Âm Dương"
        else:
            result = "Keo Âm" if keo1 == 0 else "Keo Dương"
        return {
            "keo1": keo1,
            "keo2": keo2,
            "icon1": _ICONS[keo1],
            "icon2": _ICONS[keo2],
            "result": result,
        }

    def generate_luan_giai(self, wish: str, roll_result: dict) -> str:
        """Sinh lời luận giải ngắn (2-4 câu) theo kết quả xin keo và lời khấn."""
        result_type = roll_result["result"]
        fallback = _FALLBACK_READINGS.get(result_type, "")
        if not wish or not wish.strip():
            return fallback

        prompt = (
            "Bạn là một bậc trưởng thượng am hiểu tâm linh dân gian Việt Nam, có giọng văn trang "
            "trọng, bình tĩnh, ấm áp và thành kính.\n"
            f'Người dùng vừa thực hiện nghi lễ xin keo với lời khấn sau: "{wish}"\n'
            f"Kết quả xin keo nhận được là: **{result_type}**.\n\n"
            "Hãy viết một đoạn luận giải ngắn gọn từ 2 đến 4 câu theo nguyên tắc sau:\n"
            '- Nếu là "Keo Âm Dương": Hãy khuyến khích, xác nhận nguyện vọng đã được chứng giám '
            "và đồng ý, nhắn nhủ người cầu tiếp tục giữ tâm thành ý thiện và nỗ lực hành động.\n"
            '- Nếu là "Keo Âm" hoặc "Keo Dương": Hãy an ủi nhẹ nhàng, khuyên người cầu hãy thành '
            "tâm cầu lại hoặc xem xét kỹ lại tâm nguyện của bản thân. Tuyệt đối không phán xét, "
            "không dọa dẫm hay gây lo lắng.\n"
            "- Luận giải phải liên quan trực tiếp đến nội dung lời khấn cụ thể của người dùng.\n\n"
            "Yêu cầu đặc biệt: Chỉ trả về duy nhất đoạn văn luận giải bằng tiếng Việt, không thêm "
            "bất cứ tiêu đề, lời mở đầu, hay ký hiệu đặc biệt nào khác."
        )
        return self._generate_or(prompt, fallback=fallback)
