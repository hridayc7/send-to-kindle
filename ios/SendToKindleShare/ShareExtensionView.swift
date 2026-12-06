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
    var hasAutoStarted: Bool = false

    // Shared Keychain auth (inherits Apple/Google session from SimpleInk app)
    var serverBaseURL: String = KeychainStore.serverBaseURL
    var credential: AuthCredential? = KeychainStore.loadCredential()
    var passphraseInput: String = ""
    var isUnlocking: Bool = false
    var authError: String?

    var isUnlocked: Bool { credential != nil }

    // Calm step-by-step generation state
    var isSending: Bool = false
    var isQueuedInCloud: Bool = false
    var isDelivered: Bool = false
    var sendError: String?
    var currentStage: PipelineStage = .ingesting
    var completedStages: Set<PipelineStage> = []
    var elapsedSeconds: Double = 0
    var headline: String = "Generating now"
    var draftTitle: String?
    var draftAuthor: String?
    var liveCoverData: Data?
    var deliveredItem: ArchiveItem?
    var stepDetails: [PipelineStage: String] = [:]

    private let client = KindleAPIClient()
    private var timerTask: Task<Void, Never>?

    var sourcePreviewLabel: String {
        switch payload {
        case .url(let u):
            if let host = URL(string: u)?.host { return host.replacingOccurrences(of: "www.", with: "") }
            return u
        case .text(let t):
            return String(t.prefix(64))
        case .image:
            return "Shared Screenshot"
        case .empty:
            return ""
        }
    }

    func extractAndAutoSend(from items: [NSExtensionItem]) async {
        guard !hasAutoStarted else { return }
        hasAutoStarted = true
        await extract(from: items)
        if isUnlocked {
            if case .empty = payload {
                sendError = "Nothing shareable was found in this item."
            } else {
                await send()
            }
        }
    }

    func extract(from items: [NSExtensionItem]) async {
        isExtracting = true
        defer { isExtracting = false }

        let providers = items.flatMap { $0.attachments ?? [] }

        for provider in providers where provider.hasItemConformingToTypeIdentifier(UTType.url.identifier) {
            if let urlString = await loadURLString(from: provider) {
                payload = .url(urlString)
                return
            }
        }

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
            if case .empty = payload {
                // nothing to auto-send
            } else {
                await send()
            }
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
        headline = "Connecting to SimpleInk…"
        draftTitle = nil
        draftAuthor = nil
        liveCoverData = nil
        deliveredItem = nil
        stepDetails = [
            .ingesting: PipelineStage.ingesting.defaultDetail,
            .formatting: PipelineStage.formatting.defaultDetail,
            .sketching: PipelineStage.sketching.defaultDetail,
            .delivering: PipelineStage.delivering.defaultDetail,
        ]

        startTimer()

        do {
            // Zero-input enqueue: coverMode = nil automatically uses the user's Profile default cover style!
            let queued = try await client.submitAsyncJob(
                baseURL: serverBaseURL,
                credential: credential,
                urlString: urlStr,
                text: textStr,
                imageData: imgData,
                imageFilename: imgName,
                imageMimeType: imgData != nil ? "image/jpeg" : nil,
                titleHint: nil,
                coverMode: nil
            )
            isQueuedInCloud = true
            UIImpactFeedbackGenerator(style: .light).impactOccurred()
            draftTitle = queued.title.isEmpty ? nil : queued.title
            headline = "Queued — safe to close anytime"
            stepDetails[.ingesting] = "Reading source…"

            // Poll calmly while sheet stays open so checkmarks tick & generated cover appears right here!
            let deadline = Date().addingTimeInterval(150)
            while Date() < deadline {
                try await Task.sleep(for: .milliseconds(1100))
                let status = try await client.fetchJobStatus(
                    baseURL: serverBaseURL,
                    credential: credential,
                    jobID: queued.jobID
                )
                if let st = PipelineStage(rawValue: status.stage) {
                    setActive(st)
                    if !status.headline.isEmpty {
                        stepDetails[st] = status.headline
                    }
                }
                if !status.title.isEmpty { draftTitle = status.title }
                if !status.author.isEmpty { draftAuthor = status.author }
                if !status.headline.isEmpty { headline = status.headline }

                if status.status == "done" {
                    stopTimer()
                    completedStages = Set(PipelineStage.allCases)
                    isDelivered = true
                    deliveredItem = status.item
                    headline = status.item?.title ?? (status.title.isEmpty ? "Book Ready" : status.title)
                    stepDetails[.delivering] = (status.item?.kindleEmail.isEmpty ?? true)
                        ? "Saved to your library"
                        : "Sent to your Kindle"
                    if let item = status.item, let coverPath = item.coverURL,
                       let data = try? await client.fetchCoverData(baseURL: serverBaseURL, credential: credential, coverPath: coverPath) {
                        liveCoverData = data
                        stepDetails[.sketching] = "Cover ready"
                    }
                    UINotificationFeedbackGenerator().notificationOccurred(.success)
                    break
                }
                if status.status == "failed" {
                    stopTimer()
                    sendError = status.errorDetail.isEmpty ? "Generation failed." : status.errorDetail
                    break
                }
            }
        } catch KindleAPIError.unauthorized {
            stopTimer()
            KeychainStore.clearAllCredentials()
            self.credential = nil
            authError = "Session expired. Open SimpleInk to sign in again."
        } catch {
            stopTimer()
            sendError = error.localizedDescription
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
                try? await Task.sleep(for: .milliseconds(250))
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

/// Zero-input, calm, auto-starting SimpleInk Share Sheet.
/// Immediately queues using the user's saved Profile cover style, ticks checkmarks live,
/// reveals the generated 3:4 cover right inside the sheet, and lets you close safely at any moment.
struct ShareExtensionView: View {
    let extensionItems: [NSExtensionItem]
    let onDismiss: () -> Void

    @State private var model = ShareExtensionModel()
    @State private var isPreparingEpub = false
    @State private var epubShareItem: ShareableFileItem?

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 16) {
                    if model.isExtracting {
                        VStack(spacing: 12) {
                            ProgressView().tint(.primary)
                            Text("Reading shared item…")
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                        }
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 56)
                    } else if !model.isUnlocked {
                        unlockCard
                    } else {
                        seamlessProgressView
                    }
                }
                .padding(16)
            }
            .background(EInk.groupedBackground)
            .navigationTitle("SimpleInk")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(model.isDelivered ? "Done" : "Close") {
                        onDismiss()
                    }
                }
            }
        }
        .tint(.primary)
        .sheet(item: $epubShareItem) { file in
            ActivityShareSheet(fileURL: file.url)
                .presentationDetents([.medium, .large])
        }
        .task {
            await model.extractAndAutoSend(from: extensionItems)
        }
    }

    private var unlockCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Sign In Required", systemImage: "person.crop.circle.badge.exclamationmark")
                .font(.headline)
            Text("Open the SimpleInk app once to sign in with Apple or Google — sharing will start automatically next time.")
                .font(.subheadline)
                .foregroundStyle(.secondary)

            HStack(spacing: 8) {
                SecureField("Or enter passphrase…", text: $model.passphraseInput)
                    .textFieldStyle(.roundedBorder)
                    .onSubmit { Task { await model.unlock() } }

                Button(model.isUnlocking ? "…" : "Unlock") {
                    Task { await model.unlock() }
                }
                .font(.subheadline.weight(.semibold))
                .padding(.horizontal, 14)
                .padding(.vertical, 8)
                .foregroundStyle(EInk.primaryButtonFg)
                .background(EInk.primaryButtonBg, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                .buttonStyle(.plain)
                .disabled(model.isUnlocking || model.passphraseInput.trimmingCharacters(in: .whitespaces).isEmpty)
            }

            if let err = model.authError {
                Text(err)
                    .font(.footnote)
                    .foregroundStyle(.red)
            }
        }
        .padding(16)
        .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
    }

    private var seamlessProgressView: some View {
        VStack(spacing: 16) {
            if let err = model.sendError {
                VStack(spacing: 12) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .font(.system(size: 32))
                        .foregroundStyle(.red)
                    Text("Could Not Send")
                        .font(.headline)
                    Text(err)
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                }
                .padding(20)
                .frame(maxWidth: .infinity)
                .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))

                Button {
                    Task { await model.send() }
                } label: {
                    Text("Try Again")
                        .font(.headline)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 14)
                        .foregroundStyle(EInk.primaryButtonFg)
                        .background(EInk.primaryButtonBg, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                }
                .buttonStyle(.plain)
            } else {
                // Header + Generated Cover Image (appears right here as soon as cover is ready!)
                VStack(spacing: 14) {
                    HStack {
                        Text(model.isDelivered ? "Ready" : "Generating now")
                            .font(.headline)
                        Spacer()
                        Text(String(format: "%.0fs", model.elapsedSeconds))
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(.secondary)
                    }

                    if let data = model.liveCoverData, let img = Image(jpegOrPNGData: data) {
                        img
                            .resizable()
                            .scaledToFill()
                            .aspectRatio(3.0 / 4.0, contentMode: .fit)
                            .frame(width: 156)
                            .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                            .overlay(
                                RoundedRectangle(cornerRadius: 10, style: .continuous)
                                    .stroke(EInk.cardBorder, lineWidth: 0.75)
                            )
                            .shadow(color: .black.opacity(0.14), radius: 8, y: 4)
                            .transition(.opacity.combined(with: .scale(scale: 0.96)))
                    }

                    if let title = model.draftTitle, !title.isEmpty {
                        VStack(spacing: 3) {
                            Text(title)
                                .font(.subheadline.weight(.semibold))
                                .multilineTextAlignment(.center)
                                .lineLimit(2)
                            if let author = model.draftAuthor, !author.isEmpty {
                                Text(author)
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                                    .lineLimit(1)
                            }
                        }
                    } else if !model.sourcePreviewLabel.isEmpty {
                        Text(model.sourcePreviewLabel)
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                            .truncationMode(.middle)
                    }

                    // Classic progressing 4-step checkmark checklist
                    PressStepChecklistView(
                        currentStage: model.currentStage,
                        completedStages: model.completedStages,
                        isSending: model.isSending,
                        stepDetails: model.stepDetails
                    )
                }
                .padding(18)
                .frame(maxWidth: .infinity)
                .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
                .animation(.easeOut(duration: 0.25), value: model.liveCoverData != nil)

                // Calm action footer
                if model.isDelivered {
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
                                Label(
                                    isPreparingEpub ? "Preparing .epub…" : "Share .epub (Kindle / Books / Files)",
                                    systemImage: "square.and.arrow.up"
                                )
                                .font(.subheadline.weight(.semibold))
                                .frame(maxWidth: .infinity)
                                .padding(.vertical, 13)
                                .foregroundStyle(.primary)
                                .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                            }
                            .buttonStyle(.plain)
                            .disabled(isPreparingEpub)
                        }

                        Button {
                            onDismiss()
                        } label: {
                            Text("Done")
                                .font(.headline)
                                .frame(maxWidth: .infinity)
                                .padding(.vertical, 14)
                                .foregroundStyle(EInk.primaryButtonFg)
                                .background(EInk.primaryButtonBg, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                        }
                        .buttonStyle(.plain)
                    }
                } else if model.isQueuedInCloud {
                    VStack(spacing: 10) {
                        Button {
                            onDismiss()
                        } label: {
                            VStack(spacing: 2) {
                                Text("Close — Continues in Background")
                                    .font(.headline)
                                Text("Generation will still complete & notify you")
                                    .font(.caption)
                                    .opacity(0.8)
                            }
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 13)
                            .foregroundStyle(EInk.primaryButtonFg)
                            .background(EInk.primaryButtonBg, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
        }
    }
}
