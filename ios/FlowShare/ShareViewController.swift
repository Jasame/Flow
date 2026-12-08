import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// The share sheet's 「用语流查词」 (内测版): a small card with the dictionary's answer for the selected text, over the app
/// the learner is in. No sign-in, no AI, nothing of the learner's account.
final class ShareViewController: UIViewController {
    override func viewDidLoad() {
        super.viewDidLoad()
        let model = LookupModel()
        let card = LookupCardView(model: model) { [weak self] in
            self?.extensionContext?.completeRequest(returningItems: nil)
        }
        let host = UIHostingController(rootView: card)
        addChild(host)
        host.view.frame = view.bounds
        host.view.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        view.addSubview(host.view)
        host.didMove(toParent: self)
        let items = (extensionContext?.inputItems as? [NSExtensionItem]) ?? []
        Task { await model.start(await Self.text(from: items)) }
    }

    /// The types to read as words: plain text only. Rich text and HTML also count as "text" and are often listed first;
    /// read as bytes they are markup.
    nonisolated static func textTypes(_ registered: [String]) -> [String] {
        registered.filter { UTType($0)?.conforms(to: .plainText) == true && UTType($0)?.conforms(to: .rtf) != true }
    }

    /// The selected text: the first attachment that gives plain text (apps hand it over as a string or as its bytes),
    /// else the item's own text.
    static func text(from items: [NSExtensionItem]) async -> String? {
        for item in items {
            for p in item.attachments ?? [] {
                for type in textTypes(p.registeredTypeIdentifiers) {
                    if let s = await load(p, type) { return s }
                }
            }
        }
        return items.compactMap { $0.attributedContentText?.string }.first
    }

    private static func load(_ p: NSItemProvider, _ type: String) async -> String? {
        await withCheckedContinuation { (c: CheckedContinuation<String?, Never>) in
            p.loadItem(forTypeIdentifier: type, options: nil) { @Sendable item, _ in
                let s = (item as? String) ?? (item as? Data).flatMap { String(data: $0, encoding: .utf8) }
                    ?? (item as? NSAttributedString)?.string
                c.resume(returning: s)
            }
        }
    }
}
