// Native project and service controls. Only a validated loopback console enters WebKit.
import AppKit
import WebKit
import UniformTypeIdentifiers

let appName = "万籁有声 · Agent Ensemble"

struct ClientError: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

struct Console: Decodable {
    let instance: String
    let url: URL
    let project: String
    let running: Bool
    var origin: String { "http://127.0.0.1:\(url.port!)" }

    static func parse(_ data: Data, for folder: URL) throws -> Self {
        guard let result = try? JSONDecoder().decode(Self.self, from: data),
              result.running, !result.instance.isEmpty,
              URL(fileURLWithPath: result.project).resolvingSymlinksInPath().path == folder.path,
              let port = result.url.port, (1...65535).contains(port),
              let fragment = result.url.fragment,
              fragment.range(of: #"^token=[A-Za-z0-9_-]{16,256}$"#, options: .regularExpression) != nil,
              result.url.absoluteString == result.origin + "/#" + fragment else {
            throw ClientError("项目或本机服务地址未通过校验。请检查正在运行的服务。")
        }
        return result
    }

    func allows(_ target: URL?) -> Bool {
        guard let target else { return false }
        return target.absoluteString == origin + "/" || target == url
    }
}

struct SetupReport {
    struct Doctor: Decodable {
        struct Checks: Decodable {
            struct Check: Decodable { let label, message: String; let ok: Bool }
            let checks: [Check]
        }
        let diagnostics: Checks
        let project, store: String
    }
    struct Binding: Decodable {
        let home, stamp: String
        let project: String?
        let available: Bool
    }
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

    private static func installer(_ arguments: [String], store: String? = nil) throws -> Data {
        guard let python, let script = Bundle.main.url(forResource: "install", withExtension: "py", subdirectory: "Codex")
        else { throw ClientError("未找到 Python 或内置插件安装器，请检查应用是否完整。") }
        return try run(python, [script.path] + arguments, store: store)
    }

    static func inspect(_ project: URL) throws -> SetupReport {
        let doctor = try JSONDecoder().decode(SetupReport.Doctor.self, from: invoke(project, ["doctor"]))
        let binding = try JSONDecoder().decode(SetupReport.Binding.self, from: installer(["inspect"]))
        let selected = project.resolvingSymlinksInPath().standardizedFileURL
        guard URL(fileURLWithPath: doctor.project).resolvingSymlinksInPath().path == selected.path
        else { throw ClientError("项目目录已变化。") }
        return SetupReport(project: selected, doctor: doctor, binding: binding)
    }

    static func install(_ report: SetupReport) throws {
        guard report.project.resolvingSymlinksInPath().path == report.project.path else {
            throw ClientError("项目路径已变更，请重新选择项目。")
        }
        _ = try installer(report.installArguments, store: report.store)
    }
}

func recentPaths(_ items: [String], adding path: String) -> [String] {
    Array(([path] + items.filter { $0 != path }).prefix(6))
}

@MainActor
final class App: NSObject, NSApplicationDelegate, NSToolbarDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    private let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1200, height: 810),
                                  styleMask: [.titled, .closable, .miniaturizable, .resizable],
                                  backing: .buffered, defer: false)
    private let folder = NSButton(), refresh = NSButton(), browser = NSButton(), power = NSButton()
    private let state = NSTextField(labelWithString: "未连接")
    private let message = NSTextField(wrappingLabelWithString: "")
    private let retry = NSButton()
    private let setup = NSButton(), recent = NSButton()
    private let recentMenu = NSMenu(title: "最近项目")
    private var history = UserDefaults.standard.stringArray(forKey: "recentPaths") ?? []
    private var project: URL?
    private var console: Console?
    private var web: WKWebView?
    private var timer: Timer?
    private var busy = false

    func applicationDidFinishLaunching(_ notification: Notification) {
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
        configure(folder, "选择项目", "folder", #selector(selectProject))
        configure(recent, "", "clock.arrow.circlepath", #selector(showRecent), "最近项目")
        configure(setup, "设置", "slider.horizontal.3", #selector(wizard), "设置向导与 Codex 插件")
        configure(refresh, "", "arrow.clockwise", #selector(reload), "刷新控制台")
        configure(browser, "", "safari", #selector(openBrowser), "在默认浏览器中打开")
        configure(power, "启动服务", "play.circle", #selector(toggleService))
        state.font = .systemFont(ofSize: 12, weight: .medium)
        let toolbar = NSToolbar(identifier: "AgentEnsemble")
        toolbar.displayMode = .iconOnly
        toolbar.delegate = self
        window.toolbar = toolbar

        let icon = NSImageView(image: NSApp.applicationIconImage)
        icon.imageScaling = .scaleProportionallyUpOrDown
        let title = NSTextField(labelWithString: appName)
        title.font = .systemFont(ofSize: 22, weight: .semibold)
        message.alignment = .center
        message.textColor = .secondaryLabelColor
        configure(retry, "选择项目", "folder", #selector(retryAction))
        retry.controlSize = .large
        let stack = NSStackView(views: [icon, title, message, retry])
        stack.orientation = .vertical
        stack.spacing = 16
        stack.translatesAutoresizingMaskIntoConstraints = false
        let content = window.contentView!
        content.addSubview(stack)
        NSLayoutConstraint.activate([
            icon.widthAnchor.constraint(equalToConstant: 86), icon.heightAnchor.constraint(equalToConstant: 86),
            stack.centerXAnchor.constraint(equalTo: content.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: content.centerYAnchor),
            message.widthAnchor.constraint(equalToConstant: 460)
        ])
        idle("选择项目目录，连接本机控制台。\n在设置向导中检查环境，按需安装 Codex 插件。")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    private func menus() {
        let menu = NSMenu()
        let options = NSMenu(title: "万籁有声")
        options.addItem(withTitle: "退出万籁有声", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let projectMenu = NSMenu(title: "项目")
        projectMenu.addItem(withTitle: "打开项目…", action: #selector(selectProject), keyEquivalent: "o").target = self
        projectMenu.addItem(withTitle: "最近项目", action: nil, keyEquivalent: "").submenu = recentMenu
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
        button.bezelStyle = .rounded
        button.target = self
        button.action = action
        button.toolTip = hint ?? title
        button.sizeToFit()
    }

    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.init("project"), .init("recent"), .init("status"), .flexibleSpace, .init("setup"),
         .init("reload"), .init("browser"), .init("power")]
    }
    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        toolbarDefaultItemIdentifiers(toolbar)
    }
    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier id: NSToolbarItem.Identifier,
                 willBeInsertedIntoToolbar flag: Bool) -> NSToolbarItem? {
        let views: [String: NSView] = ["project":folder, "recent":recent, "setup":setup, "status":state, "reload":refresh,
                                      "browser":browser, "power":power]
        guard let view = views[id.rawValue] else { return nil }
        let item = NSToolbarItem(itemIdentifier: id)
        item.view = view
        item.label = view.toolTip ?? "服务状态"
        item.autovalidates = false
        return item
    }

    @objc private func selectProject() {
        chooseProject(showSetup: false)
    }
    private func chooseProject(showSetup: Bool) {
        guard !busy else { return }
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.prompt = "连接项目"
        panel.message = "切换项目或退出应用后，已启动的服务将继续在本机运行。"
        panel.directoryURL = project
        panel.beginSheetModal(for: window) { [weak self] answer in
            guard answer == .OK, let path = panel.url else { return }
            self?.connect(path, showSetup: showSetup)
        }
    }

    private func updateRecent() {
        UserDefaults.standard.set(history, forKey: "recentPaths")
        recentMenu.removeAllItems()
        for path in history {
            let url = URL(fileURLWithPath: path, isDirectory: true)
            let item = recentMenu.addItem(withTitle: url.lastPathComponent + "   ·   " + url.deletingLastPathComponent().lastPathComponent,
                                          action: #selector(openRecent(_:)), keyEquivalent: "")
            item.representedObject = path
            item.toolTip = path
            item.target = self
            item.state = project?.path == path ? .on : .off
        }
        if history.isEmpty {
            recentMenu.addItem(withTitle: "选择项目…", action: #selector(selectProject), keyEquivalent: "").target = self
        } else {
            recentMenu.addItem(.separator())
            recentMenu.addItem(withTitle: "清除最近记录", action: #selector(clearRecent), keyEquivalent: "").target = self
        }
    }

    @objc private func clearRecent() {
        guard !busy else { return }
        history = []
        updateRecent()
    }
    @objc private func showRecent() {
        guard !busy else { return }
        recentMenu.popUp(positioning: nil, at: NSPoint(x: 0, y: recent.bounds.maxY + 5), in: recent)
    }
    @objc private func openRecent(_ sender: NSMenuItem) {
        guard !busy, let path = sender.representedObject as? String else { return }
        let url = URL(fileURLWithPath: path, isDirectory: true)
        var directory: ObjCBool = false
        guard FileManager.default.fileExists(atPath: path, isDirectory: &directory), directory.boolValue,
              url.resolvingSymlinksInPath().path == path else {
            notice("项目位置已变更", "请重新选择目录。当前控制台保持连接。")
            return
        }
        if project != url || console == nil { connect(url) }
    }

    private func notice(_ title: String, _ info: String) {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = info
        alert.beginSheetModal(for: window)
    }
    private func finishSetupStep() {
        busy = false
        if let console { controls("已连接 · \(console.url.port!)", color: .systemGreen) }
        else { controls("未连接") }
    }
    @objc private func wizard() {
        guard !busy else { return }
        guard let project else { chooseProject(showSetup: true); return }
        busy = true
        controls("正在检查…")
        DispatchQueue.global(qos: .userInitiated).async {
            let result = Result { try Backend.inspect(project) }
            DispatchQueue.main.async {
                self.finishSetupStep()
                switch result {
                case .success(let report): self.showSetup(report)
                case .failure: self.notice("暂时无法完成检查", "请检查 Python 3.9+、项目目录和本机插件市场的绑定文件。")
                }
            }
        }
    }
    private func showSetup(_ report: SetupReport) {
        let alert = NSAlert()
        alert.messageText = "设置向导 · " + report.project.lastPathComponent
        let checks = report.doctor.diagnostics.checks.map {
            ($0.ok ? "✓  " : "·  ") + $0.label + "　" + $0.message
        }
        let hint = report.binding.available ? "可选装轻量插件，也可以直接使用控制台。" : "需要插件时，先安装支持插件的 Codex CLI。"
        alert.informativeText = "当前项目\n\(report.project.path)\n\n" + checks.joined(separator: "\n\n") +
            "\n\n手动协作无需登录模型。\n" + hint
        alert.addButton(withTitle: "完成")
        if report.binding.available { alert.addButton(withTitle: "设置 Codex 插件…") }
        alert.beginSheetModal(for: window) { [weak self] response in
            if response == .alertSecondButtonReturn { self?.confirmInstall(report) }
        }
    }
    private func confirmInstall(_ report: SetupReport) {
        guard !busy, project == report.project else { return }
        let alert = NSAlert()
        alert.messageText = report.replacing ? "更换绑定项目并安装轻量插件？" : "安装或更新 Codex 轻量插件？"
        let previous = report.binding.project.map { "上次绑定\n\($0)\n\n" } ?? ""
        alert.informativeText = previous + "本次绑定\n\(report.project.path)\n\n任务库目录\n\(report.store)\n\n" +
            "将在 \(report.binding.home) 注册或更新本地市场和插件，替换本插件原有版本。该配置下的其他会话也能查询和修改此项目的协作记录。一次仅绑定一个项目，切换控制台不改变绑定。"
        alert.addButton(withTitle: "取消")
        alert.addButton(withTitle: report.replacing ? "更换并安装" : "确认安装")
        alert.beginSheetModal(for: window) { [weak self] response in
            guard let self, response == .alertSecondButtonReturn, self.project == report.project, !self.busy else { return }
            self.busy = true
            self.controls("正在安装…")
            DispatchQueue.global(qos: .userInitiated).async {
                let result = Result { try Backend.install(report) }
                DispatchQueue.main.async {
                    self.finishSetupStep()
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
        if let console { NSWorkspace.shared.open(console.url) }
    }
    @objc private func retryAction() {
        if let project { connect(project) } else { selectProject() }
    }
    @objc private func reload() {
        // Preserve the current WebKit session and its signer on a normal refresh.
        if !busy, let web { web.reload() }
    }
    @objc private func toggleService() { changeService(restart: false) }
    @objc private func restart() { changeService(restart: true) }

    private func changeService(restart: Bool) {
        guard !busy, let project else { return }
        guard let console else { connect(project); return }
        let verb = restart ? "重新启动" : "停止"
        let alert = NSAlert()
        alert.messageText = "\(verb)「\(project.lastPathComponent)」的后台服务？"
        alert.informativeText = "其他已打开的实时控制台会断开，任务记录会保留。"
        alert.addButton(withTitle: "取消")
        alert.addButton(withTitle: verb + "服务")
        alert.beginSheetModal(for: window) { [weak self] result in
            if result == .alertSecondButtonReturn, self?.console?.instance == console.instance {
                self?.connect(project, stopping: console.instance, restart: restart)
            }
        }
    }

    private func controls(_ text: String, color: NSColor = .secondaryLabelColor) {
        state.stringValue = text
        state.textColor = color
        state.sizeToFit()
        folder.isEnabled = !busy
        setup.isEnabled = !busy
        recent.isEnabled = !busy
        browser.isEnabled = !busy && console != nil
        refresh.isEnabled = !busy && console != nil
        power.isEnabled = !busy && project != nil
        configure(power, console == nil ? "启动服务" : "停止服务",
                  console == nil ? "play.circle" : "stop.circle", #selector(toggleService))
    }

    private func idle(_ info: String, _ label: String = "未连接") {
        timer?.invalidate()
        web?.stopLoading()
        web?.removeFromSuperview()
        web = nil
        console = nil
        message.stringValue = info
        retry.isHidden = busy
        configure(retry, project == nil ? "选择项目…" : "重新连接", project == nil ? "folder" : "arrow.clockwise",
                  #selector(retryAction))
        controls(label)
    }

    private func connect(_ path: URL, stopping: String? = nil, restart: Bool = false, showSetup: Bool = false) {
        guard !busy else { return }
        let path = path.resolvingSymlinksInPath().standardizedFileURL
        project = path
        let name = path.lastPathComponent
        folder.title = name.count > 26 ? String(name.prefix(14)) + "…" + String(name.suffix(10)) : name
        folder.toolTip = path.path
        folder.sizeToFit()
        busy = true
        idle(stopping == nil ? "正在连接本机服务…" : "正在停止本机服务…", "请稍候")
        DispatchQueue.global(qos: .userInitiated).async {
            let result = Result { () -> Console? in
                if let stopping {
                    _ = try Backend.invoke(path, ["stop", "--instance", stopping])
                    if !restart { return nil }
                }
                return try Console.parse(Backend.invoke(path, ["start"]), for: path)
            }
            DispatchQueue.main.async {
                self.busy = false
                switch result {
                case .success(let session?):
                    self.history = recentPaths(self.history, adding: path.path)
                    self.updateRecent()
                    self.display(session)
                    if showSetup || !UserDefaults.standard.bool(forKey: "setupShown") {
                        UserDefaults.standard.set(true, forKey: "setupShown")
                        self.wizard()
                    }
                case .success(nil):
                    self.idle("服务已停止。可以重新连接，或选择其他项目。", "已停止")
                case .failure(let error): self.idle(error.localizedDescription, "连接失败")
                }
            }
        }
    }

    private func display(_ session: Console) {
        console = session
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let page = WKWebView(frame: window.contentView!.bounds, configuration: config)
        page.autoresizingMask = [.width, .height]
        page.navigationDelegate = self
        page.uiDelegate = self
        web = page
        window.contentView!.addSubview(page)
        window.makeFirstResponder(page)
        page.load(URLRequest(url: session.url))
        controls("已连接 · \(session.url.port!)", color: .systemGreen)
        timer = Timer.scheduledTimer(withTimeInterval: 12, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.checkConnection() }
        }
    }

    private func checkConnection() {
        guard let console, window.isVisible else { return }
        let health = URLRequest(url: URL(string: console.origin + "/health")!,
                                cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 5)
        URLSession.shared.dataTask(with: health) { data, _, _ in
            let json = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
            let ok = json?["instance"] as? String == console.instance
            DispatchQueue.main.async {
                if !ok && self.console?.instance == console.instance {
                    self.idle("服务已停止或连接已更换。请重新连接。", "已断开")
                }
            }
        }.resume()
    }

    func webView(_ page: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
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
                  suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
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
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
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
        let data = try Backend.invoke(project, ["doctor"])
        guard let info = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              info["name"] as? String == appName else { throw ClientError("组件校验失败") }
        let checks = try JSONDecoder().decode(SetupReport.Doctor.self, from: data)
        let fixture = SetupReport.Binding(home: "/temporary", stamp: "fixture", project: "/previous", available: true)
        let report = SetupReport(project: project, doctor: checks, binding: fixture)
        precondition(report.replacing && report.installArguments.suffix(3) == ["--expect-binding", "fixture", "--replace-project"])
        precondition(recentPaths(["a", "b", "c", "d", "e", "f", "g"], adding: "b") == ["b", "a", "c", "d", "e", "f"])
        for file in ["install.py", "plugins/agent-ensemble/agent-ensemble.pyz", "plugins/agent-ensemble/LICENSE",
                     "plugins/agent-ensemble/assets/icon.svg"] {
            guard let url = Bundle.main.resourceURL?.appendingPathComponent("Codex/" + file),
                  FileManager.default.isReadableFile(atPath: url.path) else { throw ClientError("缺少内置安装资源") }
        }
        let url = "http://127.0.0.1:50100/#token=0123456789abcdef"
        func check(_ candidate: String) throws -> Console {
            let data = try JSONSerialization.data(withJSONObject: ["project": project.path, "url": candidate,
                                                                  "running": true, "instance": "test"])
            return try Console.parse(data, for: project)
        }
        let session = try check(url)
        precondition(session.allows(URL(string: session.origin + "/")))
        precondition(!session.allows(URL(string: "https://example.org")))
        for bad in [url + "&next=evil", url.replacingOccurrences(of: "127.0.0.1", with: "localhost"),
                    url.replacingOccurrences(of: "/#", with: "/?")] {
            precondition((try? check(bad)) == nil)
        }
        print("PASS Agent Ensemble · embedded CLI, loopback URL, setup and recent projects")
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
