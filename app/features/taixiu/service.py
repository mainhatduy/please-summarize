"""
Tai Xiu Service – Game Tài Xỉu 3 viên xúc xắc
===========================================
Lắc 3 viên xúc xắc ngẫu nhiên. Trả về kết quả Tài/Xỉu/Bão và Chẵn/Lẻ.
"""

import random

DICE_EMOJIS = {1: "⚀", 2: "⚁", 3: "⚂", 4: "⚃", 5: "⚄", 6: "⚅"}


class TaiXiuService:
    """Xử lý logic xúc xắc và định dạng kết quả game Tài Xỉu."""

    def roll(self) -> dict:
        """Đổ 3 viên xúc xắc bằng ``SystemRandom``."""
        rng = random.SystemRandom()
        rolls = [rng.randint(1, 6) for _ in range(3)]
        total = sum(rolls)
        is_triple = len(set(rolls)) == 1
        # Tổng 3 và 18 luôn là bộ ba nên mọi trường hợp còn lại nằm trong 4..17.
        if is_triple:
            result_type = "Bão"
        else:
            result_type = "Xỉu" if total <= 10 else "Tài"
        return {
            "rolls": rolls,
            "emojis": [DICE_EMOJIS[r] for r in rolls],
            "total": total,
            "result_type": result_type,
            "even_odd": "Chẵn" if total % 2 == 0 else "Lẻ",
            "is_triple": is_triple,
        }

    def get_result_text(self, author_name: str, result: dict) -> str:
        """Định dạng kết quả để gửi qua Discord."""
        if result["is_triple"]:
            result_type = f"**Bão** ({' '.join(result['emojis'])})"
        else:
            result_type = f"**{result['result_type']}**"
        return (
            f"# {'  '.join(result['emojis'])}\n"
            f"Tổng điểm: **{result['total']}**\n"
            f"Kết quả: {result_type}\n"
            f"Chẵn/Lẻ: **{result['even_odd']}**"
        )
