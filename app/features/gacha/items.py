"""Danh mục vật phẩm, độ hiếm và lời bình của gacha.

Thêm vật phẩm mới: thêm một ``Item`` vào ``items`` của độ hiếm phù hợp. Nếu cần loại tác
dụng (``kind``) mới, xử lý nó trong ``GachaService._apply`` và thêm test.
"""

from dataclasses import dataclass

MAX_HP = 3
BAG_SIZE = 10
KO_MINUTES = 60  # Thời gian bất tỉnh sau khi bị hạ gục
PITY_THRESHOLD = 10

# ── Vật phẩm ──────────────────────────────────────────────────────────────────

# Loại tác dụng
HOSTILE_KINDS = frozenset({"damage", "salt", "poison", "tie", "steal", "trap"})
PASSIVE_KINDS = frozenset({"shield", "phoenix"})


@dataclass(frozen=True)
class Item:
    name: str  # Emoji + tên
    verb: str  # Động từ hành động, hiển thị trong rương
    desc: str  # Mô tả công dụng
    kind: str
    target: str = "one"  # self | any (mình hoặc 1 người) | one | many | all
    power: int = 1  # Sát thương / số ❤️ hồi / số phút / số lượt
    max_targets: int = 1
    pierce: bool = False  # Xuyên khiên
    accuracy: float = 1.0
    stun: int = 0  # Số phút choáng kèm theo đòn đánh
    rarest: bool = False  # steal: lấy món hiếm nhất
    floor: str = ""  # luck: độ hiếm tối thiểu cho lượt quay tới
    cleanse: str = ""  # heal: "" | "poison" | "all"


@dataclass(frozen=True)
class Rarity:
    key: str
    label: str
    weight: int  # Tỷ lệ (tổng = 100)
    points: int  # Điểm sưu tầm cho mỗi món khác nhau
    items: tuple[Item, ...]


RARITIES: tuple[Rarity, ...] = (
    Rarity(
        key="L",
        label="🟡 Huyền Thoại",
        weight=2,
        points=50,
        items=(
            Item(
                "⚡ Búa Sấm Sét",
                "Giáng sét",
                "Giáng 3 ❤️ lên 1 người, xuyên khiên — hạ gục ngay lập tức",
                "damage",
                power=3,
                pierce=True,
            ),
            Item(
                "🐉 Rồng Lửa Thức Giấc",
                "Thiêu rụi",
                "Rồng phun lửa: mọi người chơi khác mất 1 ❤️",
                "damage",
                target="all",
            ),
            Item(
                "👑 Vương Miện Bạo Chúa",
                "Ra lệnh",
                "Ra lệnh trói tất cả người chơi khác trong 60 phút",
                "tie",
                target="all",
                power=60,
            ),
            Item(
                "🧧 Lì Xì Không Đáy",
                "Phát lì xì",
                "Mọi người chơi khác (còn chỗ trong rương) nhận 1 món Ít Gặp",
                "gift_all",
                target="all",
            ),
            Item(
                "🪶 Lông Phượng Hoàng",
                "Hồi sinh",
                "Bị động: khi bị hạ gục thì hồi sinh tại chỗ, không rơi đồ",
                "phoenix",
                target="self",
            ),
            Item(
                "🧿 Quả Cầu Tiên Tri",
                "Tiên tri",
                "Lượt quay tới chắc chắn ra Huyền Thoại",
                "luck",
                target="self",
                floor="L",
            ),
        ),
    ),
    Rarity(
        key="E",
        label="🟣 Sử Thi",
        weight=8,
        points=20,
        items=(
            Item(
                "🏹 Cung Tên Xuyên Giáp",
                "Bắn",
                "Bắn 2 ❤️ vào 1 người, xuyên khiên",
                "damage",
                power=2,
                pierce=True,
            ),
            Item(
                "🧨 Bó Pháo Tết",
                "Châm ngòi",
                "Nổ tung: tối đa 3 người bị tag mất 1 ❤️",
                "damage",
                target="many",
                max_targets=3,
            ),
            Item(
                "🦠 Bình Dịch Hạch",
                "Rải dịch",
                "Đầu độc tối đa 3 người bị tag",
                "poison",
                target="many",
                max_targets=3,
            ),
            Item(
                "⛓️ Xích Sắt Ngục Tối",
                "Xích lại",
                "Xích 1 người trong 3 giờ: không quay, không dùng đồ được",
                "tie",
                power=180,
            ),
            Item(
                "🧴 Bình Máu Lớn",
                "Ban phước",
                "Hồi đầy ❤️ và giải mọi trạng thái cho mình hoặc tối đa 3 người bị tag",
                "heal",
                target="many_or_self",
                max_targets=3,
                power=MAX_HP,
                cleanse="all",
            ),
            Item(
                "🍀 Cỏ Bốn Lá",
                "Cầu may",
                "Lượt quay tới chắc chắn ra Hiếm trở lên",
                "luck",
                target="self",
                floor="R",
            ),
            Item(
                "🐎 Chiến Mã Phi Nước Đại",
                "Phi ngựa",
                "Thêm 2 lượt `.gacha`",
                "extra_roll",
                target="self",
                power=2,
            ),
        ),
    ),
    Rarity(
        key="R",
        label="🔵 Hiếm",
        weight=20,
        points=8,
        items=(
            Item("🔪 Dao Găm", "Đâm", "Đâm 1 người mất 2 ❤️", "damage", power=2),
            Item(
                "🛡️ Khiên Gỗ",
                "Đỡ đòn",
                "Bị động: tự chặn 1 đòn (đánh, độc, trói, trộm, bẫy) rồi vỡ",
                "shield",
                target="self",
            ),
            Item(
                "🍲 Tô Phở Đặc Biệt",
                "Bồi bổ",
                "Hồi đầy ❤️ và giải độc cho mình hoặc 1 người",
                "heal",
                target="any",
                power=MAX_HP,
                cleanse="poison",
            ),
            Item(
                "🕸️ Lưới Đánh Cá",
                "Quăng lưới",
                "Trói tối đa 2 người bị tag trong 60 phút",
                "tie",
                target="many",
                max_targets=2,
                power=60,
            ),
            Item(
                "🥷 Áo Choàng Tàng Hình",
                "Tàng hình",
                "Tàng hình 2 giờ: không ai nhắm tới bạn được",
                "invis",
                target="self",
                power=120,
            ),
            Item(
                "⏳ Đồng Hồ Cát",
                "Quay ngược",
                "Thêm 1 lượt `.gacha`",
                "extra_roll",
                target="self",
            ),
            Item(
                "🪝 Móc Câu Hải Tặc",
                "Câu trộm",
                "Câu món hiếm nhất trong rương của 1 người",
                "steal",
                rarest=True,
            ),
        ),
    ),
    Rarity(
        key="U",
        label="🟢 Ít Gặp",
        weight=30,
        points=3,
        items=(
            Item(
                "🏏 Gậy Bóng Chày",
                "Đánh",
                "Đánh 1 người mất 1 ❤️ và choáng 30 phút (không dùng đồ được)",
                "damage",
                stun=30,
            ),
            Item(
                "🪢 Dây Thừng",
                "Trói",
                "Trói 1 người trong 60 phút: không quay, không dùng đồ được",
                "tie",
                power=60,
            ),
            Item(
                "🧪 Lọ Thuốc Độc",
                "Đầu độc",
                "Đầu độc 1 người: mất 1 ❤️ mỗi giờ cho tới khi được giải",
                "poison",
            ),
            Item(
                "🌿 Thuốc Giải Độc",
                "Giải độc",
                "Giải độc và hồi 1 ❤️ cho mình hoặc 1 người",
                "heal",
                target="any",
                cleanse="poison",
            ),
            Item(
                "✂️ Cây Kéo",
                "Cắt dây",
                "Cởi trói cho 1 người (bị trói thì không tự cắt được, phải nhờ bạn)",
                "untie",
            ),
            Item("🧤 Găng Tay Móc Túi", "Móc túi", "Móc 1 món ngẫu nhiên của 1 người", "steal"),
            Item(
                "☕ Cà Phê Đen Đá",
                "Đánh thức",
                "Đánh thức 1 người đang choáng/bất tỉnh và hồi 1 ❤️",
                "wake",
            ),
        ),
    ),
    Rarity(
        key="C",
        label="⚪ Thường",
        weight=40,
        points=1,
        items=(
            Item("🪵 Cành Củi Khô", "Phang", "Phang 1 người mất 1 ❤️", "damage"),
            Item(
                "🪨 Hòn Đá Ven Đường",
                "Ném",
                "Ném 1 người mất 1 ❤️ (60% trúng)",
                "damage",
                accuracy=0.6,
            ),
            Item("🥄 Cái Thìa Cong", "Gõ đầu", "Gõ đầu 1 người mất 1 ❤️", "damage"),
            Item(
                "🥚 Quả Trứng Thối",
                "Ném trứng",
                "Ném trứng thối mất 1 ❤️ (80% trúng)",
                "damage",
                accuracy=0.8,
            ),
            Item(
                "🧂 Gói Muối Hột",
                "Xát muối",
                "Xát muối vào vết thương: người đang mất máu mất thêm 2 ❤️, còn đầy máu thì vô dụng",
                "salt",
                power=2,
            ),
            Item(
                "🍌 Vỏ Chuối",
                "Đặt bẫy",
                "Gài bẫy 1 người: lượt quay tới của họ chắc chắn ra đồ Thường",
                "trap",
            ),
            Item(
                "🩹 Băng Cá Nhân",
                "Băng bó",
                "Hồi 1 ❤️ cho mình hoặc 1 người",
                "heal",
                target="any",
            ),
        ),
    ),
)

ITEMS: dict[str, Item] = {i.name: i for r in RARITIES for i in r.items}
ITEM_RARITY: dict[str, Rarity] = {i.name: r for r in RARITIES for i in r.items}
RARITY_BY_KEY: dict[str, Rarity] = {r.key: r for r in RARITIES}
TOTAL_ITEMS = len(ITEMS)
RARITY_ORDER = [r.key for r in RARITIES]  # hiếm → thường
HIGH_RARITY_KEYS = frozenset({"L", "E"})
