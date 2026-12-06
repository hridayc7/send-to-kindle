import Foundation

extension Notification.Name {
    static let inkStillOpenItem = Notification.Name("inkStillOpenItem")
}

#if os(iOS)
import UIKit
import UserNotifications

/// Clean push-notification manager (no Live Activities / ActivityKit).
/// Requests alert permission, registers the APNs device token with SimpleInk Cloud Run,
/// and deep-links tapped completion notifications straight to the finished book.
@MainActor
final class PushAndActivityManager: NSObject, UNUserNotificationCenterDelegate {
    static let shared = PushAndActivityManager()

    private let client = KindleAPIClient()
    private var serverBaseURL: String = KeychainStore.serverBaseURL
    private var credential: AuthCredential?
    private var lastDeviceToken: String = ""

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

    func configure(baseURL: String, credential: AuthCredential) {
        self.serverBaseURL = baseURL
        self.credential = credential
        requestNotificationPermissionAndRegister()
        Task {
            await syncStoredTokensIfReady()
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

    private func syncStoredTokensIfReady() async {
        guard let cred = effectiveCredential(), !lastDeviceToken.isEmpty else { return }
        try? await client.registerDeviceTokens(
            baseURL: effectiveBaseURL(),
            credential: cred,
            deviceToken: lastDeviceToken,
            liveActivityStartToken: nil
        )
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
        _ = PushAndActivityManager.shared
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
    func configure(baseURL: String, credential: AuthCredential) {}
    func clearSession() {}
}
#endif
