package com.hridayc.simpleink.data

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.File
import java.io.IOException
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

class UnauthorizedException(message: String = "Session expired. Please sign in again.") :
    IOException(message)

class SimpleInkApi(private val sessionStore: SessionStore) {
    private val json = Json {
        ignoreUnknownKeys = true
        isLenient = true
    }

    val okHttpClient: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(30, TimeUnit.SECONDS)
        .readTimeout(140, TimeUnit.SECONDS)
        .writeTimeout(140, TimeUnit.SECONDS)
        .build()

    private val jsonMediaType = "application/json; charset=utf-8".toMediaType()

    private fun url(path: String): String {
        val base = sessionStore.serverBaseUrl.trimEnd('/')
        val cleanPath = if (path.startsWith("/")) path else "/$path"
        return "$base$cleanPath"
    }

    private fun Request.Builder.withAuth(token: String? = sessionStore.loadToken()): Request.Builder {
        if (!token.isNullOrBlank()) {
            header("Authorization", "Bearer $token")
        }
        return this
    }

    private fun parseDetail(body: String): String? = runCatching {
        val obj = json.decodeFromString<JsonObject>(body)
        obj["detail"]?.jsonPrimitive?.content
    }.getOrNull()

    private fun executeJson(request: Request): String {
        okHttpClient.newCall(request).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (resp.code == 401) {
                throw UnauthorizedException(parseDetail(body) ?: "Session expired. Please sign in again.")
            }
            if (!resp.isSuccessful) {
                throw IOException(parseDetail(body) ?: "Server returned HTTP ${resp.code}.")
            }
            return body
        }
    }

    // MARK: - Auth (Sign in with Google ONLY)

    suspend fun signInWithGoogle(idToken: String): AuthSessionResponse = withContext(Dispatchers.IO) {
        val payload = buildJsonObject {
            put("id_token", JsonPrimitive(idToken))
        }.toString()
        val req = Request.Builder()
            .url(url("/api/auth/google"))
            .post(payload.toRequestBody(jsonMediaType))
            .build()
        val body = executeJson(req)
        json.decodeFromString<AuthSessionResponse>(body)
    }

    suspend fun verifyAuth(): AuthStatusResponse = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url(url("/api/auth/status"))
            .get()
            .withAuth()
            .build()
        val body = executeJson(req)
        val status = json.decodeFromString<AuthStatusResponse>(body)
        if (!status.authenticated) throw UnauthorizedException()
        status
    }

    // MARK: - Profile & Settings

    suspend fun fetchProfile(): UserProfile = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url(url("/api/me"))
            .get()
            .withAuth()
            .build()
        json.decodeFromString<UserProfile>(executeJson(req))
    }

    suspend fun updateProfile(
        kindleEmail: String? = null,
        coverStyle: CoverMode? = null,
        onboardingCompleted: Boolean? = null,
    ): UserProfile = withContext(Dispatchers.IO) {
        val payload = buildJsonObject {
            kindleEmail?.let { put("kindle_email", JsonPrimitive(it)) }
            coverStyle?.let { put("cover_style", JsonPrimitive(it.apiValue)) }
            onboardingCompleted?.let { put("onboarding_completed", JsonPrimitive(it)) }
        }.toString()
        val req = Request.Builder()
            .url(url("/api/me"))
            .put(payload.toRequestBody(jsonMediaType))
            .withAuth()
            .build()
        json.decodeFromString<UserProfile>(executeJson(req))
    }

    suspend fun deleteAccount(): Unit = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url(url("/api/me"))
            .delete()
            .withAuth()
            .build()
        executeJson(req)
    }

    // MARK: - Library Archive

    suspend fun fetchArchive(limit: Int = 120): List<ArchiveItem> = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url(url("/api/archive?limit=$limit"))
            .get()
            .withAuth()
            .build()
        json.decodeFromString<ArchiveListResponse>(executeJson(req)).items
    }

    suspend fun deleteArchiveItem(id: String): Unit = withContext(Dispatchers.IO) {
        val encoded = URLEncoder.encode(id, "UTF-8").replace("+", "%20")
        val req = Request.Builder()
            .url(url("/api/archive/$encoded"))
            .delete()
            .withAuth()
            .build()
        okHttpClient.newCall(req).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (resp.code == 401) throw UnauthorizedException()
            if (!resp.isSuccessful && resp.code != 404) {
                throw IOException(parseDetail(body) ?: "Could not delete item.")
            }
        }
    }

    suspend fun downloadEpub(context: Context, item: ArchiveItem): File = withContext(Dispatchers.IO) {
        val epubPath = item.epubURL ?: throw IOException("EPUB file unavailable.")
        val safeName = cleanFilename(item.epubFilename ?: "${item.title}.epub")
        val targetDir = File(File(context.cacheDir, "epubs"), item.id)
        val destination = File(targetDir, safeName)
        if (destination.exists() && destination.length() > 0L) {
            return@withContext destination
        }

        val req = Request.Builder()
            .url(url(epubPath))
            .get()
            .withAuth()
            .build()
        okHttpClient.newCall(req).execute().use { resp ->
            if (resp.code == 401) throw UnauthorizedException()
            if (!resp.isSuccessful) {
                throw IOException("EPUB download failed (HTTP ${resp.code}).")
            }
            val bytes = resp.body?.bytes() ?: throw IOException("Empty EPUB payload.")
            targetDir.mkdirs()
            destination.writeBytes(bytes)
            destination
        }
    }

    suspend fun fetchCoverBytes(coverPath: String): ByteArray = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url(url(coverPath))
            .get()
            .withAuth()
            .build()
        okHttpClient.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) throw IOException("Cover unavailable.")
            resp.body?.bytes() ?: throw IOException("Empty cover response.")
        }
    }

    // MARK: - Fire-and-Forget Async Jobs

    suspend fun submitAsyncJob(
        urlString: String? = null,
        text: String? = null,
        imageBytes: ByteArray? = null,
        imageFilename: String = "screenshot.jpg",
        imageMimeType: String = "image/jpeg",
        titleHint: String? = null,
        coverMode: CoverMode? = null,
    ): PressJobResponse = withContext(Dispatchers.IO) {
        val form = MultipartBody.Builder().setType(MultipartBody.FORM)
        if (!urlString.isNullOrBlank()) form.addFormDataPart("url", urlString.trim())
        if (!text.isNullOrBlank()) form.addFormDataPart("text", text.trim())
        if (!titleHint.isNullOrBlank()) form.addFormDataPart("title", titleHint.trim())
        if (coverMode != null) form.addFormDataPart("cover", coverMode.apiValue)
        if (imageBytes != null && imageBytes.isNotEmpty()) {
            form.addFormDataPart(
                "image",
                imageFilename,
                imageBytes.toRequestBody(imageMimeType.toMediaType()),
            )
        }
        val req = Request.Builder()
            .url(url("/api/jobs"))
            .post(form.build())
            .withAuth()
            .build()
        json.decodeFromString<PressJobResponse>(executeJson(req))
    }

    suspend fun fetchJobStatus(jobId: String): PressJobResponse = withContext(Dispatchers.IO) {
        val encoded = URLEncoder.encode(jobId, "UTF-8")
        val req = Request.Builder()
            .url(url("/api/jobs/$encoded"))
            .get()
            .withAuth()
            .build()
        json.decodeFromString<PressJobResponse>(executeJson(req))
    }

    fun resolveFullUrl(path: String): String =
        if (path.startsWith("http://") || path.startsWith("https://")) path else url(path)

    private fun cleanFilename(raw: String): String {
        val cleaned = raw.replace(Regex("[/:\\\\?%*|\"<>]"), " ").trim().ifBlank { "SimpleInk Edition" }
        return if (cleaned.lowercase().endsWith(".epub")) cleaned else "$cleaned.epub"
    }
}
