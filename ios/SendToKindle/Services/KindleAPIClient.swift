import Foundation

enum KindleAPIError: LocalizedError {
    case invalidURL
    case unauthorized
    case serverError(String)

    var errorDescription: String? {
        switch self {
        case .invalidURL:
            return "Invalid server URL."
        case .unauthorized:
            return "Session expired. Please sign in again."
        case .serverError(let msg):
            return msg
        }
    }
}

final class KindleAPIClient: Sendable {
    private let session: URLSession

    init() {
        let config = URLSessionConfiguration.default
        config.timeoutIntervalForRequest = 140
        config.timeoutIntervalForResource = 160
        self.session = URLSession(configuration: config)
    }

    private func makeURL(baseURL: String, path: String) throws -> URL {
        let cleanBase = baseURL.trimmingCharacters(in: .whitespacesAndNewlines)
            .trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(cleanBase)\(path)") else {
            throw KindleAPIError.invalidURL
        }
        return url
    }

    private func decodeDetail(from data: Data) -> String? {
        if let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let detail = obj["detail"] as? String {
            return detail
        }
        return nil
    }

    // MARK: - Auth & Account Endpoints

    func verifyAuth(baseURL: String, credential: AuthCredential) async throws -> AuthStatusResponse {
        let url = try makeURL(baseURL: baseURL, path: "/api/auth/status")
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        credential.apply(to: &req)

        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw KindleAPIError.serverError("No response from server.")
        }
        guard (200...299).contains(http.statusCode) else {
            throw KindleAPIError.serverError(decodeDetail(from: data) ?? "Server returned HTTP \(http.statusCode).")
        }
        let status = try JSONDecoder().decode(AuthStatusResponse.self, from: data)
        if !status.authenticated {
            throw KindleAPIError.unauthorized
        }
        return status
    }

    func signInWithApple(
        baseURL: String,
        identityToken: String,
        fullName: String?,
        email: String?
    ) async throws -> AuthSessionResponse {
        let url = try makeURL(baseURL: baseURL, path: "/api/auth/apple")
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        var payload: [String: Any] = ["identity_token": identityToken]
        if let fullName, !fullName.isEmpty { payload["full_name"] = fullName }
        if let email, !email.isEmpty { payload["email"] = email }
        req.httpBody = try JSONSerialization.data(withJSONObject: payload)

        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw KindleAPIError.serverError("No response from server.")
        }
        if http.statusCode == 401 {
            throw KindleAPIError.serverError(decodeDetail(from: data) ?? "Apple sign-in verification failed.")
        }
        guard (200...299).contains(http.statusCode) else {
            throw KindleAPIError.serverError(decodeDetail(from: data) ?? "Sign in failed (HTTP \(http.statusCode)).")
        }
        return try JSONDecoder().decode(AuthSessionResponse.self, from: data)
    }

    func signInWithGoogle(baseURL: String, idToken: String) async throws -> AuthSessionResponse {
        let url = try makeURL(baseURL: baseURL, path: "/api/auth/google")
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try JSONSerialization.data(withJSONObject: ["id_token": idToken])

        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw KindleAPIError.serverError("No response from server.")
        }
        if http.statusCode == 401 {
            throw KindleAPIError.serverError(decodeDetail(from: data) ?? "Google sign-in verification failed.")
        }
        guard (200...299).contains(http.statusCode) else {
            throw KindleAPIError.serverError(decodeDetail(from: data) ?? "Sign in failed (HTTP \(http.statusCode)).")
        }
        return try JSONDecoder().decode(AuthSessionResponse.self, from: data)
    }

    func fetchProfile(
        baseURL: String,
        credential: AuthCredential
    ) async throws -> UserProfile {
        let url = try makeURL(baseURL: baseURL, path: "/api/me")
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        credential.apply(to: &req)

        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw KindleAPIError.serverError("No response from server.")
        }
        if http.statusCode == 401 { throw KindleAPIError.unauthorized }
        guard (200...299).contains(http.statusCode) else {
            throw KindleAPIError.serverError(decodeDetail(from: data) ?? "Could not load profile.")
        }
        return try JSONDecoder().decode(UserProfile.self, from: data)
    }

    func updateProfile(
        baseURL: String,
        credential: AuthCredential,
        kindleEmail: String? = nil,
        displayName: String? = nil,
        onboardingCompleted: Bool? = nil,
        coverStyle: String? = nil
    ) async throws -> UserProfile {
        let url = try makeURL(baseURL: baseURL, path: "/api/me")
        var req = URLRequest(url: url)
        req.httpMethod = "PUT"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        credential.apply(to: &req)

        var payload: [String: Any] = [:]
        if let kindleEmail { payload["kindle_email"] = kindleEmail }
        if let displayName { payload["display_name"] = displayName }
        if let onboardingCompleted { payload["onboarding_completed"] = onboardingCompleted }
        if let coverStyle { payload["cover_style"] = coverStyle }
        req.httpBody = try JSONSerialization.data(withJSONObject: payload)

        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw KindleAPIError.serverError("No response from server.")
        }
        if http.statusCode == 401 { throw KindleAPIError.unauthorized }
        guard (200...299).contains(http.statusCode) else {
            throw KindleAPIError.serverError(decodeDetail(from: data) ?? "Could not save settings.")
        }
        return try JSONDecoder().decode(UserProfile.self, from: data)
    }

    func deleteAccount(baseURL: String, credential: AuthCredential) async throws {
        let url = try makeURL(baseURL: baseURL, path: "/api/me")
        var req = URLRequest(url: url)
        req.httpMethod = "DELETE"
        credential.apply(to: &req)

        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw KindleAPIError.serverError("No response from server.")
        }
        if http.statusCode == 401 { throw KindleAPIError.unauthorized }
        guard (200...299).contains(http.statusCode) else {
            throw KindleAPIError.serverError(decodeDetail(from: data) ?? "Could not delete account.")
        }
    }

    // MARK: - Push Registration & Fire-and-Forget Async Jobs

    func registerDeviceTokens(
        baseURL: String,
        credential: AuthCredential,
        deviceToken: String? = nil,
        liveActivityStartToken: String? = nil
    ) async throws {
        let url = try makeURL(baseURL: baseURL, path: "/api/devices/register")
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        credential.apply(to: &req)

        var payload: [String: Any] = [:]
        if let deviceToken, !deviceToken.isEmpty {
            payload["apns_device_token"] = deviceToken
        }
        if let liveActivityStartToken, !liveActivityStartToken.isEmpty {
            payload["live_activity_start_token"] = liveActivityStartToken
        }
        guard !payload.isEmpty else { return }
        req.httpBody = try JSONSerialization.data(withJSONObject: payload)
        _ = try await session.data(for: req)
    }

    func submitAsyncJob(
        baseURL: String,
        credential: AuthCredential,
        urlString: String?,
        text: String?,
        imageData: Data?,
        imageFilename: String?,
        imageMimeType: String?,
        titleHint: String?,
        coverMode: CoverMode? = nil
    ) async throws -> PressJobResponse {
        let url = try makeURL(baseURL: baseURL, path: "/api/jobs")
        let boundary = "InkStillJob-\(UUID().uuidString)"
        let body = buildMultipartBody(
            boundary: boundary,
            urlString: urlString,
            text: text,
            imageData: imageData,
            imageFilename: imageFilename,
            imageMimeType: imageMimeType,
            titleHint: titleHint,
            coverMode: coverMode
        )

        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        credential.apply(to: &req)
        req.httpBody = body

        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw KindleAPIError.serverError("No response from server.")
        }
        if http.statusCode == 401 { throw KindleAPIError.unauthorized }
        guard (200...299).contains(http.statusCode) else {
            throw KindleAPIError.serverError(decodeDetail(from: data) ?? "Could not queue press job (HTTP \(http.statusCode)).")
        }
        return try JSONDecoder().decode(PressJobResponse.self, from: data)
    }

    func attachLiveActivityToken(
        baseURL: String,
        credential: AuthCredential,
        jobID: String,
        token: String
    ) async throws {
        let url = try makeURL(baseURL: baseURL, path: "/api/jobs/\(jobID)/activity-token")
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        credential.apply(to: &req)
        req.httpBody = try JSONSerialization.data(withJSONObject: ["live_activity_token": token])
        _ = try await session.data(for: req)
    }

    func fetchJobStatus(
        baseURL: String,
        credential: AuthCredential,
        jobID: String
    ) async throws -> PressJobResponse {
        let url = try makeURL(baseURL: baseURL, path: "/api/jobs/\(jobID)")
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        credential.apply(to: &req)

        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw KindleAPIError.serverError("No response from server.")
        }
        if http.statusCode == 401 { throw KindleAPIError.unauthorized }
        guard (200...299).contains(http.statusCode) else {
            throw KindleAPIError.serverError(decodeDetail(from: data) ?? "Could not fetch job status.")
        }
        return try JSONDecoder().decode(PressJobResponse.self, from: data)
    }

    // MARK: - Archive Endpoints

    func fetchArchive(baseURL: String, credential: AuthCredential, limit: Int = 120) async throws -> [ArchiveItem] {
        let url = try makeURL(baseURL: baseURL, path: "/api/archive?limit=\(limit)")
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        credential.apply(to: &req)

        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw KindleAPIError.serverError("No response from server.")
        }
        if http.statusCode == 401 {
            throw KindleAPIError.unauthorized
        }
        guard (200...299).contains(http.statusCode) else {
            throw KindleAPIError.serverError(decodeDetail(from: data) ?? "Failed to load archive (HTTP \(http.statusCode)).")
        }
        return try JSONDecoder().decode(ArchiveListResponse.self, from: data).items
    }

    func fetchCoverData(baseURL: String, credential: AuthCredential, coverPath: String) async throws -> Data {
        let url = try makeURL(baseURL: baseURL, path: coverPath)
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        credential.apply(to: &req)

        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw KindleAPIError.serverError("Cover unavailable.")
        }
        return data
    }

    func downloadEpubFile(
        baseURL: String,
        credential: AuthCredential,
        itemID: String,
        epubPath: String,
        preferredFilename: String?
    ) async throws -> URL {
        let safeName = Self.cleanLocalFilename(preferredFilename ?? "\(itemID).epub")
        let cacheDir = FileManager.default.temporaryDirectory
            .appendingPathComponent("InkStillEPUBs", isDirectory: true)
            .appendingPathComponent(itemID, isDirectory: true)
        let destination = cacheDir.appendingPathComponent(safeName)

        if FileManager.default.fileExists(atPath: destination.path) {
            return destination
        }

        let url = try makeURL(baseURL: baseURL, path: epubPath)
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        credential.apply(to: &req)

        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw KindleAPIError.serverError("No response from server.")
        }
        if http.statusCode == 401 {
            throw KindleAPIError.unauthorized
        }
        guard (200...299).contains(http.statusCode) else {
            throw KindleAPIError.serverError(
                decodeDetail(from: data) ?? "EPUB file not available (HTTP \(http.statusCode))."
            )
        }

        try FileManager.default.createDirectory(at: cacheDir, withIntermediateDirectories: true)
        try data.write(to: destination, options: .atomic)
        return destination
    }

    private static func cleanLocalFilename(_ name: String) -> String {
        let forbidden = CharacterSet(charactersIn: "/:\\?%*|\"<>")
        let parts = name.components(separatedBy: forbidden).filter { !$0.isEmpty }
        var joined = parts.joined(separator: " ").trimmingCharacters(in: .whitespacesAndNewlines)
        if joined.isEmpty { joined = "InkStill Edition.epub" }
        if !joined.lowercased().hasSuffix(".epub") { joined += ".epub" }
        return joined
    }

    func deleteArchiveItem(baseURL: String, credential: AuthCredential, id: String) async throws {
        let encoded = id.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? id
        let url = try makeURL(baseURL: baseURL, path: "/api/archive/\(encoded)")
        var req = URLRequest(url: url)
        req.httpMethod = "DELETE"
        credential.apply(to: &req)

        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw KindleAPIError.serverError("No response from server.")
        }
        if http.statusCode == 401 {
            throw KindleAPIError.unauthorized
        }
        guard (200...299).contains(http.statusCode) || http.statusCode == 404 else {
            throw KindleAPIError.serverError(decodeDetail(from: data) ?? "Could not remove item.")
        }
    }

    // MARK: - SSE Send Stream

    func sendStream(
        baseURL: String,
        credential: AuthCredential,
        urlString: String?,
        text: String?,
        imageData: Data?,
        imageFilename: String?,
        imageMimeType: String?,
        titleHint: String?,
        coverMode: CoverMode
    ) -> AsyncThrowingStream<SendStreamEvent, Error> {
        AsyncThrowingStream { continuation in
            let task = Task {
                do {
                    let endpoint = try makeURL(baseURL: baseURL, path: "/api/send-stream")
                    let boundary = "Boundary-\(UUID().uuidString)"
                    var req = URLRequest(url: endpoint)
                    req.httpMethod = "POST"
                    credential.apply(to: &req)
                    req.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
                    req.setValue("text/event-stream", forHTTPHeaderField: "Accept")
                    req.httpBody = buildMultipartBody(
                        boundary: boundary,
                        urlString: urlString,
                        text: text,
                        imageData: imageData,
                        imageFilename: imageFilename,
                        imageMimeType: imageMimeType,
                        titleHint: titleHint,
                        coverMode: coverMode
                    )

                    let (bytes, response) = try await session.bytes(for: req)
                    guard let http = response as? HTTPURLResponse else {
                        throw KindleAPIError.serverError("No HTTP response received.")
                    }
                    if http.statusCode == 401 {
                        throw KindleAPIError.unauthorized
                    }
                    if !(200...299).contains(http.statusCode) {
                        var errData = Data()
                        for try await byte in bytes {
                            errData.append(byte)
                        }
                        throw KindleAPIError.serverError(
                            decodeDetail(from: errData) ?? "Server returned HTTP \(http.statusCode)."
                        )
                    }

                    var currentEvent = "message"
                    var dataBuffer: [String] = []
                    let decoder = JSONDecoder()

                    func flushFrame() {
                        guard !dataBuffer.isEmpty else { return }
                        let joined = dataBuffer.joined(separator: "\n")
                        dataBuffer.removeAll(keepingCapacity: true)
                        guard let jsonData = joined.data(using: .utf8) else { return }

                        switch currentEvent {
                        case "stage":
                            if let payload = try? decoder.decode(StagePayload.self, from: jsonData) {
                                continuation.yield(.stage(payload))
                            }
                        case "metadata":
                            if let payload = try? decoder.decode(MetadataPayload.self, from: jsonData) {
                                continuation.yield(.metadata(payload))
                            }
                        case "cover":
                            if let payload = try? decoder.decode(CoverPayload.self, from: jsonData) {
                                continuation.yield(.cover(payload))
                            }
                        case "done":
                            if let payload = try? decoder.decode(DonePayload.self, from: jsonData) {
                                continuation.yield(.done(payload))
                            }
                        case "error":
                            let payload = try? decoder.decode(StreamErrorPayload.self, from: jsonData)
                            continuation.yield(.error(payload?.detail ?? "Delivery failed."))
                        default:
                            break
                        }
                        currentEvent = "message"
                    }

                    var lineBytes: [UInt8] = []
                    for try await byte in bytes {
                        if byte == 0x0A {
                            if lineBytes.last == 0x0D { lineBytes.removeLast() }
                            let line = String(decoding: lineBytes, as: UTF8.self)
                            lineBytes.removeAll(keepingCapacity: true)

                            if line.isEmpty {
                                flushFrame()
                            } else if line.hasPrefix("event:") {
                                currentEvent = line.dropFirst(6).trimmingCharacters(in: .whitespaces)
                            } else if line.hasPrefix("data:") {
                                dataBuffer.append(line.dropFirst(5).trimmingCharacters(in: .whitespaces))
                            }
                        } else {
                            lineBytes.append(byte)
                        }
                    }
                    flushFrame()
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: error)
                }
            }

            continuation.onTermination = { _ in
                task.cancel()
            }
        }
    }

    private func buildMultipartBody(
        boundary: String,
        urlString: String?,
        text: String?,
        imageData: Data?,
        imageFilename: String?,
        imageMimeType: String?,
        titleHint: String?,
        coverMode: CoverMode?
    ) -> Data {
        var body = Data()
        func appendField(_ name: String, _ value: String) {
            body.append("--\(boundary)\r\n".data(using: .utf8)!)
            body.append("Content-Disposition: form-data; name=\"\(name)\"\r\n\r\n".data(using: .utf8)!)
            body.append("\(value)\r\n".data(using: .utf8)!)
        }

        if let urlString, !urlString.isEmpty { appendField("url", urlString) }
        if let text, !text.isEmpty { appendField("text", text) }
        if let titleHint, !titleHint.isEmpty { appendField("title", titleHint) }
        if let coverMode { appendField("cover", coverMode.rawValue) }

        if let imageData, !imageData.isEmpty {
            let filename = imageFilename ?? "screenshot.jpg"
            let mime = imageMimeType ?? "image/jpeg"
            body.append("--\(boundary)\r\n".data(using: .utf8)!)
            body.append("Content-Disposition: form-data; name=\"image\"; filename=\"\(filename)\"\r\n".data(using: .utf8)!)
            body.append("Content-Type: \(mime)\r\n\r\n".data(using: .utf8)!)
            body.append(imageData)
            body.append("\r\n".data(using: .utf8)!)
        }

        body.append("--\(boundary)--\r\n".data(using: .utf8)!)
        return body
    }
}

#if canImport(UIKit)
import UIKit
#elseif canImport(AppKit)
import AppKit
#endif

/// Thread-safe cover cache with RAM + Disk persistence (`Caches/SimpleInkCache/covers/`).
/// Pre-decodes UIImage/NSImage so Library covers render synchronously on frame 0 with zero flicker.
final class CoverMemoryCache: @unchecked Sendable {
    static let shared = CoverMemoryCache()
    private let dataCache = NSCache<NSString, NSData>()
    #if canImport(UIKit)
    private let imageCache = NSCache<NSString, UIImage>()
    #elseif canImport(AppKit)
    private let imageCache = NSCache<NSString, NSImage>()
    #endif
    private let ioQueue = DispatchQueue(label: "com.hridayc.simpleink.covercache", qos: .utility)

    private var coversDirectory: URL? {
        FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first?
            .appendingPathComponent("SimpleInkCache", isDirectory: true)
            .appendingPathComponent("covers", isDirectory: true)
    }

    private func diskURL(forKey key: String) -> URL? {
        let safe = key.replacingOccurrences(of: "/", with: "_")
        return coversDirectory?.appendingPathComponent("\(safe).jpg")
    }

    func data(forKey key: String) -> Data? {
        if let mem = dataCache.object(forKey: key as NSString) as Data? {
            return mem
        }
        if let url = diskURL(forKey: key), let diskData = try? Data(contentsOf: url) {
            dataCache.setObject(diskData as NSData, forKey: key as NSString)
            return diskData
        }
        return nil
    }

    #if canImport(UIKit)
    func image(forKey key: String) -> UIImage? {
        if let mem = imageCache.object(forKey: key as NSString) {
            return mem
        }
        if let diskData = data(forKey: key), let decoded = UIImage(data: diskData) {
            imageCache.setObject(decoded, forKey: key as NSString)
            return decoded
        }
        return nil
    }
    #elseif canImport(AppKit)
    func image(forKey key: String) -> NSImage? {
        if let mem = imageCache.object(forKey: key as NSString) {
            return mem
        }
        if let diskData = data(forKey: key), let decoded = NSImage(data: diskData) {
            imageCache.setObject(decoded, forKey: key as NSString)
            return decoded
        }
        return nil
    }
    #endif

    func setData(_ data: Data, forKey key: String) {
        dataCache.setObject(data as NSData, forKey: key as NSString)
        #if canImport(UIKit)
        if let decoded = UIImage(data: data) {
            imageCache.setObject(decoded, forKey: key as NSString)
        }
        #elseif canImport(AppKit)
        if let decoded = NSImage(data: data) {
            imageCache.setObject(decoded, forKey: key as NSString)
        }
        #endif

        guard let dir = coversDirectory, let fileURL = diskURL(forKey: key) else { return }
        ioQueue.async {
            try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            try? data.write(to: fileURL, options: .atomic)
        }
    }

    func clearAll() {
        dataCache.removeAllObjects()
        imageCache.removeAllObjects()
        if let dir = coversDirectory {
            ioQueue.async {
                try? FileManager.default.removeItem(at: dir)
            }
        }
    }
}

/// Lightweight local JSON cache for instant frame-0 Library & Profile rendering on app launch.
enum LocalLibraryCache {
    private static let ioQueue = DispatchQueue(label: "com.hridayc.simpleink.libcache", qos: .utility)

    private static var cacheRoot: URL? {
        FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first?
            .appendingPathComponent("SimpleInkCache", isDirectory: true)
    }

    private static var archiveURL: URL? { cacheRoot?.appendingPathComponent("archive.json") }
    private static var profileURL: URL? { cacheRoot?.appendingPathComponent("profile.json") }

    static func loadArchive() -> [ArchiveItem] {
        guard let url = archiveURL,
              let data = try? Data(contentsOf: url),
              let items = try? JSONDecoder().decode([ArchiveItem].self, from: data) else {
            return []
        }
        return items
    }

    static func saveArchive(_ items: [ArchiveItem]) {
        guard let root = cacheRoot, let url = archiveURL else { return }
        guard let data = try? JSONEncoder().encode(items) else { return }
        ioQueue.async {
            try? FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
            try? data.write(to: url, options: .atomic)
        }
    }

    static func loadProfile() -> UserProfile? {
        guard let url = profileURL,
              let data = try? Data(contentsOf: url),
              let profile = try? JSONDecoder().decode(UserProfile.self, from: data) else {
            return nil
        }
        return profile
    }

    static func saveProfile(_ profile: UserProfile) {
        guard let root = cacheRoot, let url = profileURL else { return }
        guard let data = try? JSONEncoder().encode(profile) else { return }
        ioQueue.async {
            try? FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
            try? data.write(to: url, options: .atomic)
        }
    }

    static func clearAll() {
        CoverMemoryCache.shared.clearAll()
        if let root = cacheRoot {
            ioQueue.async {
                try? FileManager.default.removeItem(at: root)
            }
        }
    }
}
