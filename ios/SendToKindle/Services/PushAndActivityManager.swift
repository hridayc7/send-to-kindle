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
    private var serverBaseURL: String = KeychainStore.defaultServerURL
    private var credential: AuthCredential?
    private var lastDeviceToken: String = ""
    private var lastPushToStartToken: String = ""
    private var activeActivities: [String: Activity<InkStillPressAttributes>] = [:]
    private var startedPushToStartObserver = false

    private override init() {
        super.init()
        UNUserNotificationCenter.current().delegate = self
    }

    func configure(baseURL: String, credential: AuthCredential) {
        self.serverBaseURL = baseURL
        self.credential = credential
        requestNotificationPermissionAndRegister()
        observePushToStartTokensIfNeeded()
        Task { await syncStoredTokensIfReady() }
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
            Task {
                for await tokenData in Activity<InkStillPressAttributes>.pushToStartTokenUpdates {
                    let hex = tokenData.map { String(format: "%02x", $0) }.joined()
                    guard !hex.isEmpty else { continue }
                    await MainActor.run {
                        self.lastPushToStartToken = hex
                    }
                    await self.syncStoredTokensIfReady()
                }
            }
        }
    }

    private func syncStoredTokensIfReady() async {
        guard let credential else { return }
        guard !lastDeviceToken.isEmpty || !lastPushToStartToken.isEmpty else { return }
        try? await client.registerDeviceTokens(
            baseURL: serverBaseURL,
            credential: credential,
            deviceToken: lastDeviceToken.isEmpty ? nil : lastDeviceToken,
            liveActivityStartToken: lastPushToStartToken.isEmpty ? nil : lastPushToStartToken
        )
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
            activeActivities[jobID] = activity

            Task { [weak self] in
                for await tokenData in activity.pushTokenUpdates {
                    let hex = tokenData.map { String(format: "%02x", $0) }.joined()
                    guard !hex.isEmpty, let self, let cred = self.credential else { continue }
                    try? await self.client.attachLiveActivityToken(
                        baseURL: self.serverBaseURL,
                        credential: cred,
                        jobID: jobID,
                        token: hex
                    )
                }
            }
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
    func configure(baseURL: String, credential: AuthCredential) {}
    func clearSession() {}
    func startPressActivity(jobID: String, sourceLabel: String, title: String) {}
    func updatePressActivity(jobID: String, stage: String, headline: String, title: String, progress: Double) {}
    func endPressActivity(jobID: String, title: String, headline: String, isDelivered: Bool, isFailed: Bool, itemID: String = "") {}
}
#endif
