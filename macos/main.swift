// Native project and service controls. Only a validated loopback console enters WebKit.
import AppKit
import WebKit
import class SwiftUI.NSHostingView
import UniformTypeIdentifiers

let appName = "万籁有声 · Agent Ensemble"

struct ClientError: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

struct Console: Decodable {
    let instance: String
    private(set) var url: URL
    let project, root_key: String
    let running, started: Bool
    var origin: String { "http://127.0.0.1:\(url.port!)" }

    static func parse(_ data: Data, for folder: URL, expectedKey: String? = nil) throws -> Self {
        guard let result = try? JSONDecoder().decode(Self.self, from: data),
              result.running, !result.instance.isEmpty, !result.root_key.isEmpty,
              expectedKey == nil || expectedKey == result.root_key, result.project == folder.path,
              folder.resolvingSymlinksInPath().path == folder.path,
              let port = result.url.port, (1...65535).contains(port),
              let fragment = result.url.fragment,
              fragment.range(of: #"^token=[A-Za-z0-9_-]{16,256}$"#, options: .regularExpression) != nil,
              result.url.absoluteString == result.origin + "/#" + fragment else {
            throw ClientError("项目或本机服务地址未通过校验。请检查正在运行的服务。")
        }
        return result
    }

    // The source belongs to this view. Reopening in a browser uses the current choice exactly once.
    func selecting(_ agent: AgentChoice?) throws -> Self {
        let base = url.absoluteString.prefix { $0 != "&" }
        let source = agent.map { "&agent=" + $0.rawValue.lowercased() } ?? ""
        guard agent.map({ AgentChoice.sources.contains($0) }) ?? true,
              let link = URL(string: String(base) + source)
        else { throw ClientError("项目来源无效，请重新选择。") }
        var view = self
        view.url = link
        return view
    }

    func allows(_ target: URL?) -> Bool {
        guard let target else { return false }
        return target.absoluteString == origin + "/" || target == url
    }

    // The Agent in the fragment is a window preference. All other connection details
    // (including the private session token) must still match before keeping a page.
    func sameService(as other: Console) -> Bool {
        instance == other.instance && project == other.project && root_key == other.root_key &&
        url.absoluteString.prefix { $0 != "&" } == other.url.absoluteString.prefix { $0 != "&" }
    }
}

// Missing replies cannot establish that the instance changed. Keep drafts in the
// original page while waiting for the same service. Reject another identity immediately.
struct ConsoleHealth {
    private var latest: UUID?
    private var missed = false
    private(set) var interrupted = false
    private(set) var pageUnavailable = false
    var projectUnavailable = false
    var needsReconnect: Bool { interrupted || pageUnavailable }
    var canOpenBrowser: Bool { !needsReconnect && !projectUnavailable }
    var warning: String? {
        if projectUnavailable { return "请重选项目" }
        return needsReconnect ? "请刷新重连" : nil
    }

    // Explicitly choosing the same workspace should keep drafts just like a reconnect.
    // A different source, service or credential must still open a fresh page.
    func canKeepPage(_ current: Console?, for session: Console, source: AgentChoice?, requested: AgentChoice?) -> Bool {
        !pageUnavailable && source == requested && current?.sameService(as: session) == true
    }

    // Only an explicit "no session" response to a user action warrants an immediate retry.
    mutating func retryAfterRefresh(_ accepted: Bool?, userInitiated: Bool) -> Bool {
        pageUnavailable = accepted != true
        return userInitiated && accepted == false
    }

    mutating func begin() -> UUID {
        let id = UUID()
        latest = id
        return id
    }

    mutating func disconnected(_ id: UUID, expected: String, received: String?, transportError: Bool) -> Bool {
        guard id == latest else { return false }
        latest = nil
        interrupted = transportError && missed
        missed = transportError
        return received != expected && (received != nil || !transportError)
    }
}

// Only retain the project and instance, never a console URL or its access token.
struct AppServices: Sendable {
    private(set) var owned: [String:String] = [:]

    mutating func connected(_ session: Console) {
        // Reopening our own service reports started=false. A different instance is independent.
        if session.started || owned[session.project] != session.instance {
            owned[session.project] = session.started ? session.instance : nil
        }
    }

    mutating func stopped(_ path: String, instance: String) {
        if owned[path] == instance { owned.removeValue(forKey: path) }
    }

    func remainingAfterQuit(run: (URL, [String]) throws -> Data = Backend.invoke) -> Self {
        var remaining = self
        for (path, instance) in owned {
            let folder = URL(fileURLWithPath: path, isDirectory: true)
            do {
                try Backend.stop(folder, instance: instance, run: run)
            } catch {
                // Another process may have replaced this instance. Never stop the replacement.
                guard let data = try? run(folder, ["status"]),
                      let state = try? JSONDecoder().decode(Backend.ServiceState.self, from: data),
                      state.project == path, state.running, let current = state.instance,
                      !current.isEmpty, current != instance else { continue }
            }
            remaining.stopped(path, instance: instance)
        }
        return remaining
    }
}

enum AgentChoice: String, CaseIterable {
    case codex = "Codex", dsh = "DSH", external = "自定义程序"
    static let sources: [Self] = [.codex, .dsh]

    static func workspace(_ name: String?) -> Self? {
        sources.first { $0.rawValue == name }
    }

    // The first (default) button dismisses setup. Only named buttons opt in.
    static func selected(_ response: NSApplication.ModalResponse, from choices: [Self] = allCases) -> Self? {
        let index = response.rawValue - NSApplication.ModalResponse.alertFirstButtonReturn.rawValue - 1
        return choices.indices.contains(index) ? choices[index] : nil
    }
}

struct ProjectCatalog: Decodable {
    final class Entry: NSObject, Decodable, Sendable {
        let id: Int
        let title, state: String
        var stateName: String {
            ["hold":"待监督", "ready":"待执行", "active":"进行中", "stopping":"停写中",
             "paused":"已暂停", "terminated":"手动终止", "interrupted":"已中断", "needs_input":"待补充",
             "review":"待复核", "audit":"待核验", "accept":"待验收", "done":"已完成"][state] ?? state
        }
    }
    final class Root: NSObject, Decodable, Sendable {
        let path, key: String
        let available: Bool
        let error: String?
        let tasks: [Entry]?
        let counts: [String:Int]?
        var selectable: Bool { available && !key.isEmpty && error == nil }
        var total: Int { counts?.values.reduce(0, +) ?? 0 }
        var status: String {
            if !available { return "目录失效" }
            if error != nil { return "记录不可用" }
            return total > (tasks?.count ?? 0) ? "共 \(total) 项 · 最近 \(tasks?.count ?? 0) 项" : "\(total) 项任务"
        }
    }
    struct Item: Decodable, Sendable {
        let id, name, stamp: String
        let roots: [Root]
        let usage: [String:Int]?
        let suggested: [String]?

        var valid: Bool {
            !id.isEmpty && !name.isEmpty && !stamp.isEmpty && !roots.isEmpty &&
            (id + name + stamp).rangeOfCharacter(from: .controlCharacters) == nil &&
            roots.allSatisfy { root in
                root.path.hasPrefix("/") && (!root.available || !root.key.isEmpty) &&
                (root.path + root.key).rangeOfCharacter(from: .controlCharacters) == nil
            }
        }
        func matches(_ item: Item) -> Bool {
            id == item.id && stamp == item.stamp && roots.elementsEqual(item.roots) {
                $0.key == $1.key && $0.path == $1.path && $0.available == $1.available
            }
        }
        var single: Root? { roots.count == 1 && roots[0].selectable ? roots[0] : nil }
        var summary: String {
            let total = roots.reduce(0) { $0 + $1.total }
            let done = roots.reduce(0) { $0 + ($1.counts?["done"] ?? 0) }
            let terminated = roots.reduce(0) { $0 + ($1.counts?["terminated"] ?? 0) }
            var label = "\(roots.count) 个目录　未完成 \(total - done - terminated)　已完成 \(done)"
            if terminated > 0 { label += "　手动终止 \(terminated)" }
            let tokens = usage?["known_tokens"] ?? 0
            let partial = (usage?["unknown"] ?? 0) > 0
            if tokens > 0 { label += "　" + (partial ? "已知 " : "") + tokens.formatted() + " Token" }
            else if partial { label += "　用量未知" }
            return label
        }
    }
    let agent: String
    let projects: [Item]
    let skipped: Int

    func matching(_ query: String) -> [Item] {
        let key = query.trimmingCharacters(in: .whitespacesAndNewlines)
        return key.isEmpty ? projects : projects.filter { project in
            project.name.localizedCaseInsensitiveContains(key) || project.id.localizedCaseInsensitiveContains(key) ||
            project.roots.contains { $0.path.localizedCaseInsensitiveContains(key) }
        }
    }
}

struct ProjectLocation: Decodable, Sendable {
    let project, root_key: String
    let initialized: Bool?
    var url: URL { URL(fileURLWithPath: project, isDirectory: true) }

    static func validName(_ name: String) -> Bool {
        !name.isEmpty && name.utf8.count <= 255 && !name.hasPrefix(".") && !name.hasSuffix(".") &&
        name == name.trimmingCharacters(in: .whitespacesAndNewlines) &&
        name.rangeOfCharacter(from: .controlCharacters.union(CharacterSet(charactersIn: "/\\:"))) == nil
    }

    static func checked(_ data: Data, expected: URL, initialized: Bool? = nil) throws -> Self {
        guard let location = try? JSONDecoder().decode(Self.self, from: data),
              location.project == expected.path, location.initialized == initialized,
              location.root_key.range(of: "^[a-f0-9]{24}$", options: .regularExpression) != nil
        else { throw ClientError("返回的目录与所选位置不一致，请重新选择。") }
        return location
    }
}

enum SetupReport {
    case codex(Plugin)
    case dsh(Doctor, String)
    case external

    struct Doctor: Decodable {
        struct Checks: Decodable {
            struct Check: Decodable { let label, message: String; let ok: Bool }
            let checks: [Check]
        }
        let diagnostics: Checks
        let project, store: String
        var summary: String {
            diagnostics.checks.map { ($0.ok ? "✓  " : "·  ") + $0.label + "　" + $0.message }
                .joined(separator: "\n\n")
        }
    }
    struct Binding: Decodable {
        let home, stamp: String
        let project: String?
        let available: Bool
    }
    struct Plugin {
        let project: URL
        let doctor: Doctor
        let binding: Binding
        var store: String { URL(fileURLWithPath: doctor.store).deletingLastPathComponent().path }
        // Use the CLI's canonical path for comparing bindings (e.g. /tmp and /private/tmp).
        var replacing: Bool { binding.project.map { $0 != doctor.project } ?? false }
        var installArguments: [String] {
            ["install", "--project", doctor.project, "--expect-binding", binding.stamp] +
                (replacing ? ["--replace-project"] : [])
        }
    }
}

enum Backend {
    private static func run(_ executable: String, _ args: [String], store: String? = nil) throws -> Data {
        let task = Process(), pipe = Pipe()
        task.executableURL = URL(fileURLWithPath: executable)
        task.arguments = ["-I", "-B", "-X", "utf8"] + args
        var env = ProcessInfo.processInfo.environment
        let paths = (env["PATH"] ?? "").split(separator: ":").filter { $0.hasPrefix("/") }
        env["PATH"] = (paths.map(String.init) + ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]).joined(separator: ":")
        if let store { env["AGENT_ENSEMBLE_HOME"] = store }
        task.environment = env
        task.currentDirectoryURL = Bundle.main.resourceURL
        task.standardInput = FileHandle.nullDevice
        task.standardOutput = pipe
        task.standardError = pipe
        try task.run()
        let timeout = DispatchWorkItem { if task.isRunning { task.terminate() } }
        // The installer handles its own timeouts so it can roll the market back on failure.
        if store == nil { DispatchQueue.global().asyncAfter(deadline: .now() + 30, execute: timeout) }
        defer { timeout.cancel() }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        task.waitUntilExit()
        guard task.terminationStatus == 0 else {
            if store != nil {
                throw ClientError("安装未完成。请核对项目绑定、同名 MCP 配置及 Codex CLI 的插件支持，然后重新打开设置向导。")
            }
            // No arbitrary subprocess output in dialogs or logs (it can contain a private URL).
            let text = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
            if text.hasPrefix(appName), !text.contains("token="), text.count < 240 {
                throw ClientError(text)
            }
            throw ClientError("本机服务未响应。请检查项目目录、Python 版本和服务状态。")
        }
        return data
    }

    private static let python: String? = {
        let files = FileManager.default
        var paths = ["/opt/homebrew/bin/python3", "/Library/Frameworks/Python.framework/Versions/Current/bin/python3",
                     "/usr/local/bin/python3"]
        // Avoid triggering the developer tools install dialog on a clean Mac.
        if files.isExecutableFile(atPath: "/Library/Developer/CommandLineTools/usr/bin/python3")
            || files.fileExists(atPath: "/Applications/Xcode.app") { paths.append("/usr/bin/python3") }
        return paths.first { path in
            files.isExecutableFile(atPath: path) &&
            (try? run(path, ["-c", "import sqlite3,sys;sys.exit(sys.version_info < (3,9))"])) != nil
        }
    }()

    static func invoke(_ folder: URL, _ args: [String]) throws -> Data {
        guard let python else {
            throw ClientError("需要 Python 3.9 或更高版本。请安装 Python 后重新打开应用。")
        }
        guard let package = Bundle.main.url(forResource: "agent-ensemble", withExtension: "pyz") else {
            throw ClientError("缺少内置服务组件。请重新解压应用。")
        }
        return try run(python, [package.path, "--project", folder.path] + args)
    }

    static func creationParent(_ folder: URL, run: (URL, [String]) throws -> Data = invoke) throws -> ProjectLocation {
        try ProjectLocation.checked(run(folder, ["new", "--check-parent"]), expected: folder)
    }

    static func createProject(in parent: ProjectLocation, name: String, initialize: Bool,
                              run: (URL, [String]) throws -> Data = invoke) throws -> ProjectLocation {
        guard ProjectLocation.validName(name) else { throw ClientError("请填写单个有效的项目名称。") }
        let args = ["new", "--root-key", parent.root_key] + (initialize ? [] : ["--directory-only"]) + ["--", name]
        let target = parent.url.appendingPathComponent(name, isDirectory: true)
        return try ProjectLocation.checked(run(parent.url, args), expected: target, initialized: initialize)
    }

    static func projects(for choice: AgentChoice, run: (URL, [String]) throws -> Data = invoke) throws -> ProjectCatalog {
        guard AgentChoice.sources.contains(choice) else { throw ClientError("请先选择项目来源。") }
        let key = choice.rawValue.lowercased()
        let data = try run(FileManager.default.homeDirectoryForCurrentUser, ["projects", "--agent", key])
        let catalog = try JSONDecoder().decode(ProjectCatalog.self, from: data)
        guard catalog.agent == key, catalog.projects.count <= 200, catalog.skipped >= 0,
              Set(catalog.projects.map(\.id)).count == catalog.projects.count,
              catalog.projects.allSatisfy(\.valid)
        else { throw ClientError("项目列表未通过校验。") }
        return catalog
    }

    static func overview(_ item: ProjectCatalog.Item, from source: String, goal: String = "",
                         run: (URL, [String]) throws -> Data = invoke) throws -> ProjectCatalog.Item {
        var args = ["projects", "--agent", source, "--inspect", item.id, "--stamp", item.stamp]
        if !goal.isEmpty { args.append("--goal=" + goal) }
        let data = try run(FileManager.default.homeDirectoryForCurrentUser, args)
        let result = try JSONDecoder().decode(ProjectCatalog.Item.self, from: data)
        guard result.valid, result.matches(item) else { throw ClientError("项目目录已变化，请刷新后重新选择。") }
        return result
    }

    static func start(_ folder: URL, key: String?, agent: AgentChoice? = nil,
                      run: (URL, [String]) throws -> Data = invoke) throws -> Console {
        let args = ["start"] + (key.map { ["--root-key", $0] } ?? [])
        let data = try run(folder, args)
        do {
            return try Console.parse(data, for: folder, expectedKey: key).selecting(agent)
        } catch {
            // The directory may have moved after start. Only undo a verified launch of our own.
            if let receipt = try? JSONDecoder().decode(ServiceState.self, from: data),
               receipt.started == true, receipt.running, receipt.project == folder.path,
               let id = receipt.instance, id.range(of: "^[a-f0-9]{24}$", options: .regularExpression) != nil {
                try stop(folder, instance: id, run: run)
            }
            throw error
        }
    }

    struct ServiceState: Decodable {
        let project: String
        let running: Bool
        let started: Bool?
        let instance: String?
    }

    static func stop(_ folder: URL, instance: String, run: (URL, [String]) throws -> Data = invoke) throws {
        let data = try run(folder, ["stop", "--instance", instance])
        let state = try JSONDecoder().decode(ServiceState.self, from: data)
        guard !state.running, state.project == folder.path else {
            throw ClientError("未能确认服务已停止，请重试。")
        }
    }

    private static func installer(_ arguments: [String], store: String? = nil) throws -> Data {
        guard let python, let script = Bundle.main.url(forResource: "install", withExtension: "py", subdirectory: "Codex")
        else { throw ClientError("未找到 Python 或内置插件安装器，请检查应用是否完整。") }
        return try run(python, [script.path] + arguments, store: store)
    }

    static func inspect(_ project: URL, choice: AgentChoice, key: String? = nil) throws -> SetupReport {
        func doctor(_ client: String) throws -> SetupReport.Doctor {
            let data = try invoke(project, ["doctor", "--agent", client] + (key.map { ["--root-key", $0] } ?? []))
            let result = try JSONDecoder().decode(SetupReport.Doctor.self, from: data)
            guard URL(fileURLWithPath: result.project).resolvingSymlinksInPath().path == project.path else {
                throw ClientError("项目目录已变化，请重新选择。")
            }
            return result
        }
        switch choice {
        case .codex:
            let checks = try doctor("codex")
            let binding = try JSONDecoder().decode(SetupReport.Binding.self, from: installer(["inspect"]))
            return .codex(.init(project: project, doctor: checks, binding: binding))
        case .dsh:
            let checks = try doctor("dsh")
            let data = try invoke(project, ["config", "dsh"])
            guard let config = String(data: data, encoding: .utf8),
                  (try? JSONSerialization.jsonObject(with: data)) is [[String: Any]] else {
                throw ClientError("生成 DSH 配置失败。")
            }
            return .dsh(checks, config)
        case .external:
            return .external
        }
    }

    static func install(_ report: SetupReport.Plugin, key: String) throws {
        _ = try invoke(report.project, ["doctor", "--agent", "codex", "--root-key", key])
        _ = try installer(report.installArguments, store: report.store)
    }
}

func recentPaths(_ items: [String], adding path: String) -> [String] {
    Array(([path] + items.filter { $0 != path }).prefix(6))
}

@MainActor
private final class NewProjectForm: NSObject, NSTextFieldDelegate {
    private let name = NSTextField()
    private let initialize = NSButton(checkboxWithTitle: "初始化 Git 仓库", target: nil, action: nil)
    private let hint = NSTextField(labelWithString: "")
    private let create = NSAlert()

    func show(in window: NSWindow, parent: ProjectLocation, agent: AgentChoice?,
              draft: String, git: Bool, error: String?, submit: @escaping (String, Bool) -> Void) {
        create.messageText = "新建项目"
        create.informativeText = error ?? (agent.map { "新任务默认使用 \($0.rawValue)，开始前可切换。" } ?? "创建后可在任务输入框选择 Agent。")
        let content = NSView(frame: NSRect(x: 0, y: 0, width: 370, height: 125))
        let location = NSTextField(labelWithString: "保存位置　" + parent.project)
        location.frame = NSRect(x: 0, y: 105, width: 370, height: 19)
        location.lineBreakMode = .byTruncatingMiddle
        location.toolTip = parent.project
        location.textColor = .secondaryLabelColor
        name.frame = NSRect(x: 0, y: 65, width: 370, height: 30)
        name.controlSize = .large
        name.placeholderString = "项目名称"
        name.setAccessibilityLabel("项目名称")
        name.stringValue = draft
        name.delegate = self
        initialize.frame = NSRect(x: 0, y: 30, width: 370, height: 22)
        initialize.state = git ? .on : .off
        initialize.target = self
        initialize.action = #selector(update)
        hint.frame = NSRect(x: 0, y: 3, width: 370, height: 20)
        hint.font = .systemFont(ofSize: 12)
        for view in [location, name, initialize, hint] { content.addSubview(view) }
        create.accessoryView = content
        create.addButton(withTitle: "创建并打开")
        create.addButton(withTitle: "取消")
        create.window.initialFirstResponder = name
        update()
        create.beginSheetModal(for: window) { [self] response in
            if response == .alertFirstButtonReturn && ProjectLocation.validName(name.stringValue) {
                submit(name.stringValue, initialize.state == .on)
            }
        }
    }

    func controlTextDidChange(_ notification: Notification) { update() }

    @objc private func update() {
        let valid = ProjectLocation.validName(name.stringValue)
        create.buttons.first?.isEnabled = valid
        if !valid && !name.stringValue.isEmpty {
            hint.textColor = .systemRed
            hint.stringValue = "请填写单个目录名，避免路径、首尾空格或点号。"
        } else {
            hint.textColor = .secondaryLabelColor
            hint.stringValue = initialize.state == .on
                ? "创建本地空提交，支持隔离执行。不会连接远程仓库。"
                : "只建空目录，支持只读分析。生成补丁需先准备 Git 提交。"
        }
    }
}

@MainActor
private final class ProjectPicker: NSObject, NSTableViewDataSource, NSTableViewDelegate,
                                   NSOutlineViewDataSource, NSOutlineViewDelegate, NSSearchFieldDelegate {
    private var catalog: ProjectCatalog
    private var rows: [ProjectCatalog.Item]
    private var overview: ProjectCatalog.Item?
    private var suggestions = Set<String>()
    private var revision = 0
    private var openWhenReady = false
    private let search = NSSearchField(frame: NSRect(x: 0, y: 308, width: 216, height: 24))
    private let goal = NSTextField(frame: NSRect(x: 230, y: 308, width: 278, height: 24))
    private let suggest = NSButton(title: "建议目录", target: nil, action: nil)
    private let list = NSTableView(), tree = NSOutlineView()
    private let heading = NSTextField(labelWithString: ""), summary = NSTextField(labelWithString: "")
    private weak var openButton: NSButton?

    init(_ catalog: ProjectCatalog) {
        self.catalog = catalog
        rows = catalog.projects
        super.init()
    }

    private func pane(_ table: NSTableView, in parent: NSView, x: CGFloat, width: CGFloat, title: String) {
        let scroll = NSScrollView(frame: NSRect(x: x, y: 0, width: width, height: 266))
        scroll.hasVerticalScroller = true
        scroll.borderType = .bezelBorder
        table.frame = scroll.contentView.bounds
        table.autoresizingMask = [.width]
        let column = NSTableColumn(identifier: .init(title))
        table.addTableColumn(column)
        table.headerView = nil
        table.setAccessibilityLabel(title)
        table.style = .fullWidth
        table.allowsEmptySelection = true
        table.allowsMultipleSelection = false
        table.columnAutoresizingStyle = .lastColumnOnlyAutoresizingStyle
        if table === tree {
            tree.outlineTableColumn = column
            tree.indentationPerLevel = 14
            tree.dataSource = self
            tree.delegate = self
        } else {
            list.rowHeight = 46
            list.delegate = self
            list.dataSource = self
            list.target = self
            list.doubleAction = #selector(openSingle)
        }
        scroll.documentView = table
        table.sizeLastColumnToFit()
        table.deselectAll(nil)
        parent.addSubview(scroll)
    }

    func show(in window: NSWindow, source: AgentChoice,
              open: @escaping (ProjectCatalog.Root, ProjectCatalog.Item) -> Void,
              manual: @escaping () -> Void, create: @escaping () -> Void) {
        let alert = NSAlert()
        alert.messageText = "\(source.rawValue) 项目"
        alert.informativeText = "只打开选中的目录。新任务默认使用 \(source.rawValue)，开始前可切换。"
        let content = NSView(frame: NSRect(x: 0, y: 0, width: 686, height: 338))
        search.placeholderString = "搜索项目名、编号或路径"
        search.delegate = self
        content.addSubview(search)
        goal.placeholderString = "按任务目标建议目录（可选）"
        goal.toolTip = "本机匹配目标中的目录名，不调用模型，不改变执行范围。"
        goal.delegate = self
        goal.target = self
        goal.action = #selector(recommend)
        goal.cell?.sendsActionOnEndEditing = false
        suggest.frame = NSRect(x: 512, y: 304, width: 84, height: 32)
        suggest.target = self
        suggest.action = #selector(recommend)
        content.addSubview(goal)
        content.addSubview(suggest)
        let refresh = NSButton(title: "刷新", target: self, action: #selector(refresh(_:)))
        refresh.frame = NSRect(x: 598, y: 304, width: 90, height: 32)
        content.addSubview(refresh)
        heading.frame = NSRect(x: 0, y: 276, width: 214, height: 18)
        summary.frame = NSRect(x: 232, y: 276, width: 454, height: 18)
        for label in [heading, summary] {
            label.font = .systemFont(ofSize: 12, weight: .medium)
            label.textColor = .secondaryLabelColor
            label.lineBreakMode = .byTruncatingTail
            content.addSubview(label)
        }
        pane(list, in: content, x: 0, width: 216, title: "项目")
        pane(tree, in: content, x: 230, width: 456, title: "工作目录与任务")
        alert.accessoryView = content
        openButton = alert.addButton(withTitle: "打开目录")
        alert.addButton(withTitle: "取消")
        alert.addButton(withTitle: "手动选择目录…")
        alert.addButton(withTitle: "新建项目…")
        alert.window.initialFirstResponder = search
        filter()
        alert.beginSheetModal(for: window) { [self] response in
            revision += 1
            if response == .alertThirdButtonReturn { manual(); return }
            if response.rawValue == NSApplication.ModalResponse.alertThirdButtonReturn.rawValue + 1 { create(); return }
            guard response == .alertFirstButtonReturn, let root = selection, let overview else { return }
            open(root, overview)
        }
    }

    private var selection: ProjectCatalog.Root? {
        guard let overview, rows.indices.contains(list.selectedRow),
              overview.matches(rows[list.selectedRow]), tree.selectedRow >= 0,
              let root = tree.item(atRow: tree.selectedRow) as? ProjectCatalog.Root,
              root.selectable, overview.roots.contains(where: { $0 === root }) else { return nil }
        return root
    }
    private func reset(_ hint: String) {
        revision += 1
        openWhenReady = false
        openButton?.isEnabled = false
        overview = nil
        suggestions.removeAll()
        goal.stringValue = ""
        goal.isEnabled = false
        suggest.isEnabled = false
        tree.deselectAll(nil)
        tree.reloadData()
        summary.stringValue = hint
        summary.toolTip = nil
    }
    private func filter() {
        list.deselectAll(nil)
        rows = catalog.matching(search.stringValue)
        list.reloadData()
        heading.stringValue = "\(rows.count) 个项目" + (catalog.skipped > 0 ? "　跳过 \(catalog.skipped) 项" : "")
        reset(rows.isEmpty ? "无匹配结果，可新建项目或手动选择目录" : "选择左侧项目查看目录和任务")
    }
    func controlTextDidChange(_ notification: Notification) {
        if notification.object as? NSTextField === search { filter(); return }
        guard let overview else { return }
        suggest.isEnabled = !goal.stringValue.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        if !suggestions.isEmpty {
            suggestions.removeAll()
            for root in overview.roots { tree.reloadItem(root) }
        }
        summary.stringValue = overview.summary
    }
    @objc private func recommend() {
        let query = goal.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        guard suggest.isEnabled, let overview, !query.isEmpty else { return }
        let selectedKey = selection?.key
        reset("正在匹配工作目录…")
        goal.stringValue = query
        load(overview, query: query, keeping: selectedKey)
    }
    @objc private func refresh(_ sender: NSButton) {
        let choice: AgentChoice = catalog.agent == "codex" ? .codex : .dsh
        sender.isEnabled = false
        search.isEnabled = false
        list.isEnabled = false
        list.deselectAll(nil)
        reset("正在刷新项目…")
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let result = Result { try Backend.projects(for: choice) }
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                sender.isEnabled = true
                self.search.isEnabled = true
                self.list.isEnabled = true
                switch result {
                case .success(let catalog): self.catalog = catalog; self.filter()
                case .failure: self.reset("刷新失败，请重新打开项目列表。")
                }
            }
        }
    }
    @objc private func openSingle() {
        guard rows.indices.contains(list.clickedRow), list.clickedRow == list.selectedRow,
              rows[list.clickedRow].single != nil else { return }
        if overview == nil { openWhenReady = true }
        else if selection != nil { openButton?.performClick(nil) }
    }

    func tableViewSelectionDidChange(_ notification: Notification) {
        guard notification.object as? NSTableView === list else { return }
        reset("选择左侧项目查看目录和任务")
        guard rows.indices.contains(list.selectedRow) else { return }
        summary.stringValue = "正在读取任务概览…"
        load(rows[list.selectedRow])
    }
    private func load(_ item: ProjectCatalog.Item, query: String = "", keeping key: String? = nil) {
        let revision = self.revision, agent = catalog.agent
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.12) { [weak self] in
            guard self?.revision == revision else { return }
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                let result = Result { try Backend.overview(item, from: agent, goal: query) }
                DispatchQueue.main.async { [weak self] in
                    guard let self, self.revision == revision else { return }
                    switch result {
                    case .failure: self.reset("项目已变更或暂时不可用，请刷新后重试。")
                    case .success(let item):
                        self.overview = item
                        self.goal.isEnabled = true
                        self.suggest.isEnabled = !query.isEmpty
                        self.suggestions = Set(item.suggested ?? [])
                        let noMatch = !query.isEmpty && self.suggestions.isEmpty
                        self.summary.stringValue = noMatch ? "没有匹配的目录，请手动选择" : item.summary
                        self.summary.toolTip = item.summary
                        self.tree.reloadData()
                        if item.single != nil || item.roots.reduce(0, { $0 + $1.total + 1 }) <= 7 {
                            self.tree.expandItem(nil, expandChildren: true)
                        }
                        if let root = item.single ?? item.roots.first(where: { $0.key == key && $0.selectable }) {
                            let row = self.tree.row(forItem: root)
                            guard row >= 0 else { return }
                            self.tree.selectRowIndexes(IndexSet(integer: row), byExtendingSelection: false)
                            self.openButton?.isEnabled = self.selection != nil
                            if self.openWhenReady { self.openButton?.performClick(nil) }
                        }
                    }
                }
            }
        }
    }
    func outlineViewSelectionDidChange(_ notification: Notification) {
        openButton?.isEnabled = selection != nil
    }

    private func cell(_ title: String, _ subtitle: String?, dim: Bool = false, accent: Bool = false) -> NSView {
        let result = NSTableCellView()
        let name = NSTextField(labelWithString: title)
        name.font = .systemFont(ofSize: 13, weight: subtitle == nil ? .regular : .medium)
        name.textColor = dim ? .disabledControlTextColor : (accent ? .controlAccentColor : .labelColor)
        let fields = [name] + (subtitle.map { [NSTextField(labelWithString: $0)] } ?? [])
        if fields.count > 1 {
            fields[1].font = .systemFont(ofSize: 11)
            fields[1].textColor = .secondaryLabelColor
        }
        for field in fields {
            field.lineBreakMode = .byTruncatingMiddle
            field.translatesAutoresizingMaskIntoConstraints = false
            field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
            result.addSubview(field)
            NSLayoutConstraint.activate([
                field.leadingAnchor.constraint(equalTo: result.leadingAnchor, constant: 6),
                field.trailingAnchor.constraint(equalTo: result.trailingAnchor, constant: -6),
                field.centerYAnchor.constraint(equalTo: result.centerYAnchor,
                    constant: subtitle == nil ? 0 : (field === name ? -8 : 9))
            ])
        }
        result.toolTip = fields.map(\.stringValue).joined(separator: "\n")
        return result
    }
    func numberOfRows(in tableView: NSTableView) -> Int { rows.count }
    func tableView(_ tableView: NSTableView, viewFor column: NSTableColumn?, row: Int) -> NSView? {
        let item = rows[row]
        let sub = item.roots.count == 1 ? item.roots[0].path : "\(item.roots.count) 个目录"
        let result = cell(item.name, "\(item.id.prefix(8))  ·  \(sub)")
        result.toolTip = item.id + "\n" + item.roots.map(\.path).joined(separator: "\n")
        return result
    }
    func outlineView(_ view: NSOutlineView, numberOfChildrenOfItem item: Any?) -> Int {
        if let item { return (item as? ProjectCatalog.Root)?.tasks?.count ?? 0 }
        return overview?.roots.count ?? 0
    }
    func outlineView(_ view: NSOutlineView, child index: Int, ofItem item: Any?) -> Any {
        if let root = item as? ProjectCatalog.Root, let tasks = root.tasks, tasks.indices.contains(index) { return tasks[index] }
        if let roots = overview?.roots, roots.indices.contains(index) { return roots[index] }
        return NSNull()
    }
    func outlineView(_ view: NSOutlineView, isItemExpandable item: Any) -> Bool {
        ((item as? ProjectCatalog.Root)?.tasks?.count ?? 0) > 0
    }
    func outlineView(_ view: NSOutlineView, shouldSelectItem item: Any) -> Bool {
        (item as? ProjectCatalog.Root)?.selectable == true
    }
    func outlineView(_ view: NSOutlineView, heightOfRowByItem item: Any) -> CGFloat {
        item is ProjectCatalog.Root ? 46 : 26
    }
    func outlineView(_ view: NSOutlineView, viewFor column: NSTableColumn?, item: Any) -> NSView? {
        if let root = item as? ProjectCatalog.Root {
            let suggested = root.selectable && suggestions.contains(root.key)
            let prefix = suggested ? "建议　" : ""
            return cell(prefix + URL(fileURLWithPath: root.path, isDirectory: true).lastPathComponent + "　" + root.status,
                        root.path, dim: !root.selectable, accent: suggested)
        }
        if let task = item as? ProjectCatalog.Entry {
            return cell("#\(task.id)　\(task.stateName)　\(task.title)", nil)
        }
        return nil
    }
}

@MainActor
final class App: NSObject, NSApplicationDelegate, NSToolbarDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate, WKScriptMessageHandler {
    private let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1200, height: 810),
                                  styleMask: [.titled, .closable, .miniaturizable, .resizable],
                                  backing: .buffered, defer: false)
    private let folder = NSButton(), refresh = NSButton(), browser = NSButton(), power = NSButton()
    private let state = NSTextField(labelWithString: "未连接")
    private let agentProjects = NSButton(), createButton = NSButton()
    private var home: NSHostingView<ProjectHome>?
    private var mode = AppearanceMode(saved: UserDefaults.standard.string(forKey: AppearanceMode.key))
    private lazy var homeMark: NSImage = Bundle.main.url(forResource: "Brand", withExtension: "svg")
        .flatMap { NSImage(contentsOf: $0) } ?? NSApp.applicationIconImage
    private var homeMessage = ""
    private var homeRecovery: HomeRecovery?
    private let setup = NSButton(), recent = NSButton()
    private let recentPopover = NSPopover()
    private var history = UserDefaults.standard.stringArray(forKey: "recentPaths") ?? []
    private var historyKeys = UserDefaults.standard.dictionary(forKey: "recentRootKeys") as? [String:String] ?? [:]
    private var historyAgents = UserDefaults.standard.dictionary(forKey: "recentAgents") as? [String:String] ?? [:]
    private var project: URL?
    private var projectKey: String?
    private var projectAgent: AgentChoice?
    // The task composer may override the workspace default for this window only.
    private var selectedAgent: AgentChoice?
    private var console: Console?
    private var web: WKWebView?
    private var timer: Timer?
    private var health = ConsoleHealth()
    private var needsReconnect: Bool { health.needsReconnect }
    private var busy = false
    private var services = AppServices()
    private var quitting = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.appearance = mode.appearance
        let preferences = UserDefaults.standard
        if let old = preferences.string(forKey: "projectPath") {
            history = recentPaths(history, adding: old)
            preferences.set(history, forKey: "recentPaths")
            preferences.removeObject(forKey: "projectPath")
        }
        menus()
        window.title = appName
        window.isReleasedWhenClosed = false
        window.minSize = NSSize(width: 780, height: 540)
        window.center()
        window.setFrameAutosaveName("AgentEnsembleMain")
        window.toolbarStyle = .unifiedCompact
        window.titleVisibility = .hidden
        configure(folder, "", "folder", #selector(selectProject), "打开项目")
        configure(createButton, "", "folder.badge.plus", #selector(newProject), "新建项目")
        configure(agentProjects, "打开 Agent 项目", "list.bullet.rectangle", #selector(chooseAgentProject))
        configure(recent, "", "clock.arrow.circlepath", #selector(showRecent), "最近项目")
        configure(setup, "设置", "slider.horizontal.3", #selector(wizard), "设置外观与 Agent 接入")
        configure(refresh, "", "arrow.clockwise", #selector(reload), "刷新控制台")
        configure(browser, "", "safari", #selector(openBrowser), "在默认浏览器中打开")
        configure(power, "", "play.circle", #selector(toggleService), "启动服务")
        state.font = .systemFont(ofSize: 12, weight: .medium)
        let toolbar = NSToolbar(identifier: "AgentEnsemble")
        toolbar.displayMode = .iconOnly
        toolbar.delegate = self
        window.toolbar = toolbar

        idle("")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showWindow()
        return false
    }

    @objc private func showWindow() {
        guard !quitting else { return }
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.makeKeyAndOrderFront(nil)
        checkConnection()
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if quitting { return .terminateLater }
        guard busy || !services.owned.isEmpty else { return .terminateNow }
        quitting = true
        // A start/restart already in flight must register its result before we take the snapshot.
        if !busy { stopForQuit() }
        return .terminateLater
    }

    private func stopForQuit() {
        busy = true
        controls("正在停止后台服务…")
        let pending = services
        DispatchQueue.global(qos: .userInitiated).async {
            let remaining = pending.remainingAfterQuit()
            DispatchQueue.main.async {
                self.services = remaining
                guard !remaining.owned.isEmpty else {
                    NSApp.reply(toApplicationShouldTerminate: true)
                    return
                }
                self.quitting = false
                self.busy = false
                NSApp.reply(toApplicationShouldTerminate: false)
                if self.console == nil {
                    self.idle("部分服务尚未停止。请重试退出，或重新连接检查状态。", "退出已暂停")
                } else {
                    self.controls("退出已暂停")
                }
                self.showWindow()
                let alert = NSAlert()
                alert.messageText = "尚有 \(remaining.owned.count) 个后台服务未确认停止"
                alert.informativeText = "已暂停退出。请重试，或返回应用检查服务状态。\n" +
                    remaining.owned.keys.sorted().prefix(4).joined(separator: "\n")
                alert.addButton(withTitle: "重试退出")
                alert.addButton(withTitle: "返回应用")
                alert.beginSheetModal(for: self.window) { response in
                    if response == .alertFirstButtonReturn { NSApp.terminate(nil) }
                }
            }
        }
    }

    private func menus() {
        let menu = NSMenu()
        let options = NSMenu(title: "万籁有声")
        options.addItem(withTitle: "退出万籁有声", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let projectMenu = NSMenu(title: "项目")
        projectMenu.addItem(withTitle: "显示主窗口", action: #selector(showWindow), keyEquivalent: "0").target = self
        projectMenu.addItem(withTitle: "新建项目…", action: #selector(newProject), keyEquivalent: "n").target = self
        let fromAgent = projectMenu.addItem(withTitle: "打开 Agent 项目…", action: #selector(chooseAgentProject), keyEquivalent: "o")
        fromAgent.keyEquivalentModifierMask = [.command, .shift]
        fromAgent.target = self
        projectMenu.addItem(withTitle: "打开项目…", action: #selector(selectProject), keyEquivalent: "o").target = self
        projectMenu.addItem(withTitle: "最近项目", action: #selector(showRecent), keyEquivalent: "").target = self
        updateRecent()
        projectMenu.addItem(withTitle: "设置向导…", action: #selector(wizard), keyEquivalent: ",").target = self
        projectMenu.addItem(withTitle: "刷新控制台", action: #selector(reload), keyEquivalent: "r").target = self
        projectMenu.addItem(withTitle: "重新启动服务…", action: #selector(restart), keyEquivalent: "").target = self
        projectMenu.addItem(withTitle: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        let edit = NSMenu(title: "编辑")
        for (name, action, key) in [("撤销", "undo:", "z"), ("剪切", "cut:", "x"), ("复制", "copy:", "c"),
                                    ("粘贴", "paste:", "v"), ("全选", "selectAll:", "a")] {
            edit.addItem(withTitle: name, action: NSSelectorFromString(action), keyEquivalent: key)
        }
        for section in [options, projectMenu, edit] {
            let item = NSMenuItem()
            item.submenu = section
            menu.addItem(item)
        }
        NSApp.mainMenu = menu
    }

    private func configure(_ button: NSButton, _ title: String, _ symbol: String, _ action: Selector, _ hint: String? = nil) {
        button.title = title
        button.image = NSImage(systemSymbolName: symbol, accessibilityDescription: hint ?? title)
        button.imagePosition = title.isEmpty ? .imageOnly : .imageLeading
        button.isBordered = false
        button.target = self
        button.action = action
        button.toolTip = hint ?? title
        button.setAccessibilityLabel(title.isEmpty ? hint : title)
        button.sizeToFit()
        button.setFrameSize(NSSize(width: max(28, button.frame.width), height: max(24, button.frame.height)))
    }

    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.init("create"), .init("agentProjects"), .init("project"), .init("recent"), .init("status"), .flexibleSpace, .init("setup"),
         .init("reload"), .init("browser"), .init("power")]
    }
    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        toolbarDefaultItemIdentifiers(toolbar)
    }
    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier id: NSToolbarItem.Identifier,
                 willBeInsertedIntoToolbar flag: Bool) -> NSToolbarItem? {
        let views: [String: NSView] = ["agentProjects":agentProjects, "project":folder, "recent":recent, "setup":setup, "status":state, "reload":refresh,
                                      "browser":browser, "power":power, "create":createButton]
        guard let view = views[id.rawValue] else { return nil }
        let item = NSToolbarItem(itemIdentifier: id)
        item.view = view
        item.label = view.toolTip ?? "服务状态"
        item.autovalidates = false
        return item
    }

    @objc private func newProject() { chooseParent(agent: nil) }

    private func chooseParent(agent: AgentChoice?) {
        guard !busy, window.attachedSheet == nil else { return }
        if !window.isVisible { showWindow() }
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.resolvesAliases = false
        panel.canCreateDirectories = false
        panel.prompt = "选择位置"
        panel.message = "选择保存位置，下一步在这里创建新的项目目录。已有目录不会被覆盖。"
        panel.beginSheetModal(for: window) { [weak self] answer in
            guard let self, !self.busy, answer == .OK, let folder = panel.url else { return }
            self.busy = true
            self.controls("正在核对保存位置…")
            DispatchQueue.global(qos: .userInitiated).async { [self] in
                let result = Result { try Backend.creationParent(folder) }
                DispatchQueue.main.async {
                    guard self.finishOperation() else { return }
                    switch result {
                    case .success(let parent): self.nameProject(in: parent, agent: agent)
                    case .failure(let error): self.notice("保存位置不可用", error.localizedDescription)
                    }
                }
            }
        }
    }

    private func nameProject(in parent: ProjectLocation, agent: AgentChoice?,
                             draft: String = "", git: Bool = true, error: String? = nil) {
        NewProjectForm().show(in: window, parent: parent, agent: agent, draft: draft, git: git, error: error) {
            [weak self] name, initialize in
            guard let self, !self.busy else { return }
            self.busy = true
            self.controls("正在创建项目…")
            DispatchQueue.global(qos: .userInitiated).async { [self] in
                let result = Result { try Backend.createProject(in: parent, name: name, initialize: initialize) }
                DispatchQueue.main.async {
                    guard self.finishOperation() else { return }
                    switch result {
                    case .success(let created):
                        self.connect(created.url, key: created.root_key, agent: agent, reason: .created)
                    case .failure(let error):
                        self.nameProject(in: parent, agent: agent, draft: name, git: initialize,
                                         error: error.localizedDescription)
                    }
                }
            }
        }
    }

    @objc private func selectProject() {
        chooseProject(showSetup: false)
    }
    private func chooseProject(showSetup: Bool, agent: AgentChoice? = nil, confirming recovery: HomeRecovery? = nil) {
        guard !busy, window.attachedSheet == nil else { return }
        if !window.isVisible { showWindow() }
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.resolvesAliases = false
        panel.prompt = recovery == nil ? "打开项目" : "确认并打开"
        panel.message = recovery?.selectionMessage ?? agent.map { "新任务默认使用 \($0.rawValue)，开始前可切换。" }
            ?? "关闭窗口后任务继续运行。退出应用会停止本次启动的所有项目服务。"
        panel.directoryURL = recovery == nil ? project : recovery?.selectionURL
        panel.beginSheetModal(for: window) { [weak self] answer in
            guard let self, !self.quitting, answer == .OK, let path = panel.url else { return }
            // An explicitly confirmed original path keeps its Agent. A different directory never inherits it.
            if recovery?.path == path.path, let key = self.historyKeys[path.path], !key.isEmpty {
                let expected = recovery?.kind == .choose(.access) ? key : nil
                self.connect(path, key: expected, agent: AgentChoice.workspace(self.historyAgents[key]))
            } else {
                self.connect(path, key: nil, agent: agent, showSetup: showSetup)
            }
        }
    }

    @objc private func chooseAgentProject() {
        guard !busy, window.attachedSheet == nil else { return }
        if !window.isVisible { showWindow() }
        let sources = AgentChoice.sources
        let alert = NSAlert()
        alert.messageText = "从哪里打开项目？"
        alert.informativeText = "仅查看本机项目列表。新任务默认使用所选客户端，打开项目不会调用模型或更改插件绑定。"
        alert.addButton(withTitle: "取消")
        for source in sources { alert.addButton(withTitle: source.rawValue + "…") }
        alert.beginSheetModal(for: window) { [weak self] response in
            guard let self, !self.busy, let choice = AgentChoice.selected(response, from: sources) else { return }
            self.openAgentProjects(choice)
        }
    }

    private func openAgentProjects(_ choice: AgentChoice) {
        guard !busy, !quitting, AgentChoice.sources.contains(choice) else { return }
        self.busy = true
        self.controls("正在读取项目…")
        DispatchQueue.global(qos: .userInitiated).async { [self] in
            let result = Result { try Backend.projects(for: choice) }
            DispatchQueue.main.async {
                guard self.finishOperation() else { return }
                switch result {
                case .success(let catalog) where !catalog.projects.isEmpty:
                    ProjectPicker(catalog).show(in: self.window, source: choice,
                        open: { [weak self] root, item in
                            self?.openExisting(root.path, key: root.key, source: (choice, item))
                        },
                        manual: { [weak self] in self?.chooseProject(showSetup: false, agent: choice) },
                        create: { [weak self] in self?.chooseParent(agent: choice) })
                case .success: self.offerDirectory("未找到可打开的 \(choice.rawValue) 项目", agent: choice)
                case .failure: self.offerDirectory("暂时无法读取 \(choice.rawValue) 的项目列表", agent: choice)
                }
            }
        }
    }

    private func offerDirectory(_ title: String, agent: AgentChoice? = nil) {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = "可以新建项目，或选择已有目录继续原来的任务。"
        alert.addButton(withTitle: "取消")
        alert.addButton(withTitle: "手动选择目录…")
        alert.addButton(withTitle: "新建项目…")
        alert.beginSheetModal(for: window) { [weak self] response in
            if response == .alertSecondButtonReturn { self?.chooseProject(showSetup: false, agent: agent) }
            if response == .alertThirdButtonReturn { self?.chooseParent(agent: agent) }
        }
    }

    private func updateRecent() {
        UserDefaults.standard.set(history, forKey: "recentPaths")
        historyKeys = historyKeys.filter { history.contains($0.key) }
        UserDefaults.standard.set(historyKeys, forKey: "recentRootKeys")
        historyAgents = historyAgents.filter { historyKeys.values.contains($0.key) && AgentChoice.workspace($0.value) != nil }
        UserDefaults.standard.set(historyAgents, forKey: "recentAgents")
        if recentPopover.isShown { renderRecent() }
        if home != nil { refreshHome() }
    }

    private func rememberProject(_ path: String, key: String, agent: AgentChoice?) {
        historyKeys[path] = key
        historyAgents[key] = agent?.rawValue
        history = recentPaths(history, adding: path)
        updateRecent()
    }

    private func renderRecent() {
        let size = NSSize(width: 340, height: 42 + 46 * CGFloat(history.count))
        let controller = recentPopover.contentViewController ?? NSViewController()
        let list = NSView(frame: NSRect(origin: .zero, size: size))
        let title = NSTextField(labelWithString: history.isEmpty ? "暂无最近项目" : "最近项目")
        title.font = .systemFont(ofSize: 12, weight: .medium)
        title.textColor = .secondaryLabelColor
        title.frame = NSRect(x: 16, y: size.height - 30, width: 290, height: 18)
        list.addSubview(title)
        for (index, path) in history.enumerated() {
            let url = URL(fileURLWithPath: path, isDirectory: true)
            let name = url.lastPathComponent
            let agent = historyKeys[path].flatMap { historyAgents[$0] }
            let y = size.height - 78 - CGFloat(index) * 46
            let open = NSButton(title: name, target: self, action: #selector(openRecent(_:)))
            open.identifier = NSUserInterfaceItemIdentifier(path)
            open.isBordered = false
            open.alignment = .left
            open.toolTip = path
            open.frame = NSRect(x: 14, y: y, width: 274, height: 42)
            let style = NSMutableParagraphStyle()
            style.lineBreakMode = .byTruncatingMiddle
            style.lineSpacing = 2
            let heading = name + (agent.map { "  ·  " + $0 } ?? "")
            let label = NSMutableAttributedString(string: heading, attributes: [
                .font: NSFont.systemFont(ofSize: 13, weight: .medium), .paragraphStyle: style,
                .foregroundColor: project?.path == path ? NSColor.controlAccentColor : NSColor.labelColor])
            label.append(NSAttributedString(string: "\n" + url.deletingLastPathComponent().path, attributes: [
                .font: NSFont.systemFont(ofSize: 11), .paragraphStyle: style, .foregroundColor: NSColor.secondaryLabelColor]))
            open.attributedTitle = label
            list.addSubview(open)

            let remove = NSButton()
            configure(remove, "", "xmark", #selector(removeRecent(_:)), "仅移除这条记录，保留文件和任务")
            remove.identifier = open.identifier
            remove.setAccessibilityLabel("从最近项目移除 \(name)")
            remove.contentTintColor = .secondaryLabelColor
            remove.frame = NSRect(x: 298, y: y+6, width: 30, height: 30)
            list.addSubview(remove)
        }
        controller.view = list
        recentPopover.contentViewController = controller
        recentPopover.contentSize = size
    }

    @objc private func removeRecent(_ sender: NSButton) {
        if let path = sender.identifier?.rawValue { removeRecentPath(path) }
    }

    private func removeRecentPath(_ path: String) {
        guard !busy, history.contains(path) else { return }
        history.removeAll { $0 == path }
        if homeRecovery?.path == path {
            homeRecovery = nil
            homeMessage = ""
        }
        updateRecent()
    }

    @objc private func showRecent() {
        guard !busy, window.attachedSheet == nil, let content = window.contentView else { return }
        if recentPopover.isShown { recentPopover.close(); return }
        if !window.isVisible || window.isMiniaturized { showWindow() }
        renderRecent()
        recentPopover.behavior = .transient
        if recent.window != nil && !recent.visibleRect.isEmpty {
            recentPopover.show(relativeTo: recent.bounds, of: recent, preferredEdge: .minY)
        } else {
            let anchor = NSRect(x: content.bounds.midX, y: content.bounds.maxY-1, width: 1, height: 1)
            recentPopover.show(relativeTo: anchor, of: content, preferredEdge: .minY)
        }
    }
    @objc private func openRecent(_ sender: NSButton) {
        if let path = sender.identifier?.rawValue { openRecentPath(path) }
    }

    private func openRecentPath(_ path: String) {
        guard !busy, history.contains(path) else { return }
        recentPopover.close()
        guard let key = historyKeys[path], !key.isEmpty else {
            chooseProject(showSetup: false, confirming: HomeRecovery(path: path, kind: .choose(.unverified)))
            return
        }
        openExisting(path, key: key)
    }
    private func openExisting(_ path: String, key: String, source: (AgentChoice, ProjectCatalog.Item)? = nil) {
        guard !busy, !key.isEmpty else { return }
        let url = URL(fileURLWithPath: path, isDirectory: true)
        let agent = source?.0 ?? AgentChoice.workspace(historyAgents[key])
        if project != url || console?.root_key != key || projectAgent != agent {
            connect(url, key: key, agent: agent, item: source?.1, reason: source == nil ? .recent : .selected)
        } else if health.projectUnavailable {
            chooseProject(showSetup: false, confirming: HomeRecovery(path: path, kind: .choose(.changed)))
        } else if needsReconnect {
            retryAction()
        } else if source != nil {
            rememberProject(path, key: key, agent: agent)
        }
    }

    private func notice(_ title: String, _ info: String) {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = info
        alert.beginSheetModal(for: window)
    }
    private func finishOperation() -> Bool {
        busy = false
        if quitting {
            stopForQuit()
            return false
        }
        if console != nil { showAgentStatus() }
        else { controls("未连接") }
        return true
    }
    // Seed the first paint and any subsequent navigation, without reloading an open task.
    private func installAppearance(_ controller: WKUserContentController) {
        let script = "globalThis.ensembleAppearance = '\(mode.rawValue)';"
        controller.removeAllUserScripts()
        controller.addUserScript(WKUserScript(source: script, injectionTime: .atDocumentStart, forMainFrameOnly: true))
    }

    private func setAppearance(_ choice: AppearanceMode) {
        guard mode != choice, !quitting else { return }
        mode = choice
        UserDefaults.standard.set(choice.rawValue, forKey: AppearanceMode.key)
        NSApp.appearance = choice.appearance
        if home != nil { refreshHome() }
        if let web {
            installAppearance(web.configuration.userContentController)
            web.evaluateJavaScript("globalThis.ensembleAppearance = '\(choice.rawValue)'; globalThis.applyEnsembleAppearance?.()")
        }
    }

    @objc private func changeAppearance(_ sender: NSSegmentedControl) {
        let modes = AppearanceMode.allCases
        guard modes.indices.contains(sender.selectedSegment) else { return }
        setAppearance(modes[sender.selectedSegment])
    }

    @objc private func wizard() {
        guard !busy else { return }
        if !window.isVisible { showWindow() }
        guard let project else { chooseProject(showSetup: true); return }
        let alert = NSAlert()
        alert.messageText = "选择要接入的 Agent"
        alert.informativeText = "\(project.path)\n\n选择客户端可查看接入方式，不会更改项目的默认 Agent。"
        let choices = AppearanceMode.allCases
        let picker = NSSegmentedControl(labels: choices.map(\.title), trackingMode: .selectOne,
                                        target: self, action: #selector(changeAppearance(_:)))
        picker.selectedSegment = choices.firstIndex(of: mode) ?? 0
        picker.setAccessibilityLabel("外观")
        picker.setToolTip("跟随系统外观", forSegment: 0)
        let row = NSStackView(views: [NSTextField(labelWithString: "外观"), picker])
        row.setFrameSize(row.fittingSize)
        alert.accessoryView = row
        alert.addButton(withTitle: "暂不接入")
        for choice in AgentChoice.allCases { alert.addButton(withTitle: choice.rawValue + "…") }
        alert.beginSheetModal(for: window) { [weak self] response in
            guard let self, !self.busy, self.project == project,
                  let choice = AgentChoice.selected(response) else { return }
            self.inspect(project, choice: choice)
        }
    }
    private func inspect(_ project: URL, choice: AgentChoice) {
        busy = true
        controls("正在检查…")
        let key = projectKey
        DispatchQueue.global(qos: .userInitiated).async {
            let result = Result { try Backend.inspect(project, choice: choice, key: key) }
            DispatchQueue.main.async {
                guard self.finishOperation(), self.project == project else { return }
                switch result {
                case .success(let report): self.showSetup(report, for: project)
                case .failure(let error): self.notice("暂时无法检查 \(choice.rawValue)", error.localizedDescription)
                }
            }
        }
    }
    private func showSetup(_ report: SetupReport, for project: URL) {
        let alert = NSAlert()
        alert.addButton(withTitle: "完成")
        switch report {
        case .codex(let plugin):
            alert.messageText = "Codex · " + project.lastPathComponent
            let hint = plugin.binding.available ? "可选装轻量插件，也可直接在任务中选择 Codex。" : "需要插件时，先安装支持插件的 Codex CLI。"
            alert.informativeText = plugin.doctor.summary + "\n\n" + hint + "\n\n默认优先使用 Codex 登录，其次使用已有 API Key。可在任务中手动切换或重新检测。API Key 可能单独计费。"
            if plugin.binding.available { alert.addButton(withTitle: "设置 Codex 插件…") }
        case .dsh(let checks, _):
            alert.messageText = "DSH · " + project.lastPathComponent
            alert.informativeText = checks.summary + "\n\n自主执行仅支持只读。要在 DSH 中管理任务，可复制本项目的 MCP 配置，核对后在 DSH 中启用。"
            alert.addButton(withTitle: "复制 MCP 配置")
        case .external:
            alert.messageText = "自定义程序 · 只读"
            alert.informativeText = "Codex 和 DSH 可在任务中直接开始执行。\n\n使用自定义程序时，展开「高级操作」，点「生成终端命令」，选择「自定义程序」并填写项目外可信程序的绝对路径。程序仅能读取隔离副本。"
        }
        alert.beginSheetModal(for: window) { [weak self] response in
            guard let self, !self.busy, self.project == project, response == .alertSecondButtonReturn else { return }
            switch report {
            case .codex(let plugin): self.confirmInstall(plugin)
            case .dsh(_, let config):
                let pasteboard = NSPasteboard.general
                pasteboard.clearContents()
                if !pasteboard.setString(config, forType: .string) {
                    self.notice("复制失败", "请在「项目与接入」中生成 DSH 配置。")
                }
            case .external: break
            }
        }
    }
    private func confirmInstall(_ report: SetupReport.Plugin) {
        guard !busy, project == report.project, let projectKey else { return }
        let alert = NSAlert()
        alert.messageText = report.replacing ? "更换绑定项目并安装轻量插件？" : "安装或更新 Codex 轻量插件？"
        let previous = report.binding.project.map { "上次绑定\n\($0)\n\n" } ?? ""
        alert.informativeText = previous + "本次绑定\n\(report.project.path)\n\n任务库目录\n\(report.store)\n\n" +
            "将在 \(report.binding.home) 注册或更新本地市场和插件，替换本插件原有版本。该配置下的其他会话也能查询和修改此项目的协作记录。一次仅绑定一个项目，切换控制台不改变绑定。"
        alert.addButton(withTitle: "取消")
        alert.addButton(withTitle: report.replacing ? "更换并安装" : "确认安装")
        alert.beginSheetModal(for: window) { [weak self] response in
            guard let self, response == .alertSecondButtonReturn, self.project == report.project,
                  self.projectKey == projectKey, !self.busy else { return }
            self.busy = true
            self.controls("正在安装…")
            DispatchQueue.global(qos: .userInitiated).async {
                let result = Result { try Backend.install(report, key: projectKey) }
                DispatchQueue.main.async {
                    guard self.finishOperation() else { return }
                    switch result {
                    case .success:
                        self.notice("轻量插件已安装", "在 Codex 新会话中选择「万籁有声 · Agent Ensemble」，请它列出绑定项目的任务。")
                    case .failure(let error): self.notice("安装未完成", error.localizedDescription)
                    }
                }
            }
        }
    }

    @objc private func openBrowser() {
        guard !busy, health.canOpenBrowser else { return }
        if let session = try? console?.selecting(selectedAgent) { NSWorkspace.shared.open(session.url) }
    }
    @objc private func retryAction() {
        if let project, let projectKey { connect(project, key: projectKey, agent: projectAgent, reason: .retry) } else { selectProject() }
    }
    @objc private func reload() {
        guard !busy, !quitting else { return }
        if needsReconnect { retryAction(); return }
        refreshPage(userInitiated: true)
    }

    private func refreshPage(userInitiated: Bool = false) {
        // A full navigation loses in-memory drafts and unconfirmed dispatch IDs.
        guard let web, !web.isLoading, console?.allows(web.url) == true else { return }
        web.evaluateJavaScript("typeof window.refreshEnsemble === 'function' ? window.refreshEnsemble() : null") {
            [weak self, weak web] result, error in
            guard let self, let web, self.web === web, !self.busy, !self.quitting else { return }
            let accepted = error == nil ? result as? Bool : nil
            if self.health.retryAfterRefresh(accepted, userInitiated: userInitiated) {
                self.retryAction()
            } else if self.health.pageUnavailable {
                self.showAgentStatus()
            }
        }
    }
    @objc private func toggleService() { changeService(restart: false) }
    @objc private func restart() { changeService(restart: true) }

    private func changeService(restart: Bool) {
        guard !busy, let project else { return }
        if !window.isVisible { showWindow() }
        guard let console else { retryAction(); return }
        let verb = restart ? "重新启动" : "停止"
        let alert = NSAlert()
        alert.messageText = "\(verb)「\(project.lastPathComponent)」的后台服务？"
        alert.informativeText = "该服务发起的任务将停止，其他已打开的实时控制台会断开。任务记录会保留。"
        alert.addButton(withTitle: "取消")
        alert.addButton(withTitle: verb + "服务")
        alert.beginSheetModal(for: window) { [weak self] result in
            if let self, result == .alertSecondButtonReturn, self.console?.instance == console.instance {
                self.connect(project, key: console.root_key, agent: self.projectAgent,
                             stopping: console.instance, restart: restart, reason: .retry)
            }
        }
    }

    private func showAgentStatus() {
        if let warning = health.warning {
            controls(warning, color: .systemOrange)
            return
        }
        controls(selectedAgent?.rawValue ?? "未选择 Agent")
    }

    private func controls(_ text: String, color: NSColor = .secondaryLabelColor) {
        state.stringValue = text
        state.textColor = color
        state.sizeToFit()
        agentProjects.isEnabled = !busy
        createButton.isEnabled = !busy
        folder.isEnabled = !busy
        setup.isEnabled = !busy
        recent.isEnabled = !busy
        browser.isEnabled = !busy && console != nil && health.canOpenBrowser
        refresh.isEnabled = !busy && console != nil
        refresh.toolTip = health.projectUnavailable ? "重新检查项目目录" : (needsReconnect ? "重新连接当前项目" : "刷新控制台")
        refresh.setAccessibilityLabel(refresh.toolTip)
        power.isEnabled = !busy && project != nil
        configure(power, "", console == nil ? "play.circle" : "stop.circle", #selector(toggleService),
                  console == nil ? "启动服务" : "停止服务")
        // Keep the overflow menu in sync with the actions in a narrow window.
        for item in window.toolbar?.items ?? [] where item.view === refresh || item.view === power {
            if let hint = item.view?.toolTip { item.label = hint }
        }
        refreshHome()
    }

    private func detachConsole() {
        timer?.invalidate()
        health = ConsoleHealth()
        web?.stopLoading()
        web?.configuration.userContentController.removeScriptMessageHandler(forName: "newProject")
        web?.configuration.userContentController.removeScriptMessageHandler(forName: "selectedAgent")
        web?.configuration.userContentController.removeScriptMessageHandler(forName: "appearance")
        web?.configuration.userContentController.removeScriptMessageHandler(forName: "projectUnavailable")
        web?.removeFromSuperview()
        web = nil
        console = nil
        state.toolTip = nil
    }

    private func idle(_ info: String, _ label: String = "未连接", recovery: HomeRecovery? = nil) {
        detachConsole()
        homeRecovery = recovery ?? project.map { HomeRecovery(path: $0.path, kind: .reconnect) }
        showLanding(info, label)
    }

    private func showLanding(_ info: String, _ label: String) {
        if !busy { homeMessage = info }
        controls(busy ? info : label)
    }

    private func refreshHome() {
        let showToolbar = console != nil
        let onHome = !showToolbar
        if window.titlebarAppearsTransparent != onHome {
            window.titlebarAppearsTransparent = onHome
            window.titlebarSeparatorStyle = showToolbar ? .automatic : .none
            window.backgroundColor = showToolbar ? .windowBackgroundColor : ProjectHome.backgroundTop
        }
        if window.toolbar?.isVisible != showToolbar { window.toolbar?.isVisible = showToolbar }
        if let web, !web.isHidden {
            home?.removeFromSuperview()
            home = nil
            return
        }
        guard let content = window.contentView else { return }
        let rows = history.prefix(6).map { RecentProject(path: $0, key: historyKeys[$0], sources: historyAgents) }
        let root = ProjectHome(icon: homeMark, projects: rows,
                               message: busy ? state.stringValue : homeMessage,
                               recovery: homeRecovery, busy: busy, mode: mode) { [weak self] in self?.homeAction($0) }
        if let home {
            home.rootView = root
        } else {
            let view = NSHostingView(rootView: root)
            view.sizingOptions = []
            view.frame = content.bounds
            view.autoresizingMask = [.width, .height]
            content.addSubview(view)
            home = view
        }
    }

    private func homeAction(_ action: ProjectHome.Action) {
        guard !quitting, home != nil, web == nil, window.attachedSheet == nil else { return }
        switch action {
        case .appearance(let choice): setAppearance(choice)
        case _ where busy: return
        case .open: selectProject()
        case .create: newProject()
        case .agent(let choice): openAgentProjects(choice)
        case .recent(let path): openRecentPath(path)
        case .remove(let path): removeRecentPath(path)
        case .retry:
            guard let recovery = homeRecovery else { return }
            switch recovery.kind {
            case .choose: chooseProject(showSetup: false, confirming: recovery)
            case .recent: openRecentPath(recovery.path)
            case .reconnect: retryAction()
            }
        case .dismiss:
            homeRecovery = nil
            homeMessage = ""
            refreshHome()
        case .drop(let folder):
            guard let folder else {
                notice("请拖入一个本机文件夹", "请使用项目所在的文件夹，或点「打开文件夹」选择目录。")
                return
            }
            connect(folder, key: nil)
        }
    }

    private func setProject(_ path: URL, key: String, agent: AgentChoice?) {
        project = path
        projectKey = key
        projectAgent = agent
        folder.toolTip = "打开项目\n当前目录　\(path.path)"
    }

    private enum OpenReason { case selected, recent, created, retry }

    // The directory exists. Keep its verified identity so a retry never repeats creation.
    private func recoverCreatedProject(_ path: URL, key: String, agent: AgentChoice?, error: Error) {
        rememberProject(path.path, key: key, agent: agent)
        let title = "「\(path.lastPathComponent)」已创建，暂时无法连接"
        guard let web else {
            setProject(path, key: key, agent: agent)
            selectedAgent = agent
            idle("\(title)。\n\(error.localizedDescription)", "连接失败")
            return
        }
        window.makeFirstResponder(web)
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = "\(error.localizedDescription)\n\n已保留当前项目。也可以稍后从「最近项目」打开新目录。"
        alert.addButton(withTitle: "重试打开")
        alert.addButton(withTitle: "稍后")
        alert.beginSheetModal(for: window) { [weak self] response in
            guard response == .alertFirstButtonReturn, let self, !self.quitting else { return }
            self.connect(path, key: key, agent: agent, reason: .created)
        }
    }

    private func connect(_ path: URL, key: String?, agent: AgentChoice? = nil, item: ProjectCatalog.Item? = nil,
                         stopping: String? = nil, restart: Bool = false, showSetup: Bool = false, reason: OpenReason = .selected) {
        guard !busy else { return }
        recentPopover.close()
        busy = true
        let reconnecting = reason == .retry && path.path == project?.path && key == projectKey
        let choice = reconnecting ? selectedAgent : agent
        // Keep the previous page and any unsent draft until the replacement is validated.
        // Explicitly stopping the service invalidates that page even if restart fails.
        if stopping != nil { detachConsole() }
        web?.isHidden = true
        showLanding(stopping == nil ? "正在打开「\(path.lastPathComponent)」…" : "正在停止本机服务…", "请稍候")
        DispatchQueue.global(qos: .userInitiated).async {
            let result = Result { () -> Console? in
                if let stopping {
                    try Backend.stop(path, instance: stopping)
                    if !restart { return nil }
                }
                if let item {
                    guard let agent else { throw ClientError("请重新选择项目来源。") }
                    let latest = try Backend.projects(for: agent)
                    guard latest.projects.contains(where: { $0.matches(item) }) else {
                        throw ClientError("项目目录列表已变化，请重新打开项目。")
                    }
                }
                return try Backend.start(path, key: key, agent: choice)
            }
            DispatchQueue.main.async {
                self.web?.isHidden = false
                if case .success(let session) = result {
                    if let stopping { self.services.stopped(path.path, instance: stopping) }
                    if let session { self.services.connected(session) }
                }
                guard self.finishOperation() else { return }
                switch result {
                case .success(let session?):
                    if reason != .retry { self.rememberProject(path.path, key: session.root_key, agent: agent) }
                    if self.health.canKeepPage(self.console, for: session, source: self.projectAgent, requested: agent) {
                        self.health = ConsoleHealth()
                        self.showAgentStatus()
                        self.refreshPage()
                        if showSetup { self.wizard() }
                        return
                    }
                    self.detachConsole()
                    self.setProject(path, key: session.root_key, agent: agent)
                    self.display(session, initialAgent: choice)
                    if showSetup { self.wizard() }
                case .success(nil):
                    self.idle("「\(path.lastPathComponent)」的服务已停止。", "已停止")
                case .failure(let error):
                    let recovery = reason == .recent ? HomeRecovery.recentFailure(path.path, detail: error.localizedDescription) : nil
                    if reason == .created, let key {
                        self.recoverCreatedProject(path, key: key, agent: agent, error: error)
                    } else if let recovery, let message = recovery.selectionMessage {
                        if self.web == nil { self.idle(message, "等待确认", recovery: recovery) }
                        self.chooseProject(showSetup: false, confirming: recovery)
                    } else if let web = self.web {
                        self.window.makeFirstResponder(web)
                        self.notice("未能打开「\(path.lastPathComponent)」，已保留当前项目", error.localizedDescription)
                    } else if let recovery {
                        self.idle("未能打开「\(path.lastPathComponent)」。\(error.localizedDescription)", "连接失败", recovery: recovery)
                    } else if self.project != nil && !reconnecting {
                        // Keep the previous project's reconnect action attached to its own message.
                        self.notice("未能打开「\(path.lastPathComponent)」", error.localizedDescription)
                    } else {
                        self.idle("未能打开「\(path.lastPathComponent)」。\(error.localizedDescription)", "连接失败")
                    }
                }
            }
        }
    }

    private func display(_ session: Console, initialAgent: AgentChoice?) {
        homeMessage = ""
        homeRecovery = nil
        console = session
        selectedAgent = initialAgent
        state.toolTip = services.owned[session.project] == session.instance
            ? "关闭窗口后继续运行，退出应用时停止。"
            : "已连接独立启动的服务，退出应用后该服务仍会运行。"
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        installAppearance(config.userContentController)
        config.userContentController.add(self, name: "appearance")
        config.userContentController.add(self, name: "newProject")
        config.userContentController.add(self, name: "selectedAgent")
        config.userContentController.add(self, name: "projectUnavailable")
        let page = WKWebView(frame: window.contentView!.bounds, configuration: config)
        page.underPageBackgroundColor = .windowBackgroundColor
        page.autoresizingMask = [.width, .height]
        page.navigationDelegate = self
        page.uiDelegate = self
        web = page
        window.contentView!.addSubview(page)
        window.makeFirstResponder(page)
        page.load(URLRequest(url: session.url))
        showAgentStatus()
        timer = Timer.scheduledTimer(withTimeInterval: 12, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.checkConnection() }
        }
    }

    private func checkConnection() {
        guard let console, window.isVisible, !busy, !quitting else { return }
        let probe = health.begin()
        let request = URLRequest(url: URL(string: console.origin + "/health")!,
                                 cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 5)
        URLSession.shared.dataTask(with: request) { data, _, error in
            let json = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
            let instance = json?["instance"] as? String
            DispatchQueue.main.async {
                guard !self.busy, !self.quitting else { return }
                let interrupted = self.health.interrupted
                if self.health.disconnected(probe, expected: console.instance, received: instance, transportError: error != nil) {
                    self.idle("服务已停止或连接已更换。请重新连接。", "已断开")
                } else if self.health.interrupted != interrupted {
                    self.showAgentStatus()
                    if !self.needsReconnect { self.refreshPage() }
                }
            }
        }.resume()
    }

    // Only the current main frame can request a picker or change appearance and Agent labels.
    // No filesystem paths or creation settings cross this bridge.
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let web, message.webView === web, message.frameInfo.isMainFrame, !quitting,
              console?.allows(web.url) == true, let value = message.body as? String else { return }
        switch message.name {
        case "appearance":
            if let choice = AppearanceMode(rawValue: value) { setAppearance(choice) }
        case "newProject" where value == "choose" && window.isVisible: newProject()
        case "projectUnavailable" where value == "moved" || value == "available":
            health.projectUnavailable = value == "moved"
            if !busy { showAgentStatus() }
        case "selectedAgent":
            let agent = AgentChoice.sources.first { $0.rawValue.lowercased() == value }
            guard value.isEmpty || agent != nil else { return }
            selectedAgent = agent
            if !busy { showAgentStatus() }
        default: return
        }
    }

    func webView(_ page: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor @Sendable (WKNavigationActionPolicy) -> Void) {
        guard page === web, let console else { decisionHandler(.cancel); return }
        if action.shouldPerformDownload,
           action.request.url?.absoluteString.hasPrefix("blob:" + console.origin + "/") == true {
            decisionHandler(.download)
        } else {
            decisionHandler(console.allows(action.request.url) ? .allow : .cancel)
        }
    }
    func webView(_ page: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }
    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping @MainActor @Sendable (URL?) -> Void) {
        let save = NSSavePanel()
        save.allowedContentTypes = [.json]
        save.nameFieldStringValue = "万籁有声-会话索引.json"
        save.beginSheetModal(for: window) { result in
            guard result == .OK, let file = save.url else { completionHandler(nil); return }
            // WebKit requires a new file. Never remove an existing export.
            if FileManager.default.fileExists(atPath: file.path) {
                completionHandler(nil)
                let warning = NSAlert()
                warning.messageText = "文件已存在，请重新导出并选择新名称。"
                warning.beginSheetModal(for: self.window)
            } else { completionHandler(file) }
        }
    }
    func webView(_ page: WKWebView, runJavaScriptConfirmPanelWithMessage text: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor @Sendable (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = text
        alert.addButton(withTitle: "确认")
        alert.addButton(withTitle: "取消")
        alert.beginSheetModal(for: window) { completionHandler($0 == .alertFirstButtonReturn) }
    }
    func webView(_ page: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                 withError error: Error) {
        if page === web && (error as NSError).code != NSURLErrorCancelled {
            idle("无法载入控制台，请检查服务并重试。", "载入失败")
        }
    }
    func webViewWebContentProcessDidTerminate(_ page: WKWebView) {
        if page === web { idle("控制台意外关闭，请重新连接。", "已断开") }
    }
}

if CommandLine.arguments.contains("--self-test") {
    let project = FileManager.default.temporaryDirectory.resolvingSymlinksInPath()
    do {
        precondition(AgentChoice.selected(.alertFirstButtonReturn) == nil)
        precondition(AgentChoice.selected(.cancel) == nil)
        precondition(AgentChoice.selected(.alertSecondButtonReturn) == .codex)
        precondition(AgentChoice.selected(.alertThirdButtonReturn) == .dsh)
        let fourth = NSApplication.ModalResponse(rawValue: NSApplication.ModalResponse.alertThirdButtonReturn.rawValue + 1)
        precondition(AgentChoice.selected(fourth) == .external)
        let sources = AgentChoice.sources
        precondition(AgentChoice.selected(fourth, from: sources) == nil)
        let parentID = String(repeating: "a", count: 24)
        let childID = String(repeating: "b", count: 24)
        let parent = try Backend.creationParent(project) { folder, args in
            precondition(folder == project && args == ["new", "--check-parent"])
            return try JSONSerialization.data(withJSONObject: ["project": project.path, "root_key": parentID])
        }
        for invalid in ["", ".git", "..", "../next", "a/b", "a\\b", "/tmp", "bad:", " x", "x.", "x\n", String(repeating: "字", count: 86)] {
            precondition((try? Backend.createProject(in: parent, name: invalid, initialize: true) {
                _, _ in fatalError("invalid directory name")
            }) == nil)
        }
        for git in [true, false] {
            let name = "示例 项目"
            let path = project.appendingPathComponent(name, isDirectory: true)
            let created = try Backend.createProject(in: parent, name: name, initialize: git) { folder, args in
                precondition(folder.path == project.path)
                precondition(args == ["new", "--root-key", parentID] + (git ? [] : ["--directory-only"]) + ["--", name])
                return try JSONSerialization.data(withJSONObject: ["project": path.path, "root_key": childID, "initialized": git])
            }
            precondition(created.url.path == path.path && created.root_key == childID)
            for (returned, key, initialized) in [(project.path, childID, git), (path.path, "wrong", git), (path.path, childID, !git)] {
                precondition((try? Backend.createProject(in: parent, name: name, initialize: git) { _, _ in
                    try JSONSerialization.data(withJSONObject: ["project": returned, "root_key": key, "initialized": initialized])
                }) == nil)
            }
        }
        precondition(AgentChoice.selected(.alertFirstButtonReturn, from: sources) == nil)
        // A stub command never reads the host's project history.
        let group = #"{"id":"alpha","name":"示例","stamp":"snap","roots":[{"path":"/First/示例","key":"a","available":true},{"path":"/Second/示例","key":"b","available":true},{"path":"/Missing","key":"","available":false}]}"#
        let solo = #"{"id":"beta","name":"示例","stamp":"other","roots":[{"path":"/First/示例","key":"a","available":true}]}"#
        let sample = Data(#"{"agent":"codex","projects":[\#(group),\#(solo)],"skipped":1}"#.utf8)
        let catalog = try Backend.projects(for: .codex) { _, args in
            precondition(args == ["projects", "--agent", "codex"])
            return sample
        }
        precondition(catalog.matching("示例").count == 2 && catalog.skipped == 1)
        precondition(catalog.matching("second").map(\.id) == ["alpha"])
        precondition(catalog.matching("BETA").map(\.id) == ["beta"])
        let duplicate = Data(#"{"agent":"codex","projects":[\#(group),\#(group)],"skipped":0}"#.utf8)
        precondition((try? Backend.projects(for: .codex) { _, _ in duplicate }) == nil)
        let pick = catalog.projects[0]
        precondition(pick.single == nil && !pick.roots[2].selectable && catalog.projects[1].single?.key == "a")
        let detail = try Backend.overview(pick, from: catalog.agent) { _, args in
            precondition(args == ["projects", "--agent", "codex", "--inspect", "alpha", "--stamp", "snap"])
            return Data(group.replacingOccurrences(of: #""key":"a""#,
                with: #""key":"a","tasks":[{"id":1,"title":"检查","state":"active"}],"counts":{"active":1,"done":2}"#).utf8)
        }
        precondition(detail.summary.contains("未完成 1") && detail.summary.contains("已完成 2"))
        precondition(detail.roots[0].tasks?.first?.stateName == "进行中")
        let states = ["paused", "terminated", "interrupted", "needs_input"]
        let recovery = try Backend.overview(pick, from: catalog.agent) { _, _ in
            let tasks = states.enumerated().map { #"{"id":\#($0.offset + 1),"title":"检查","state":"\#($0.element)"}"# }
            return Data(group.replacingOccurrences(of: #""key":"a""#,
                with: #""key":"a","tasks":[\#(tasks.joined(separator: ","))],"counts":{"paused":1,"terminated":1,"interrupted":1,"needs_input":1}"#).utf8)
        }
        precondition(recovery.summary.contains("未完成 3　已完成 0　手动终止 1"))
        precondition(recovery.roots[0].tasks?.map(\.stateName) == ["已暂停", "手动终止", "已中断", "待补充"])
        let unknown = try Backend.overview(pick, from: catalog.agent) { _, _ in
            Data(group.replacingOccurrences(of: #""roots":"#, with: #""usage":{"unknown":1},"roots":"#).utf8)
        }
        precondition(unknown.summary.contains("用量未知"))
        let hint = try Backend.overview(pick, from: catalog.agent, goal: "只读检查 First") { _, args in
            precondition(args.last == "--goal=只读检查 First")
            return Data(group.replacingOccurrences(of: #""roots":"#, with: #""suggested":["a"],"roots":"#).utf8)
        }
        precondition(hint.suggested == ["a"] && hint.single == nil)
        for change in ["alpha", "snap", "/First/示例", #""key":"a"#] {
            let changed = Data(group.replacingOccurrences(of: change, with: change + "changed").utf8)
            precondition((try? Backend.overview(pick, from: catalog.agent) { _, _ in changed }) == nil)
        }
        let empty = try Backend.projects(for: .dsh) { _, args in
            precondition(args == ["projects", "--agent", "dsh"])
            return Data(#"{"agent":"dsh","projects":[],"skipped":0}"#.utf8)
        }
        precondition(empty.projects.isEmpty)
        let invalid = Data(#"{"agent":"dsh","projects":[{"id":"c","name":"示例","stamp":"s","roots":[{"path":"relative","available":true,"key":"c"}]}],"skipped":0}"#.utf8)
        for data in [sample, invalid] {
            precondition((try? Backend.projects(for: .dsh) { _, _ in data }) == nil)
        }
        precondition((try? Backend.projects(for: .external) { _, _ in fatalError("unexpected client") }) == nil)
        guard case .external = try Backend.inspect(project, choice: .external),
              case .dsh(let dsh, let config) = try Backend.inspect(project, choice: .dsh),
              dsh.diagnostics.checks.count == 2, config.contains("dsh-mcp-client") else {
            throw ClientError("手动接入校验失败")
        }
        let data = try Backend.invoke(project, ["doctor", "--agent", "codex"])
        guard let info = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              info["name"] as? String == appName else { throw ClientError("组件校验失败") }
        let checks = try JSONDecoder().decode(SetupReport.Doctor.self, from: data)
        let fixture = SetupReport.Binding(home: "/temporary", stamp: "fixture", project: "/previous", available: true)
        let report = SetupReport.Plugin(project: project, doctor: checks, binding: fixture)
        precondition(report.replacing && report.installArguments.suffix(3) == ["--expect-binding", "fixture", "--replace-project"])
        let firstRow = RecentProject(path: "/one/client", key: "a", sources: ["a": "Codex"])
        let secondRow = RecentProject(path: "/two/client", key: "b", sources: ["b": "DSH"])
        precondition(firstRow.name == secondRow.name && firstRow.parent != secondRow.parent && firstRow.id != secondRow.id)
        precondition(firstRow.source == .codex && secondRow.source == .dsh && !secondRow.needsSelection)
        for detail in ["本机服务未响应。", "目录已变化或后台版本过旧，请先停止旧服务并重新选择目录",
                       "[Errno 1] Operation not permitted", "[Errno 13] Permission denied: '/two/client-x'"] {
            let retry = HomeRecovery.recentFailure(secondRow.id, detail: detail)
            precondition(retry == HomeRecovery(path: secondRow.id, kind: .recent) && retry.selectionURL == nil)
        }
        for detail in ["项目目录身份已变化，请刷新并重新选择", "项目目录已被替换"] {
            let changed = HomeRecovery.recentFailure(project.path, detail: detail)
            precondition(changed.kind == .choose(.changed) && changed.selectionURL?.path == project.path)
            precondition(changed.selectionMessage?.contains(project.lastPathComponent) == true)
        }
        let missing = HomeRecovery.recentFailure(firstRow.id, detail: "[Errno 2] No such file or directory: '/one/client'")
        precondition(missing.kind == .choose(.missing) && missing.selectionURL == nil)
        for detail in ["[Errno 1] Operation not permitted: '/one/client'", "[Errno 13] Permission denied: '/one/client/.agent-ensemble'"] {
            precondition(HomeRecovery.recentFailure(firstRow.id, detail: detail).kind == .choose(.access))
        }
        precondition(RecentProject(path: "/old", key: "", sources: [:]).needsSelection)
        precondition(droppedFolder(FileManager.default.temporaryDirectory.resolvingSymlinksInPath()) != nil)
        precondition(droppedFolder(Bundle.main.executableURL) == nil && droppedFolder(nil) == nil)
        if Bundle.main.bundleURL.pathExtension == "app" { precondition(droppedFolder(Bundle.main.bundleURL) == nil) }
        precondition(droppedFolder(URL(string: "https://example.invalid/")) == nil)
        precondition(droppedFolder(URL(string: "file://remote/Users")) == nil && droppedFolder(URL(fileURLWithPath: "/")) == nil)
        precondition(recentPaths(["a", "b", "c", "d", "e", "f", "g"], adding: "b") == ["b", "a", "c", "d", "e", "f"])
        precondition(AppearanceMode(saved: nil) == .auto && AppearanceMode(saved: "unknown") == .auto)
        precondition(AppearanceMode.auto.appearance == nil)
        precondition(AppearanceMode(saved: "dark").appearance?.name == .darkAqua)
        precondition(AppearanceMode(saved: "light").appearance?.name == .aqua)
        guard ProjectHome.hasRoleIcons else { throw ClientError("无法读取启动页角色图标。") }
        for file in ["install.py", "plugins/agent-ensemble/agent-ensemble.pyz", "plugins/agent-ensemble/LICENSE",
                     "plugins/agent-ensemble/assets/icon.svg"] {
            guard let url = Bundle.main.resourceURL?.appendingPathComponent("Codex/" + file),
                  FileManager.default.isReadableFile(atPath: url.path) else { throw ClientError("缺少内置安装资源") }
        }
        let url = "http://127.0.0.1:50100/#token=0123456789abcdef"
        func check(_ candidate: String, expected: String? = "root", agent: AgentChoice? = nil,
                   started: Bool = true, instance: String = "test", at directory: URL = project) throws -> Console {
            try Backend.start(directory, key: expected, agent: agent) { folder, args in
                precondition(folder == directory)
                precondition(args == (expected.map { ["start", "--root-key", $0] } ?? ["start"]))
                return try JSONSerialization.data(withJSONObject: ["project": directory.path, "url": candidate,
                    "running": true, "started": started, "instance": instance, "root_key":"root"])
            }
        }
        precondition((try? check(url, expected: "changed")) == nil)
        precondition((try? check(url, expected: nil))?.root_key == "root")
        let session = try check(url)
        let codexView = try check(url, agent: .codex)
        let dshView = try check(url, agent: .dsh)
        precondition(session.url.absoluteString == url && session.instance == codexView.instance && codexView.instance == dshView.instance)
        precondition(codexView.url.absoluteString == url + "&agent=codex" && dshView.url.absoluteString == url + "&agent=dsh")
        precondition((try? codexView.selecting(.dsh))?.url == dshView.url)
        precondition((try? dshView.selecting(nil))?.url == session.url)
        precondition((try? dshView.selecting(.dsh))?.url == dshView.url)
        precondition((try? check(url, expected: nil, agent: .codex))?.url == codexView.url)
        var health = ConsoleHealth()
        let stale = health.begin()
        let current = health.begin()
        precondition(!health.disconnected(stale, expected: "a", received: "b", transportError: false))
        precondition(!health.disconnected(current, expected: "a", received: nil, transportError: true))
        for (reply, interrupted) in [("a", false), (nil, false), (nil, true), (nil, true), ("a", false)] {
            let probe = health.begin()
            precondition(!health.disconnected(probe, expected: "a", received: reply, transportError: reply == nil))
            precondition(health.interrupted == interrupted)
        }
        for reply: String? in ["b", nil] {
            let probe = health.begin()
            precondition(health.disconnected(probe, expected: "a", received: reply, transportError: false))
        }
        var refresh = ConsoleHealth()
        precondition(!refresh.retryAfterRefresh(true, userInitiated: true) && refresh.canOpenBrowser)
        precondition(refresh.retryAfterRefresh(false, userInitiated: true) && refresh.pageUnavailable)
        precondition(!refresh.retryAfterRefresh(false, userInitiated: false) && refresh.needsReconnect)
        precondition(!refresh.retryAfterRefresh(nil, userInitiated: true) && refresh.warning == "请刷新重连")
        refresh = ConsoleHealth()
        refresh.projectUnavailable = true
        let alive = refresh.begin()
        precondition(!refresh.disconnected(alive, expected: "a", received: "a", transportError: false))
        precondition(refresh.warning == "请重选项目" && !refresh.canOpenBrowser && !refresh.needsReconnect)
        refresh.projectUnavailable = false
        precondition(refresh.warning == nil && refresh.canOpenBrowser)
        precondition(codexView.sameService(as: dshView))
        let changedToken = try check(url.replacingOccurrences(of: "0123456789abcdef", with: "fedcba9876543210"))
        let changedPort = try check(url.replacingOccurrences(of: "50100", with: "50101"))
        let changedInstance = try check(url, instance: "other")
        precondition(!session.sameService(as: changedToken) && !session.sameService(as: changedPort))
        precondition(!session.sameService(as: changedInstance))
        precondition(health.canKeepPage(session, for: session, source: nil, requested: nil))
        precondition(health.canKeepPage(dshView, for: codexView, source: .codex, requested: .codex))
        precondition(!health.canKeepPage(codexView, for: session, source: .codex, requested: nil))
        precondition(!health.canKeepPage(codexView, for: dshView, source: .codex, requested: .dsh))
        for replacement in [changedToken, changedPort, changedInstance] {
            precondition(!health.canKeepPage(session, for: replacement, source: nil, requested: nil))
        }
        _ = health.retryAfterRefresh(false, userInitiated: false)
        precondition(!health.canKeepPage(session, for: session, source: nil, requested: nil))
        precondition(codexView.allows(codexView.url) && !codexView.allows(dshView.url) && !session.allows(codexView.url))
        precondition((try? check(url, agent: .external)) == nil)
        precondition((try? check(url, expected: "changed", agent: .dsh)) == nil)
        precondition((try? check(codexView.url.absoluteString, agent: .dsh)) == nil)
        precondition(AgentChoice.workspace("Codex") == .codex && AgentChoice.workspace("DSH") == .dsh)
        precondition(AgentChoice.workspace("自定义程序") == nil && AgentChoice.workspace(nil) == nil)
        precondition(session.allows(URL(string: session.origin + "/")))
        precondition(!session.allows(URL(string: "https://example.org")))
        let thread = "codex://threads/" + UUID().uuidString
        for invalid in [thread, thread + "?x=1", thread + "/more", "codex://threads/run-local", "codex://new"] {
            precondition(!session.allows(URL(string: invalid)))
        }
        for bad in [url + "&next=evil", url.replacingOccurrences(of: "127.0.0.1", with: "localhost"),
                    url.replacingOccurrences(of: "/#", with: "/?")] {
            precondition((try? check(bad)) == nil)
        }
        // Reopening, switching and clearing recent projects must not change ownership.
        var services = AppServices()
        let other = project.appendingPathComponent("other", isDirectory: true)
        let reused = try check(url, started: false)
        services.connected(reused)
        precondition(services.owned.isEmpty)
        services.connected(session)
        services.connected(reused)
        services.connected(try check(url, instance: "old", at: other))
        services.connected(try check(url, instance: "new", at: other))
        services.stopped(other.path, instance: "old")
        precondition(services.owned == [project.path: "test", other.path: "new"])
        var calls = 0
        let pending = services.remainingAfterQuit { folder, args in
            if args == ["status"] {
                precondition(folder.path == other.path)
                return try JSONSerialization.data(withJSONObject: ["project": other.path, "running": true, "instance": "new"])
            }
            calls += 1
            precondition(args == ["stop", "--instance", services.owned[folder.path]!])
            return try JSONSerialization.data(withJSONObject: ["project": folder.path, "running": folder.path == other.path])
        }
        precondition(calls == 2 && pending.owned == [other.path: "new"])
        let replaced = pending.remainingAfterQuit { folder, args in
            if args == ["stop", "--instance", "new"] { throw ClientError("已更换") }
            precondition(args == ["status"])
            return try JSONSerialization.data(withJSONObject: ["project": folder.path, "running": true, "instance": "external"])
        }
        precondition(replaced.owned.isEmpty)
        services.connected(try check(url, started: false, instance: "external", at: other))
        services.stopped(project.path, instance: session.instance)
        precondition(services.owned.isEmpty)
        for started in [false, true] {
            let id = String(repeating: "a", count: 24)
            var stopped = false
            let invalid = try? Backend.start(project, key: "root") { folder, args in
                if args.first == "stop" {
                    precondition(args == ["stop", "--instance", id])
                    stopped = true
                    return try JSONSerialization.data(withJSONObject: ["project": folder.path, "running": false])
                }
                return try JSONSerialization.data(withJSONObject: ["project": folder.path, "url": "https://example.org",
                    "running": true, "started": started, "instance": id, "root_key": "root"])
            }
            precondition(invalid == nil && stopped == started)
        }
        print("PASS Agent Ensemble · embedded CLI, project creation, workspace Agent defaults, grouped projects, root identity, task summaries, recent projects, in-place reconnection, owned services and quit")
    } catch {
        FileHandle.standardError.write(Data((error.localizedDescription + "\n").utf8))
        exit(1)
    }
} else {
    MainActor.assumeIsolated {
        let app = NSApplication.shared
        let delegate = App()
        app.setActivationPolicy(.regular)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }
}
