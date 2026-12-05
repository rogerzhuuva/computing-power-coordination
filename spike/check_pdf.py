"""检查 PDF 的内嵌字体和文本层。用法：check_pdf.py <名称> <pdf> <输出目录>"""
import json
import subprocess
import sys

name, pdf, out = sys.argv[1], sys.argv[2], sys.argv[3]
fonts = subprocess.run(["pdffonts", pdf], capture_output=True, text=True, check=True).stdout
text = subprocess.run(["pdftotext", "-enc", "UTF-8", pdf, "-"], capture_output=True, text=True, check=True).stdout

# 康熙部首区 U+2F00–2FDF，部首补充区 U+2E80–2EFF
radicals = sorted({c for c in text if 0x2F00 <= ord(c) <= 0x2FDF or 0x2E80 <= ord(c) <= 0x2EFF})
font_rows = [line.split() for line in fonts.splitlines()[2:] if line.strip()]
# pdffonts 的列：name type encoding emb sub uni object ID；type 可能是两个词，从右数更稳
not_embedded = [r[0] for r in font_rows if len(r) >= 6 and r[-5] != "yes"]
has_phrase = "绿电直连" in text and "低压三相制供电" in text

result = {
    "name": name,
    "font_count": len(font_rows),
    "font_names": [r[0] for r in font_rows],
    "not_embedded": not_embedded,
    "phrases_found": has_phrase,
    "radical_codepoints": [f"U+{ord(c):04X}" for c in radicals],
    "text_chars": len(text),
}
with open(f"{out}/{name}.fonts.txt", "w", encoding="utf-8") as f:
    f.write(fonts)
with open(f"{out}/{name}.text.txt", "w", encoding="utf-8") as f:
    f.write(text)
with open(f"{out}/{name}.check.json", "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=1)
ok = has_phrase and not radicals and not not_embedded and font_rows
print(f"::notice title=PDF {name}::ok={bool(ok)} fonts={result['font_names']} not_embedded={not_embedded} "
      f"phrases_found={has_phrase} radicals={len(radicals)}")
