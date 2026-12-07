package com.hridayc.simpleink.ui

import android.app.Application
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.browser.customtabs.CustomTabsIntent
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.FileProvider
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.hridayc.simpleink.auth.GoogleAuthHelper
import com.hridayc.simpleink.data.ArchiveCategory
import com.hridayc.simpleink.data.ArchiveItem
import com.hridayc.simpleink.data.CoverMode
import com.hridayc.simpleink.data.PipelineStage
import com.hridayc.simpleink.data.SessionStore
import com.hridayc.simpleink.data.SimpleInkApi
import com.hridayc.simpleink.data.UnauthorizedException
import com.hridayc.simpleink.data.UsageQuota
import com.hridayc.simpleink.data.UserProfile
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

class SimpleInkViewModel(application: Application) : AndroidViewModel(application) {
    val sessionStore = SessionStore(application)
    val api = SimpleInkApi(sessionStore)

    var isSignedIn by mutableStateOf(false)
        private set
    var isSigningIn by mutableStateOf(false)
        private set
    var loginError by mutableStateOf<String?>(null)
        private set

    var currentUser by mutableStateOf<UserProfile?>(null)
        private set
    var usage by mutableStateOf<UsageQuota?>(null)
        private set
    var archiveItems by mutableStateOf<List<ArchiveItem>>(emptyList())
        private set
    var isRefreshing by mutableStateOf(false)
        private set

    var selectedCategory by mutableStateOf(ArchiveCategory.ALL)
    var searchQuery by mutableStateOf("")
    var showOnboarding by mutableStateOf(false)
    var toastMessage by mutableStateOf<String?>(null)

    // In-app Send Sheet live state
    var isSending by mutableStateOf(false)
        private set
    var sendStage by mutableStateOf(PipelineStage.INGESTING)
        private set
    var completedStages by mutableStateOf<Set<PipelineStage>>(emptySet())
        private set
    var sendHeadline by mutableStateOf("")
        private set
    var sendDraftTitle by mutableStateOf<String?>(null)
        private set
    var sendLiveCoverBytes by mutableStateOf<ByteArray?>(null)
        private set
    var sendError by mutableStateOf<String?>(null)
        private set
    var sendDeliveredItem by mutableStateOf<ArchiveItem?>(null)
        private set

    val serverBaseUrl: String get() = sessionStore.serverBaseUrl
    val kindleEmail: String get() = currentUser?.kindleEmail.orEmpty()
    val senderEmail: String get() = currentUser?.effectiveSenderEmail.orEmpty()
    val defaultCoverStyle: CoverMode get() = CoverMode.fromApi(currentUser?.coverStyle)

    init {
        // Optimistic frame-0 launch from local cache (mirrors iOS LocalLibraryCache)
        val token = sessionStore.loadToken()
        if (!token.isNullOrBlank()) {
            isSignedIn = true
            sessionStore.loadCachedProfile()?.let { cached ->
                currentUser = cached
                usage = cached.usage
            }
            archiveItems = sessionStore.loadCachedArchive()
            viewModelScope.launch { refreshAllInBackground() }
        }
    }

    fun filteredArchiveItems(): List<ArchiveItem> {
        val cat = selectedCategory
        return if (cat == ArchiveCategory.ALL) {
            archiveItems
        } else {
            archiveItems.filter { it.category.equals(cat.apiValue, ignoreCase = true) }
        }
    }

    fun searchArchiveItems(query: String): List<ArchiveItem> {
        val q = query.trim().lowercase()
        if (q.isEmpty()) return archiveItems
        return archiveItems.filter { item ->
            item.title.lowercase().contains(q) ||
                item.author.lowercase().contains(q) ||
                item.domainLabel.lowercase().contains(q) ||
                item.category.lowercase().contains(q) ||
                item.summary.lowercase().contains(q)
        }
    }

    fun signInWithGoogle(activityContext: Context) {
        if (isSigningIn) return
        viewModelScope.launch {
            isSigningIn = true
            loginError = null
            try {
                val idToken = GoogleAuthHelper.requestGoogleIdToken(activityContext).getOrThrow()
                val resp = api.signInWithGoogle(idToken)
                val token = resp.token?.takeIf { it.isNotBlank() }
                    ?: throw IllegalStateException("Server did not return a session token.")
                sessionStore.saveToken(token)
                resp.user?.let { user ->
                    currentUser = user
                    usage = user.usage
                    sessionStore.saveCachedProfile(user)
                    showOnboarding = !user.onboardingCompleted && user.kindleEmail.isBlank()
                }
                isSignedIn = true
                refreshAllInBackground()
            } catch (exc: Exception) {
                loginError = exc.localizedMessage ?: "Sign in with Google failed."
            } finally {
                isSigningIn = false
            }
        }
    }

    suspend fun refreshAllInBackground() {
        if (!isSignedIn) return
        isRefreshing = true
        try {
            coroutineScope {
                val statusDeferred = async { runCatching { api.verifyAuth() } }
                val archiveDeferred = async { runCatching { api.fetchArchive() } }

                val statusRes = statusDeferred.await()
                val archiveRes = archiveDeferred.await()

                statusRes.exceptionOrNull()?.let { err ->
                    if (err is UnauthorizedException) {
                        handleUnauthorized()
                        return@coroutineScope
                    }
                }
                statusRes.getOrNull()?.let { status ->
                    status.user?.let { user ->
                        currentUser = user
                        usage = status.usage ?: user.usage
                        sessionStore.saveCachedProfile(user)
                    } ?: run {
                        usage = status.usage
                    }
                }

                archiveRes.exceptionOrNull()?.let { err ->
                    if (err is UnauthorizedException) {
                        handleUnauthorized()
                        return@coroutineScope
                    }
                }
                archiveRes.getOrNull()?.let { items ->
                    archiveItems = items
                    sessionStore.saveCachedArchive(items)
                }
            }
        } finally {
            isRefreshing = false
        }
    }

    fun refreshProfile() {
        viewModelScope.launch {
            runCatching { api.fetchProfile() }
                .onSuccess { user ->
                    currentUser = user
                    usage = user.usage
                    sessionStore.saveCachedProfile(user)
                }
                .onFailure { if (it is UnauthorizedException) handleUnauthorized() }
        }
    }

    fun triggerRefresh() {
        viewModelScope.launch { refreshAllInBackground() }
    }

    suspend fun saveDefaultCoverStyle(style: CoverMode): Result<Unit> = runCatching {
        val updated = api.updateProfile(coverStyle = style)
        currentUser = updated
        usage = updated.usage ?: usage
        sessionStore.saveCachedProfile(updated)
    }.onFailure { if (it is UnauthorizedException) handleUnauthorized() }

    suspend fun saveKindleSettings(
        kindleEmail: String,
        coverStyle: CoverMode = defaultCoverStyle,
        completeOnboarding: Boolean = true,
    ): Result<Unit> = runCatching {
        val updated = api.updateProfile(
            kindleEmail = kindleEmail.trim(),
            coverStyle = coverStyle,
            onboardingCompleted = completeOnboarding,
        )
        currentUser = updated
        usage = updated.usage ?: usage
        sessionStore.saveCachedProfile(updated)
        if (completeOnboarding) showOnboarding = false
    }.onFailure { if (it is UnauthorizedException) handleUnauthorized() }

    fun skipOnboarding() {
        showOnboarding = false
        viewModelScope.launch {
            runCatching { api.updateProfile(onboardingCompleted = true) }
                .onSuccess { user ->
                    currentUser = user
                    sessionStore.saveCachedProfile(user)
                }
        }
    }

    fun deleteItems(ids: Collection<String>) {
        val idSet = ids.toSet()
        if (idSet.isEmpty()) return
        // Optimistic UI removal
        val remaining = archiveItems.filterNot { it.id in idSet }
        archiveItems = remaining
        sessionStore.saveCachedArchive(remaining)

        viewModelScope.launch {
            for (id in idSet) {
                runCatching { api.deleteArchiveItem(id) }
                    .onFailure { if (it is UnauthorizedException) handleUnauthorized() }
            }
            refreshAllInBackground()
        }
    }

    fun resendItem(item: ArchiveItem) {
        val source = item.sourceURL
        if (source.isNullOrBlank()) {
            toastMessage = "Original source URL unavailable — use Share .epub instead."
            return
        }
        viewModelScope.launch {
            toastMessage = "Re-sending \"${item.title}\"…"
            runCatching {
                api.submitAsyncJob(
                    urlString = source,
                    titleHint = item.title,
                    coverMode = defaultCoverStyle,
                )
            }.onSuccess {
                toastMessage = "Queued \"${item.title}\" for Kindle."
            }.onFailure { err ->
                if (err is UnauthorizedException) handleUnauthorized()
                else toastMessage = err.localizedMessage ?: "Could not re-send book."
            }
        }
    }

    fun shareEpub(context: Context, item: ArchiveItem) {
        viewModelScope.launch {
            toastMessage = "Preparing .epub…"
            runCatching {
                val file = api.downloadEpub(context, item)
                val uri = FileProvider.getUriForFile(
                    context,
                    "${context.packageName}.fileprovider",
                    file,
                )
                val shareIntent = Intent(Intent.ACTION_SEND).apply {
                    type = "application/epub+zip"
                    putExtra(Intent.EXTRA_STREAM, uri)
                    putExtra(Intent.EXTRA_SUBJECT, item.title)
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
                context.startActivity(Intent.createChooser(shareIntent, "Share .epub"))
                toastMessage = null
            }.onFailure { err ->
                if (err is UnauthorizedException) handleUnauthorized()
                else toastMessage = err.localizedMessage ?: "Could not download .epub."
            }
        }
    }

    fun resetSendState() {
        isSending = false
        sendError = null
        sendHeadline = ""
        sendDraftTitle = null
        sendLiveCoverBytes = null
        sendDeliveredItem = null
        completedStages = emptySet()
        sendStage = PipelineStage.INGESTING
    }

    fun submitSendJob(
        rawInput: String,
        imageBytes: ByteArray? = null,
        titleHint: String? = null,
        coverMode: CoverMode = defaultCoverStyle,
    ) {
        if (isSending) return
        val trimmed = rawInput.trim()
        val isUrl = trimmed.startsWith("http://", ignoreCase = true) ||
            trimmed.startsWith("https://", ignoreCase = true)
        if (trimmed.isEmpty() && imageBytes == null) {
            sendError = "Paste a URL, text, or attach a screenshot first."
            return
        }

        viewModelScope.launch {
            isSending = true
            sendError = null
            sendDeliveredItem = null
            sendLiveCoverBytes = null
            sendStage = PipelineStage.INGESTING
            completedStages = emptySet()
            sendHeadline = "Connecting to SimpleInk…"
            sendDraftTitle = titleHint?.takeIf { it.isNotBlank() }

            try {
                val queued = api.submitAsyncJob(
                    urlString = if (isUrl) trimmed else null,
                    text = if (!isUrl && trimmed.isNotEmpty()) trimmed else null,
                    imageBytes = imageBytes,
                    titleHint = titleHint?.takeIf { it.isNotBlank() },
                    coverMode = coverMode,
                )
                if (queued.title.isNotBlank()) sendDraftTitle = queued.title
                sendHeadline = "Queued in SimpleInk cloud…"

                val deadlineMs = System.currentTimeMillis() + 150_000L
                while (System.currentTimeMillis() < deadlineMs) {
                    delay(1_100L)
                    val st = api.fetchJobStatus(queued.jobId)
                    PipelineStage.fromApi(st.stage)?.let { stage ->
                        sendStage = stage
                        completedStages = PipelineStage.entries
                            .filter { it.orderIndex < stage.orderIndex }
                            .toSet()
                    }
                    if (st.title.isNotBlank()) sendDraftTitle = st.title
                    if (st.headline.isNotBlank()) sendHeadline = st.headline

                    if (st.status == "done") {
                        completedStages = PipelineStage.entries.toSet()
                        sendDeliveredItem = st.item
                        sendHeadline = st.item?.title?.ifBlank { st.title } ?: "Book Ready"
                        st.item?.coverURL?.let { coverPath ->
                            sendLiveCoverBytes = runCatching { api.fetchCoverBytes(coverPath) }.getOrNull()
                        }
                        st.usage?.let { usage = it }
                        refreshAllInBackground()
                        break
                    }
                    if (st.status == "failed") {
                        sendError = st.errorDetail.ifBlank { "Generation failed." }
                        break
                    }
                }
            } catch (err: UnauthorizedException) {
                handleUnauthorized()
            } catch (err: Exception) {
                sendError = err.localizedMessage ?: "Could not send item."
            } finally {
                isSending = false
            }
        }
    }

    fun signOut(context: Context) {
        viewModelScope.launch {
            GoogleAuthHelper.clearCredentialState(context)
        }
        handleUnauthorized(clearLoginError = true)
    }

    suspend fun deleteAccount(context: Context): Result<Unit> = runCatching {
        api.deleteAccount()
        GoogleAuthHelper.clearCredentialState(context)
        handleUnauthorized(clearLoginError = true)
    }

    private fun handleUnauthorized(clearLoginError: Boolean = false) {
        sessionStore.clearAll()
        isSignedIn = false
        currentUser = null
        usage = null
        archiveItems = emptyList()
        showOnboarding = false
        if (clearLoginError) loginError = null
    }

    fun openWebUrl(context: Context, url: String) {
        runCatching {
            CustomTabsIntent.Builder().build().launchUrl(context, Uri.parse(url))
        }.onFailure {
            runCatching {
                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
            }
        }
    }

    companion object {
        const val AMAZON_PERSONAL_DOCS_URL =
            "https://www.amazon.com/hz/mycd/myx#/home/settings/pdoc"
    }
}
