import Foundation

enum CoverMode: String, CaseIterable, Identifiable, Sendable {
    case ai
    case minimal
    case none

    var id: String { rawValue }

    var label: String {
        switch self {
        case .ai: return "AI Sketch"
        case .minimal: return "Typography"
        case .none: return "None"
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

struct UserProfile: Codable, Hashable, Sendable {
    let uid: String
    let provider: String
    let email: String
    let displayName: String
    let kindleEmail: String
    let onboardingCompleted: Bool
    let senderEmail: String

    init(
        uid: String,
        provider: String,
        email: String,
        displayName: String,
        kindleEmail: String,
        onboardingCompleted: Bool,
        senderEmail: String
    ) {
        self.uid = uid
        self.provider = provider
        self.email = email
        self.displayName = displayName
        self.kindleEmail = kindleEmail
        self.onboardingCompleted = onboardingCompleted
        self.senderEmail = senderEmail
    }

    enum CodingKeys: String, CodingKey {
        case uid
        case provider
        case email
        case displayName = "display_name"
        case kindleEmail = "kindle_email"
        case onboardingCompleted = "onboarding_completed"
        case senderEmail = "sender_email"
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
    let user: UserProfile?

    enum CodingKeys: String, CodingKey {
        case authenticated
        case kindleEmail = "kindle_email"
        case senderEmail = "sender_email"
        case onboardingCompleted = "onboarding_completed"
        case generateCovers = "generate_covers"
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
    let coverDataURL: String?

    enum CodingKeys: String, CodingKey {
        case status
        case message
        case item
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
