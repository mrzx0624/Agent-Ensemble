// Build an ICNS from the original SVG, keeping 1× and 2× representations.
import AppKit
import zlib

let output = URL(fileURLWithPath: CommandLine.arguments[2])
func chunk(_ tag: String, _ body: Data) -> Data {
    var size = UInt32(body.count + 8).bigEndian
    return Data(tag.utf8) + withUnsafeBytes(of: &size) { Data($0) } + body
}

var icons = Data()
// AppKit's PNG writer favours speed. Recompress only the image stream, keeping all
// colour information and the original scanline filters. Preserve unknown encodings.
func compactPNG(_ png: Data, pixels: Int) -> Data {
    var offset = 8, compressed = [UInt8]()
    var first: Int?
    while offset + 12 <= png.count {
        let length = png[offset..<(offset + 4)].reduce(0) { $0 * 256 + Int($1) }
        guard offset + 12 + length <= png.count else { return png }
        if png[(offset + 4)..<(offset + 8)].elementsEqual("IDAT".utf8) {
            if first == nil { first = offset }
            compressed += png[(offset + 8)..<(offset + 8 + length)]
        } else if first != nil { break }
        offset += 12 + length
    }
    guard let start = first else { return png }
    var size = uLong((4 * pixels + 1) * pixels)
    var rows = [UInt8](repeating: 0, count: Int(size))
    guard uncompress(&rows, &size, compressed, uLong(compressed.count)) == Z_OK else { return png }
    var count = uLong(compressed.count)
    guard compress2(&compressed, &count, rows, size, Z_BEST_COMPRESSION) == Z_OK else { return png }
    var length = UInt32(count).bigEndian
    let body = Array("IDAT".utf8) + compressed.prefix(Int(count))
    var checksum = UInt32(crc32(0, body, uInt(body.count))).bigEndian
    var out = png.prefix(start)
    withUnsafeBytes(of: &length) { out.append(contentsOf: $0) }
    out.append(contentsOf: body)
    withUnsafeBytes(of: &checksum) { out.append(contentsOf: $0) }
    out.append(png.suffix(from: offset))
    return out.count < png.count ? out : png
}
guard let mark = NSImage(contentsOfFile: CommandLine.arguments[1]) else {
    fatalError("无法读取万籁有声图标")
}
let base = NSColor(srgbRed: 0.942, green: 0.928, blue: 0.995, alpha: 1)
let wash = NSGradient(starting: .white, ending: base)!
for (points, plain, retina) in [(16, "icp4", "ic11"), (32, "icp5", "ic12"),
                                (128, "ic07", "ic13"), (256, "ic08", "ic14"), (512, "ic09", "ic10")] {
    for (scale, tag) in [(1, plain), (2, retina)] {
        let pixels = points * scale
        let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        let context = NSGraphicsContext(bitmapImageRep: bitmap)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = context
        context.cgContext.scaleBy(x: CGFloat(pixels) / 1024, y: CGFloat(pixels) / 1024)
        let tile = NSBezierPath(roundedRect: NSRect(x: 100, y: 100, width: 824, height: 824),
                                xRadius: 191, yRadius: 191)
        wash.draw(in: tile, angle: -90)
        NSColor(srgbRed: 0.48, green: 0.40, blue: 0.70, alpha: 0.22).setStroke()
        tile.lineWidth = 4
        tile.stroke()
        // 16、32 像素图标的声柱区分别占 10、20 像素，两侧留白对齐整像素。
        // 大图略下移，平衡圆顶和笔尖的视觉重量。
        context.imageInterpolation = .high
        mark.draw(in: NSRect(x: 192, y: pixels <= 32 ? 192 : 176, width: 640, height: 640))
        NSGraphicsContext.restoreGraphicsState()
        let png = bitmap.representation(using: .png, properties: [:])!
        icons.append(chunk(tag, compactPNG(png, pixels: pixels)))
    }
}
try chunk("icns", icons).write(to: output)
guard NSImage(contentsOf: output)?.isValid == true else { fatalError("无法解码图标") }
