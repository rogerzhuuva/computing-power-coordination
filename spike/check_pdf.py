"""检查 PDF 的内嵌字体和文本层。用法：check_pdf.py <名称> <pdf> <输出目录>

部首码位直接从 PDF 的 ToUnicode 映射里读，不看 pdftotext 的输出：
pdftotext 会把康熙部首规范化成普通汉字，用它检查会漏报（2026-12-06 实测）。
"""
import json
import re
import subprocess
import sys
import zlib

HEX = rb"<([0-9A-Fa-f]+)>"


def is_radical(v):
    # 康熙部首区 U+2F00–2FDF，部首补充区 U+2E80–2EFF
    return 0x2E80 <= v <= 0x2FDF


def tounicode_radicals(path):
    """返回 (映射表个数, 映射目标里的部首码位集合)。"""
    data = open(path, "rb").read()
    found, cmaps = set(), 0
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        try:
            s = zlib.decompress(m.group(1))
        except zlib.error:
            continue
        if b"beginbfchar" not in s and b"beginbfrange" not in s:
            continue
        cmaps += 1
        targets = []
        for blk in re.findall(rb"beginbfchar(.*?)endbfchar", s, re.S):
            targets += [dst for _src, dst in re.findall(HEX + rb"\s*" + HEX, blk)]
        for blk in re.findall(rb"beginbfrange(.*?)endbfrange", s, re.S):
            for a, b, c in re.findall(HEX + rb"\s*" + HEX + rb"\s*" + HEX, blk):
                if len(c) == 4:
                    targets += [b"%04X" % (int(c, 16) + i) for i in range(int(b, 16) - int(a, 16) + 1)]
                else:
                    targets.append(c)
            for arr in re.findall(rb"\[(.*?)\]", blk, re.S):
                targets += re.findall(HEX, arr)
        for h in targets:
            for i in range(0, len(h), 4):
                v = int(h[i:i + 4], 16)
                if is_radical(v):
                    found.add(v)
    return cmaps, found


def main():
    name, pdf, out = sys.argv[1], sys.argv[2], sys.argv[3]
    fonts = subprocess.run(["pdffonts", pdf], capture_output=True, text=True, check=True).stdout
    text = subprocess.run(["pdftotext", "-enc", "UTF-8", pdf, "-"], capture_output=True, text=True, check=True).stdout
    font_rows = [line.split() for line in fonts.splitlines()[2:] if line.strip()]
    # pdffonts 的列：name type encoding emb sub uni object ID；type 可能是两个词，从右数更稳
    not_embedded = sorted({r[0] for r in font_rows if len(r) >= 6 and r[-5] != "yes"})
    cmaps, radicals = tounicode_radicals(pdf)
    has_phrase = "绿电直连" in text and "低压三相制供电" in text
    result = {
        "name": name,
        "font_names": sorted({r[0] for r in font_rows}),
        "font_objects": len(font_rows),
        "not_embedded": not_embedded,
        "phrases_found": has_phrase,
        "tounicode_cmaps": cmaps,
        "radical_codepoints": [f"U+{v:04X}" for v in sorted(radicals)],
    }
    with open(f"{out}/{name}.check.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    ok = bool(has_phrase and cmaps and not radicals and not not_embedded and font_rows)
    level = "notice" if ok else "error"
    print(f"::{level} title=PDF {name}::ok={ok} fonts={result['font_names']} not_embedded={not_embedded} "
          f"phrases_found={has_phrase} radicals={len(radicals)}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
