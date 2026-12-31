import AppKit
import UserNotifications

// Only counts go to Notification Center. Open the private inbox for details.
final class Ivy: NSObject, NSApplicationDelegate, UNUserNotificationCenterDelegate {
    let center = UNUserNotificationCenter.current()
    let args = CommandLine.arguments
    var answered = false

    func finish(_ value: String) {
        DispatchQueue.main.async {
            guard !self.answered else { return }
            self.answered = true
            if self.args.count == 4, let id = UUID(uuidString: self.args[1]) {
                let root = Bundle.main.bundleURL.deletingLastPathComponent()
                let file = root.appendingPathComponent(id.uuidString + ".result")
                try? Data(value.utf8).write(to: file, options: [.atomic])
            }
            NSApp.terminate(nil)
        }
    }

    // Acceptance by add() alone does not prove the message reached Notification Center.
    func verifyDelivery(_ identifier: String, attempts: Int = 6) {
        center.getDeliveredNotifications { items in
            if items.contains(where: { $0.request.identifier == identifier }) {
                self.finish("delivered to Notification Center")
            } else if attempts == 1 {
                self.finish("accepted")
            } else {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) {
                    self.verifyDelivery(identifier, attempts: attempts - 1)
                }
            }
        }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        center.delegate = self
        guard args.count == 4, let requestID = UUID(uuidString: args[1]),
              let urgent = Int(args[2]), let brief = Int(args[3]) else {
            DispatchQueue.main.asyncAfter(deadline: .now() + 1) { self.openInbox() }
            return
        }
        center.requestAuthorization(options: [.alert]) { allowed, error in
            guard error == nil && allowed else { self.finish("permission denied"); return }
            if urgent == 0 && brief == 0 { self.finish("authorized"); return }
            guard let info = Bundle.main.infoDictionary,
                  let name = info["BridgeZone"] as? String, let zone = TimeZone(identifier: name),
                  let start = info["BridgeStart"] as? Int, let end = info["BridgeEnd"] as? Int,
                  start < end else { self.finish("invalid policy"); return }
            let hour = Calendar.current.dateComponents(in: zone, from: Date()).hour ?? -1
            guard (start..<end).contains(hour) else { self.finish("quiet hours"); return }
            let content = UNMutableNotificationContent()
            content.title = urgent > 0 ? "Ivy · Bridge needs your attention" : "Ivy · Bridge briefing"
            var parts = [String]()
            if urgent > 0 { parts.append("\(urgent) urgent") }
            if brief > 0 { parts.append("\(brief) in your briefing") }
            content.body = parts.joined(separator: " · ") + ". Open the inbox to review."
            content.threadIdentifier = "bridge"
            let request = UNNotificationRequest(identifier: requestID.uuidString, content: content, trigger: nil)
            self.center.add(request) { err in
                guard err == nil else { self.finish("delivery failed"); return }
                self.verifyDelivery(request.identifier)
            }
        }
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        DispatchQueue.main.async { completionHandler(); self.openInbox() }
    }

    func openInbox() {
        guard !answered else { return }
        answered = true
        let alert = NSAlert()
        alert.messageText = "Bridge · Current inbox"
        let task = Process()
        let output = Pipe()
        task.executableURL = URL(fileURLWithPath: Bundle.main.infoDictionary!["BridgeBinary"] as! String)
        var env = ProcessInfo.processInfo.environment
        env["XDG_STATE_HOME"] = Bundle.main.infoDictionary?["BridgeState"] as? String
        task.environment = env
        task.arguments = ["inbox"]
        task.standardOutput = output
        do {
            try task.run()
            let data = output.fileHandleForReading.readDataToEndOfFile()
            task.waitUntilExit()
            alert.informativeText = task.terminationStatus == 0 ?
                String(decoding: data.prefix(1600), as: UTF8.self) : "Inbox unavailable. Check Bridge."
        } catch { alert.informativeText = "Open Bridge and press i for the inbox." }
        NSApp.activate(ignoringOtherApps: true)
        alert.runModal()
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
let delegate = Ivy()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
