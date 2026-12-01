import Foundation
import SwiftUI
import UIKit
import UniformTypeIdentifiers

enum SharedPayload: Sendable {
    case url(String)
    case text(String)
    case image(Data, String)
    case empty
}

@MainActor
@Observable
final class ShareExtensionModel {
    var payload: SharedPayload = .empty
    var isExtracting: Bool = true
    var coverMode: CoverMode = .sketch

    // Shared Keychain auth (automatically inherits Apple/Google session from InkStill app!)
    var serverBaseURL: String = KeychainStore.serverBaseURL
    var credential: AuthCredential? = KeychainStore.loadCredential()
    var passphraseInput: String = ""
    var isUnlocking: Bool = false
    var authError: String?

    var isUnlocked: Bool { credential != nil }

    // Live Streaming State
    var isSending: Bool = false
    var isQueuedInCloud: Bool = false
    var isDelivered: Bool = false
    var sendError: String?
    var currentStage: PipelineStage = .ingesting
    var completedStages: Set<PipelineStage> = []
    var elapsedSeconds: Double = 0
    var headline: String = "Ready to print"
    var draftEyebrow: String?
    var draftTitle: String?
    var draftAuthor: String?
    var draftSketchIdea: String?
    var liveCoverData: Data?
    var deliveredItem: ArchiveItem?
    var stepDetails: [PipelineStage: String] = [:]

    private let client = KindleAPIClient()
    private var timerTask: Task<Void, Never>?

    func extract(from items: [NSExtensionItem]) async {
        isExtracting = true
        defer { isExtracting = false }

        let providers = items.flatMap { $0.attachments ?? [] }

        // 1. Direct URL attachment (Safari, X, Substack, Chrome, etc.)
        for provider in providers where provider.hasItemConformingToTypeIdentifier(UTType.url.identifier) {
            if let urlString = await loadURLString(from: provider) {
                payload = .url(urlString)
                return
            }
        }

        // 2. Plain text (X app sometimes shares text + embedded URL)
        for provider in providers where provider.hasItemConformingToTypeIdentifier(UTType.plainText.identifier) {
            if let text = await loadPlainText(from: provider) {
                if let detectedURL = extractFirstHTTPURL(from: text) {
                    payload = .url(detectedURL)
                } else {
                    payload = .text(text)
                }
                return
            }
        }

        // 3. Image / Screenshot (Photos, iOS Screenshot share sheet)
        for provider in providers where provider.hasItemConformingToTypeIdentifier(UTType.image.identifier) {
            if let imageData = await loadImageJPEGData(from: provider) {
                payload = .image(imageData, "shared-image.jpg")
                return
            }
        }

        payload = .empty
    }

    func unlock() async {
        let trimmed = passphraseInput.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        authError = nil
        isUnlocking = true
        defer { isUnlocking = false }

        let cred = AuthCredential.apiKey(trimmed)
        do {
            _ = try await client.verifyAuth(baseURL: serverBaseURL, credential: cred)
            KeychainStore.saveAPIKey(trimmed)
            credential = cred
            passphraseInput = ""
        } catch {
            authError = error.localizedDescription
        }
    }

    func send() async {
        guard !isSending, let credential else { return }
        var urlStr: String?
        var textStr: String?
        var imgData: Data?
        var imgName: String?

        switch payload {
        case .url(let u): urlStr = u
        case .text(let t): textStr = t
        case .image(let d, let n):
            imgData = d
            imgName = n
        case .empty:
            sendError = "Nothing shareable was found in this item."
            return
        }

        isSending = true
        isQueuedInCloud = false
        isDelivered = false
        sendError = nil
        currentStage = .ingesting
        completedStages = []
        elapsedSeconds = 0
        headline = "Sending to your Kindle…"
        draftEyebrow = nil
        draftTitle = nil
        draftAuthor = nil
        draftSketchIdea = nil
        liveCoverData = nil
        deliveredItem = nil
        stepDetails = [
            .ingesting: PipelineStage.ingesting.defaultDetail,
            .formatting: PipelineStage.formatting.defaultDetail,
            .sketching: coverMode == .none ? "Skipped" : PipelineStage.sketching.defaultDetail,
            .delivering: PipelineStage.delivering.defaultDetail,
        ]

        startTimer()

        do {
            // 1. Fire-and-forget enqueue on Cloud Run / Cloud Tasks (<200ms)
            let queued = try await client.submitAsyncJob(
                baseURL: serverBaseURL,
                credential: credential,
                urlString: urlStr,
                text: textStr,
                imageData: imgData,
                imageFilename: imgName,
                imageMimeType: imgData != nil ? "image/jpeg" : nil,
                titleHint: nil,
                coverMode: coverMode
            )
            isQueuedInCloud = true
            draftTitle = queued.title.isEmpty ? "InkStill Press" : queued.title
            headline = "Queued in cloud — safe to close!"
            stepDetails[.ingesting] = "Queued in cloud — fetching source…"

            // 2. If the user keeps the Share Sheet open, poll real live progress!
            //    If they tap "Done — Continue in Background", Cloud Run + Live Activity finish it.
            let deadline = Date().addingTimeInterval(150)
            while Date() < deadline {
                try await Task.sleep(for: .milliseconds(1200))
                let status = try await client.fetchJobStatus(
                    baseURL: serverBaseURL,
                    credential: credential,
                    jobID: queued.jobID
                )
                if let st = PipelineStage(rawValue: status.stage) {
                    setActive(st)
                    stepDetails[st] = status.headline
                }
                if !status.title.isEmpty { draftTitle = status.title }
                if !status.author.isEmpty { draftAuthor = status.author }
                if !status.headline.isEmpty { headline = status.headline }

                if status.status == "done" {
                    stopTimer()
                    completedStages = Set(PipelineStage.allCases)
                    isDelivered = true
                    deliveredItem = status.item
                    headline = status.item?.title ?? (status.title.isEmpty ? "Delivered to Kindle" : status.title)
                    if let item = status.item, let coverPath = item.coverURL,
                       let data = try? await client.fetchCoverData(baseURL: serverBaseURL, credential: credential, coverPath: coverPath) {
                        liveCoverData = data
                    }
                    stepDetails[.delivering] = status.headline.isEmpty ? "Delivered to Kindle" : status.headline
                    break
                }
                if status.status == "failed" {
                    stopTimer()
                    sendError = status.errorDetail.isEmpty ? "Delivery failed" : status.errorDetail
                    headline = "Delivery failed"
                    break
                }
            }
        } catch KindleAPIError.unauthorized {
            stopTimer()
            KeychainStore.clearAllCredentials()
            self.credential = nil
            authError = "Session expired. Open InkStill to sign in again."
        } catch {
            stopTimer()
            sendError = error.localizedDescription
            headline = "Delivery failed"
        }

        stopTimer()
        isSending = false
    }

    func downloadEpubURL(for item: ArchiveItem) async throws -> URL {
        guard let epubPath = item.epubURL, let credential else {
            throw KindleAPIError.serverError("EPUB file unavailable.")
        }
        return try await client.downloadEpubFile(
            baseURL: serverBaseURL,
            credential: credential,
            itemID: item.id,
            epubPath: epubPath,
            preferredFilename: item.epubFilename ?? "\(item.title).epub"
        )
    }

    private func setActive(_ stage: PipelineStage) {
        currentStage = stage
        for s in PipelineStage.allCases where s.orderIndex < stage.orderIndex {
            completedStages.insert(s)
        }
    }

    private func startTimer() {
        stopTimer()
        let start = Date()
        timerTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(100))
                guard !Task.isCancelled, let self else { break }
                self.elapsedSeconds = Date().timeIntervalSince(start)
            }
        }
    }

    private func stopTimer() {
        timerTask?.cancel()
        timerTask = nil
    }

    // MARK: - NSItemProvider Extraction Helpers

    private nonisolated static func isHTTPURL(_ value: String) -> Bool {
        let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty,
              trimmed.rangeOfCharacter(from: .whitespacesAndNewlines) == nil else {
            return false
        }
        let lower = trimmed.lowercased()
        return lower.hasPrefix("http://") || lower.hasPrefix("https://")
    }

    private func loadURLString(from provider: NSItemProvider) async -> String? {
        await withCheckedContinuation { cont in
            provider.loadItem(forTypeIdentifier: UTType.url.identifier, options: nil) { item, _ in
                if let url = item as? URL, ["http", "https"].contains(url.scheme?.lowercased() ?? "") {
                    cont.resume(returning: url.absoluteString)
                } else if let str = item as? String, Self.isHTTPURL(str) {
                    cont.resume(returning: str.trimmingCharacters(in: .whitespacesAndNewlines))
                } else if let data = item as? Data,
                          let str = String(data: data, encoding: .utf8),
                          Self.isHTTPURL(str) {
                    cont.resume(returning: str.trimmingCharacters(in: .whitespacesAndNewlines))
                } else {
                    cont.resume(returning: nil)
                }
            }
        }
    }

    private func loadPlainText(from provider: NSItemProvider) async -> String? {
        await withCheckedContinuation { cont in
            provider.loadItem(forTypeIdentifier: UTType.plainText.identifier, options: nil) { item, _ in
                if let str = item as? String {
                    let trimmed = str.trimmingCharacters(in: .whitespacesAndNewlines)
                    cont.resume(returning: trimmed.isEmpty ? nil : trimmed)
                } else if let data = item as? Data, let str = String(data: data, encoding: .utf8) {
                    let trimmed = str.trimmingCharacters(in: .whitespacesAndNewlines)
                    cont.resume(returning: trimmed.isEmpty ? nil : trimmed)
                } else {
                    cont.resume(returning: nil)
                }
            }
        }
    }

    private func loadImageJPEGData(from provider: NSItemProvider) async -> Data? {
        await withCheckedContinuation { cont in
            provider.loadItem(forTypeIdentifier: UTType.image.identifier, options: nil) { item, _ in
                if let img = item as? UIImage {
                    cont.resume(returning: img.jpegData(compressionQuality: 0.88))
                } else if let url = item as? URL, let data = try? Data(contentsOf: url) {
                    if let img = UIImage(data: data), let jpg = img.jpegData(compressionQuality: 0.88) {
                        cont.resume(returning: jpg)
                    } else {
                        cont.resume(returning: data)
                    }
                } else if let data = item as? Data {
                    cont.resume(returning: data)
                } else {
                    cont.resume(returning: nil)
                }
            }
        }
    }

    private func extractFirstHTTPURL(from text: String) -> String? {
        guard let detector = try? NSDataDetector(types: NSTextCheckingResult.CheckingType.link.rawValue) else {
            return nil
        }
        let range = NSRange(text.startIndex..<text.endIndex, in: text)
        for match in detector.matches(in: text, options: [], range: range) {
            if let url = match.url, ["http", "https"].contains(url.scheme?.lowercased() ?? "") {
                return url.absoluteString
            }
        }
        return nil
    }
}

struct ShareExtensionView: View {
    let extensionItems: [NSExtensionItem]
    let onDismiss: () -> Void

    @State private var model = ShareExtensionModel()
    @State private var isPreparingEpub = false
    @State private var epubShareItem: ShareableFileItem?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                // Header
                HStack(alignment: .center) {
                    PressMastheadMark()
                    VStack(alignment: .leading, spacing: 1) {
                        Text("PERSONAL READING PRESS")
                            .eyebrowStyle()
                        Text("InkStill")
                            .font(.system(size: 22, weight: .bold, design: .serif))
                            .foregroundStyle(EInk.ink)
                    }
                    Spacer()
                    Button(model.isDelivered ? "DONE" : "CLOSE") {
                        onDismiss()
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 11.5, weight: .bold))
                    .tracking(1.0)
                    .foregroundStyle(EInk.inkMid)
                }

                Rectangle()
                    .fill(EInk.ink)
                    .frame(height: 1.5)

                if model.isExtracting {
                    HStack(spacing: 10) {
                        ProgressView().tint(EInk.ink)
                        Text("Reading shared item…")
                            .font(.system(size: 14, design: .serif))
                            .italic()
                            .foregroundStyle(EInk.inkMid)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 44)
                } else if !model.isUnlocked {
                    unlockCard
                } else if model.isSending || model.isDelivered || model.liveCoverData != nil {
                    liveProgressView
                } else {
                    composeConfirmationView
                }
            }
            .padding(20)
        }
        .background(EInk.paper)
        .preferredColorScheme(.light)
        .sheet(item: $epubShareItem) { file in
            ActivityShareSheet(fileURL: file.url)
                .presentationDetents([.medium, .large])
        }
        .task {
            await model.extract(from: extensionItems)
        }
    }

    private var unlockCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("SIGN IN REQUIRED")
                .eyebrowStyle()
            Text("Open InkStill once and sign in with Apple or Google — sharing from any app will unlock automatically.")
                .font(.system(size: 14))
                .foregroundStyle(EInk.inkMid)

            HStack(spacing: 8) {
                SecureField("Passphrase…", text: $model.passphraseInput)
                    .textFieldStyle(.plain)
                    .font(.system(size: 14))
                    .foregroundStyle(EInk.ink)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 10)
                    .inkPrintFrame(borderWidth: 1.5)
                    .onSubmit { Task { await model.unlock() } }

                Button(model.isUnlocking ? "…" : "Unlock") {
                    Task { await model.unlock() }
                }
                .buttonStyle(InkButtonStyle())
                .disabled(model.isUnlocking || model.passphraseInput.trimmingCharacters(in: .whitespaces).isEmpty)
            }

            if let err = model.authError {
                Text(err)
                    .font(.system(size: 13))
                    .foregroundStyle(EInk.ink)
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .inkPrintFrame(borderWidth: 1, background: EInk.paperSubtle)
            }
        }
        .padding(18)
        .inkPrintFrame(borderWidth: 1.5, shadowOffset: 4)
    }

    private var composeConfirmationView: some View {
        VStack(alignment: .leading, spacing: 16) {
            // Preview of shared item
            VStack(alignment: .leading, spacing: 8) {
                switch model.payload {
                case .url(let url):
                    Text("SHARED LINK")
                        .eyebrowStyle()
                    Text(url)
                        .font(.system(size: 13.5, design: .monospaced))
                        .foregroundStyle(EInk.ink)
                        .lineLimit(4)
                case .text(let text):
                    Text("SHARED TEXT")
                        .eyebrowStyle()
                    Text(text)
                        .font(.system(size: 15, design: .serif))
                        .foregroundStyle(EInk.ink)
                        .lineLimit(6)
                case .image(let data, _):
                    Text("SHARED IMAGE")
                        .eyebrowStyle()
                    if let img = Image(jpegOrPNGData: data) {
                        img
                            .resizable()
                            .scaledToFit()
                            .frame(maxHeight: 190)
                            .overlay(Rectangle().stroke(EInk.ink, lineWidth: 1))
                    }
                case .empty:
                    Text("NOTHING TO SEND")
                        .eyebrowStyle()
                    Text("No link, text, or image could be read from this share item.")
                        .font(.system(size: 14))
                        .foregroundStyle(EInk.inkMid)
                }
            }
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .inkPrintFrame(borderWidth: 1.5, background: EInk.paperSubtle)

            // Cover mode selector
            HStack(spacing: 8) {
                Text("COVER")
                    .font(.system(size: 10, weight: .bold))
                    .tracking(1.4)
                    .foregroundStyle(EInk.inkMuted)
                ForEach(Array(CoverMode.allCases.enumerated()), id: \.element.id) { idx, mode in
                    if idx > 0 {
                        Text("·").foregroundStyle(EInk.inkMuted)
                    }
                    Button {
                        model.coverMode = mode
                    } label: {
                        Text(mode.label)
                            .font(.system(size: 12.5, weight: model.coverMode == mode ? .bold : .medium))
                            .foregroundStyle(model.coverMode == mode ? EInk.ink : EInk.inkMuted)
                            .underline(model.coverMode == mode)
                    }
                    .buttonStyle(.plain)
                }
            }

            if let err = model.sendError {
                Text(err)
                    .font(.system(size: 13))
                    .foregroundStyle(EInk.ink)
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .inkPrintFrame(borderWidth: 1, background: EInk.paperSubtle)
            }

            Button {
                Task { await model.send() }
            } label: {
                Text("Send to Kindle")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(InkButtonStyle())
            .disabled({
                if case .empty = model.payload { return true }
                return false
            }())
        }
    }

    private var liveProgressView: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text(model.isDelivered ? "EDITION DELIVERED" : "IN THE PRESS")
                    .eyebrowStyle()
                Spacer()
                Text(String(format: "%.1fs", model.elapsedSeconds))
                    .font(.system(size: 12, design: .monospaced))
                    .foregroundStyle(EInk.inkMuted)
            }

            if let data = model.liveCoverData, let img = Image(jpegOrPNGData: data) {
                HStack {
                    Spacer()
                    img
                        .resizable()
                        .scaledToFill()
                        .aspectRatio(3.0 / 4.0, contentMode: .fit)
                        .frame(width: 195)
                        .clipped()
                        .inkPrintFrame(borderWidth: 1.5, shadowOffset: 4)
                    Spacer()
                }
            } else if let title = model.draftTitle {
                VStack(alignment: .leading, spacing: 4) {
                    if let eyebrow = model.draftEyebrow {
                        Text(eyebrow).eyebrowStyle()
                    }
                    Text(title)
                        .font(.system(size: 20, weight: .bold, design: .serif))
                        .foregroundStyle(EInk.ink)
                    if let author = model.draftAuthor {
                        Text(author)
                            .font(.system(size: 14, design: .serif))
                            .italic()
                            .foregroundStyle(EInk.inkMid)
                    }
                }
            }

            if let idea = model.draftSketchIdea {
                HStack(spacing: 8) {
                    Rectangle().fill(EInk.ink).frame(width: 2)
                    Text("“\(idea)”")
                        .font(.system(size: 12.5, design: .serif))
                        .italic()
                        .foregroundStyle(EInk.inkMid)
                }
                .fixedSize(horizontal: false, vertical: true)
            }

            VStack(spacing: 0) {
                Divider().overlay(EInk.ruleSoft)
                ForEach(PipelineStage.allCases) { stage in
                    let isDone = model.completedStages.contains(stage)
                    let isActive = !isDone && model.isSending && model.currentStage == stage
                    HStack(spacing: 10) {
                        Text(stage.numberLabel)
                            .font(.system(size: 11, weight: .semibold, design: .monospaced))
                            .foregroundStyle(isDone || isActive ? EInk.ink : EInk.inkMuted)
                        VStack(alignment: .leading, spacing: 1) {
                            Text(stage.title)
                                .font(.system(size: 13, weight: .semibold))
                                .foregroundStyle(isDone || isActive ? EInk.ink : EInk.inkMuted)
                            Text(model.stepDetails[stage] ?? stage.defaultDetail)
                                .font(.system(size: 11.5))
                                .foregroundStyle(EInk.inkMuted)
                                .lineLimit(2)
                        }
                        Spacer()
                        if isDone {
                            Text("✓").font(.system(size: 13, weight: .bold)).foregroundStyle(EInk.ink)
                        } else if isActive {
                            ProgressView().controlSize(.small).tint(EInk.ink)
                        } else {
                            Text("○").font(.system(size: 11)).foregroundStyle(EInk.ruleSoft)
                        }
                    }
                    .padding(.vertical, 9)
                    Divider().overlay(EInk.ruleSoft)
                }
            }

            if let err = model.sendError {
                Text(err)
                    .font(.system(size: 13))
                    .foregroundStyle(EInk.ink)
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .inkPrintFrame(borderWidth: 1, background: EInk.paperSubtle)

                Button {
                    Task { await model.send() }
                } label: {
                    Text("Retry")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(InkButtonStyle())
            } else if model.isDelivered {
                VStack(spacing: 10) {
                    if let item = model.deliveredItem, item.hasEpub {
                        Button {
                            Task {
                                isPreparingEpub = true
                                defer { isPreparingEpub = false }
                                if let url = try? await model.downloadEpubURL(for: item) {
                                    epubShareItem = ShareableFileItem(url: url)
                                }
                            }
                        } label: {
                            HStack(spacing: 6) {
                                Image(systemName: "square.and.arrow.up")
                                Text(isPreparingEpub ? "Preparing .epub…" : "Share .epub (XTEINK / Files)")
                            }
                            .frame(maxWidth: .infinity)
                        }
                        .buttonStyle(InkButtonStyle(secondary: true))
                        .disabled(isPreparingEpub)
                    }

                    Button {
                        onDismiss()
                    } label: {
                        Text("✓ Delivered — Done")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(InkButtonStyle())
                }
            } else if model.isQueuedInCloud {
                VStack(spacing: 8) {
                    Text("Processing in the cloud — you can close this sheet now and watch your Dynamic Island or wait for the notification.")
                        .font(.system(size: 12))
                        .foregroundStyle(EInk.inkMid)
                        .multilineTextAlignment(.center)
                        .frame(maxWidth: .infinity)

                    Button {
                        onDismiss()
                    } label: {
                        Text("Done — Continue in Background")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(InkButtonStyle())
                }
            }
        }
    }
}
