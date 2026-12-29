// The eyes and hands of the release test on a borrowed Mac: test.py beside this compiles and runs it there.
//
//   probe screen                    the screens, and which permissions this process has (asks for none)
//   probe windows [pid]             the windows on screen, of one process or of all
//   probe tree <pid>                what accessibility reads of the app: role, words, place; exit 3 = refused
//   probe press <pid> <words>       presses the button with these words through accessibility
//   probe click <pid> <words>       moves the mouse to that button and clicks
//   probe key <code> [cmd,shift]    presses one key (53 is Escape, 36 Return)
//   probe type <words>              types the words into whatever has the keyboard
//   probe web <url> <js> <png>      opens a page in WebKit, runs the script after 4 s, pictures the page after 6 more
import AppKit
import ApplicationServices
import WebKit

func fail(_ words: String, _ code: Int32 = 1) -> Never {
    FileHandle.standardError.write(Data("probe: \(words)\n".utf8))
    exit(code)
}

func attribute(_ element: AXUIElement, _ name: String) -> CFTypeRef? {
    var value: CFTypeRef?
    return AXUIElementCopyAttributeValue(element, name as CFString, &value) == .success ? value : nil
}

struct Node {
    let element: AXUIElement
    let role: String
    let words: String
    let frame: CGRect
    let depth: Int
}

func frame(_ element: AXUIElement) -> CGRect {
    var origin = CGPoint.zero
    var size = CGSize.zero
    if let v = attribute(element, kAXPositionAttribute) { AXValueGetValue(v as! AXValue, .cgPoint, &origin) }
    if let v = attribute(element, kAXSizeAttribute) { AXValueGetValue(v as! AXValue, .cgSize, &size) }
    return CGRect(origin: origin, size: size)
}

func nodes(_ pid: pid_t) -> [Node] {
    guard AXIsProcessTrusted() else { fail("accessibility is refused to this process", 3) }
    let app = AXUIElementCreateApplication(pid)
    AXUIElementSetMessagingTimeout(app, 5)
    var found: [Node] = []
    func walk(_ element: AXUIElement, _ depth: Int) {
        guard depth < 40, found.count < 3000 else { return }
        let role = attribute(element, kAXRoleAttribute) as? String ?? "?"
        // The menu bar is long and says nothing about the window.
        if role == kAXMenuBarRole { return }
        let words = [kAXTitleAttribute, kAXDescriptionAttribute, kAXValueAttribute]
            .compactMap { attribute(element, $0) as? String }.filter { !$0.isEmpty }
        found.append(
            Node(
                element: element, role: role, words: words.joined(separator: " | "), frame: frame(element), depth: depth
            ))
        for child in attribute(element, kAXChildrenAttribute) as? [AXUIElement] ?? [] { walk(child, depth + 1) }
    }
    walk(app, 0)
    return found
}

func button(_ pid: pid_t, _ words: String) -> Node {
    let all = nodes(pid).filter { $0.role == kAXButtonRole }
    // A SwiftUI button may carry its words in a text inside it, not on itself.
    func inside(_ node: Node) -> String {
        (attribute(node.element, kAXChildrenAttribute) as? [AXUIElement] ?? [])
            .compactMap { attribute($0, kAXValueAttribute) as? String }.joined(separator: " ")
    }
    // The very words first: “Next” is a button, and also a part of others' words.
    let exact = all.first { $0.words == words || inside($0) == words }
    guard let hit = exact ?? all.first(where: { $0.words.contains(words) || inside($0).contains(words) }) else {
        fail("no button says “\(words)”; the buttons: \(all.map { $0.words + inside($0) })", 4)
    }
    return hit
}

func pid(_ word: String) -> pid_t { pid_t(word) ?? { fail("not a process number: \(word)", 64) }() }

/// One page, one script, one picture.
@MainActor func web(_ url: URL, _ js: String, _ out: String) async {
    let size = NSRect(x: 0, y: 0, width: 390, height: 844)
    let view = WKWebView(frame: size)
    let window = NSWindow(contentRect: size, styleMask: [.borderless], backing: .buffered, defer: false)
    window.contentView = view
    window.orderFrontRegardless()
    view.load(URLRequest(url: url))
    try? await _Concurrency.Task.sleep(for: .seconds(4))
    if !js.isEmpty {
        do { print("script:", try await view.evaluateJavaScript(js) as Any) } catch { print("script failed:", error) }
    }
    try? await _Concurrency.Task.sleep(for: .seconds(6))
    let words = try? await view.evaluateJavaScript("document.body.innerText.slice(0, 600)")
    print("page says:", words ?? "nothing")
    do {
        let image = try await view.takeSnapshot(configuration: nil)
        guard let tiff = image.tiffRepresentation,
            let png = NSBitmapImageRep(data: tiff)?.representation(using: .png, properties: [:])
        else { fail("the picture is empty") }
        try png.write(to: URL(fileURLWithPath: out))
    } catch { fail("no picture: \(error)") }
    exit(0)
}

func click(_ f: CGRect) {
    let point = CGPoint(x: f.midX, y: f.midY)
    for type in [CGEventType.mouseMoved, .leftMouseDown, .leftMouseUp] {
        guard let e = CGEvent(mouseEventSource: nil, mouseType: type, mouseCursorPosition: point, mouseButton: .left)
        else { fail("no mouse event could be made") }
        if type != .mouseMoved { e.setIntegerValueField(.mouseEventClickState, value: 1) }
        e.post(tap: .cghidEventTap)
        usleep(150_000)
    }
    print("clicked at \(Int(point.x)),\(Int(point.y))")
}

let args = Array(CommandLine.arguments.dropFirst())
switch (args.first ?? "", args.count) {
case ("screen", 1):
    for s in NSScreen.screens {
        print("screen: \(Int(s.frame.width))x\(Int(s.frame.height)) at \(s.backingScaleFactor)x")
    }
    if NSScreen.screens.isEmpty { print("screen: none") }
    print("accessibility: \(AXIsProcessTrusted())")
    print("screen recording: \(CGPreflightScreenCaptureAccess())")
    print("sending clicks: \(CGPreflightPostEventAccess())")
case ("windows", 1...2):
    let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly], kCGNullWindowID) as? [[String: Any]] ?? []
    for w in list {
        let owner = w[kCGWindowOwnerPID as String] as? Int32 ?? 0
        if args.count == 2, owner != pid(args[1]) { continue }
        let b = w[kCGWindowBounds as String] as? [String: Double] ?? [:]
        print(
            "\(owner)\t\(w[kCGWindowOwnerName as String] ?? "?")\t\(Int(b["Width"] ?? 0))x\(Int(b["Height"] ?? 0))"
                + "\tlayer \(w[kCGWindowLayer as String] ?? "?")\twindow \(w[kCGWindowNumber as String] ?? "?")")
    }
case ("tree", 2):
    for n in nodes(pid(args[1])) {
        let f = n.frame
        // SwiftUI gives some elements an endless or missing place, which Int() stops the program on.
        let numbers = [f.origin.x, f.origin.y, f.size.width, f.size.height].map { Int(exactly: $0.rounded()) ?? -1 }
        let place = "\(numbers[0]),\(numbers[1]) \(numbers[2])x\(numbers[3])"
        print(String(repeating: "  ", count: n.depth) + "\(n.role) “\(n.words)” \(place)")
    }
case ("press", 3):
    let result = AXUIElementPerformAction(button(pid(args[1]), args[2]).element, kAXPressAction as CFString)
    guard result == .success else { fail("the press was refused (\(result.rawValue))") }
case ("click", 3): click(button(pid(args[1]), args[2]).frame)
case ("field", 3):
    // The field under a heading: the first one after these words.
    let all = nodes(pid(args[1]))
    guard let heading = all.firstIndex(where: { $0.words == args[2] }),
        let field = all[heading...].first(where: { $0.role == kAXTextAreaRole || $0.role == kAXTextFieldRole })
    else { fail("no field under “\(args[2])”", 4) }
    click(field.frame)
case ("type", 2):
    for letter in args[1] {
        let units = Array(String(letter).utf16)
        for down in [true, false] {
            let e = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: down)
            e?.keyboardSetUnicodeString(stringLength: units.count, unicodeString: units)
            e?.flags = []  // else a shortcut sent just before may still count as held
            e?.post(tap: .cghidEventTap)
            usleep(15_000)
        }
    }
case ("paste", 2):
    NSPasteboard.general.clearContents()
    NSPasteboard.general.setString(args[1], forType: .string)
    for down in [true, false] {
        let e = CGEvent(keyboardEventSource: nil, virtualKey: 9, keyDown: down)
        e?.flags = .maskCommand
        e?.post(tap: .cghidEventTap)
        usleep(80_000)
    }
case ("key", 2...3):
    guard let code = CGKeyCode(args[1]) else { fail("not a key code: \(args[1])", 64) }
    for down in [true, false] {
        let e = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: down)
        let held = args.count == 3 ? args[2] : ""
        e?.flags = [held.contains("cmd") ? .maskCommand : [], held.contains("shift") ? .maskShift : []]
        e?.post(tap: .cghidEventTap)
        usleep(80_000)
    }
case ("panel", 1):
    // macOS's own folder window from a program that is nothing else: does it open on this Mac at all?
    let app = NSApplication.shared
    app.setActivationPolicy(.regular)
    let begun = Date()
    DispatchQueue.global().asyncAfter(deadline: .now() + 60) { fail("no folder window in 60 s", 3) }
    DispatchQueue.main.async {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.begin { _ in }
        Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { _ in
            guard panel.isVisible, panel.frame.height > 250 else { return }
            print("the folder window opened after \(Int(Date().timeIntervalSince(begun))) s")
            exit(0)
        }
    }
    app.run()
case ("web", 4):
    guard let url = URL(string: args[1]) else { fail("not an address: \(args[1])", 64) }
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    _Concurrency.Task { @MainActor in await web(url, args[2], args[3]) }
    app.run()
default: fail("see the comment at the top of probe.swift", 64)
}
