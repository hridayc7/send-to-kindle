package com.hridayc.simpleink.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

enum class CoverMode(
    val apiValue: String,
    val displayTitle: String,
    val shortDescription: String,
) {
    SKETCH("sketch", "Fine-Liner", "Editorial pen illustration"),
    WOODCUT("woodcut", "Woodcut", "Framed vintage engraving"),
    MINIMAL("minimal", "Editorial", "Pure bold serif typography"),
    NONE("none", "No Cover", "Text only, no cover image");

    companion object {
        val onboardingStyles = listOf(SKETCH, WOODCUT, MINIMAL)

        fun fromApi(raw: String?): CoverMode = when (raw?.trim()?.lowercase()) {
            "woodcut" -> WOODCUT
            "minimal" -> MINIMAL
            "none" -> NONE
            "ai", "sketch" -> SKETCH
            else -> SKETCH
        }
    }
}

enum class PipelineStage(
    val apiValue: String,
    val orderIndex: Int,
    val title: String,
    val defaultDetail: String,
) {
    INGESTING("ingesting", 0, "Fetch & Extract", "Reading article content"),
    FORMATTING("formatting", 1, "Format for Kindle", "Editorial Markdown & typography"),
    SKETCHING("sketching", 2, "Illustrate Cover", "Editorial 3:4 monochrome cover"),
    DELIVERING("delivering", 3, "Bind EPUB & Deliver", "Sending to your Kindle inbox");

    companion object {
        fun fromApi(raw: String?): PipelineStage? =
            entries.firstOrNull { it.apiValue == raw?.trim()?.lowercase() }
    }
}

enum class ArchiveCategory(val apiValue: String, val label: String) {
    ALL("ALL", "All"),
    ESSAY("ESSAY", "Essay"),
    GUIDE("GUIDE", "Guide"),
    ARTICLE("ARTICLE", "Article"),
    THREAD("THREAD", "Thread"),
    NOTES("NOTES", "Notes"),
}

@Serializable
data class UsageQuota(
    @SerialName("daily_used") val dailyUsed: Int = 0,
    @SerialName("daily_limit") val dailyLimit: Int = 5,
    @SerialName("monthly_used") val monthlyUsed: Int = 0,
    @SerialName("monthly_limit") val monthlyLimit: Int = 20,
    @SerialName("total_books") val totalBooks: Int = 0,
    @SerialName("is_unlimited") val isUnlimited: Boolean = false,
    val plan: String = "beta",
)

@Serializable
data class UserProfile(
    val uid: String = "",
    val provider: String = "google",
    val email: String = "",
    @SerialName("display_name") val displayName: String = "",
    @SerialName("kindle_email") val kindleEmail: String = "",
    @SerialName("onboarding_completed") val onboardingCompleted: Boolean = false,
    @SerialName("sender_email") val senderEmail: String = "",
    @SerialName("personal_sender_email") val personalSenderEmail: String = "",
    @SerialName("cover_style") val coverStyle: String = "sketch",
    val usage: UsageQuota? = null,
) {
    val effectiveSenderEmail: String
        get() = senderEmail.ifBlank { personalSenderEmail }
}

@Serializable
data class AuthSessionResponse(
    val authenticated: Boolean = false,
    val token: String? = null,
    @SerialName("sender_email") val senderEmail: String? = null,
    val user: UserProfile? = null,
)

@Serializable
data class AuthStatusResponse(
    val authenticated: Boolean = false,
    @SerialName("kindle_email") val kindleEmail: String? = null,
    @SerialName("sender_email") val senderEmail: String? = null,
    @SerialName("onboarding_completed") val onboardingCompleted: Boolean? = null,
    @SerialName("cover_style") val coverStyle: String? = null,
    val usage: UsageQuota? = null,
    val user: UserProfile? = null,
)

@Serializable
data class ArchiveListResponse(
    val items: List<ArchiveItem> = emptyList(),
)

@Serializable
data class ArchiveItem(
    val id: String = "",
    val title: String = "",
    val author: String = "",
    val category: String = "ARTICLE",
    val summary: String = "",
    @SerialName("read_minutes") val readMinutes: Int = 0,
    @SerialName("source_url") val sourceURL: String? = null,
    @SerialName("source_type") val sourceType: String = "url",
    @SerialName("domain_label") val domainLabel: String = "",
    @SerialName("badge_label") val badgeLabel: String = "",
    @SerialName("extraction_method") val extractionMethod: String = "",
    @SerialName("cover_embedded") val coverEmbedded: Boolean = false,
    @SerialName("cover_sketch_idea") val coverSketchIdea: String = "",
    @SerialName("kindle_email") val kindleEmail: String = "",
    @SerialName("sent_at") val sentAt: String = "",
    @SerialName("has_cover") val hasCover: Boolean = false,
    @SerialName("cover_url") val coverURL: String? = null,
    @SerialName("has_epub") val hasEpub: Boolean = false,
    @SerialName("epub_filename") val epubFilename: String? = null,
    @SerialName("epub_url") val epubURL: String? = null,
)

@Serializable
data class PressJobResponse(
    @SerialName("job_id") val jobId: String = "",
    val status: String = "queued",
    val stage: String = "ingesting",
    val progress: Double = 0.1,
    val headline: String = "",
    val title: String = "",
    val author: String = "",
    @SerialName("source_url") val sourceURL: String? = null,
    @SerialName("cover_mode") val coverMode: String? = null,
    @SerialName("error_detail") val errorDetail: String = "",
    @SerialName("item_id") val itemId: String = "",
    val item: ArchiveItem? = null,
    val usage: UsageQuota? = null,
)
