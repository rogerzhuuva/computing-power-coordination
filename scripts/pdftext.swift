// 读 PDF 里的文字，给录入和核对用。只在 macOS 上能跑（用系统自带的 PDFKit 和 Vision）。
// 用法：
//   swift scripts/pdftext.swift 文件.pdf              有文字层的 PDF，按页输出文字
//   swift scripts/pdftext.swift --ocr 文件.pdf [起 止]  扫描件，逐页做文字识别（慢，个别字会认错）
// 输出里每页前面有一行 "=====PAGE n"。读出来的文字只是帮助定位，摘录要对着原件看。
import Foundation
import PDFKit
import Vision
import AppKit

var args = Array(CommandLine.arguments.dropFirst())
let ocr = args.first == "--ocr"
if ocr { args.removeFirst() }
guard let path = args.first, let doc = PDFDocument(url: URL(fileURLWithPath: path)) else {
  fputs("打不开 PDF。用法见文件开头。\n", stderr); exit(1)
}
let first = args.count > 1 ? (Int(args[1]) ?? 1) : 1
let last = min(args.count > 2 ? (Int(args[2]) ?? doc.pageCount) : doc.pageCount, doc.pageCount)
if first < 1 || first > last { fputs("页码范围不对。\n", stderr); exit(1) }
for i in first...last {
  guard let page = doc.page(at: i - 1) else { continue }
  print("=====PAGE \(i)")
  if !ocr { print(page.string ?? ""); continue }
  let box = page.bounds(for: .mediaBox)
  let image = page.thumbnail(of: NSSize(width: box.width * 2.5, height: box.height * 2.5), for: .mediaBox)
  guard let cg = image.cgImage(forProposedRect: nil, context: nil, hints: nil) else { continue }
  let request = VNRecognizeTextRequest()
  request.recognitionLevel = .accurate
  request.recognitionLanguages = ["zh-Hans", "en-US"]
  try? VNImageRequestHandler(cgImage: cg, options: [:]).perform([request])
  for line in request.results ?? [] { if let t = line.topCandidates(1).first { print(t.string) } }
}
