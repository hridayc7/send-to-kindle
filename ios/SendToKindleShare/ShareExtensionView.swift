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

    // Shared Keychain auth (inherits Apple/Google session from SimpleInk app)
    var serverBaseURL: String = KeychainStore.serverBaseURL
    var credential: AuthCredential? = KeychainStore.loadCredential()
    var passphraseInput: String = ""
    var isUnlocking: Bool = false
    var authError: String?

    var isUnlocked: Bool { credential != nil }

    // Async generation state
    var isSending: Bool = false
    var isQueuedInCloud: Bool = false
    var isDelivered: Bool = false
    var sendError: String?
    var currentStage: PipelineStage = .ingesting
    var elapsedSeconds: Double = 0
    var headline: String = "Generating now"
    var draftTitle: String?
    var liveCoverData: Data?
    var deliveredItem: ArchiveItem?

    private let client = KindleAPIClient()
    private var timerTask: Task<Void, Never>?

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
        elapsedSeconds = 0
        headline = "Sending to SimpleInk…"
        draftTitle = nil
        liveCoverData = nil
        deliveredItem = nil

        startTimer()

        do {
            // 1. Fire-and-forget enqueue (<200ms) -> Cloud Run & Cloud Tasks finish it even if sheet closes!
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
            draftTitle = queued.title.isEmpty ? nil : queued.title
            headline = "Formatting & creating your Kindle book…"

            // 2. If user keeps the Share Sheet open, quietly show completion!
            let deadline = Date().addingTimeInterval(150)
            while Date() < deadline {
                try await Task.sleep(for: .milliseconds(1300))
                let status = try await client.fetchJobStatus(
                    baseURL: serverBaseURL,
                    credential: credential,
                    jobID: queued.jobID
                )
                if let st = PipelineStage(rawValue: status.stage) {
                    currentStage = st
                }
                if !status.title.isEmpty { draftTitle = status.title }
                if !status.headline.isEmpty { headline = status.headline }

                if status.status == "done" {
                    stopTimer()
                    isDelivered = true
                    deliveredItem = status.item
                    headline = status.item?.title ?? (status.title.isEmpty ? "Book Ready" : status.title)
                    if let item = status.item, let coverPath = item.coverURL,
                       let data = try? await client.fetchCoverData(baseURL: serverBaseURL, credential: credential, coverPath: coverPath) {
                        liveCoverData = data
                    }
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

    var progressFraction: Double {
        if isDelivered { return 1.0 }
        switch currentStage {
        case .ingesting: return 0.22
        case .formatting: return 0.48
        case .sketching: return 0.74
        case .delivering: return 0.92
        }
    }

    private func startTimer() {
        stopTimer()
        let start = Date()
        timerTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(200))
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
    @State private var showCoverOptions = false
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
                    } else if model.isSending || model.isQueuedInCloud || model.isDelivered {
                        generatingNotificationView
                    } else {
                        composeView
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
            await model.extract(from: extensionItems)
        }
    }

    private var unlockCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Sign In Required", systemImage: "person.crop.circle.badge.exclamationmark")
                .font(.headline)
            Text("Open the SimpleInk app once to sign in with Apple or Google — sharing from any app will work automatically.")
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

    private var composeView: some View {
        VStack(spacing: 16) {
            // Shared content preview
            VStack(alignment: .leading, spacing: 8) {
                switch model.payload {
                case .url(let url):
                    Label("Shared Link", systemImage: "link")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(.secondary)
                    Text(url)
                        .font(.subheadline.monospaced())
                        .lineLimit(4)
                case .text(let text):
                    Label("Shared Text", systemImage: "doc.text")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(.secondary)
                    Text(text)
                        .font(.body)
                        .lineLimit(6)
                case .image(let data, _):
                    Label("Shared Image", systemImage: "photo")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(.secondary)
                    if let img = Image(jpegOrPNGData: data) {
                        img
                            .resizable()
                            .scaledToFit()
                            .frame(maxHeight: 190)
                            .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                    }
                case .empty:
                    Label("Nothing to Send", systemImage: "exclamationmark.circle")
                        .font(.subheadline.weight(.semibold))
                    Text("No link, text, or image could be read from this item.")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }
            }
            .padding(16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))

            // Compact collapsible cover style row
            VStack(alignment: .leading, spacing: 10) {
                Button {
                    withAnimation(.easeOut(duration: 0.2)) {
                        showCoverOptions.toggle()
                    }
                } label: {
                    HStack {
                        Label("Cover Style", systemImage: "book.closed")
                            .font(.subheadline.weight(.medium))
                            .foregroundStyle(.primary)
                        Spacer()
                        Text(model.coverMode.label)
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                        Image(systemName: showCoverOptions ? "chevron.up" : "chevron.down")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(.tertiary)
                    }
                }
                .buttonStyle(.plain)

                if showCoverOptions {
                    Picker("Cover Style", selection: $model.coverMode) {
                        ForEach(CoverMode.allCases) { mode in
                            Text(mode.label).tag(mode)
                        }
                    }
                    .pickerStyle(.segmented)
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 13)
            .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 14, style: .continuous))

            if let err = model.sendError {
                Text(err)
                    .font(.footnote)
                    .foregroundStyle(.red)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(12)
                    .background(Color.red.opacity(0.08), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
            }

            Button {
                Task { await model.send() }
            } label: {
                Label("Send to Kindle", systemImage: "paperplane.fill")
                    .font(.headline)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 15)
                    .foregroundStyle(EInk.primaryButtonFg)
                    .background(EInk.primaryButtonBg, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
            }
            .buttonStyle(.plain)
            .disabled({
                if case .empty = model.payload { return true }
                return false
            }())
        }
    }

    /// Clean, reassuring "Generating now" notification view with explicit safe-to-close button.
    private var generatingNotificationView: some View {
        VStack(spacing: 18) {
            if let err = model.sendError {
                VStack(spacing: 12) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .font(.system(size: 36))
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
            } else if model.isDelivered {
                VStack(spacing: 14) {
                    if let data = model.liveCoverData, let img = Image(jpegOrPNGData: data) {
                        img
                            .resizable()
                            .scaledToFill()
                            .aspectRatio(3.0 / 4.0, contentMode: .fit)
                            .frame(width: 150)
                            .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                            .overlay(
                                RoundedRectangle(cornerRadius: 10, style: .continuous)
                                    .stroke(EInk.cardBorder, lineWidth: 0.75)
                            )
                            .shadow(color: .black.opacity(0.14), radius: 8, y: 4)
                    } else {
                        Image(systemName: "checkmark.circle.fill")
                            .font(.system(size: 42))
                            .foregroundStyle(.green)
                    }

                    Text("Delivered to Kindle")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(.green)

                    Text(model.headline)
                        .font(.headline)
                        .multilineTextAlignment(.center)
                }
                .padding(20)
                .frame(maxWidth: .infinity)
                .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))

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
            } else {
                // Active "Generating now" notification card
                VStack(spacing: 14) {
                    ZStack {
                        Circle()
                            .fill(EInk.controlFill)
                            .frame(width: 60, height: 60)
                        Image(systemName: "bell.badge.fill")
                            .font(.system(size: 26))
                            .foregroundStyle(.primary)
                    }

                    VStack(spacing: 6) {
                        Text("Generating now")
                            .font(.title3.weight(.bold))

                        if let title = model.draftTitle, !title.isEmpty {
                            Text(title)
                                .font(.subheadline.weight(.medium))
                                .foregroundStyle(.primary)
                                .multilineTextAlignment(.center)
                                .lineLimit(2)
                        }

                        Text(model.headline)
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                            .multilineTextAlignment(.center)
                    }

                    ProgressView(value: model.progressFraction)
                        .tint(.primary)
                        .padding(.horizontal, 8)

                    Text("Generation will still complete if you close this — we'll send you a notification when your book is ready.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .padding(.top, 2)
                }
                .padding(22)
                .frame(maxWidth: .infinity)
                .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))

                if model.isQueuedInCloud {
                    Button {
                        onDismiss()
                    } label: {
                        VStack(spacing: 2) {
                            Text("Close — Continues in Background")
                                .font(.headline)
                            Text("Generation will still complete")
                                .font(.caption)
                                .opacity(0.85)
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
