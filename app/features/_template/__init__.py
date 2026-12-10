"""Mô tả 1 dòng về feature (hiện trong log khi load).

Đây là feature mẫu: thư mục bắt đầu bằng ``_`` nên bot KHÔNG load nó.
Copy thư mục này thành ``app/features/<ten_feature>/`` rồi sửa theo CONTRIBUTING.md.
"""

from app.features._template.cog import TemplateCog
from app.features._template.service import TemplateService


async def setup(bot) -> None:
    """Được bot gọi tự động khi load feature. Tạo service và đăng ký cog."""
    await bot.add_cog(TemplateCog(bot, TemplateService()))
