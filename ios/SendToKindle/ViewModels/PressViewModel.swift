import AuthenticationServices
import Foundation
import Observation

enum AppTab: Hashable {
    case library
    case profile
    case search
}

@MainActor
@Observable
final class PressViewModel {
    // Navigation
    var selectedTab: AppTab = .library
    var showSendSheet: Bool = false

    // Auth & Server config
    var serverBaseURL: String = KeychainStore.serverBaseURL
    var credential: AuthCredential?
    var isCheckingAuth: Bool = false
    var isUnlocked: Bool = false
    var currentUser: UserProfile?
    var usage: UsageQuota?
    var defaultCoverStyle: CoverMode = .sketch
    var kindleEmail: String = ""
    var senderEmail: String = "hello@simpleink.app"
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
    var isQueuedInCloud: Bool = false
    var isDelivered: Bool = false
    var currentStage: PipelineStage = .ingesting
    var completedStages: Set<PipelineStage> = []
    var elapsedSeconds: Double = 0
    var liveHeadline: String = "Preparing your book…"
    var liveStageEyebrow: String = "GENERATING NOW"
    var draftEyebrow: String?
    var draftTitle: String?
    var draftAuthor: String?
    var draftBadge: String = "EDITION"
    var draftDomain: String = "simpleink"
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

    init() {
        // Instant optimistic frame-0 launch: hydrate saved Keychain session + disk Library/Profile
        // so SimpleInk opens in <50ms with zero splash spinner, then syncs silently in background.
        if let savedCred = KeychainStore.loadCredential() {
            credential = savedCred
            isUnlocked = true
            isCheckingAuth = false
            archiveItems = LocalLibraryCache.loadArchive()
            if let cachedProfile = LocalLibraryCache.loadProfile() {
                applyUserProfile(cachedProfile, persist: false)
                needsOnboarding = !cachedProfile.onboardingCompleted
            }
        } else {
            isUnlocked = false
            isCheckingAuth = false
        }
    }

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
        #if DEBUG
        let env = ProcessInfo.processInfo.environment
        if let screen = env["INKSTILL_PREVIEW_SCREEN"], !screen.isEmpty {
            await applyDebugPreview(screen: screen, apiKey: env["INKSTILL_PREVIEW_KEY"])
            return
        }
        #endif

        guard let savedCred = credential ?? KeychainStore.loadCredential() else {
            isUnlocked = false
            isCheckingAuth = false
            return
        }

        credential = savedCred
        isUnlocked = true
        isCheckingAuth = false
        PushAndActivityManager.shared.configure(baseURL: serverBaseURL, credential: savedCred)

        // Run auth verification and archive refresh IN PARALLEL without blocking the UI!
        async let authResult: Result<AuthStatusResponse, Error> = {
            do {
                return .success(try await client.verifyAuth(baseURL: serverBaseURL, credential: savedCred))
            } catch {
                return .failure(error)
            }
        }()

        async let archiveResult: Result<[ArchiveItem], Error> = {
            do {
                return .success(try await client.fetchArchive(baseURL: serverBaseURL, credential: savedCred))
            } catch {
                return .failure(error)
            }
        }()

        let (authRes, archRes) = await (authResult, archiveResult)

        switch authRes {
        case .success(let status):
            applyAuthStatus(status)
        case .failure(KindleAPIError.unauthorized):
            signOut()
            return
        case .failure:
            // Keep optimistic cached session alive on transient network / cold-start hiccups
            break
        }

        switch archRes {
        case .success(let items):
            archiveItems = items
            LocalLibraryCache.saveArchive(items)
        case .failure(KindleAPIError.unauthorized):
            signOut()
        case .failure:
            break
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
            PushAndActivityManager.shared.configure(baseURL: serverBaseURL, credential: cred)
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
        let cred = AuthCredential.bearerToken(token)
        credential = cred
        applyUserProfile(resp.user, fallbackSender: resp.senderEmail)
        needsOnboarding = !(resp.user?.onboardingCompleted ?? false)
        isUnlocked = true
        PushAndActivityManager.shared.configure(baseURL: serverBaseURL, credential: cred)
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
        fallbackKindle: String? = nil,
        persist: Bool = true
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
        if persist, let user {
            LocalLibraryCache.saveProfile(user)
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
        LocalLibraryCache.clearAll()
        PushAndActivityManager.shared.clearSession()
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
        if archiveItems.isEmpty {
            isLoadingArchive = true
        }
        defer { isLoadingArchive = false }

        do {
            let fetched = try await client.fetchArchive(baseURL: serverBaseURL, credential: credential)
            archiveItems = fetched
            LocalLibraryCache.saveArchive(fetched)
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
            LocalLibraryCache.saveArchive(archiveItems)
            if selectedItem?.id == item.id {
                selectedItem = nil
            }
        } catch KindleAPIError.unauthorized {
            signOut()
        } catch {
            sendError = error.localizedDescription
        }
    }

    func deleteItems(ids: Set<String>) async {
        guard !ids.isEmpty else { return }
        let targets = archiveItems.filter { ids.contains($0.id) }
        for item in targets {
            await deleteItem(item)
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
        showSendSheet = true
        await performSend(urlString: url, text: nil, imageData: nil, imageName: nil, imageMime: nil, titleHint: nil, mode: coverMode)
    }

    func dismissLiveStage() {
        isLiveStageVisible = false
    }

    private func resetLiveStage(mode: CoverMode) {
        isLiveStageVisible = true
        isSending = true
        isQueuedInCloud = false
        isDelivered = false
        sendError = nil
        currentStage = .ingesting
        completedStages = []
        elapsedSeconds = 0
        liveStageEyebrow = "GENERATING NOW"
        liveHeadline = "Generating your book…"
        draftEyebrow = nil
        draftTitle = nil
        draftAuthor = nil
        draftBadge = "EDITION"
        draftDomain = "simpleink"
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

    func openBookByID(_ itemID: String) async {
        selectedTab = .library
        if let existing = archiveItems.first(where: { $0.id == itemID }) {
            selectedItem = existing
            return
        }
        await loadArchive()
        if let loaded = archiveItems.first(where: { $0.id == itemID }) {
            selectedItem = loaded
        }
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

        do {
            // 1. Fire-and-forget enqueue on Cloud Run / Cloud Tasks (<200ms)
            let queued = try await client.submitAsyncJob(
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
            if let updatedUsage = queued.usage {
                usage = updatedUsage
            }

            // Clear input immediately — safe to close the app or lock phone!
            isQueuedInCloud = true
            inputText = ""
            clearAttachment()
            liveStageEyebrow = "GENERATING NOW"
            liveHeadline = queued.headline.isEmpty ? "Generating in SimpleInk…" : queued.headline

            // 2. Poll job status while foregrounded; if closed, Cloud Run finishes & sends push alert
            let deadline = Date().addingTimeInterval(150)
            while Date() < deadline {
                try await Task.sleep(for: .milliseconds(1400))
                let status = try await client.fetchJobStatus(
                    baseURL: serverBaseURL,
                    credential: credential,
                    jobID: queued.jobID
                )

                if let st = PipelineStage(rawValue: status.stage) {
                    setActiveStage(st)
                    stepDetails[st] = status.headline
                }
                if !status.title.isEmpty {
                    draftTitle = status.title
                }
                if !status.author.isEmpty {
                    draftAuthor = status.author
                }
                if !status.headline.isEmpty {
                    liveHeadline = status.headline
                    draftSketchCaption = status.headline
                }

                if status.status == "done" {
                    stopTimer()
                    completedStages = Set(PipelineStage.allCases)
                    isDelivered = true
                    let wasEmailed = !(status.item?.kindleEmail.isEmpty ?? true)
                    liveStageEyebrow = wasEmailed ? "DELIVERED" : "READY"
                    liveHeadline = status.item?.title ?? (status.title.isEmpty ? "Book Ready" : status.title)
                    deliveredMessage = wasEmailed ? "Delivered to Kindle" : "Ready to Share"
                    stepDetails[.delivering] = status.headline.isEmpty ? deliveredMessage : status.headline

                    if let item = status.item {
                        if let coverData = await loadCoverData(for: item) {
                            liveCoverData = coverData
                            coverRevealTrigger += 1
                            stepDetails[.sketching] = "3:4 cover ready"
                        }
                        lastDeliveredItem = item
                        archiveItems.removeAll { $0.id == item.id }
                        archiveItems.insert(item, at: 0)
                        LocalLibraryCache.saveArchive(archiveItems)
                    }

                    isSending = false
                    return
                }

                if status.status == "failed" {
                    stopTimer()
                    liveStageEyebrow = "DELIVERY FAILED"
                    liveHeadline = "Could not complete delivery"
                    sendError = status.errorDetail.isEmpty ? "Could not generate book." : status.errorDetail
                    await refreshProfile()
                    isSending = false
                    return
                }
            }

            // Still running in cloud after foreground wait — push notification will finish it
            stopTimer()
            liveStageEyebrow = "CONTINUING IN CLOUD"
            liveHeadline = "We'll send a notification when your book is ready."
            isSending = false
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
            liveHeadline = "Creating editorial fine-liner cover…"
            draftEyebrow = "ESSAY · 12 MIN READ"
            draftTitle = "Superintelligence Is Arriving"
            draftAuthor = "Alexandr Wang"
            draftBadge = "X ARTICLE"
            draftDomain = "x.com"
            draftSketchCaption = "Creating editorial fine-liner cover…"
            sketchIdea = "A brass sundial beside a rising clockwork skyline drawn with clean fine-liner pen strokes."
            stepDetails = [
                .ingesting: "Extracted via fxtwitter",
                .formatting: "12 min read · ESSAY",
                .sketching: "Creating editorial fine-liner cover…",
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
