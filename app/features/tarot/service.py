"""Tarot draws and Gemini readings backed by the local card database."""

import json
import logging
import random
from dataclasses import dataclass
from pathlib import Path

from app.core.gemini import GeminiService

CARDS_FILE = Path(__file__).resolve().parent / "data" / "cards_data.json"

# Major Arcana Vietnamese Display Names
MAJOR_ARCANA_VI = {
    "The_Fool_Meaning": "The Fool (Kẻ Khờ)",
    "The_Magician_Meaning": "The Magician (Pháp Sư)",
    "The_High_Priestess_Meaning": "The High Priestess (Nữ Tư Tế)",
    "The_Empress_Meaning": "The Empress (Hoàng Hậu)",
    "The_Emperor_Meaning": "The Emperor (Hoàng Đế)",
    "The_Hierophant_Meaning": "The Hierophant (Giáo Hoàng)",
    "The_Lovers_Meaning": "The Lovers (Tình Nhân)",
    "The_Chariot_Meaning": "The Chariot (Cỗ Xe)",
    "Strength_Meaning": "Strength (Sức Mạnh)",
    "The_Hermit_Meaning": "The Hermit (Ẩn Sĩ)",
    "The_Wheel_of_Fortune_Meaning": "Wheel of Fortune (Vòng Quay Số Phận)",
    "Justice_Meaning": "Justice (Công Lý)",
    "The_Hanged_Man_Meaning": "The Hanged Man (Người Treo Ngược)",
    "Death_Meaning": "Death (Tử Thần)",
    "Temperance_Meaning": "Temperance (Tiết Chế)",
    "The_Devil_Meaning": "The Devil (Ác Quỷ)",
    "The_Tower_Meaning": "The Tower (Tòa Tháp)",
    "The_Star_Meaning": "The Star (Ngôi Sao)",
    "The_Moon_Meaning": "The Moon (Mặt Trăng)",
    "The_Sun_Meaning": "The Sun (Mặt Trời)",
    "Judgement_Meaning": "Judgement (Phán Xét)",
    "The_World_Meaning": "The World (Thế Giới)",
}


def get_display_name(key: str) -> str:
    """``The_Fool_Meaning`` → Vietnamese major name; ``Page_of_Wands_Meaning`` → ``Page of Wands``."""
    return MAJOR_ARCANA_VI.get(key) or key.replace("_Meaning", "").replace("_", " ")


CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "love": (
        "yêu",
        "tình",
        "bạn đời",
        "người yêu",
        "love",
        "crush",
        "hôn nhân",
        "cưới",
        "hẹn hò",
        "nửa kia",
        "đối phương",
    ),
    "career": (
        "công việc",
        "sự nghiệp",
        "học",
        "thi",
        "làm",
        "career",
        "job",
        "dự án",
        "sếp",
        "đồng nghiệp",
        "kinh doanh",
        "công ty",
        "phỏng vấn",
    ),
    "finance": (
        "tiền",
        "tài chính",
        "giàu",
        "mua",
        "bán",
        "đầu tư",
        "money",
        "finance",
        "lương",
        "nợ",
        "giá",
        "tiêu xài",
    ),
}

CATEGORY_VI = {
    "love": "tình cảm/mối quan hệ",
    "career": "công việc/học tập",
    "finance": "tài chính/tiền bạc",
    "general": "cuộc sống/tổng quan",
}

# Metadata key suffix of the category-specific meaning in cards_data.json.
_CATEGORY_META = {"love": "love", "career": "career", "finance": "finances"}


@dataclass
class DrawnCard:
    card_key: str
    name: str
    is_reversed: bool

    @property
    def label(self) -> str:
        return f"{self.name} ({'Ngược' if self.is_reversed else 'Xuôi'})"

    @property
    def markdown(self) -> str:
        return f"**{self.name}** ({'Ngược' if self.is_reversed else 'Xuôi'})"


class TarotService(GeminiService):
    log = logging.getLogger("bot.tarot")

    def __init__(self) -> None:
        super().__init__()
        try:
            with CARDS_FILE.open(encoding="utf-8") as file:
                self.cards_data: dict = json.load(file)
            self.log.info("Loaded %d tarot cards from %s", len(self.cards_data), CARDS_FILE)
        except Exception as error:
            self.log.error("Failed to load tarot database %s: %s", CARDS_FILE, error)
            self.cards_data = {}

    def draw_cards(self) -> dict:
        """Rút 4 lá không trùng: 1 lá chính (key) và 3 lá phụ (supporting)."""
        if not self.cards_data:
            self.log.error("Card database is empty, cannot draw cards.")
            return {}
        rng = random.SystemRandom()
        drawn = [
            DrawnCard(
                card_key=key, name=get_display_name(key), is_reversed=rng.choice([True, False])
            )
            for key in rng.sample(list(self.cards_data), 4)
        ]
        return {"key_card": drawn[0], "supporting_cards": drawn[1:]}

    @staticmethod
    def detect_category(question: str) -> str:
        """Nhận diện danh mục câu hỏi: love, career, finance hoặc general."""
        q = question.lower()
        for category, keywords in CATEGORY_KEYWORDS.items():
            if any(keyword in q for keyword in keywords):
                return category
        return "general"

    def _card_details(self, card: DrawnCard, role: str, category: str) -> str:
        header = f"- {card.markdown} - [{role}]"
        card_info = self.cards_data.get(card.card_key)
        if not card_info:
            return header

        metadata = card_info.get("metadata", {})
        side = "reversal" if card.is_reversed else "upright"
        orientation = "reversed" if card.is_reversed else "upright"
        keywords = ", ".join(metadata.get(f"{orientation}_keywords", []))
        lines = [header, f"  * Keywords: {keywords}"]
        if general := metadata.get(f"{side}_meaning", ""):
            lines.append(f"  * General Meaning ({orientation}): {general.strip()}")
        if category in _CATEGORY_META:
            specific = metadata.get(f"{side}_{_CATEGORY_META[category]}_meaning", "")
            if specific:
                lines.append(
                    f"  * Category-specific Meaning ({category} - {orientation}): {specific.strip()}"
                )
        return "\n".join(lines) + "\n"

    def _find_combo(self, first: str, second: str) -> dict | None:
        pair = tuple(sorted((first, second)))
        for key in (first, second):
            combos = self.cards_data.get(key, {}).get("metadata", {}).get("combinations", {})
            for relation in ("reinforcing", "opposing"):
                for combo in combos.get(relation, []):
                    if tuple(sorted(combo.get("cards", []))) == pair:
                        return combo
        return None

    @staticmethod
    def _format_combo(combo: dict) -> str:
        lines = [
            f"- **{combo['name']}** ({combo['relationship'].upper()}):",
            f"  * Explanation: {combo['explanation'].strip()}",
        ]
        if combo.get("contrasts"):
            lines.append("  * Contrasts:")
            lines += [f"    - {c['left']} vs {c['right']}" for c in combo["contrasts"]]
        return "\n".join(lines) + "\n"

    def build_context(self, draw_result: dict, category: str) -> str:
        """Bối cảnh cho Gemini: ý nghĩa từng lá theo chiều/danh mục và các tổ hợp được kích hoạt."""
        cards: list[DrawnCard] = [draw_result["key_card"], *draw_result["supporting_cards"]]
        parts = ["### Card Details in this Reading:"]
        for index, card in enumerate(cards):
            role = (
                "Key Card (Lá chính - Trọng tâm)"
                if index == 0
                else f"Supporting Card {index} (Lá phụ)"
            )
            parts.append(self._card_details(card, role, category))

        combos = []
        seen: set[tuple[str, ...]] = set()
        for i, first in enumerate(cards):
            for second in cards[i + 1 :]:
                pair = tuple(sorted((first.card_key, second.card_key)))
                if pair in seen:
                    continue
                seen.add(pair)
                if combo := self._find_combo(first.card_key, second.card_key):
                    combos.append(self._format_combo(combo))
        if combos:
            parts.append("\n### Card Combinations Triggered in this Spread:")
            parts.extend(combos)
        return "\n".join(parts)

    def generate_reading(self, question: str, draw_result: dict, user_name: str) -> str:
        """Luận giải trải bài bằng Gemini dựa trên câu hỏi và tên người cầu."""
        if not draw_result:
            return "Đã xảy ra lỗi khi rút bài. Xin hãy thử lại sau."

        key_card: DrawnCard = draw_result["key_card"]
        supp_cards: list[DrawnCard] = draw_result["supporting_cards"]
        category = self.detect_category(question)
        context = self.build_context(draw_result, category)
        category_desc = CATEGORY_VI[category]
        supp_str = ", ".join(card.markdown for card in supp_cards)

        prompt = (
            f"Người cầu: {user_name}\n"
            f"Câu hỏi: '{question}'\n"
            f"Lá chính: {key_card.markdown}\n"
            f"3 lá phụ: {supp_str}\n\n"
            f"Dưới đây là thông tin chi tiết về các lá bài được rút và mối quan hệ của chúng để bạn sử dụng làm bối cảnh luận giải:\n"
            f"{context}\n\n"
            f"Bạn là một chuyên gia giải Tarot thấu cảm, sâu sắc và thực tế. Hãy luận giải trải bài này để trả lời câu hỏi cụ thể của {user_name}.\n\n"
            f"Nguyên tắc luận giải quan trọng:\n"
            f"1. TÔN TRỌNG TỔNG QUAN LÁ BÀI: Kết luận đưa ra PHẢI dựa hoàn toàn vào sắc thái (tích cực/tiêu cực) của các lá bài được rút. Nếu bài ra tốt, hãy mạnh dạn đưa ra lời khuyên tích cực, ủng hộ và khích lệ người hỏi. TUYỆT ĐỐI KHÔNG để các bộ lọc an toàn hay định kiến tự nhiên của AI (như luôn khuyên cẩn trọng khi hỏi về người yêu cũ/đầu tư mạo hiểm) làm lu mờ đi ý nghĩa tốt đẹp của các lá bài.\n"
            f"2. TRẢ LỜI TRỰC DIỆN & THẤU CẢM: Đưa ra nhận định rõ ràng, ấm áp và hướng tới việc chữa lành/khích lệ. Đi thẳng vào vấn đề của {user_name} nhưng không được khô khan hay phán xét.\n"
            f"3. KHÔNG SAO CHÉP HAY DỊCH THÔ TỪ KHÓA: Hãy chuyển hóa ý nghĩa các lá bài thành tình huống thực tế cụ thể trong khía cạnh {category_desc} của {user_name}, dùng văn phong tự nhiên.\n"
            f"4. LIÊN KẾT TRẢI BÀI: Lá chính là năng lượng cốt lõi, các lá phụ bổ trợ/giải thích/cảnh báo. Hãy liên kết các lá bài thành một thông điệp thống nhất.\n\n"
            f"Yêu cầu trả lời cực kỳ ngắn gọn theo đúng định dạng sau (đảm bảo mỗi ý phân tích chỉ viết trong 1 câu ngắn gọn, không lan man):\n\n"
            f"**Tổng quan:**\n"
            f"(1-2 câu trả lời thẳng vào câu hỏi, tóm tắt tình thế và kết luận chính cho câu hỏi của {user_name})\n\n"
            f"**Phân tích:**\n"
            f"- **{key_card.label}** (lá chính): (1 câu ngắn gọn chỉ ra vấn đề cốt lõi hoặc trạng thái {category_desc} hiện tại của {user_name} liên quan đến câu hỏi)\n"
            f"- **{supp_cards[0].label}**: (1 câu ngắn gọn chỉ ra cách lá này tác động, cản trước hoặc làm rõ thêm khía cạnh nào cho tình huống trên)\n"
            f"- **{supp_cards[1].label}**: (1 câu ngắn gọn chỉ ra cảnh báo cụ thể hoặc bài học cần lưu ý)\n"
            f"- **{supp_cards[2].label}**: (1 câu ngắn gọn chỉ ra kết quả tiềm năng hoặc lưu ý về mặt hành động của {user_name})\n\n"
            f"**Lời khuyên:**\n"
            f"(1 câu ngắn gọn, thực tế và có tính hành động ngay lập tức dành cho {user_name})"
        )

        return self._generate_or(
            prompt,
            fallback="Các linh hồn Tarot đang bối rối, xin hãy thử lại sau...",
            error_fallback=(
                "Đã có lỗi xảy ra khi kết nối với cõi tâm linh (Lỗi AI). Xin hãy thử lại sau."
            ),
        )
