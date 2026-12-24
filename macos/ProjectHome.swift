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

struct ProjectHome: View {
    enum Action {
        case open, create, agent(AgentChoice), recent(String), remove(String), retry, drop(URL?)
    }

    let icon: NSImage
    let projects: [RecentProject]
    let message: String
    let reconnect: String?
    let busy: Bool
    let perform: (Action) -> Void

    @Environment(\.colorScheme) private var scheme
    @ViewState private var dragging = false
    @ViewState private var hovered: String?
    private var dark: Bool { scheme == .dark }
    private var violet: Color { dark ? Color(red: 0.75, green: 0.68, blue: 0.94) : Color(red: 0.37, green: 0.29, blue: 0.55) }

    var body: some View {
        GeometryReader { box in
            let compact = box.size.height < 630 || box.size.width < 900
            let width = min(980, box.size.width - (compact ? 40 : 96))
            let height = min(614, box.size.height - (compact ? 32 : 80))
            HStack(spacing: 0) {
                landscape
                    .frame(width: width * 0.39)
                    .clipped()
                VStack(alignment: .leading, spacing: compact ? 18 : 25) {
                    HStack {
                        Text("开始协作").font(.system(size: compact ? 21 : 24, weight: .semibold))
                        Spacer()
                        if busy { ProgressView().controlSize(.small) }
                    }
                    VStack(spacing: compact ? 12 : 17) {
                        HStack(spacing: 12) {
                            launch("打开文件夹", symbol: "folder", shortcut: "⌘ O", primary: true, action: .open)
                            launch("新建项目", symbol: "plus", shortcut: "⌘ N", primary: false, action: .create)
                        }
                        HStack(spacing: 18) {
                            Text("从 Agent 打开").foregroundStyle(.secondary)
                            Spacer(minLength: 0)
                            ForEach(AgentChoice.sources, id: \.rawValue) { source in
                                Button { perform(.agent(source)) } label: {
                                    HStack(spacing: 4) {
                                        Text(source.rawValue).fontWeight(.medium)
                                        Image(systemName: "arrow.up.right").font(.system(size: 10, weight: .semibold))
                                    }.padding(.vertical, 5).contentShape(Rectangle())
                                }
                                .buttonStyle(.plain).foregroundColor(violet)
                                .accessibilityLabel("打开 \(source.rawValue) 项目")
                                .help("查看 \(source.rawValue) 中的项目")
                            }
                        }
                    }
                    if !message.isEmpty { notice }
                    Divider()
                    VStack(alignment: .leading, spacing: 10) {
                        HStack {
                            Text("最近项目").font(.system(size: 15, weight: .semibold))
                            Spacer()
                            if !projects.isEmpty && message.isEmpty {
                                Text("也可拖入文件夹").font(.system(size: 12)).foregroundStyle(.secondary)
                            }
                        }
                        if projects.isEmpty {
                            dropHint
                        } else {
                            let rows = VStack(spacing: 2) {
                                ForEach(projects) { project in row(project) }
                            }
                            ViewThatFits(in: .vertical) {
                                rows.fixedSize(horizontal: false, vertical: true)
                                ScrollView { rows }
                            }.frame(maxHeight: .infinity, alignment: .top)
                        }
                    }
                }
                .padding(.horizontal, compact ? 28 : 44)
                .padding(.vertical, compact ? 24 : 36)
                .disabled(busy)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                .background(dark ? Color(white: 0.145) : Color.white)
            }
            .frame(width: width, height: height)
            .clipShape(RoundedRectangle(cornerRadius: 20, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 20, style: .continuous).strokeBorder(Color.primary.opacity(0.075)))
            .background {
                RoundedRectangle(cornerRadius: 20, style: .continuous)
                    .fill(dark ? Color(white: 0.145) : .white)
                    .shadow(color: .black.opacity(dark ? 0.17 : 0.055), radius: 22, y: 8)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .background(dark ? Color(white: 0.10) : Color(red: 0.966, green: 0.965, blue: 0.978))
        .overlay {
            if dragging && !busy {
                RoundedRectangle(cornerRadius: 18).strokeBorder(violet, lineWidth: 2).padding(8).allowsHitTesting(false)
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

    private func launch(_ title: String, symbol: String, shortcut: String, primary: Bool, action: Action) -> some View {
        Button { perform(action) } label: {
            HStack(spacing: 8) {
                Image(systemName: symbol).font(.system(size: 15, weight: .medium))
                Text(title).font(.system(size: 14, weight: .medium))
                Spacer(minLength: 4)
                Text(shortcut).font(.system(size: 12)).opacity(0.76).accessibilityHidden(true)
            }
            .lineLimit(1).padding(.horizontal, 15).frame(maxWidth: .infinity, minHeight: 46)
            .contentShape(Rectangle())
        }
        .buttonStyle(HomeButton(primary: primary))
        .opacity(busy ? 0.6 : 1)
    }

    private var notice: some View {
        HStack(spacing: 10) {
            if !busy { Image(systemName: "info.circle").foregroundStyle(.secondary) }
            Text(message).lineLimit(3).help(message).frame(maxWidth: .infinity, alignment: .leading)
            if !busy, let reconnect {
                Button("重新连接") { perform(.retry) }.help("重新连接 \(reconnect)")
            }
        }
        .font(.system(size: 13)).padding(12)
        .background(violet.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    private var dropHint: some View {
        VStack(spacing: 9) {
            Image(systemName: "folder.badge.plus").font(.system(size: 28, weight: .light)).foregroundColor(violet)
            Text("拖入文件夹即可打开").font(.system(size: 14, weight: .medium))
            Text("最近打开的项目会显示在这里").font(.system(size: 12)).foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(violet.opacity(dragging ? 0.1 : 0.025), in: RoundedRectangle(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(violet.opacity(dragging ? 0.8 : 0.24),
                                                               style: StrokeStyle(lineWidth: 1, dash: [5, 4])))
    }

    private func row(_ project: RecentProject) -> some View {
        HStack(spacing: 6) {
            Button { perform(.recent(project.id)) } label: {
                HStack(spacing: 12) {
                    Image(systemName: "folder.fill").font(.system(size: 19)).foregroundColor(violet.opacity(0.80))
                    VStack(alignment: .leading, spacing: 3) {
                        Text(verbatim: project.name).font(.system(size: 14, weight: .medium))
                        Text(verbatim: project.parent).font(.system(size: 12)).foregroundStyle(.secondary)
                    }.lineLimit(1).truncationMode(.middle)
                    Spacer(minLength: 0)
                    if let source = project.source {
                        Text(source.rawValue).font(.system(size: 12)).foregroundStyle(.secondary)
                    } else if project.needsSelection {
                        Text("重新选择").font(.system(size: 12)).foregroundStyle(.secondary)
                    }
                }
                .padding(.leading, 10).frame(height: 50).contentShape(Rectangle())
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
    }

    private var landscape: some View {
        GeometryReader { area in
            let size = min(area.size.width / 380, area.size.height / 600)
            ZStack(alignment: .top) {
                LinearGradient(colors: dark ? [Color(red: 0.15, green: 0.14, blue: 0.23), Color(red: 0.32, green: 0.29, blue: 0.45)] :
                    [Color(red: 0.952, green: 0.94, blue: 0.988), Color(red: 0.996, green: 0.974, blue: 0.962), Color(red: 0.81, green: 0.8, blue: 0.91)],
                    startPoint: .top, endPoint: .bottom)
                Landscape(dark: dark).accessibilityHidden(true)
                VStack(spacing: 0) {
                    Image(nsImage: icon).resizable().interpolation(.high).scaledToFit()
                        .frame(width: 93 * size, height: 93 * size).accessibilityHidden(true)
                    Text("万籁有声").font(.custom("Songti SC", size: 36 * size)).fontWeight(.semibold)
                        .tracking(5 * size).padding(.leading, 5 * size).padding(.top, 10 * size)
                    Text("Agent Ensemble").font(.system(size: 14 * size, weight: .medium))
                        .tracking(1.25 * size).opacity(0.72).padding(.top, 5 * size)
                }
                .foregroundColor(dark ? .white : Color(red: 0.22, green: 0.17, blue: 0.34))
                .padding(.top, area.size.height * 0.143)
            }
        }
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

// Ink ridges, fading into the lake. Normalized coordinates keep the composition on resize.
private struct Landscape: View {
    let dark: Bool

    var body: some View {
        Canvas { context, size in
            let w = size.width, h = size.height
            let ink = dark ? Color(red: 0.075, green: 0.06, blue: 0.16) : Color(red: 0.29, green: 0.23, blue: 0.46)
            let light = dark ? Color(red: 0.91, green: 0.85, blue: 1) : .white
            let radius = min(w * 0.069, h * 0.047)
            let sun = CGRect(x: 0.7*w-radius, y: 0.591*h-radius, width: radius*2, height: radius*2)
            context.fill(Path(ellipseIn: sun), with: .color(dark ? light.opacity(0.8) : Color(red: 0.945, green: 0.73, blue: 0.64)))
            func point(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: w*x, y: h*y) }
            func ridge(_ heights: [CGFloat], opacity: Double, bottom: CGFloat) {
                var path = Path()
                path.move(to: point(0, bottom))
                for i in 0...320 {
                    let x = CGFloat(i)/320, u = x*CGFloat(heights.count-1)
                    let j = min(Int(u), heights.count-2), t = u-CGFloat(j)
                    let drift = (sin(x*79) + sin(x*131) / 2 + sin(x*289) / 3 + sin(x*572) / 5) * 0.0026
                    let y = heights[j] + (heights[j+1]-heights[j])*(t + sin(t*2*CGFloat.pi) * -0.096) + drift
                    path.addLine(to: point(x, y))
                }
                path.addLine(to: point(1, bottom))
                path.closeSubpath()
                let gradient = Gradient(colors: [ink.opacity(opacity), ink.opacity(opacity * 0.05)])
                context.fill(path, with: .linearGradient(gradient, startPoint: point(0, heights.min()!), endPoint: point(0, bottom)))
            }
            ridge([0.59,0.62,0.58,0.61,0.63,0.61,0.65,0.62,0.67,0.66,0.63,0.65,0.61,0.62,0.59], opacity: 0.22, bottom: 0.77)
            ridge([0.68,0.66,0.7,0.69,0.67,0.7,0.69,0.66,0.64,0.65,0.62,0.58,0.565], opacity: 0.32, bottom: 0.79)
            ridge([0.605,0.63,0.675,0.67,0.71,0.73,0.744,0.756,0.78,0.779,0.785], opacity: 0.52, bottom: 0.80)
            ridge([0.81,0.8,0.8,0.78,0.79,0.769,0.75,0.735,0.694,0.705,0.67], opacity: 0.61, bottom: 0.816)
            for i in 0..<53 {
                let t = CGFloat(i)
                let x = 0.5 + sin(t*2.4)*0.44, y = 0.80+t*0.0039
                let line = CGRect(x: w*x, y: h*y, width: w*(0.03+0.12*abs(sin(t))), height: 0.8)
                context.fill(Path(line), with: .color(light.opacity(0.46)))
            }
            ridge([0.797,0.82,0.89,0.929,0.96,1.02,1.1], opacity: 0.72, bottom: 1.065)
            ridge([1.1,1.02,0.989,0.97,0.952,0.92,0.89], opacity: 0.53, bottom: 1.05)
            // A solitary sail and its reflection.
            var boat = Path()
            boat.move(to: point(0.505,0.866))
            boat.addQuadCurve(to: point(0.597,0.862), control: point(0.56,0.87))
            boat.addQuadCurve(to: point(0.505,0.866), control: point(0.557,0.886))
            boat.move(to: point(0.549,0.861))
            boat.addLine(to: point(0.549,0.81))
            boat.addQuadCurve(to: point(0.518,0.862), control: point(0.53,0.842))
            boat.closeSubpath()
            context.fill(boat, with: .color((dark ? light : ink).opacity(0.85)))
            context.fill(Path(CGRect(x: w*0.524, y: h*0.88, width: w*0.061, height: 1)), with: .color(ink.opacity(0.35)))
        }
    }
}
