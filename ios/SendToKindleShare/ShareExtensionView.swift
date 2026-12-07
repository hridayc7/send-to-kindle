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

                    // Live 3:4 Cover Stage: animated ink-drawing canvas while generating,
                    // smoothly cross-fading into the final generated cover art on completion.
                    ZStack {
                        if let data = model.liveCoverData, let img = Image(jpegOrPNGData: data) {
                            img
                                .resizable()
                                .scaledToFill()
                                .frame(width: 156, height: 208)
                                .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                                .overlay(
                                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                                        .stroke(EInk.cardBorder, lineWidth: 0.75)
                                )
                                .shadow(color: .black.opacity(0.14), radius: 8, y: 4)
                                .transition(.opacity.combined(with: .scale(scale: 0.97)))
                        } else {
                            CoverDrawingCanvasView(
                                stage: model.currentStage,
                                title: model.draftTitle
                            )
                            .frame(width: 156, height: 208)
                            .transition(.opacity)
                        }
                    }
                    .animation(.spring(response: 0.45, dampingFraction: 0.85), value: model.liveCoverData != nil)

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

/// Editorial 3:4 book cover canvas with a live fountain-pen ink sketching animation
/// shown inside the Share Sheet while the cover is being illustrated.
private struct CoverDrawingCanvasView: View {
    let stage: PipelineStage
    let title: String?

    @Environment(\.colorScheme) private var colorScheme
    @State private var startDate: Date = .now

    private var paperColor: Color {
        colorScheme == .dark
            ? Color(red: 0.145, green: 0.142, blue: 0.138)
            : Color(red: 0.976, green: 0.969, blue: 0.953)
    }

    private var inkColor: Color {
        colorScheme == .dark
            ? Color(white: 0.90)
            : Color(red: 0.11, green: 0.11, blue: 0.12)
    }

    private var stageCaption: String {
        switch stage {
        case .ingesting: return "Reading source…"
        case .formatting: return "Typesetting…"
        case .sketching: return "Drawing cover…"
        case .delivering: return "Binding book…"
        }
    }

    /// Normalized polyline strokes (coordinates in 0...1 of inner illustration box)
    /// that draw an editorial open-book + rising sun + botanical horizon + hatching sketch.
    private static let sketchStrokes: [[CGPoint]] = [
        // 1. Inner editorial frame (clockwise)
        [
            CGPoint(x: 0.04, y: 0.04), CGPoint(x: 0.96, y: 0.04),
            CGPoint(x: 0.96, y: 0.96), CGPoint(x: 0.04, y: 0.96),
            CGPoint(x: 0.04, y: 0.04),
        ],
        // 2. Left curved page / rolling hill
        [
            CGPoint(x: 0.14, y: 0.68), CGPoint(x: 0.25, y: 0.61),
            CGPoint(x: 0.38, y: 0.60), CGPoint(x: 0.50, y: 0.66),
        ],
        // 3. Right curved page / rolling hill
        [
            CGPoint(x: 0.50, y: 0.66), CGPoint(x: 0.62, y: 0.60),
            CGPoint(x: 0.75, y: 0.61), CGPoint(x: 0.86, y: 0.68),
        ],
        // 4. Book base & spine crease
        [
            CGPoint(x: 0.14, y: 0.68), CGPoint(x: 0.14, y: 0.75),
            CGPoint(x: 0.50, y: 0.74), CGPoint(x: 0.86, y: 0.75),
            CGPoint(x: 0.86, y: 0.68),
        ],
        // 5. Center spine vertical line
        [
            CGPoint(x: 0.50, y: 0.66), CGPoint(x: 0.50, y: 0.74),
        ],
        // 6. Sun / moon medallion arc above the open book
        [
            CGPoint(x: 0.36, y: 0.44), CGPoint(x: 0.38, y: 0.34),
            CGPoint(x: 0.45, y: 0.28), CGPoint(x: 0.55, y: 0.28),
            CGPoint(x: 0.62, y: 0.34), CGPoint(x: 0.64, y: 0.44),
            CGPoint(x: 0.58, y: 0.52), CGPoint(x: 0.42, y: 0.52),
            CGPoint(x: 0.36, y: 0.44),
        ],
        // 7. Fountain-pen quill rising from center of book
        [
            CGPoint(x: 0.50, y: 0.64), CGPoint(x: 0.54, y: 0.52),
            CGPoint(x: 0.63, y: 0.38), CGPoint(x: 0.74, y: 0.23),
            CGPoint(x: 0.64, y: 0.26), CGPoint(x: 0.54, y: 0.39),
            CGPoint(x: 0.50, y: 0.64),
        ],
        // 8. Left horizon ink rays & hatching
        [
            CGPoint(x: 0.18, y: 0.46), CGPoint(x: 0.29, y: 0.46),
        ],
        [
            CGPoint(x: 0.22, y: 0.52), CGPoint(x: 0.32, y: 0.52),
        ],
        // 9. Right horizon ink rays & hatching
        [
            CGPoint(x: 0.71, y: 0.46), CGPoint(x: 0.82, y: 0.46),
        ],
        [
            CGPoint(x: 0.68, y: 0.52), CGPoint(x: 0.78, y: 0.52),
        ],
        // 10. Editorial title rule lines at bottom
        [
            CGPoint(x: 0.20, y: 0.83), CGPoint(x: 0.80, y: 0.83),
        ],
        [
            CGPoint(x: 0.30, y: 0.89), CGPoint(x: 0.70, y: 0.89),
        ],
    ]

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 60.0)) { timeline in
            let elapsed = timeline.date.timeIntervalSince(startDate)
            // 6.2s cycle: 0..4.6s actively drawing, 4.6..5.5s hold, 5.5..6.2s gentle paper wash reset
            let cycle = elapsed.truncatingRemainder(dividingBy: 6.2)
            let drawFraction = min(1.0, max(0.0, cycle / 4.6))
            let fadeAlpha: Double = cycle > 5.5 ? max(0.0, 1.0 - (cycle - 5.5) / 0.7) : 1.0
            let isPenActive = cycle < 4.6

            ZStack {
                // Archival paper base
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .fill(paperColor)

                // Subtle left book spine groove
                HStack(spacing: 0) {
                    Rectangle()
                        .fill(inkColor.opacity(0.06))
                        .frame(width: 9)
                    Rectangle()
                        .fill(inkColor.opacity(0.10))
                        .frame(width: 0.75)
                    Spacer()
                }
                .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))

                // Live animated ink strokes + gliding fountain-pen nib tip
                Canvas { context, size in
                    let padX: CGFloat = 16
                    let topPad: CGFloat = 24
                    let bottomPad: CGFloat = 34
                    let drawRect = CGRect(
                        x: padX + 4,
                        y: topPad,
                        width: size.width - (padX * 2) - 4,
                        height: size.height - topPad - bottomPad
                    )

                    let totalStrokes = Self.sketchStrokes.count
                    let scaledProgress = drawFraction * Double(totalStrokes)
                    var penTip: CGPoint?

                    for (index, rawPoints) in Self.sketchStrokes.enumerated() {
                        let localT = min(1.0, max(0.0, scaledProgress - Double(index)))
                        guard localT > 0 else { break }

                        let mapped = rawPoints.map { pt in
                            CGPoint(
                                x: drawRect.minX + pt.x * drawRect.width,
                                y: drawRect.minY + pt.y * drawRect.height
                            )
                        }

                        let (partialPath, tip) = Self.partialPolyline(points: mapped, progress: localT)
                        let lineWidth: CGFloat = index == 0 ? 1.0 : (index >= 7 ? 1.1 : 1.55)
                        let opacity: Double = (index == 0 ? 0.35 : 0.85) * fadeAlpha

                        context.stroke(
                            partialPath,
                            with: .color(inkColor.opacity(opacity)),
                            style: StrokeStyle(lineWidth: lineWidth, lineCap: .round, lineJoin: .round)
                        )

                        if localT < 1.0 {
                            penTip = tip
                        }
                    }

                    // Active fountain-pen ink tip & nib indicator
                    if isPenActive, let tip = penTip {
                        let haloRect = CGRect(x: tip.x - 7, y: tip.y - 7, width: 14, height: 14)
                        context.fill(
                            Path(ellipseIn: haloRect),
                            with: .color(inkColor.opacity(0.14 * fadeAlpha))
                        )
                        let dotRect = CGRect(x: tip.x - 2.6, y: tip.y - 2.6, width: 5.2, height: 5.2)
                        context.fill(
                            Path(ellipseIn: dotRect),
                            with: .color(inkColor.opacity(0.95 * fadeAlpha))
                        )

                        // Tilted fountain pen nib silhouette trailing up-right from active ink tip
                        var nib = Path()
                        nib.move(to: tip)
                        nib.addLine(to: CGPoint(x: tip.x + 11, y: tip.y - 16))
                        nib.addLine(to: CGPoint(x: tip.x + 16, y: tip.y - 11))
                        nib.closeSubpath()
                        context.fill(nib, with: .color(inkColor.opacity(0.88 * fadeAlpha)))
                    }
                }

                // Top micro editorial masthead + bottom live status caption
                VStack {
                    Text("SIMPLEINK EDITION")
                        .font(.system(size: 7.5, weight: .semibold, design: .serif))
                        .tracking(1.6)
                        .foregroundStyle(inkColor.opacity(0.42))
                        .padding(.top, 9)

                    Spacer()

                    HStack(spacing: 5) {
                        Image(systemName: "pencil.tip")
                            .font(.system(size: 9.5, weight: .semibold))
                        Text(stageCaption)
                            .font(.system(size: 10, weight: .medium))
                    }
                    .foregroundStyle(inkColor.opacity(0.68))
                    .padding(.horizontal, 9)
                    .padding(.vertical, 4)
                    .background(inkColor.opacity(0.07), in: Capsule())
                    .padding(.bottom, 9)
                }
            }
            .overlay(
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .stroke(EInk.cardBorder, lineWidth: 0.75)
            )
            .shadow(color: .black.opacity(0.10), radius: 8, y: 4)
        }
    }

    private static func partialPolyline(points: [CGPoint], progress: Double) -> (Path, CGPoint) {
        var path = Path()
        guard let first = points.first else { return (path, .zero) }
        path.move(to: first)
        guard points.count > 1 else { return (path, first) }

        var segmentLengths: [CGFloat] = []
        var totalLength: CGFloat = 0
        for i in 0..<(points.count - 1) {
            let dx = points[i + 1].x - points[i].x
            let dy = points[i + 1].y - points[i].y
            let len = hypot(dx, dy)
            segmentLengths.append(len)
            totalLength += len
        }

        let targetLength = totalLength * CGFloat(min(1.0, max(0.0, progress)))
        var remaining = targetLength
        var tip = first

        for i in 0..<(points.count - 1) {
            let segLen = segmentLengths[i]
            let p0 = points[i]
            let p1 = points[i + 1]
            if remaining >= segLen {
                path.addLine(to: p1)
                tip = p1
                remaining -= segLen
            } else if segLen > 0 {
                let ratio = remaining / segLen
                let interp = CGPoint(
                    x: p0.x + (p1.x - p0.x) * ratio,
                    y: p0.y + (p1.y - p0.y) * ratio
                )
                path.addLine(to: interp)
                tip = interp
                break
            }
        }
        return (path, tip)
    }
}
