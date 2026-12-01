import Foundation

extension Notification.Name {
    static let inkStillOpenItem = Notification.Name("inkStillOpenItem")
}

#if os(iOS)
import ActivityKit
import UIKit
import UserNotifications

@MainActor
final class PushAndActivityManager: NSObject, UNUserNotificationCenterDelegate {
    static let shared = PushAndActivityManager()

    private let client = KindleAPIClient()
    private var serverBaseURL: String = KeychainStore.serverBaseURL
    private var credential: AuthCredential?
    private var lastDeviceToken: String = ""
    private var lastPushToStartToken: String = ""
    private var activeActivities: [String: Activity<InkStillPressAttributes>] = [:]
    private var observedActivityIDs: Set<String> = []
    private var startedPushToStartObserver = false
    private var startedActivityUpdatesObserver = false

    private override init() {
        super.init()
        UNUserNotificationCenter.current().delegate = self
    }

    private func effectiveCredential() -> AuthCredential? {
        credential ?? KeychainStore.loadCredential()
    }

    private func effectiveBaseURL() -> String {
        let base = serverBaseURL.trimmingCharacters(in: .whitespacesAndNewlines)
        return base.isEmpty ? KeychainStore.serverBaseURL : base
    }

    /// Called immediately at app launch (including silent background wakes from Push-to-Start)
    /// so remotely spawned Live Activities hand their per-activity pushToken back to Cloud Run.
    func startObservingLiveActivities() {
        observePushToStartTokensIfNeeded()

        for existing in Activity<InkStillPressAttributes>.activities {
            attachTokenObserver(to: existing)
        }

        guard !startedActivityUpdatesObserver else { return }
        startedActivityUpdatesObserver = true

        Task { [weak self] in
            for await activity in Activity<InkStillPressAttributes>.activityUpdates {
                await MainActor.run {
                    self?.attachTokenObserver(to: activity)
                }
            }
        }
    }

    func configure(baseURL: String, credential: AuthCredential) {
        self.serverBaseURL = baseURL
        self.credential = credential
        startObservingLiveActivities()
        requestNotificationPermissionAndRegister()
        Task {
            await syncStoredTokensIfReady()
            await reconcileActiveActivities()
        }
    }

    func clearSession() {
        credential = nil
    }

    func requestNotificationPermissionAndRegister() {
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge]) { granted, _ in
            guard granted else { return }
            DispatchQueue.main.async {
                UIApplication.shared.registerForRemoteNotifications()
            }
        }
    }

    func didRegisterForRemoteNotifications(deviceToken: Data) {
        let hex = deviceToken.map { String(format: "%02x", $0) }.joined()
        guard !hex.isEmpty else { return }
        lastDeviceToken = hex
        Task { await syncStoredTokensIfReady() }
    }

    private func observePushToStartTokensIfNeeded() {
        guard !startedPushToStartObserver else { return }
        startedPushToStartObserver = true

        if #available(iOS 17.2, *) {
            Task { [weak self] in
                for await tokenData in Activity<InkStillPressAttributes>.pushToStartTokenUpdates {
                    let hex = tokenData.map { String(format: "%02x", $0) }.joined()
                    guard !hex.isEmpty else { continue }
                    await MainActor.run {
                        self?.lastPushToStartToken = hex
                    }
                    await self?.syncStoredTokensIfReady()
                }
            }
        }
    }

    private func syncStoredTokensIfReady() async {
        guard let cred = effectiveCredential() else { return }
        guard !lastDeviceToken.isEmpty || !lastPushToStartToken.isEmpty else { return }
        try? await client.registerDeviceTokens(
            baseURL: effectiveBaseURL(),
            credential: cred,
            deviceToken: lastDeviceToken.isEmpty ? nil : lastDeviceToken,
            liveActivityStartToken: lastPushToStartToken.isEmpty ? nil : lastPushToStartToken
        )
    }

    private func attachTokenObserver(to activity: Activity<InkStillPressAttributes>) {
        let jobID = activity.attributes.jobID
        activeActivities[jobID] = activity

        guard !observedActivityIDs.contains(activity.id) else { return }
        observedActivityIDs.insert(activity.id)

        // Immediately upload current pushToken if iOS has already assigned one
        if let initialToken = activity.pushToken {
            let hex = initialToken.map { String(format: "%02x", $0) }.joined()
            if !hex.isEmpty {
                Task { await sendActivityToken(jobID: jobID, tokenHex: hex) }
            }
        }

        // Observe future pushToken updates (critical for Push-to-Start activities!)
        Task { [weak self] in
            for await tokenData in activity.pushTokenUpdates {
                let hex = tokenData.map { String(format: "%02x", $0) }.joined()
                guard !hex.isEmpty else { continue }
                await self?.sendActivityToken(jobID: jobID, tokenHex: hex)
            }
        }
    }

    private func sendActivityToken(jobID: String, tokenHex: String) async {
        guard let cred = effectiveCredential() else { return }
        let base = effectiveBaseURL()
        // Retry once quickly if transient network wake hiccup occurs
        for attempt in 0..<2 {
            do {
                try await client.attachLiveActivityToken(
                    baseURL: base,
                    credential: cred,
                    jobID: jobID,
                    token: tokenHex
                )
                return
            } catch {
                if attempt == 0 {
                    try? await Task.sleep(for: .milliseconds(600))
                }
            }
        }
    }

    /// Reconcile any active Live Activities against live Cloud Run job status on foreground return.
    func reconcileActiveActivities() async {
        guard let cred = effectiveCredential() else { return }
        let base = effectiveBaseURL()

        for activity in Activity<InkStillPressAttributes>.activities {
            let jobID = activity.attributes.jobID
            attachTokenObserver(to: activity)
            guard let status = try? await client.fetchJobStatus(
                baseURL: base,
                credential: cred,
                jobID: jobID
            ) else { continue }

            let displayTitle = status.title.isEmpty ? "InkStill Press" : status.title
            if status.status == "done" {
                let state = InkStillPressAttributes.ContentState(
                    stage: "delivering",
                    headline: status.headline.isEmpty ? "✓ Delivered" : status.headline,
                    title: displayTitle,
                    progress: 1.0,
                    isDelivered: true,
                    isFailed: false,
                    itemID: status.itemID
                )
                await activity.end(
                    .init(state: state, staleDate: nil),
                    dismissalPolicy: .after(Date().addingTimeInterval(30))
                )
                activeActivities.removeValue(forKey: jobID)
            } else if status.status == "failed" {
                let state = InkStillPressAttributes.ContentState(
                    stage: "delivering",
                    headline: status.errorDetail.isEmpty ? "Could not press edition" : status.errorDetail,
                    title: displayTitle,
                    progress: 0.0,
                    isDelivered: false,
                    isFailed: true,
                    itemID: ""
                )
                await activity.end(
                    .init(state: state, staleDate: nil),
                    dismissalPolicy: .after(Date().addingTimeInterval(20))
                )
                activeActivities.removeValue(forKey: jobID)
            } else {
                let state = InkStillPressAttributes.ContentState(
                    stage: status.stage,
                    headline: status.headline,
                    title: displayTitle,
                    progress: status.progress,
                    isDelivered: false,
                    isFailed: false,
                    itemID: ""
                )
                await activity.update(.init(state: state, staleDate: Date().addingTimeInterval(300)))
            }
        }
    }

    func startPressActivity(jobID: String, sourceLabel: String, title: String) {
        guard ActivityAuthorizationInfo().areActivitiesEnabled else { return }
        let attrs = InkStillPressAttributes(jobID: jobID, sourceLabel: sourceLabel)
        let state = InkStillPressAttributes.ContentState(
            stage: "ingesting",
            headline: "Queued in InkStill Press…",
            title: title.isEmpty ? "InkStill Press" : title,
            progress: 0.10,
            isDelivered: false,
            isFailed: false,
            itemID: ""
        )
        do {
            let activity = try Activity<InkStillPressAttributes>.request(
                attributes: attrs,
                content: .init(state: state, staleDate: Date().addingTimeInterval(300)),
                pushType: .token
            )
            attachTokenObserver(to: activity)
        } catch {
            // Live Activities may be unavailable on simulator or disabled by user
        }
    }

    func updatePressActivity(
        jobID: String,
        stage: String,
        headline: String,
        title: String,
        progress: Double
    ) {
        guard let activity = activeActivities[jobID] else { return }
        let state = InkStillPressAttributes.ContentState(
            stage: stage,
            headline: headline,
            title: title.isEmpty ? "InkStill Press" : title,
            progress: progress,
            isDelivered: false,
            isFailed: false,
            itemID: ""
        )
        Task {
            await activity.update(.init(state: state, staleDate: Date().addingTimeInterval(300)))
        }
    }

    func endPressActivity(
        jobID: String,
        title: String,
        headline: String,
        isDelivered: Bool,
        isFailed: Bool,
        itemID: String = ""
    ) {
        guard let activity = activeActivities.removeValue(forKey: jobID) else { return }
        let state = InkStillPressAttributes.ContentState(
            stage: "delivering",
            headline: headline,
            title: title.isEmpty ? "InkStill Press" : title,
            progress: isDelivered ? 1.0 : 0.0,
            isDelivered: isDelivered,
            isFailed: isFailed,
            itemID: itemID
        )
        Task {
            await activity.end(
                .init(state: state, staleDate: nil),
                dismissalPolicy: .after(Date().addingTimeInterval(120))
            )
        }
    }

    // MARK: - UNUserNotificationCenterDelegate

    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        willPresent notification: UNNotification
    ) async -> UNNotificationPresentationOptions {
        [.banner, .sound]
    }

    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        didReceive response: UNNotificationResponse
    ) async {
        let userInfo = response.notification.request.content.userInfo
        if let itemID = userInfo["item_id"] as? String, !itemID.isEmpty {
            await MainActor.run {
                NotificationCenter.default.post(
                    name: .inkStillOpenItem,
                    object: nil,
                    userInfo: ["item_id": itemID]
                )
            }
        }
    }
}

final class InkStillAppDelegate: NSObject, UIApplicationDelegate {
    func application(
        _ application: UIApplication,
        didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil
    ) -> Bool {
        Task { @MainActor in
            PushAndActivityManager.shared.startObservingLiveActivities()
        }
        return true
    }

    func application(
        _ application: UIApplication,
        didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data
    ) {
        Task { @MainActor in
            PushAndActivityManager.shared.didRegisterForRemoteNotifications(deviceToken: deviceToken)
        }
    }
}
#else
@MainActor
final class PushAndActivityManager {
    static let shared = PushAndActivityManager()
    func startObservingLiveActivities() {}
    func configure(baseURL: String, credential: AuthCredential) {}
    func clearSession() {}
    func reconcileActiveActivities() async {}
    func startPressActivity(jobID: String, sourceLabel: String, title: String) {}
    func updatePressActivity(jobID: String, stage: String, headline: String, title: String, progress: Double) {}
    func endPressActivity(jobID: String, title: String, headline: String, isDelivered: Bool, isFailed: Bool, itemID: String = "") {}
}
#endif
