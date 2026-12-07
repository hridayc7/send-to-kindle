package com.hridayc.simpleink.data

import android.content.Context
import com.hridayc.simpleink.BuildConfig
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.io.File

/**
 * Local session + frame-0 library/profile cache (mirrors iOS KeychainStore + LocalLibraryCache).
 */
class SessionStore(context: Context) {
    private val appContext = context.applicationContext
    private val prefs = appContext.getSharedPreferences("simpleink_session_v1", Context.MODE_PRIVATE)
    private val cacheDir = File(appContext.cacheDir, "simpleink_cache")
    private val archiveCacheFile = File(cacheDir, "archive.json")
    private val profileCacheFile = File(cacheDir, "profile.json")

    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
    }

    val serverBaseUrl: String
        get() = prefs.getString(KEY_SERVER_URL, null)
            ?.trim()
            ?.trimEnd('/')
            ?.ifBlank { null }
            ?: BuildConfig.API_BASE_URL.trimEnd('/')

    fun loadToken(): String? =
        prefs.getString(KEY_SESSION_TOKEN, null)?.trim()?.ifBlank { null }

    fun saveToken(token: String) {
        prefs.edit().putString(KEY_SESSION_TOKEN, token.trim()).apply()
    }

    fun loadCachedProfile(): UserProfile? = runCatching {
        if (!profileCacheFile.exists()) return null
        json.decodeFromString<UserProfile>(profileCacheFile.readText())
    }.getOrNull()

    fun saveCachedProfile(profile: UserProfile) {
        runCatching {
            cacheDir.mkdirs()
            profileCacheFile.writeText(json.encodeToString(profile))
        }
    }

    fun loadCachedArchive(): List<ArchiveItem> = runCatching {
        if (!archiveCacheFile.exists()) return emptyList()
        json.decodeFromString<List<ArchiveItem>>(archiveCacheFile.readText())
    }.getOrDefault(emptyList())

    fun saveCachedArchive(items: List<ArchiveItem>) {
        runCatching {
            cacheDir.mkdirs()
            archiveCacheFile.writeText(json.encodeToString(items))
        }
    }

    fun clearAll() {
        prefs.edit().remove(KEY_SESSION_TOKEN).apply()
        runCatching { cacheDir.deleteRecursively() }
        runCatching { File(appContext.cacheDir, "epubs").deleteRecursively() }
    }

    companion object {
        private const val KEY_SESSION_TOKEN = "session_jwt"
        private const val KEY_SERVER_URL = "server_base_url"
    }
}
