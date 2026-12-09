"""Shared bot and service instances."""

from discord.ext import commands

from app.services.danh_hieu import DanhHieuService
from app.services.facebook import FacebookService
from app.services.fortune import FortuneService
from app.services.gacha import GachaService
from app.services.kinhdich import KinhDichService
from app.services.music import MusicService
from app.services.pixel_art import PixelArtService
from app.services.summarize import SummarizeService
from app.services.taixiu import TaiXiuService
from app.services.tarot import TarotService
from app.services.tiktok import TikTokService
from app.services.xinkeo import XinKeoService

bot = commands.Bot(command_prefix=".", self_bot=True, help_command=None)

summarize_service = SummarizeService()
music_service = MusicService()
facebook_service = FacebookService()
fortune_service = FortuneService()
pixel_art_service = PixelArtService()
taixiu_service = TaiXiuService()
gacha_service = GachaService()
danh_hieu_service = DanhHieuService()
xinkeo_service = XinKeoService()
tarot_service = TarotService()
kinhdich_service = KinhDichService()
tiktok_service = TikTokService()
