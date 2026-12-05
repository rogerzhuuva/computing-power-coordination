"""检查 PDF 的文本层和内嵌字体。

部首码位直接从 PDF 的 ToUnicode 映射里读，不看 pdftotext 的输出：
pdftotext 会把康熙部首规范化成普通汉字，用它检查会漏报（2026-12-06 实测）。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import zlib
from pathlib import Path

HEX = rb"<([0-9A-Fa-f]+)>"


def is_radical(v: int) -> bool:
    # 部首补充区 U+2E80–2EFF，康熙部首区 U+2F00–2FDF
    return 0x2E80 <= v <= 0x2FDF


def tounicode_radicals(data: bytes) -> tuple[int, set[int]]:
    """返回 (映射表个数, 映射目标里的部首码位集合)。"""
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


def check_pdf(path: Path, phrases: list[str]) -> dict:
    """返回检查结果。ok 为真要求：有文本映射、没有部首码位、字体全部内嵌、指定的词句能从文本层取出。

    字体和词句两项要用 poppler 的 pdffonts、pdftotext；本机没装时这两项记为没查，ok 为假。
    """
    cmaps, radicals = tounicode_radicals(Path(path).read_bytes())
    result = {"file": Path(path).name, "tounicode_cmaps": cmaps, "radical_codepoints": [f"U+{v:04X}" for v in sorted(radicals)],
              "fonts": None, "not_embedded": None, "phrases_missing": None, "skipped": []}
    if shutil.which("pdffonts"):
        rows = [line.split() for line in subprocess.run(["pdffonts", str(path)], capture_output=True, text=True, check=True).stdout.splitlines()[2:]
                if line.strip()]
        # pdffonts 的列：name type encoding emb sub uni object ID；type 可能是两个词，从右数更稳
        result["fonts"] = sorted({r[0] for r in rows})
        result["not_embedded"] = sorted({r[0] for r in rows if len(r) >= 6 and r[-5] != "yes"})
    else:
        result["skipped"].append("内嵌字体（没有 pdffonts）")
    if shutil.which("pdftotext"):
        text = subprocess.run(["pdftotext", "-enc", "UTF-8", str(path), "-"], capture_output=True, text=True, check=True).stdout
        flat = re.sub(r"\s+", "", text)
        result["phrases_missing"] = [p for p in phrases if re.sub(r"\s+", "", p) not in flat]
    else:
        result["skipped"].append("文本可检索（没有 pdftotext）")
    result["ok"] = bool(cmaps and not radicals and result["fonts"] and not result["not_embedded"] and result["phrases_missing"] == [])
    return result
