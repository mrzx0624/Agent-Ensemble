import SwiftUI
import UniformTypeIdentifiers

// Use the macOS 13 property wrapper even when the standalone SDK also declares a State macro.
private typealias ViewState<Value> = SwiftUI.State<Value>

// The start page uses only the app's saved list. Opening a row still rechecks the directory.
struct RecentProject: Identifiable {
    let id: String
    let name: String
    let parent: String
    let source: AgentChoice?
    let needsSelection: Bool

    init(path: String, key: String?, sources: [String: String]) {
        id = path
        name = (path as NSString).lastPathComponent
        let directory = (path as NSString).deletingLastPathComponent
        parent = (directory as NSString).abbreviatingWithTildeInPath
        needsSelection = key?.isEmpty != false
        source = needsSelection ? nil : AgentChoice.workspace(key.flatMap { sources[$0] })
    }
}

func droppedFolder(_ url: URL?) -> URL? {
    guard let url, url.isFileURL, ["", "localhost"].contains(url.host ?? ""),
          url.query == nil, url.fragment == nil, url.path.hasPrefix("/"),
          !url.pathComponents.contains(".."), url.standardizedFileURL.path != "/" else { return nil }
    // Finder treats application and document packages as files, even though they are directories.
    let folder = URL(fileURLWithPath: url.path, isDirectory: true)
    guard let flags = try? folder.resourceValues(forKeys: [.isDirectoryKey, .isSymbolicLinkKey, .isPackageKey]),
          flags.isDirectory == true, flags.isSymbolicLink == false, flags.isPackage == false else { return nil }
    return folder
}

// A retry of a recent item must use that entry's verified key, even after another service stopped.
struct HomeRecovery: Equatable {
    enum Kind { case reconnect, recent, choose }
    let path: String
    let kind: Kind

    var title: String {
        switch kind {
        case .reconnect: return "重新连接"
        case .recent: return "重试打开"
        case .choose: return "重新选择"
        }
    }

    static func recentFailure(_ path: String, detail: String) -> Self {
        // These CLI diagnostics require a fresh directory selection. Unknown errors keep identity checks intact.
        let choose = detail.contains("重新选择") || detail.contains("项目目录已被替换")
            || detail.contains("项目目录不存在") || (detail.contains("[Errno 2]") && detail.contains(path))
        return Self(path: path, kind: choose ? .choose : .recent)
    }
}

struct ProjectHome: View {
    static let sky = NSColor(name: nil) { appearance in
        appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
            ? NSColor(srgbRed: 0.10, green: 0.10, blue: 0.175, alpha: 1)
            : NSColor(srgbRed: 0.932, green: 0.923, blue: 0.978, alpha: 1)
    }

    enum Action {
        case open, create, agent(AgentChoice), recent(String), remove(String), retry, dismiss, drop(URL?)
    }

    let icon: NSImage
    let projects: [RecentProject]
    let message: String
    let recovery: HomeRecovery?
    let busy: Bool
    let perform: (Action) -> Void

    @Environment(\.colorScheme) private var scheme
    @ViewState private var dragging = false
    @ViewState private var hovered: String?
    private var dark: Bool { scheme == .dark }
    private var violet: Color { dark ? Color(red: 0.75, green: 0.68, blue: 0.94) : Color(red: 0.37, green: 0.29, blue: 0.55) }

    var body: some View {
        GeometryReader { box in
            let compact = box.size.height < 600 || box.size.width < 900
            let width = min(1100, box.size.width)
            let margin = min(80, max(32, (width - 670) * 0.2))
            let panel = min(532, width * 0.49 + 42)
            let left = width - panel - margin
            HStack(spacing: 0) {
                wordmark(scale: min(1.14, left / 415, box.size.height / 605))
                    .frame(width: left)
                    .offset(y: -min(box.size.height * 0.16, 145))
                VStack(alignment: .leading, spacing: compact ? 16 : 22) {
                    actions
                    if !message.isEmpty { notice }
                    if projects.isEmpty {
                        dropHint.frame(height: compact ? 136 : 188)
                    } else {
                        Divider()
                        history(compact: compact)
                    }
                }
                .padding(compact ? 23 : 32)
                .frame(width: panel)
                .disabled(busy)
                .background {
                    let card = RoundedRectangle(cornerRadius: 22, style: .continuous)
                    card.fill(dark ? Color(red: 0.15, green: 0.146, blue: 0.20) : .white)
                        .shadow(color: .black.opacity(dark ? 0.2 : 0.06), radius: 30, y: 12)
                        .overlay(card.strokeBorder(Color.primary.opacity(0.07)))
                }
                .padding(.trailing, margin)
            }
            .padding(.vertical, compact ? 22 : 42)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .background { Landscape(dark: dark).accessibilityHidden(true) }
        .overlay {
            if dragging && !busy {
                RoundedRectangle(cornerRadius: 16).strokeBorder(violet, lineWidth: 3).padding(8).allowsHitTesting(false)
            }
        }
        .onDrop(of: [UTType.fileURL], isTargeted: $dragging) { providers in
            guard !busy else { return false }
            guard providers.count == 1, let provider = providers.first else { perform(.drop(nil)); return false }
            _ = provider.loadObject(ofClass: URL.self) { url, _ in
                let folder = droppedFolder(url)
                DispatchQueue.main.async { perform(.drop(folder)) }
            }
            return true
        }
    }

    private var actions: some View {
        VStack(spacing: 16) {
            HStack(spacing: 12) {
                launch("打开文件夹", symbol: "folder", shortcut: "⌘O", primary: true, action: .open)
                launch("新建项目", symbol: "plus", shortcut: "⌘N", primary: false, action: .create)
            }
            HStack(spacing: 8) {
                Text("从 Agent 打开").font(.system(size: 14)).foregroundStyle(.secondary)
                Spacer(minLength: 4)
                ForEach(AgentChoice.sources, id: \.rawValue) { source in
                    Button { perform(.agent(source)) } label: {
                        HStack(spacing: 7) {
                            Text(source.rawValue).font(.system(size: 13, weight: .medium))
                            Image(systemName: "chevron.right").font(.system(size: 10, weight: .semibold)).opacity(0.7)
                        }.padding(.horizontal, 12).frame(height: 31).contentShape(Rectangle())
                    }
                    .buttonStyle(HomeButton(primary: false))
                    .accessibilityLabel("打开 \(source.rawValue) 项目")
                    .help("查看 \(source.rawValue) 中的项目")
                }
            }
        }
        .opacity(busy ? 0.55 : 1)
    }

    private func history(compact: Bool) -> some View {
        VStack(alignment: .leading, spacing: compact ? 8 : 13) {
            HStack {
                Text("最近项目").font(.system(size: 17, weight: .semibold))
                Spacer()
                Text("也可直接拖入文件夹").font(.system(size: 12)).foregroundStyle(.secondary)
            }
            let rows = VStack(spacing: 2) {
                ForEach(projects) { project in row(project).frame(height: compact ? 52 : 62) }
            }
            ViewThatFits(in: .vertical) {
                rows.fixedSize(horizontal: false, vertical: true)
                ScrollView { rows.padding(.horizontal, 8) }.padding(.horizontal, -8)
            }
        }
    }

    private func launch(_ title: String, symbol: String, shortcut: String, primary: Bool, action: Action) -> some View {
        Button { perform(action) } label: {
            HStack(spacing: 8) {
                Image(systemName: symbol).font(.system(size: 15, weight: .medium))
                Text(title).font(.system(size: 15, weight: .medium))
                Spacer(minLength: 4)
                Text(shortcut).font(.system(size: 12)).opacity(0.76).accessibilityHidden(true)
            }
            .lineLimit(1).padding(.horizontal, 15).frame(maxWidth: .infinity, minHeight: 48)
            .contentShape(Rectangle())
        }
        .buttonStyle(HomeButton(primary: primary))
    }

    private var notice: some View {
        HStack(spacing: 10) {
            if busy { ProgressView().controlSize(.small) }
            else { Image(systemName: "info.circle").foregroundStyle(.secondary) }
            Text(message).lineLimit(3).help(message).frame(maxWidth: .infinity, alignment: .leading)
            if !busy, let recovery {
                Button(recovery.title) { perform(.retry) }.help("\(recovery.title) · \(recovery.path)")
            }
            if !busy {
                Button { perform(.dismiss) } label: {
                    Image(systemName: "xmark").frame(width: 22, height: 22).contentShape(Rectangle())
                }.buttonStyle(.plain).accessibilityLabel("关闭提示").help("关闭提示")
            }
        }
        .font(.system(size: 13)).padding(12)
        .background(violet.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    private var dropHint: some View {
        Button { perform(.open) } label: {
            VStack(spacing: 9) {
                Image(systemName: "folder.badge.plus").font(.system(size: 30, weight: .light))
                    .foregroundColor(violet).padding(.bottom, 4)
                Text(dragging ? "松开以打开文件夹" : "将项目文件夹拖到这里")
                    .font(.system(size: 15, weight: .medium))
                Text("也可以点此选择文件夹").font(.system(size: 13)).foregroundStyle(.secondary)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(violet.opacity(dragging ? 0.12 : 0.035), in: RoundedRectangle(cornerRadius: 13))
            .overlay(RoundedRectangle(cornerRadius: 13).strokeBorder(violet.opacity(dragging ? 0.8 : 0.28),
                                                                   style: StrokeStyle(lineWidth: 1, dash: [5, 4])))
            .contentShape(Rectangle())
        }.buttonStyle(.plain)
    }

    private func row(_ project: RecentProject) -> some View {
        HStack(spacing: 6) {
            Button { perform(.recent(project.id)) } label: {
                HStack(spacing: 12) {
                    Image(systemName: "folder.fill").font(.system(size: 19)).foregroundColor(violet.opacity(0.83))
                        .frame(width: 38, height: 38).background(violet.opacity(0.085), in: RoundedRectangle(cornerRadius: 10))
                    VStack(alignment: .leading, spacing: 3) {
                        Text(verbatim: project.name).font(.system(size: 14, weight: .medium))
                        Text(verbatim: project.parent).font(.system(size: 12)).foregroundStyle(.secondary)
                    }.lineLimit(1).truncationMode(.middle)
                    Spacer(minLength: 0)
                    if let source = project.source {
                        Text(source.rawValue).font(.system(size: 12, weight: .medium)).foregroundStyle(.secondary).fixedSize()
                    } else if project.needsSelection {
                        Text("重新选择").font(.system(size: 12)).foregroundStyle(.secondary).fixedSize()
                    }
                }
                .padding(.leading, 8).frame(maxHeight: .infinity).contentShape(Rectangle())
            }
            .buttonStyle(.plain).help(project.id)
            Button { perform(.remove(project.id)) } label: {
                Image(systemName: "xmark").font(.system(size: 11, weight: .medium))
                    .foregroundStyle(.secondary).frame(width: 30, height: 30).contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("从最近项目移除 \(project.name)，位于 \(project.parent)")
            .help("仅移除这条记录，保留文件和任务")
        }
        .padding(.trailing, 3)
        .background(violet.opacity(hovered == project.id ? 0.075 : 0), in: RoundedRectangle(cornerRadius: 9))
        .onHover { inside in
            if inside { hovered = project.id } else if hovered == project.id { hovered = nil }
        }
        .padding(.horizontal, -8)
    }

    private func wordmark(scale: CGFloat) -> some View {
        VStack(spacing: 0) {
            Image(nsImage: icon).renderingMode(dark ? .template : .original)
                .resizable().interpolation(.high).scaledToFit()
                .frame(width: 68 * scale, height: 68 * scale)
                .foregroundStyle(LinearGradient(colors: [violet, .white, violet], startPoint: .leading, endPoint: .trailing))
                .accessibilityHidden(true)
            Text("万籁有声").font(.custom("Songti SC", size: 40 * scale)).fontWeight(.semibold)
                .tracking(6 * scale).padding(.leading, 6 * scale).padding(.top, 14 * scale)
            Text("Agent Ensemble").font(.system(size: 14 * scale, weight: .medium))
                .tracking(1.75 * scale).opacity(0.72).padding(.top, 7 * scale)
        }
        .foregroundColor(dark ? .white : Color(red: 0.22, green: 0.17, blue: 0.34))
    }
}

private struct HomeButton: ButtonStyle {
    let primary: Bool
    @ViewState private var hovering = false
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .foregroundColor(primary ? .white : .primary)
            .background(primary ? Color(red: 0.37, green: 0.29, blue: 0.55) : Color.primary.opacity(0.05),
                        in: RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).fill(Color.primary.opacity(configuration.isPressed ? 0.13 : hovering ? 0.06 : 0)))
            .onHover { hovering = $0 }
    }
}

// Scale the sun and sail uniformly while the mountains extend across the window.
private struct Landscape: View {
    let dark: Bool

    var body: some View {
        Canvas { context, size in
            let w = size.width, h = size.height, unit = min(w / 1100, h / 730)
            func point(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: w*x, y: h*y) }
            let ink = dark ? Color(red: 0.055, green: 0.05, blue: 0.14) : Color(red: 0.245, green: 0.19, blue: 0.405)
            let light = dark ? Color(red: 0.84, green: 0.82, blue: 1) : .white
            let sky = dark ? [Color(nsColor: ProjectHome.sky), Color(red: 0.27, green: 0.255, blue: 0.40),
                              Color(red: 0.46, green: 0.41, blue: 0.56), Color(red: 0.17, green: 0.165, blue: 0.29)] :
                             [Color(nsColor: ProjectHome.sky), Color(red: 0.987, green: 0.98, blue: 0.987),
                              Color(red: 1, green: 0.953, blue: 0.913), Color(red: 0.765, green: 0.758, blue: 0.877)]
            let rect = Path(CGRect(origin: .zero, size: size))
            context.fill(rect, with: .linearGradient(Gradient(colors: sky), startPoint: .zero, endPoint: point(0, 1)))
            let sun = point(0.327, 0.59), radius = 32 * unit
            let glow = dark ? light : Color(red: 1, green: 0.62, blue: 0.38)
            context.fill(rect, with: .radialGradient(Gradient(colors: [glow.opacity(0.17), .clear]),
                                                     center: sun, startRadius: 0, endRadius: 6 * radius))
            let disc = CGRect(x: sun.x-radius, y: sun.y-radius, width: 2*radius, height: 2*radius)
            context.fill(Path(ellipseIn: disc), with: .linearGradient(Gradient(colors: [glow.opacity(0.93), glow.opacity(0.42)]),
                                                                      startPoint: point(0.327,0.54), endPoint: point(0.327,0.64)))
            func ridge(_ heights: [CGFloat], opacity: Double, base: CGFloat) {
                var path = Path()
                path.move(to: point(0, base))
                for i in 0...800 {
                    let x = CGFloat(i) / 800, u = x * CGFloat(heights.count-1)
                    let j = min(Int(u), heights.count-2), t = u-CGFloat(j)
                    let drift = sin(x*169+base*17) + sin(x*313)/2 + sin(x*677)/3 + sin(x*1543)/5
                    let y = heights[j] + (heights[j+1]-heights[j])*(t - sin(t*2*CGFloat.pi) * 0.068)
                    path.addLine(to: point(x, y + drift * 0.0044))
                }
                path.addLine(to: point(1, base))
                path.closeSubpath()
                let gradient = Gradient(colors: [ink.opacity(opacity), ink.opacity(opacity * 0.04)])
                context.fill(path, with: .linearGradient(gradient, startPoint: point(0, heights.min()!), endPoint: point(0, base)))
            }
            ridge([0.54,0.58,0.57,0.62,0.60,0.66,0.64,0.67,0.69,0.66,0.63,0.64,0.58,0.61,0.63,0.58,0.53,0.56,0.50,0.56,0.49,0.51,0.45],
                  opacity: 0.24, base: 0.78)
            ridge([0.51,0.57,0.63,0.65,0.68,0.67,0.72,0.73,0.70,0.67,0.69,0.62,0.61,0.64,0.63,0.56,0.59,0.55,0.57,0.49],
                  opacity: 0.39, base: 0.79)
            ridge([0.63,0.67,0.665,0.714,0.738,0.759,0.76,0.75,0.74,0.73,0.76,0.735,0.68,0.70,0.66,0.673,0.62,0.55],
                  opacity: 0.57, base: 0.805)
            ridge([0.81,0.82,0.81,0.80,0.806,0.786,0.78,0.75,0.704,0.738,0.675,0.72,0.704,0.65,0.683,0.64,0.59],
                  opacity: 0.66, base: 0.819)
            for i in 0..<110 {
                let t = CGFloat(i)
                let x = 0.48 + sin(t*1.86)*0.47, y = 0.812+t*0.0018
                let line = CGRect(x: w*x, y: h*y, width: w*(0.009+0.055*abs(sin(t))), height: unit*0.8)
                context.fill(Path(line), with: .color(light.opacity(0.33)))
            }
            ridge([0.695,0.75,0.793,0.814,0.861,0.899,0.94,1.04,1.05,1.06,1.06,1.06,1.06,1.02,0.95,0.84,0.81,0.74,0.72],
                  opacity: 0.82, base: 1.05)
            ridge([0.793,0.858,0.891,0.954,1.01,1.04,1.1,1.1,1.1,1.1,1.1,1.04,0.994,0.96,0.88,0.846],
                  opacity: 0.87, base: 1.18)
            let detail = dark ? light : ink
            for (x, y, span) in [(0.146,0.537,8.0), (0.164,0.526,5.8), (0.171,0.546,4.0)] {
                let center = point(x,y), r = span * unit
                var bird = Path()
                bird.move(to: CGPoint(x: center.x-r, y: center.y-r*0.32))
                bird.addQuadCurve(to: center, control: CGPoint(x: center.x-r*0.4, y: center.y-r*0.42))
                bird.addQuadCurve(to: CGPoint(x: center.x+r, y: center.y-r*0.62),
                                  control: CGPoint(x: center.x+r*0.3, y: center.y-r*0.6))
                context.stroke(bird, with: .color(detail.opacity(0.58)), lineWidth: unit)
            }
            context.translateBy(x: 0.33*w, y: 0.869*h)
            context.scaleBy(x: unit, y: unit)
            var boat = Path()
            boat.move(to: CGPoint(x: -23, y: 0))
            boat.addQuadCurve(to: CGPoint(x: 23, y: -2), control: CGPoint(x: 0, y: 3))
            boat.addQuadCurve(to: CGPoint(x: -23, y: 0), control: CGPoint(x: 0, y: 11))
            boat.move(to: CGPoint(x: 1, y: -2))
            boat.addLine(to: CGPoint(x: 1, y: -39))
            boat.addQuadCurve(to: CGPoint(x: -12, y: -2), control: CGPoint(x: -4, y: -14))
            boat.closeSubpath()
            context.fill(boat, with: .color(detail.opacity(0.82)))
            context.fill(Path(CGRect(x: -13, y: 9, width: 23, height: 1)), with: .color(detail.opacity(0.48)))
        }
    }
}
