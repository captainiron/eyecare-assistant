"""Generate lightweight static Noto Sans SC subset TTFs from NotoSansSC-VF.ttf.

Why:
  Loading the full 17.8 MB Variable Font (65k CJK glyphs across multiple weight axes)
  in Qt6/DirectWrite expands to ~152 MB of private RAM. Instantiating static subsets
  for the exact glyphs used by the UI preserves identical Noto Sans SC typography
  while reducing font size by ~99% (< 250 KB total) and RAM by ~150 MB.

Usage:
  .venv\\Scripts\\python.exe scripts\\subset_font.py path\\to\\NotoSansSC-VF.ttf
"""

from __future__ import annotations

from pathlib import Path
import string
import sys

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parent.parent
EYECARE_DIR = ROOT / "eyecare"
OUT_DIR = EYECARE_DIR / "assets" / "fonts"

# Common UI/time/status fallback characters so minor copy tweaks stay inside the subset
EXTRA_UI_CHARS = (
    "零一二三四五六七八九十百千万分秒小时天日周月年"
    "开启关闭静音提醒护眼远眺暂停恢复跳过稍后设置面板退出"
    "深色浅色跟随系统默认成功失败错误保存取消确定完成"
    "·–−—…、，。：；！？（）【】《》“”‘’+-*/%°"
)

WEIGHTS: tuple[tuple[str, int, str], ...] = (
    ("Regular", 400, "NotoSansSC-Subset-Regular.ttf"),
    ("Medium", 500, "NotoSansSC-Subset-Medium.ttf"),
    ("Bold", 700, "NotoSansSC-Subset-Bold.ttf"),
)


def collect_ui_characters() -> set[str]:
    chars: set[str] = set(string.printable) | set(EXTRA_UI_CHARS)
    for py_file in EYECARE_DIR.rglob("*.py"):
        text = py_file.read_text(encoding="utf-8")
        for ch in text:
            if ord(ch) >= 32:
                chars.add(ch)
    return chars


def _set_name_record(font: TTFont, name_id: int, text: str) -> None:
    name_table = font["name"]
    # Windows Unicode BMP (platformID=3, platEncID=1, langID=0x0409)
    name_table.setName(text, name_id, 3, 1, 0x0409)
    # macOS Roman (platformID=1, platEncID=0, langID=0)
    name_table.setName(text, name_id, 1, 0, 0)


def build_subsets(source_vf: Path) -> list[Path]:
    if not source_vf.exists():
        raise FileNotFoundError(f"Source variable font not found: {source_vf}")

    chars = collect_ui_characters()
    unicodes = sorted(ord(c) for c in chars)
    print(f"Collected {len(unicodes)} unique codepoints from {EYECARE_DIR}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []

    for style_name, weight_val, out_name in WEIGHTS:
        vf = TTFont(str(source_vf))
        static_font = instantiateVariableFont(vf, {"wght": weight_val}, inplace=False)

        options = subset.Options()
        options.name_IDs = ["*"]
        options.layout_features = ["kern", "tnum", "lnum"]
        options.glyph_names = False
        options.hinting = False
        options.desubroutinize = True

        subsetter = subset.Subsetter(options=options)
        subsetter.populate(unicodes=unicodes)
        subsetter.subset(static_font)

        # Ensure clean static family/style metadata so Qt6/DirectWrite registers all 3 weights
        static_font["OS/2"].usWeightClass = weight_val
        family_name = "Noto Sans SC"
        full_name = f"{family_name} {style_name}"
        ps_name = f"NotoSansSC-{style_name}"
        # Keep Windows GDI family+subfamily consistent (Regular/Bold in nameID 1/2,
        # Typographic family/subfamily in nameID 16/17 for Medium)
        if style_name == "Medium":
            _set_name_record(static_font, 1, f"{family_name} Medium")
            _set_name_record(static_font, 2, "Regular")
            _set_name_record(static_font, 16, family_name)
            _set_name_record(static_font, 17, "Medium")
        else:
            _set_name_record(static_font, 1, family_name)
            _set_name_record(static_font, 2, style_name)
            _set_name_record(static_font, 16, family_name)
            _set_name_record(static_font, 17, style_name)
        _set_name_record(static_font, 4, full_name)
        _set_name_record(static_font, 6, ps_name)

        out_path = OUT_DIR / out_name
        static_font.save(str(out_path))
        size_kb = out_path.stat().st_size / 1024.0
        print(f"  -> {out_path.name} (wght={weight_val}, {size_kb:.1f} KB)")
        outputs.append(out_path)
        static_font.close()
        vf.close()

    return outputs


def main() -> int:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else (OUT_DIR / "NotoSansSC-VF.ttf")
    build_subsets(source)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
