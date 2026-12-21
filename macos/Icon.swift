// Build an ICNS from the original SVG, keeping 1× and 2× representations.
import AppKit

let output = URL(fileURLWithPath: CommandLine.arguments[2])
func chunk(_ tag: String, _ body: Data) -> Data {
    var size = UInt32(body.count + 8).bigEndian
    return Data(tag.utf8) + withUnsafeBytes(of: &size) { Data($0) } + body
}

var icons = Data()
guard let mark = NSImage(contentsOfFile: CommandLine.arguments[1]) else {
    fatalError("无法读取万籁有声图标")
}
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
        NSColor(red: 0.98, green: 0.97, blue: 1, alpha: 1).setFill()
        let tile = NSBezierPath(roundedRect: NSRect(x: 100, y: 100, width: 824, height: 824),
                                xRadius: 184, yRadius: 184)
        tile.fill()
        NSColor(red: 0.77, green: 0.74, blue: 0.86, alpha: 0.7).setStroke()
        tile.lineWidth = 4
        tile.stroke()
        mark.draw(in: NSRect(x: 182, y: 182, width: 660, height: 660))
        NSGraphicsContext.restoreGraphicsState()
        icons.append(chunk(tag, bitmap.representation(using: .png, properties: [:])!))
    }
}
try chunk("icns", icons).write(to: output)
guard NSImage(contentsOf: output)?.isValid == true else { fatalError("无法解码图标") }
