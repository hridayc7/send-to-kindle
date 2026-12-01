import AuthenticationServices
import Foundation
import Observation

@MainActor
@Observable
final class PressViewModel {
    // Auth & Server config
    var serverBaseURL: String = KeychainStore.serverBaseURL
    var credential: AuthCredential?
    var isCheckingAuth: Bool = true
    var isUnlocked: Bool = false
    var currentUser: UserProfile?
    var usage: UsageQuota?
    var defaultCoverStyle: CoverMode = .sketch
    var kindleEmail: String = ""
    var senderEmail: String = "hridaychhabria7@gmail.com"
    var needsOnboarding: Bool = false
    var loginError: String?
    var isSigningIn: Bool = false
    var showSettings: Bool = false

    // Smart Input Bar
    var inputText: String = ""
    var coverMode: CoverMode = .sketch
    var attachedImageData: Data?
    var attachedImageName: String?
    var attachedImageMime: String = "image/jpeg"
    var sendError: String?

    // Live Sending & Cover Reveal Stage
    var isLiveStageVisible: Bool = false
    var isSending: Bool = false
    var isDelivered: Bool = false
    var currentStage: PipelineStage = .ingesting
    var completedStages: Set<PipelineStage> = []
    var elapsedSeconds: Double = 0
    var liveHeadline: String = "Preparing your edition…"
    var liveStageEyebrow: String = "IN THE PRESS"
    var draftEyebrow: String?
    var draftTitle: String?
    var draftAuthor: String?
    var draftBadge: String = "EDITION"
    var draftDomain: String = "inkstill"
    var draftSketchCaption: String = "Fetching source…"
    var draftHideSketchBox: Bool = false
    var sketchIdea: String?
    var liveCoverData: Data?
    var coverRevealTrigger: Int = 0
    var stepDetails: [PipelineStage: String] = [:]
    var deliveredMessage: String = "Delivered to Kindle"
    var lastDeliveredItem: ArchiveItem?

    // Archive Collection
    var archiveItems: [ArchiveItem] = []
    var isLoadingArchive: Bool = false
    var searchQuery: String = ""
    var activeCategory: ArchiveCategory = .all
    var selectedItem: ArchiveItem?

    private let client = KindleAPIClient()
    private let googleOAuth = GoogleOAuthCoordinator()
    private var timerTask: Task<Void, Never>?

    var filteredArchiveItems: [ArchiveItem] {
        let query = searchQuery.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return archiveItems.filter { item in
            if activeCategory != .all && item.category.uppercased() != activeCategory.rawValue {
                return false
            }
            if !query.isEmpty {
                let haystack = "\(item.title) \(item.author) \(item.domainLabel)".lowercased()
                if !haystack.contains(query) {
                    return false
                }
            }
            return true
        }
    }

    var inputModeHint: String {
        let trimmed = inputText.trimmingCharacters(in: .whitespacesAndNewlines)
        if attachedImageData != nil {
            return "Image attached · Optional title in box"
        } else if Self.looksLikeURL(trimmed) {
            return "Detected URL · Will fetch, format & send"
        } else if !trimmed.isEmpty {
            return "Detected raw text · Will format as EPUB"
        }
        return "Auto-detects URL, text, or image"
    }

    var canSubmit: Bool {
        !isSending && (attachedImageData != nil || !inputText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
    }

    static func looksLikeURL(_ value: String) -> Bool {
        let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty,
              trimmed.rangeOfCharacter(from: .whitespacesAndNewlines) == nil else {
            return false
        }
        let lower = trimmed.lowercased()
        return lower.hasPrefix("http://") || lower.hasPrefix("https://")
    }

    // MARK: - Auth Lifecycle

    func bootstrap() async {
        isCheckingAuth = true
        defer { isCheckingAuth = false }

        #if DEBUG
        let env = ProcessInfo.processInfo.environment
        if let screen = env["INKSTILL_PREVIEW_SCREEN"], !screen.isEmpty {
            await applyDebugPreview(screen: screen, apiKey: env["INKSTILL_PREVIEW_KEY"])
            return
        }
        #endif

        guard let savedCred = KeychainStore.loadCredential() else {
            isUnlocked = false
            return
        }

        do {
            let status = try await client.verifyAuth(baseURL: serverBaseURL, credential: savedCred)
            credential = savedCred
            applyAuthStatus(status)
            isUnlocked = true
            await loadArchive()
        } catch {
            isUnlocked = false
        }
    }

    func handleAppleSignInResult(_ result: Result<ASAuthorization, Error>) async {
        loginError = nil
        switch result {
        case .failure(let error):
            if let authErr = error as? ASAuthorizationError, authErr.code == .canceled {
                return
            }
            loginError = error.localizedDescription
        case .success(let auth):
            guard let appleCred = auth.credential as? ASAuthorizationAppleIDCredential,
                  let tokenData = appleCred.identityToken,
                  let identityToken = String(data: tokenData, encoding: .utf8) else {
                loginError = "Apple Sign-In did not return a valid identity token."
                return
            }

            let formatter = PersonNameComponentsFormatter()
            let fullName = appleCred.fullName.map { formatter.string(from: $0).trimmingCharacters(in: .whitespacesAndNewlines) }

            isSigningIn = true
            defer { isSigningIn = false }
            KeychainStore.serverBaseURL = serverBaseURL
            serverBaseURL = KeychainStore.serverBaseURL

            do {
                let resp = try await client.signInWithApple(
                    baseURL: serverBaseURL,
                    identityToken: identityToken,
                    fullName: fullName,
                    email: appleCred.email
                )
                try await finishOAuthSignIn(resp)
            } catch {
                loginError = error.localizedDescription
            }
        }
    }

    func signInWithGoogle() async {
        loginError = nil
        isSigningIn = true
        defer { isSigningIn = false }

        KeychainStore.serverBaseURL = serverBaseURL
        serverBaseURL = KeychainStore.serverBaseURL

        do {
            let idToken = try await googleOAuth.signIn()
            let resp = try await client.signInWithGoogle(baseURL: serverBaseURL, idToken: idToken)
            try await finishOAuthSignIn(resp)
        } catch let error as ASWebAuthenticationSessionError where error.code == .canceledLogin {
            return
        } catch {
            loginError = error.localizedDescription
        }
    }

    func unlockWithPassphrase(_ passphrase: String) async {
        let trimmed = passphrase.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }

        loginError = nil
        isSigningIn = true
        defer { isSigningIn = false }

        KeychainStore.serverBaseURL = serverBaseURL
        serverBaseURL = KeychainStore.serverBaseURL

        let cred = AuthCredential.apiKey(trimmed)
        do {
            let status = try await client.verifyAuth(baseURL: serverBaseURL, credential: cred)
            KeychainStore.saveAPIKey(trimmed)
            credential = cred
            applyAuthStatus(status)
            isUnlocked = true
            await loadArchive()
        } catch {
            loginError = error.localizedDescription
        }
    }

    private func finishOAuthSignIn(_ resp: AuthSessionResponse) async throws {
        guard let token = resp.token, !token.isEmpty else {
            throw KindleAPIError.serverError("Server did not return a session token.")
        }
        KeychainStore.saveSessionToken(token)
        credential = .bearerToken(token)
        applyUserProfile(resp.user, fallbackSender: resp.senderEmail)
        needsOnboarding = !(resp.user?.onboardingCompleted ?? false)
        isUnlocked = true
        await loadArchive()
    }

    private func applyAuthStatus(_ status: AuthStatusResponse) {
        applyUserProfile(status.user, fallbackSender: status.senderEmail, fallbackKindle: status.kindleEmail)
        if usage == nil, let statusUsage = status.usage {
            usage = statusUsage
        }
        if let style = status.coverStyle {
            let parsed = CoverMode.fromAPI(style)
            defaultCoverStyle = parsed
            coverMode = parsed
        }
        let onboarded = status.user?.onboardingCompleted ?? status.onboardingCompleted ?? true
        needsOnboarding = !onboarded
    }

    private func applyUserProfile(
        _ user: UserProfile?,
        fallbackSender: String? = nil,
        fallbackKindle: String? = nil
    ) {
        currentUser = user
        kindleEmail = user?.kindleEmail ?? fallbackKindle ?? ""
        if let sender = fallbackSender ?? user?.senderEmail, !sender.isEmpty {
            senderEmail = sender
        }
        if let userUsage = user?.usage {
            usage = userUsage
        }
        if let styleRaw = user?.coverStyle, !styleRaw.isEmpty {
            let parsed = CoverMode.fromAPI(styleRaw)
            defaultCoverStyle = parsed
            coverMode = parsed
        }
    }

    func refreshProfile() async {
        guard let credential else { return }
        do {
            let profile = try await client.fetchProfile(baseURL: serverBaseURL, credential: credential)
            applyUserProfile(profile)
        } catch {
            // Keep cached profile if transient error
        }
    }

    func saveKindleSettings(
        kindleEmail newEmail: String,
        coverStyle: CoverMode? = nil,
        completeOnboarding: Bool = true
    ) async throws {
        guard let credential else { throw KindleAPIError.unauthorized }
        let updated = try await client.updateProfile(
            baseURL: serverBaseURL,
            credential: credential,
            kindleEmail: newEmail.trimmingCharacters(in: .whitespacesAndNewlines),
            onboardingCompleted: completeOnboarding,
            coverStyle: coverStyle?.rawValue
        )
        applyUserProfile(updated)
        if completeOnboarding { needsOnboarding = false }
    }

    func saveDefaultCoverStyle(_ style: CoverMode) async throws {
        guard let credential else { throw KindleAPIError.unauthorized }
        let updated = try await client.updateProfile(
            baseURL: serverBaseURL,
            credential: credential,
            coverStyle: style.rawValue
        )
        applyUserProfile(updated)
    }

    func deleteAccount() async throws {
        guard let credential else { return }
        try await client.deleteAccount(baseURL: serverBaseURL, credential: credential)
        signOut()
    }

    func signOut() {
        KeychainStore.clearAllCredentials()
        credential = nil
        currentUser = nil
        usage = nil
        defaultCoverStyle = .sketch
        coverMode = .sketch
        kindleEmail = ""
        isUnlocked = false
        needsOnboarding = false
        showSettings = false
        isLiveStageVisible = false
        archiveItems = []
        selectedItem = nil
        stopTimer()
    }

    // MARK: - Archive Operations

    func loadArchive() async {
        guard isUnlocked, let credential else { return }
        isLoadingArchive = true
        defer { isLoadingArchive = false }

        do {
            archiveItems = try await client.fetchArchive(baseURL: serverBaseURL, credential: credential)
        } catch KindleAPIError.unauthorized {
            signOut()
        } catch {
            // Keep UI responsive on transient network hiccups
        }
    }

    func loadCoverData(for item: ArchiveItem) async -> Data? {
        if let cached = CoverMemoryCache.shared.data(forKey: item.id) {
            return cached
        }
        guard let coverPath = item.coverURL, let credential else { return nil }
        do {
            let data = try await client.fetchCoverData(baseURL: serverBaseURL, credential: credential, coverPath: coverPath)
            CoverMemoryCache.shared.setData(data, forKey: item.id)
            return data
        } catch {
            return nil
        }
    }

    func downloadEpubURL(for item: ArchiveItem) async throws -> URL {
        guard let epubPath = item.epubURL, let credential else {
            throw KindleAPIError.serverError("EPUB file is not available for this entry.")
        }
        return try await client.downloadEpubFile(
            baseURL: serverBaseURL,
            credential: credential,
            itemID: item.id,
            epubPath: epubPath,
            preferredFilename: item.epubFilename ?? "\(item.title).epub"
        )
    }

    func deleteItem(_ item: ArchiveItem) async {
        guard let credential else { return }
        do {
            try await client.deleteArchiveItem(baseURL: serverBaseURL, credential: credential, id: item.id)
            archiveItems.removeAll { $0.id == item.id }
            if selectedItem?.id == item.id {
                selectedItem = nil
            }
        } catch KindleAPIError.unauthorized {
            signOut()
        } catch {
            sendError = error.localizedDescription
        }
    }

    // MARK: - Image Attachment

    func attachImage(data: Data, name: String, mimeType: String = "image/jpeg") {
        attachedImageData = data
        attachedImageName = name
        attachedImageMime = mimeType
    }

    func clearAttachment() {
        attachedImageData = nil
        attachedImageName = nil
        attachedImageMime = "image/jpeg"
    }

    // MARK: - Send & Live Cover Streaming

    func submitCurrentInput() async {
        let trimmed = inputText.trimmingCharacters(in: .whitespacesAndNewlines)
        if let imgData = attachedImageData {
            await performSend(
                urlString: nil,
                text: nil,
                imageData: imgData,
                imageName: attachedImageName,
                imageMime: attachedImageMime,
                titleHint: trimmed.isEmpty ? nil : trimmed,
                mode: coverMode
            )
            return
        }

        guard !trimmed.isEmpty else { return }
        if Self.looksLikeURL(trimmed) {
            await performSend(urlString: trimmed, text: nil, imageData: nil, imageName: nil, imageMime: nil, titleHint: nil, mode: coverMode)
        } else {
            await performSend(urlString: nil, text: trimmed, imageData: nil, imageName: nil, imageMime: nil, titleHint: nil, mode: coverMode)
        }
    }

    func resendItem(_ item: ArchiveItem) async {
        guard let url = item.sourceURL, !url.isEmpty else { return }
        selectedItem = nil
        await performSend(urlString: url, text: nil, imageData: nil, imageName: nil, imageMime: nil, titleHint: nil, mode: coverMode)
    }

    func dismissLiveStage() {
        isLiveStageVisible = false
    }

    private func resetLiveStage(mode: CoverMode) {
        isLiveStageVisible = true
        isSending = true
        isDelivered = false
        sendError = nil
        currentStage = .ingesting
        completedStages = []
        elapsedSeconds = 0
        liveStageEyebrow = "IN THE PRESS"
        liveHeadline = "Preparing your edition…"
        draftEyebrow = nil
        draftTitle = nil
        draftAuthor = nil
        draftBadge = "EDITION"
        draftDomain = "inkstill"
        draftSketchCaption = "Fetching source…"
        draftHideSketchBox = (mode == .none)
        sketchIdea = nil
        liveCoverData = nil
        lastDeliveredItem = nil
        deliveredMessage = kindleEmail.isEmpty ? "EPUB Ready" : "Delivered to Kindle"

        stepDetails = [
            .ingesting: PipelineStage.ingesting.defaultDetail,
            .formatting: PipelineStage.formatting.defaultDetail,
            .sketching: mode == .none
                ? "Skipped (no cover selected)"
                : (mode == .minimal ? "Minimalist typography layout" : PipelineStage.sketching.defaultDetail),
            .delivering: kindleEmail.isEmpty ? "Binding EPUB for your shelf" : PipelineStage.delivering.defaultDetail,
        ]
    }

    private func setActiveStage(_ stage: PipelineStage) {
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

    private func performSend(
        urlString: String?,
        text: String?,
        imageData: Data?,
        imageName: String?,
        imageMime: String?,
        titleHint: String?,
        mode: CoverMode
    ) async {
        guard !isSending, let credential else { return }

        resetLiveStage(mode: mode)
        startTimer()

        var succeeded = false
        let stream = client.sendStream(
            baseURL: serverBaseURL,
            credential: credential,
            urlString: urlString,
            text: text,
            imageData: imageData,
            imageFilename: imageName,
            imageMimeType: imageMime,
            titleHint: titleHint,
            coverMode: mode
        )

        do {
            for try await event in stream {
                switch event {
                case .stage(let payload):
                    if let rawStage = payload.stage, let stage = PipelineStage(rawValue: rawStage) {
                        setActiveStage(stage)
                        if let msg = payload.message {
                            liveHeadline = msg
                            stepDetails[stage] = msg
                            draftSketchCaption = msg
                        }
                    }
                    if let method = payload.extractionMethod, !method.isEmpty {
                        stepDetails[.ingesting] = "Extracted via \(method)"
                    }

                case .metadata(let payload):
                    let cat = (payload.category ?? "ARTICLE").uppercased()
                    let mins = payload.readMinutes ?? 1
                    draftEyebrow = "\(cat) · \(mins) MIN READ"
                    draftTitle = payload.title ?? "Untitled"
                    draftAuthor = payload.author ?? "Unknown"
                    draftBadge = payload.badgeLabel ?? "WEB"
                    draftDomain = payload.domainLabel ?? "web"

                    let effectiveMode = payload.coverMode ?? mode.rawValue
                    draftHideSketchBox = (effectiveMode == "none")
                    if effectiveMode == "woodcut" {
                        draftSketchCaption = "Carving woodcut press cover…"
                    } else if effectiveMode == "ai" || effectiveMode == "sketch" {
                        draftSketchCaption = "Sketching fine-liner ink illustration…"
                    } else {
                        draftSketchCaption = "Composing Swiss Editorial cover…"
                    }

                    if (effectiveMode == "ai" || effectiveMode == "sketch" || effectiveMode == "woodcut"),
                       let idea = payload.coverSketchIdea, !idea.isEmpty {
                        sketchIdea = idea
                    }

                    stepDetails[.formatting] = "\(mins) min read · \(cat)"
                    let nextStage = PipelineStage(rawValue: payload.stage ?? "sketching") ?? .sketching
                    setActiveStage(nextStage)
                    liveHeadline = payload.message ?? "Illustrating cover…"
                    if nextStage == .sketching {
                        stepDetails[.sketching] = payload.message ?? "Generating 3:4 E-Ink cover…"
                    }

                case .cover(let payload):
                    if let jpegData = payload.decodedCoverData {
                        liveCoverData = jpegData
                        coverRevealTrigger += 1
                        stepDetails[.sketching] = "3:4 cover ready"
                    }
                    setActiveStage(.delivering)
                    liveHeadline = payload.message ?? "Binding EPUB…"
                    stepDetails[.delivering] = payload.message ?? "Delivering…"

                case .done(let payload):
                    stopTimer()
                    completedStages = Set(PipelineStage.allCases)
                    isDelivered = true
                    succeeded = true
                    let wasEmailed = payload.status == "sent"
                    liveStageEyebrow = wasEmailed ? "EDITION DELIVERED" : "EDITION READY"
                    liveHeadline = payload.item?.title ?? (wasEmailed ? "Delivered to Kindle" : "EPUB Ready")
                    deliveredMessage = wasEmailed ? "✓ Delivered to Kindle" : "✓ Ready to Share"
                    stepDetails[.delivering] = payload.message ?? deliveredMessage

                    if let updatedUsage = payload.usage {
                        usage = updatedUsage
                    }

                    if let item = payload.item {
                        if let coverData = payload.decodedCoverData ?? liveCoverData {
                            CoverMemoryCache.shared.setData(coverData, forKey: item.id)
                        }
                        lastDeliveredItem = item
                        archiveItems.removeAll { $0.id == item.id }
                        archiveItems.insert(item, at: 0)
                    }

                case .error(let detail):
                    stopTimer()
                    liveStageEyebrow = "DELIVERY FAILED"
                    liveHeadline = "Could not complete delivery"
                    sendError = detail
                }
            }

            if succeeded {
                inputText = ""
                clearAttachment()
            }
        } catch KindleAPIError.unauthorized {
            stopTimer()
            signOut()
        } catch {
            stopTimer()
            liveStageEyebrow = "DELIVERY FAILED"
            liveHeadline = "Could not complete delivery"
            sendError = error.localizedDescription
        }

        stopTimer()
        isSending = false
    }

    #if DEBUG
    private func applyDebugPreview(screen: String, apiKey: String?) async {
        let sampleUser = UserProfile(
            uid: "apple_preview",
            provider: "apple",
            email: "brother@icloud.com",
            displayName: "Brother",
            kindleEmail: screen == "onboarding" ? "" : "brother_kindle@kindle.com",
            onboardingCompleted: screen != "onboarding",
            senderEmail: "hridaychhabria7@gmail.com"
        )

        if screen == "signin" {
            isUnlocked = false
            return
        }

        if let key = apiKey, !key.isEmpty {
            let cred = AuthCredential.apiKey(key)
            credential = cred
            isUnlocked = true
            currentUser = sampleUser
            kindleEmail = sampleUser.kindleEmail
            senderEmail = sampleUser.senderEmail
            needsOnboarding = (screen == "onboarding")
            if screen != "onboarding" {
                await loadArchive()
            }
        } else {
            isUnlocked = true
            currentUser = sampleUser
            kindleEmail = sampleUser.kindleEmail
            senderEmail = sampleUser.senderEmail
            needsOnboarding = (screen == "onboarding")
        }

        if screen == "live" {
            inputText = "https://x.com/alexandr_wang/status/2124636606959345776"
            isLiveStageVisible = true
            isSending = true
            currentStage = .sketching
            completedStages = [.ingesting, .formatting]
            elapsedSeconds = 8.4
            liveStageEyebrow = "IN THE PRESS"
            liveHeadline = "Sketching xkcd-style cover illustration…"
            draftEyebrow = "ESSAY · 12 MIN READ"
            draftTitle = "Superintelligence Is Arriving"
            draftAuthor = "Alexandr Wang"
            draftBadge = "X ARTICLE"
            draftDomain = "x.com"
            draftSketchCaption = "Sketching fine-liner ink illustration…"
            sketchIdea = "A stick figure calmly adjusting a tiny sundial while an enormous clockwork skyline rises behind them."
            stepDetails = [
                .ingesting: "Extracted via fxtwitter",
                .formatting: "12 min read · ESSAY",
                .sketching: "Sketching xkcd-style cover illustration…",
                .delivering: "Sending to your Kindle inbox",
            ]
        } else if screen == "settings" {
            showSettings = true
        } else if screen == "detail" {
            if let first = archiveItems.first {
                selectedItem = first
            }
        }
    }
    #endif
}
