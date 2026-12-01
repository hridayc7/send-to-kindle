import Foundation

enum CoverMode: String, CaseIterable, Identifiable, Codable, Sendable {
    case sketch
    case woodcut
    case minimal
    case none

    static let onboardingStyles: [CoverMode] = [.sketch, .woodcut, .minimal]

    var id: String { rawValue }

    var label: String {
        switch self {
        case .sketch: return "Ink Sketch"
        case .woodcut: return "Woodcut"
        case .minimal: return "Editorial"
        case .none: return "None"
        }
    }

    var displayTitle: String {
        switch self {
        case .sketch: return "Ink Sketch"
        case .woodcut: return "Woodcut Press"
        case .minimal: return "Swiss Editorial"
        case .none: return "No Cover"
        }
    }

    var shortDescription: String {
        switch self {
        case .sketch: return "Witty fine-liner pen metaphor"
        case .woodcut: return "Framed vintage engraving"
        case .minimal: return "Pure bold serif typography"
        case .none: return "Text only, no cover image"
        }
    }

    var usesAIArt: Bool {
        self == .sketch || self == .woodcut
    }

    static func fromAPI(_ raw: String?) -> CoverMode {
        switch (raw ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "woodcut": return .woodcut
        case "minimal": return .minimal
        case "none": return .none
        case "ai", "sketch": return .sketch
        default: return .sketch
        }
    }
}

enum PipelineStage: String, CaseIterable, Identifiable, Sendable {
    case ingesting
    case formatting
    case sketching
    case delivering

    var id: String { rawValue }

    var numberLabel: String {
        switch self {
        case .ingesting: return "01"
        case .formatting: return "02"
        case .sketching: return "03"
        case .delivering: return "04"
        }
    }

    var title: String {
        switch self {
        case .ingesting: return "Fetch & Extract"
        case .formatting: return "Format for Kindle"
        case .sketching: return "Illustrate Cover"
        case .delivering: return "Bind EPUB & Deliver"
        }
    }

    var defaultDetail: String {
        switch self {
        case .ingesting: return "Reading article content"
        case .formatting: return "Editorial Markdown & typography"
        case .sketching: return "Hand-drawn xkcd-style 3:4 cover"
        case .delivering: return "Sending to your Kindle inbox"
        }
    }

    var orderIndex: Int {
        switch self {
        case .ingesting: return 0
        case .formatting: return 1
        case .sketching: return 2
        case .delivering: return 3
        }
    }
}

enum ArchiveCategory: String, CaseIterable, Identifiable {
    case all = "ALL"
    case essay = "ESSAY"
    case guide = "GUIDE"
    case article = "ARTICLE"
    case thread = "THREAD"
    case notes = "NOTES"

    var id: String { rawValue }

    var label: String {
        switch self {
        case .all: return "All"
        case .essay: return "Essay"
        case .guide: return "Guide"
        case .article: return "Article"
        case .thread: return "Thread"
        case .notes: return "Notes"
        }
    }
}

struct UsageQuota: Codable, Hashable, Sendable {
    let dailyUsed: Int
    let dailyLimit: Int
    let monthlyUsed: Int
    let monthlyLimit: Int
    let totalBooks: Int
    let isUnlimited: Bool
    let plan: String

    init(
        dailyUsed: Int = 0,
        dailyLimit: Int = 5,
        monthlyUsed: Int = 0,
        monthlyLimit: Int = 20,
        totalBooks: Int = 0,
        isUnlimited: Bool = false,
        plan: String = "beta"
    ) {
        self.dailyUsed = dailyUsed
        self.dailyLimit = dailyLimit
        self.monthlyUsed = monthlyUsed
        self.monthlyLimit = monthlyLimit
        self.totalBooks = totalBooks
        self.isUnlimited = isUnlimited
        self.plan = plan
    }

    enum CodingKeys: String, CodingKey {
        case dailyUsed = "daily_used"
        case dailyLimit = "daily_limit"
        case monthlyUsed = "monthly_used"
        case monthlyLimit = "monthly_limit"
        case totalBooks = "total_books"
        case isUnlimited = "is_unlimited"
        case plan
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        dailyUsed = try c.decodeIfPresent(Int.self, forKey: .dailyUsed) ?? 0
        dailyLimit = try c.decodeIfPresent(Int.self, forKey: .dailyLimit) ?? 5
        monthlyUsed = try c.decodeIfPresent(Int.self, forKey: .monthlyUsed) ?? 0
        monthlyLimit = try c.decodeIfPresent(Int.self, forKey: .monthlyLimit) ?? 20
        totalBooks = try c.decodeIfPresent(Int.self, forKey: .totalBooks) ?? 0
        isUnlimited = try c.decodeIfPresent(Bool.self, forKey: .isUnlimited) ?? false
        plan = try c.decodeIfPresent(String.self, forKey: .plan) ?? (isUnlimited ? "owner" : "beta")
    }

    var dailyRemaining: Int {
        guard !isUnlimited, dailyLimit > 0 else { return Int.max }
        return max(0, dailyLimit - dailyUsed)
    }

    var monthlyRemaining: Int {
        guard !isUnlimited, monthlyLimit > 0 else { return Int.max }
        return max(0, monthlyLimit - monthlyUsed)
    }
}

struct UserProfile: Codable, Hashable, Sendable {
    let uid: String
    let provider: String
    let email: String
    let displayName: String
    let kindleEmail: String
    let onboardingCompleted: Bool
    let senderEmail: String
    let coverStyle: String
    let usage: UsageQuota?

    init(
        uid: String,
        provider: String,
        email: String,
        displayName: String,
        kindleEmail: String,
        onboardingCompleted: Bool,
        senderEmail: String,
        coverStyle: String = "sketch",
        usage: UsageQuota? = nil
    ) {
        self.uid = uid
        self.provider = provider
        self.email = email
        self.displayName = displayName
        self.kindleEmail = kindleEmail
        self.onboardingCompleted = onboardingCompleted
        self.senderEmail = senderEmail
        self.coverStyle = coverStyle
        self.usage = usage
    }

    enum CodingKeys: String, CodingKey {
        case uid
        case provider
        case email
        case displayName = "display_name"
        case kindleEmail = "kindle_email"
        case onboardingCompleted = "onboarding_completed"
        case senderEmail = "sender_email"
        case coverStyle = "cover_style"
        case usage
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        uid = try c.decode(String.self, forKey: .uid)
        provider = try c.decodeIfPresent(String.self, forKey: .provider) ?? "apple"
        email = try c.decodeIfPresent(String.self, forKey: .email) ?? ""
        displayName = try c.decodeIfPresent(String.self, forKey: .displayName) ?? ""
        kindleEmail = try c.decodeIfPresent(String.self, forKey: .kindleEmail) ?? ""
        onboardingCompleted = try c.decodeIfPresent(Bool.self, forKey: .onboardingCompleted) ?? false
        senderEmail = try c.decodeIfPresent(String.self, forKey: .senderEmail) ?? ""
        coverStyle = try c.decodeIfPresent(String.self, forKey: .coverStyle) ?? "sketch"
        usage = try c.decodeIfPresent(UsageQuota.self, forKey: .usage)
    }
}

struct AuthSessionResponse: Decodable, Sendable {
    let authenticated: Bool
    let token: String?
    let senderEmail: String?
    let user: UserProfile?

    enum CodingKeys: String, CodingKey {
        case authenticated
        case token
        case senderEmail = "sender_email"
        case user
    }
}

struct AuthStatusResponse: Decodable, Sendable {
    let authenticated: Bool
    let kindleEmail: String?
    let senderEmail: String?
    let onboardingCompleted: Bool?
    let generateCovers: Bool?
    let coverStyle: String?
    let usage: UsageQuota?
    let user: UserProfile?

    enum CodingKeys: String, CodingKey {
        case authenticated
        case kindleEmail = "kindle_email"
        case senderEmail = "sender_email"
        case onboardingCompleted = "onboarding_completed"
        case generateCovers = "generate_covers"
        case coverStyle = "cover_style"
        case usage
        case user
    }
}

struct ArchiveListResponse: Decodable, Sendable {
    let items: [ArchiveItem]
}

struct ArchiveItem: Identifiable, Codable, Hashable, Sendable {
    let id: String
    let title: String
    let author: String
    let category: String
    let summary: String
    let readMinutes: Int
    let sourceURL: String?
    let sourceType: String
    let domainLabel: String
    let badgeLabel: String
    let extractionMethod: String
    let coverEmbedded: Bool
    let coverSketchIdea: String
    let kindleEmail: String
    let sentAt: String
    let hasCover: Bool
    let coverURL: String?
    let hasEpub: Bool
    let epubFilename: String?
    let epubURL: String?

    enum CodingKeys: String, CodingKey {
        case id
        case title
        case author
        case category
        case summary
        case readMinutes = "read_minutes"
        case sourceURL = "source_url"
        case sourceType = "source_type"
        case domainLabel = "domain_label"
        case badgeLabel = "badge_label"
        case extractionMethod = "extraction_method"
        case coverEmbedded = "cover_embedded"
        case coverSketchIdea = "cover_sketch_idea"
        case kindleEmail = "kindle_email"
        case sentAt = "sent_at"
        case hasCover = "has_cover"
        case coverURL = "cover_url"
        case hasEpub = "has_epub"
        case epubFilename = "epub_filename"
        case epubURL = "epub_url"
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        title = try c.decode(String.self, forKey: .title)
        author = try c.decodeIfPresent(String.self, forKey: .author) ?? "Unknown"
        category = try c.decodeIfPresent(String.self, forKey: .category) ?? "ARTICLE"
        summary = try c.decodeIfPresent(String.self, forKey: .summary) ?? ""
        readMinutes = try c.decodeIfPresent(Int.self, forKey: .readMinutes) ?? 1
        sourceURL = try c.decodeIfPresent(String.self, forKey: .sourceURL)
        sourceType = try c.decodeIfPresent(String.self, forKey: .sourceType) ?? "url"
        domainLabel = try c.decodeIfPresent(String.self, forKey: .domainLabel) ?? "web"
        badgeLabel = try c.decodeIfPresent(String.self, forKey: .badgeLabel) ?? "WEB"
        extractionMethod = try c.decodeIfPresent(String.self, forKey: .extractionMethod) ?? ""
        coverEmbedded = try c.decodeIfPresent(Bool.self, forKey: .coverEmbedded) ?? false
        coverSketchIdea = try c.decodeIfPresent(String.self, forKey: .coverSketchIdea) ?? ""
        kindleEmail = try c.decodeIfPresent(String.self, forKey: .kindleEmail) ?? ""
        sentAt = try c.decodeIfPresent(String.self, forKey: .sentAt) ?? ""
        hasCover = try c.decodeIfPresent(Bool.self, forKey: .hasCover) ?? false
        coverURL = try c.decodeIfPresent(String.self, forKey: .coverURL)
        hasEpub = try c.decodeIfPresent(Bool.self, forKey: .hasEpub) ?? false
        epubFilename = try c.decodeIfPresent(String.self, forKey: .epubFilename)
        epubURL = try c.decodeIfPresent(String.self, forKey: .epubURL)
    }

    var parsedDate: Date? {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let d = formatter.date(from: sentAt) { return d }
        formatter.formatOptions = [.withInternetDateTime]
        return formatter.date(from: sentAt)
    }

    var shortDateLabel: String {
        guard let date = parsedDate else { return "" }
        return date.formatted(date: .abbreviated, time: .omitted)
    }

    var fullDateLabel: String {
        guard let date = parsedDate else { return sentAt }
        return date.formatted(date: .abbreviated, time: .shortened)
    }
}

// MARK: - SSE Stream Events

struct StagePayload: Decodable, Sendable {
    let stage: String?
    let message: String?
    let extractionMethod: String?

    enum CodingKeys: String, CodingKey {
        case stage
        case message
        case extractionMethod = "extraction_method"
    }
}

struct MetadataPayload: Decodable, Sendable {
    let stage: String?
    let message: String?
    let title: String?
    let author: String?
    let category: String?
    let readMinutes: Int?
    let domainLabel: String?
    let badgeLabel: String?
    let badgeKind: String?
    let coverSketchIdea: String?
    let coverMode: String?

    enum CodingKeys: String, CodingKey {
        case stage
        case message
        case title
        case author
        case category
        case readMinutes = "read_minutes"
        case domainLabel = "domain_label"
        case badgeLabel = "badge_label"
        case badgeKind = "badge_kind"
        case coverSketchIdea = "cover_sketch_idea"
        case coverMode = "cover_mode"
    }
}

struct CoverPayload: Decodable, Sendable {
    let stage: String?
    let message: String?
    let coverEmbedded: Bool?
    let coverDataURL: String?

    enum CodingKeys: String, CodingKey {
        case stage
        case message
        case coverEmbedded = "cover_embedded"
        case coverDataURL = "cover_data_url"
    }

    var decodedCoverData: Data? {
        guard let url = coverDataURL,
              let comma = url.firstIndex(of: ",") else { return nil }
        let base64 = String(url[url.index(after: comma)...])
        return Data(base64Encoded: base64)
    }
}

struct DonePayload: Decodable, Sendable {
    let status: String?
    let message: String?
    let item: ArchiveItem?
    let usage: UsageQuota?
    let coverDataURL: String?

    enum CodingKeys: String, CodingKey {
        case status
        case message
        case item
        case usage
        case coverDataURL = "cover_data_url"
    }

    var decodedCoverData: Data? {
        guard let url = coverDataURL,
              let comma = url.firstIndex(of: ",") else { return nil }
        let base64 = String(url[url.index(after: comma)...])
        return Data(base64Encoded: base64)
    }
}

struct StreamErrorPayload: Decodable, Sendable {
    let detail: String?
}

enum SendStreamEvent: Sendable {
    case stage(StagePayload)
    case metadata(MetadataPayload)
    case cover(CoverPayload)
    case done(DonePayload)
    case error(String)
}

// MARK: - Fire-and-Forget Async Press Jobs

struct PressJobResponse: Decodable, Sendable {
    let jobID: String
    let status: String
    let stage: String
    let progress: Double
    let headline: String
    let title: String
    let author: String
    let sourceURL: String?
    let coverMode: String?
    let errorDetail: String
    let itemID: String
    let item: ArchiveItem?
    let usage: UsageQuota?

    enum CodingKeys: String, CodingKey {
        case jobID = "job_id"
        case status
        case stage
        case progress
        case headline
        case title
        case author
        case sourceURL = "source_url"
        case coverMode = "cover_mode"
        case errorDetail = "error_detail"
        case itemID = "item_id"
        case item
        case usage
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        jobID = try c.decode(String.self, forKey: .jobID)
        status = try c.decodeIfPresent(String.self, forKey: .status) ?? "queued"
        stage = try c.decodeIfPresent(String.self, forKey: .stage) ?? "ingesting"
        progress = try c.decodeIfPresent(Double.self, forKey: .progress) ?? 0.1
        headline = try c.decodeIfPresent(String.self, forKey: .headline) ?? ""
        title = try c.decodeIfPresent(String.self, forKey: .title) ?? ""
        author = try c.decodeIfPresent(String.self, forKey: .author) ?? ""
        sourceURL = try c.decodeIfPresent(String.self, forKey: .sourceURL)
        coverMode = try c.decodeIfPresent(String.self, forKey: .coverMode)
        errorDetail = try c.decodeIfPresent(String.self, forKey: .errorDetail) ?? ""
        itemID = try c.decodeIfPresent(String.self, forKey: .itemID) ?? ""
        item = try c.decodeIfPresent(ArchiveItem.self, forKey: .item)
        usage = try c.decodeIfPresent(UsageQuota.self, forKey: .usage)
    }
}
