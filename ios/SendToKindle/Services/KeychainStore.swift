import Foundation
import Security

enum AuthCredential: Sendable {
    case bearerToken(String)
    case apiKey(String)

    func apply(to request: inout URLRequest) {
        switch self {
        case .bearerToken(let token):
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        case .apiKey(let key):
            request.setValue(key, forHTTPHeaderField: "X-API-Key")
        }
    }
}

enum KeychainStore {
    private static let service = "com.hridayc.inkpress"
    private static let sharedAccessGroup = "5D9A7BCSZ6.com.hridayc.inkpress"
    private static let bearerAccount = "session_jwt"
    private static let apiKeyAccount = "api_key"
    private static let serverURLDefaultsKey = "stk_server_base_url"

    static let defaultServerURL = "https://send-to-kindle-581792670014.us-west1.run.app"
    static let googleOAuthClientID = "581792670014-5vl81526jv24o4mf0jncn5kvsdu5dmi3.apps.googleusercontent.com"
    static let googleReversedClientID = "com.googleusercontent.apps.581792670014-5vl81526jv24o4mf0jncn5kvsdu5dmi3"

    static var serverBaseURL: String {
        get {
            let stored = UserDefaults.standard.string(forKey: serverURLDefaultsKey)?
                .trimmingCharacters(in: .whitespacesAndNewlines)
            return (stored?.isEmpty == false ? stored! : defaultServerURL)
        }
        set {
            let trimmed = newValue.trimmingCharacters(in: .whitespacesAndNewlines)
                .trimmingCharacters(in: CharacterSet(charactersIn: "/"))
            UserDefaults.standard.set(trimmed.isEmpty ? defaultServerURL : trimmed, forKey: serverURLDefaultsKey)
        }
    }

    // MARK: - Unified Credential Helpers (Shared Between Main App & Share Extension)

    static func saveSessionToken(_ token: String) {
        clearValue(account: apiKeyAccount)
        saveValue(token, account: bearerAccount)
    }

    static func saveAPIKey(_ key: String) {
        clearValue(account: bearerAccount)
        saveValue(key, account: apiKeyAccount)
    }

    static func loadCredential() -> AuthCredential? {
        if let jwt = loadValue(account: bearerAccount), !jwt.isEmpty {
            return .bearerToken(jwt)
        }
        if let key = loadValue(account: apiKeyAccount), !key.isEmpty {
            return .apiKey(key)
        }
        return nil
    }

    static func clearAllCredentials() {
        clearValue(account: bearerAccount)
        clearValue(account: apiKeyAccount)
    }

    // MARK: - Low-Level Keychain (Shared Access Group with Local Fallback)

    private static func saveValue(_ value: String, account: String) {
        let data = Data(value.utf8)
        clearValue(account: account)

        // Try shared Keychain access group first (shares sign-in automatically with Share Extension)
        var sharedAttrs: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecAttrAccessGroup as String: sharedAccessGroup,
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlock,
        ]
        let status = SecItemAdd(sharedAttrs as CFDictionary, nil)
        if status == errSecSuccess {
            return
        }

        // Fallback to default app Keychain (e.g., unsigned simulator builds)
        sharedAttrs.removeValue(forKey: kSecAttrAccessGroup as String)
        SecItemAdd(sharedAttrs as CFDictionary, nil)
    }

    private static func loadValue(account: String) -> String? {
        // 1. Check shared Keychain access group
        if let found = queryValue(account: account, accessGroup: sharedAccessGroup) {
            return found
        }
        // 2. Fallback to default app Keychain
        return queryValue(account: account, accessGroup: nil)
    }

    private static func queryValue(account: String, accessGroup: String?) -> String? {
        var query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        if let accessGroup {
            query[kSecAttrAccessGroup as String] = accessGroup
        }
        var result: AnyObject?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        guard status == errSecSuccess, let data = result as? Data else {
            return nil
        }
        return String(data: data, encoding: .utf8)
    }

    private static func clearValue(account: String) {
        let sharedQuery: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecAttrAccessGroup as String: sharedAccessGroup,
        ]
        SecItemDelete(sharedQuery as CFDictionary)

        let localQuery: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        SecItemDelete(localQuery as CFDictionary)
    }
}
