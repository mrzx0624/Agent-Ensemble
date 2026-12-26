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
    enum Kind: Equatable { case reconnect, recent, choose(Reason) }
    enum Reason: String {
        case unverified = "需要确认原项目文件夹"
        case changed = "目录标识已变化，请核对文件夹"
        case missing = "原目录不可用，请选择项目所在的文件夹"
        case access = "目录访问受限，请重新选择并允许访问"
    }
    let path: String
    let kind: Kind

    var title: String {
        switch kind {
        case .reconnect: return "重新连接"
        case .recent: return "重试打开"
        case .choose: return "确认文件夹"
        }
    }

    var selectionMessage: String? {
        guard case .choose(let reason) = kind else { return nil }
        return "「\((path as NSString).lastPathComponent)」\(reason.rawValue)。"
    }

    // Only position the system picker. Never authorize a parent, alternate or same-named folder here.
    var selectionURL: URL? {
        guard case .choose(let reason) = kind, reason != .missing,
              path.hasPrefix("/"), path != "/", !(path as NSString).pathComponents.contains("..") else { return nil }
        let folder = URL(fileURLWithPath: path, isDirectory: true)
        return folder.resolvingSymlinksInPath().path == path ? folder : nil
    }

    static func recentFailure(_ path: String, detail: String) -> Self {
        // A stale service, a busy port, or a missing executable cannot be fixed by granting access.
        let kind: Kind
        if detail.contains("项目目录身份已变化") || detail.contains("项目目录已被替换") {
            kind = .choose(.changed)
        } else if detail.contains("项目目录不存在") || detail.contains("项目目录不可用或含软链接")
                    || (detail.contains("[Errno 2]") && detail.contains("'\(path)'")) {
            kind = .choose(.missing)
        } else if (detail.contains("[Errno 1]") || detail.contains("[Errno 13]"))
                    && (detail.contains("'\(path)'") || detail.contains("'\(path)/")) {
            kind = .choose(.access)
        } else {
            kind = .recent
        }
        return Self(path: path, kind: kind)
    }
}

enum AppearanceMode: String, CaseIterable {
    case auto, dark, light

    static let key = "appearanceMode"
    init(saved: String?) {
        self = saved.flatMap(Self.init(rawValue:)) ?? .auto
    }

    var title: String {
        switch self {
        case .auto: return "自动"
        case .dark: return "深色"
        case .light: return "浅色"
        }
    }

    var symbol: String {
        switch self {
        case .auto: return "circle.lefthalf.filled"
        case .dark: return "moon"
        case .light: return "sun.max"
        }
    }

    var appearance: NSAppearance? {
        switch self {
        case .auto: return nil
        case .dark: return NSAppearance(named: .darkAqua)
        case .light: return NSAppearance(named: .aqua)
        }
    }
}

struct ProjectHome: View {
    static var hasRoleIcons: Bool { Voice.all.allSatisfy { $0.image?.isValid == true } }

    static let backgroundTop = NSColor(name: nil) { appearance in
        appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
            ? NSColor(srgbRed: 0.10, green: 0.10, blue: 0.175, alpha: 1)
            : NSColor(srgbRed: 0.968, green: 0.966, blue: 0.99, alpha: 1)
    }

    enum Action {
        case open, create, agent(AgentChoice), recent(String), remove(String), retry, dismiss, drop(URL?)
        case appearance(AppearanceMode)
    }

    let icon: NSImage
    let projects: [RecentProject]
    let message: String
    let recovery: HomeRecovery?
    let busy: Bool
    var mode: AppearanceMode = .auto
    let perform: (Action) -> Void

    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ViewState private var introProgress: CGFloat = 0
    @ViewState private var focus: String?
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
            let scale = min(1.08, left / 445, box.size.height / 580)
            let center = CGPoint(x: (box.size.width - width + left) / 2, y: box.size.height / 2 - 36 * scale)
            HStack(spacing: 0) {
                ensemble(scale: scale)
                    .frame(width: left)
                    .offset(y: -36 * scale)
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
                    card.fill(dark ? Color(red: 0.145, green: 0.141, blue: 0.201) : .white)
                        .shadow(color: .black.opacity(dark ? 0.2 : 0.06), radius: 28, y: 10)
                        .overlay(card.strokeBorder(Color.primary.opacity(0.07)))
                }
                .padding(.trailing, margin)
            }
            .padding(.vertical, compact ? 22 : 42)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background { Resonance(center: center, scale: scale, dark: dark, focus: focus) }
        }
        .overlay(alignment: .topLeading) {
            Menu {
                Picker("外观", selection: Binding(get: { mode }, set: { perform(.appearance($0)) })) {
                    ForEach(AppearanceMode.allCases, id: \.self) { choice in
                        Label(choice == .auto ? "自动（跟随系统）" : choice.title, systemImage: choice.symbol).tag(choice)
                    }
                }.pickerStyle(.inline).labelsHidden()
            } label: {
                Label(mode.title, systemImage: mode.symbol)
                    .font(.system(size: 13, weight: .medium))
            }
            .menuStyle(.borderlessButton).fixedSize()
            .accessibilityLabel("外观").accessibilityValue(mode.title)
            .help("切换外观，自动模式跟随系统")
            .padding(.leading, 22).padding(.top, 12)
        }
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

    private func ensemble(scale: CGFloat) -> some View {
        ZStack {
            Circle().stroke(violet.opacity(0.19), lineWidth: 1)
                .frame(width: 256 * scale, height: 256 * scale)
            let active = Voice.all.first { $0.name == focus }
            let echo = active.map { dark ? $0.nightColor : $0.color } ?? violet
            Circle().stroke(echo.opacity(active == nil ? 0.14 : 0.32), lineWidth: 1)
                .frame(width: 158 * scale, height: 158 * scale)
                .scaleEffect(active == nil || reduceMotion ? 1 : 1.12)
            let mark = Image(nsImage: icon)
            let side = 62 * scale
            mark.renderingMode(.original)
                .resizable().interpolation(.high).scaledToFit()
                .overlay {
                    if dark {
                        mark.renderingMode(.template).resizable().scaledToFit()
                            .foregroundStyle(.white.opacity(0.4))
                    }
                }
                .frame(width: side, height: side)
                .modifier(VoiceRipple(animatableData: introProgress, side: side, still: reduceMotion))
                .onAppear {
                    withAnimation(reduceMotion ? nil : .linear(duration: 0.64)) { introProgress = 1 }
                }
                .scaleEffect(active == nil || reduceMotion ? 1 : 1.07)
                .frame(width: 108 * scale, height: 108 * scale)
                .background(Circle().fill(dark ? Color(red: 0.105, green: 0.095, blue: 0.19) : .white)
                    .shadow(color: echo.opacity(0.20), radius: 15, y: 5))
                .overlay(Circle().strokeBorder(violet.opacity(0.15)))
                .accessibilityHidden(true)
            ForEach(Voice.all, id: \.name) { voice in
                let highlighted = focus == voice.name
                let tint = dark ? voice.nightColor : voice.color
                let textOffset: CGFloat = voice.y > 0 ? 37 : -37
                ZStack {
                    Text(voice.label)
                        .font(.system(size: max(11, 12.5 * scale), weight: .medium))
                        .foregroundColor(highlighted ? tint : .primary.opacity(0.78))
                        .fixedSize().offset(y: textOffset * scale)
                        .accessibilityHidden(true)
                    (voice.image.map(Image.init(nsImage:)) ?? Image(systemName: "person"))
                        .renderingMode(.original)
                        .resizable().interpolation(.high)
                        .frame(width: 40 * scale, height: 40 * scale)
                        .shadow(color: voice.color.opacity(highlighted ? 0.26 : 0.12), radius: 6, y: 3)
                        .overlay(RoundedRectangle(cornerRadius: 12 * scale)
                            .strokeBorder(tint.opacity(highlighted ? 0.75 : 0.14)))
                        .scaleEffect(highlighted && !reduceMotion ? 1.08 : 1)
                        .contentShape(Rectangle())
                        .onHover { inside in
                            if inside { focus = voice.name }
                            else if focus == voice.name { focus = nil }
                        }
                        .accessibilityLabel(voice.label)
                }
                .offset(x: voice.x * scale, y: voice.y * scale)
            }
            VStack(spacing: 7 * scale) {
                Text("万籁有声").font(.system(size: 35 * scale, weight: .semibold))
                    .tracking(2.5 * scale).padding(.leading, 2.5 * scale)
                Text("Agent Ensemble").font(.system(size: 14 * scale, weight: .medium, design: .rounded))
                    .tracking(0.85 * scale).opacity(0.72)
            }
            .foregroundColor(dark ? .white : Color(red: 0.22, green: 0.17, blue: 0.34))
            .offset(y: 205 * scale)
        }
        .frame(width: 306 * scale, height: 306 * scale)
        .animation(reduceMotion ? nil : .easeOut(duration: 0.16), value: focus)
    }
}

// Split the 64-unit mark in the gaps between voices only during the opening beat.
private struct VoiceRipple: ViewModifier, Animatable {
    var animatableData: CGFloat
    let side: CGFloat
    let still: Bool

    func body(content: Content) -> some View {
        if still || animatableData <= 0 || animatableData >= 1 {
            content
        } else {
            let unit = side / 64
            let edges: [CGFloat] = [0, 11, 25, 39, 53, 64]
            ZStack {
                ForEach(0..<5) { i in
                    let phase = min(1, max(0, 2 * animatableData - CGFloat(i) / 4))
                    let lift = sin(.pi * phase)
                    let slice = CGRect(x: edges[i] * unit, y: 0,
                                       width: (edges[i + 1] - edges[i]) * unit, height: side)
                    content.clipShape(Path(slice)).offset(y: -5 * unit * lift * lift)
                }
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

// Each role has a single waveform, built once in point coordinates.
private struct Voice {
    let name, duty: String
    let color, nightColor: Color
    let x, y: CGFloat
    let image: NSImage?
    let trace: Path
    var label: String { name == duty ? duty : "\(name) · \(duty)" }
    static let extent: CGFloat = 217

    private struct Mark: Decodable {
        let name: String
        let ink: Int
        let image: Data
    }
    private static let marks: [String: Mark] = {
        guard let url = Bundle.main.url(forResource: "Roles", withExtension: "plist"),
              let data = try? Data(contentsOf: url) else { return [:] }
        return (try? PropertyListDecoder().decode([String: Mark].self, from: data)) ?? [:]
    }()

    init(_ duty: String, _ x: CGFloat, _ y: CGFloat,
         amplitude: CGFloat, period: CGFloat, phase: CGFloat) {
        let mark = Self.marks[duty]
        name = mark?.name ?? duty
        self.duty = duty
        image = mark.flatMap { NSImage(data: $0.image) }
        let ink = mark?.ink ?? 0x5d5089
        color = Color(.sRGB, red: Double(ink >> 16) / 255, green: Double((ink >> 8) & 255) / 255,
                      blue: Double(ink & 255) / 255)
        nightColor = Color(nsColor: NSColor(color).blended(withFraction: 0.42, of: .white) ?? .white)
        self.x = x
        self.y = y
        trace = Path { line in
            for t in stride(from: -Self.extent, through: Self.extent, by: 2) {
                let envelope = exp(-pow((abs(t) - 109) / 95, 2))
                let point = CGPoint(x: t, y: amplitude * envelope * sin(t / period + phase))
                if line.isEmpty { line.move(to: point) } else { line.addLine(to: point) }
            }
        }
    }

    static let all = [
        Voice("统筹", 0, -128, amplitude: 64, period: 31, phase: 0),
        Voice("分析", -116, -54, amplitude: 48, period: 33, phase: 1.9),
        Voice("开发", -78, 101, amplitude: 60, period: 35, phase: -1.2),
        Voice("测试", 78, 101, amplitude: 48, period: 37, phase: 0.95),
        Voice("评审", 116, -54, amplitude: 35, period: 39, phase: -2.2)
    ]
}

// Sound traces meet under the brand mark. No audio, timers or project access.
private struct Resonance: View {
    let center: CGPoint
    let scale: CGFloat
    let dark: Bool
    let focus: String?

    var body: some View {
        Canvas { context, size in
            let paper = Path(CGRect(origin: .zero, size: size))
            let indigo = Color(red: 0.54, green: 0.43, blue: 0.93)
            let blue = Color(red: 0.28, green: 0.7, blue: 0.91)
            let base = dark ? Color(red: 0.086, green: 0.083, blue: 0.135) : Color(red: 0.994, green: 0.994, blue: 1)
            context.fill(paper, with: .linearGradient(Gradient(colors: [Color(nsColor: ProjectHome.backgroundTop), base]),
                                                         startPoint: .zero, endPoint: CGPoint(x: 0, y: size.height)))
            func haze(_ color: Color, x: CGFloat, y: CGFloat, radius: CGFloat) {
                context.fill(paper, with: .radialGradient(Gradient(colors: [color, color.opacity(0)]),
                             center: CGPoint(x: x, y: y), startRadius: 0, endRadius: radius * scale))
            }
            haze(indigo.opacity(dark ? 0.19 : 0.13), x: center.x-24, y: center.y-12, radius: 330)
            haze(blue.opacity(dark ? 0.12 : 0.09), x: 0, y: center.y+100, radius: 290)
            haze(indigo.opacity(dark ? 0.1 : 0.09), x: size.width*0.8, y: size.height, radius: 490)
            context.translateBy(x: center.x, y: center.y)
            context.scaleBy(x: scale, y: scale)
            for voice in Voice.all {
                let active = focus == voice.name
                let color = dark ? voice.nightColor : voice.color
                let fade = Gradient(stops: [
                    .init(color: color.opacity(0), location: 0), .init(color: color, location: 0.2),
                    .init(color: color, location: 0.8), .init(color: color.opacity(0), location: 1)
                ])
                let stroke = GraphicsContext.Shading.linearGradient(fade, startPoint: CGPoint(x: -Voice.extent, y: 0),
                                                                    endPoint: CGPoint(x: Voice.extent, y: 0))
                context.opacity = active ? 1 : focus == nil ? 0.62 : 0.14
                context.stroke(voice.trace, with: stroke, lineWidth: active ? 2.1 : 1.35)
            }
        }
        .accessibilityHidden(true)
    }
}
