package com.hridayc.simpleink.share

import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.animation.AnimatedContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Share
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import com.hridayc.simpleink.MainActivity
import com.hridayc.simpleink.data.ArchiveItem
import com.hridayc.simpleink.data.PipelineStage
import com.hridayc.simpleink.data.SessionStore
import com.hridayc.simpleink.data.SimpleInkApi
import com.hridayc.simpleink.data.UnauthorizedException
import com.hridayc.simpleink.ui.CoverDrawingCanvas
import com.hridayc.simpleink.ui.PipelineChecklist
import com.hridayc.simpleink.ui.theme.SimpleInkTheme
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Zero-input Android Share Sheet Receiver (mirrors iOS ShareExtensionView).
 * Immediately queues using the user's Profile default cover style, shows the live
 * fountain-pen ink-drawing cover animation + 4-step checklist, reveals the generated cover,
 * and lets the user close safely while cloud generation continues.
 */
class ShareReceiverActivity : ComponentActivity() {

    private sealed class SharedPayload {
        data class Url(val value: String) : SharedPayload()
        data class PlainText(val value: String) : SharedPayload()
        data class ImageBytes(val bytes: ByteArray, val mimeType: String) : SharedPayload()
        data object Empty : SharedPayload()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val payload = extractPayload(intent)
        val sessionStore = SessionStore(applicationContext)
        val api = SimpleInkApi(sessionStore)

        setContent {
            SimpleInkTheme {
                ShareSheetOverlay(
                    payload = payload,
                    isSignedIn = !sessionStore.loadToken().isNullOrBlank(),
                    api = api,
                    onOpenMainApp = {
                        startActivity(
                            Intent(this, MainActivity::class.java).apply {
                                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                            },
                        )
                        finish()
                    },
                    onShareEpub = { item -> shareEpubFile(api, item) },
                    onDismiss = { finish() },
                )
            }
        }
    }

    private fun extractPayload(intent: Intent?): SharedPayload {
        if (intent?.action != Intent.ACTION_SEND) return SharedPayload.Empty
        val type = intent.type.orEmpty()
        if (type.startsWith("image/")) {
            val uri: Uri? = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
            } else {
                @Suppress("DEPRECATION")
                intent.getParcelableExtra(Intent.EXTRA_STREAM)
            }
            if (uri != null) {
                val bytes = runCatching {
                    contentResolver.openInputStream(uri)?.use { it.readBytes() }
                }.getOrNull()
                if (bytes != null && bytes.isNotEmpty()) {
                    return SharedPayload.ImageBytes(bytes, type)
                }
            }
        }
        val rawText = intent.getStringExtra(Intent.EXTRA_TEXT)?.trim().orEmpty()
        if (rawText.isNotEmpty()) {
            val urlMatch = Regex("https?://\\S+").find(rawText)?.value
            return if (urlMatch != null) SharedPayload.Url(urlMatch) else SharedPayload.PlainText(rawText)
        }
        return SharedPayload.Empty
    }

    private fun shareEpubFile(api: SimpleInkApi, item: ArchiveItem) {
        kotlinx.coroutines.MainScope().launch {
            runCatching {
                val file = api.downloadEpub(this@ShareReceiverActivity, item)
                val uri = FileProvider.getUriForFile(
                    this@ShareReceiverActivity,
                    "${packageName}.fileprovider",
                    file,
                )
                val share = Intent(Intent.ACTION_SEND).apply {
                    type = "application/epub+zip"
                    putExtra(Intent.EXTRA_STREAM, uri)
                    putExtra(Intent.EXTRA_SUBJECT, item.title)
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
                startActivity(Intent.createChooser(share, "Share .epub"))
            }
        }
    }

    @Composable
    private fun ShareSheetOverlay(
        payload: SharedPayload,
        isSignedIn: Boolean,
        api: SimpleInkApi,
        onOpenMainApp: () -> Unit,
        onShareEpub: (ArchiveItem) -> Unit,
        onDismiss: () -> Unit,
    ) {
        val scope = rememberCoroutineScope()
        var isSending by remember { mutableStateOf(false) }
        var isQueued by remember { mutableStateOf(false) }
        var isDelivered by remember { mutableStateOf(false) }
        var errorText by remember { mutableStateOf<String?>(null) }
        var currentStage by remember { mutableStateOf(PipelineStage.INGESTING) }
        var completedStages by remember { mutableStateOf<Set<PipelineStage>>(emptySet()) }
        var stepDetails by remember { mutableStateOf<Map<PipelineStage, String>>(emptyMap()) }
        var draftTitle by remember { mutableStateOf<String?>(null) }
        var draftAuthor by remember { mutableStateOf<String?>(null) }
        var liveCoverBytes by remember { mutableStateOf<ByteArray?>(null) }
        var deliveredItem by remember { mutableStateOf<ArchiveItem?>(null) }
        var elapsedSeconds by remember { mutableDoubleStateOf(0.0) }

        fun startSending() {
            if (isSending) return
            scope.launch {
                isSending = true
                isQueued = false
                isDelivered = false
                errorText = null
                currentStage = PipelineStage.INGESTING
                completedStages = emptySet()
                liveCoverBytes = null
                deliveredItem = null
                elapsedSeconds = 0.0

                val startMs = System.currentTimeMillis()
                val timerJob = launch {
                    while (true) {
                        delay(250L)
                        elapsedSeconds = (System.currentTimeMillis() - startMs) / 1000.0
                    }
                }

                try {
                    val queued = when (payload) {
                        is SharedPayload.Url -> api.submitAsyncJob(urlString = payload.value, coverMode = null)
                        is SharedPayload.PlainText -> api.submitAsyncJob(text = payload.value, coverMode = null)
                        is SharedPayload.ImageBytes -> api.submitAsyncJob(
                            imageBytes = payload.bytes,
                            imageMimeType = payload.mimeType,
                            coverMode = null,
                        )
                        SharedPayload.Empty -> throw IllegalArgumentException("Nothing shareable was found.")
                    }
                    isQueued = true
                    if (queued.title.isNotBlank()) draftTitle = queued.title

                    val deadlineMs = System.currentTimeMillis() + 150_000L
                    while (System.currentTimeMillis() < deadlineMs) {
                        delay(1_100L)
                        val st = api.fetchJobStatus(queued.jobId)
                        PipelineStage.fromApi(st.stage)?.let { stage ->
                            currentStage = stage
                            completedStages = PipelineStage.entries
                                .filter { it.orderIndex < stage.orderIndex }
                                .toSet()
                            if (st.headline.isNotBlank()) {
                                stepDetails = stepDetails + (stage to st.headline)
                            }
                        }
                        if (st.title.isNotBlank()) draftTitle = st.title
                        if (st.author.isNotBlank()) draftAuthor = st.author

                        if (st.status == "done") {
                            completedStages = PipelineStage.entries.toSet()
                            isDelivered = true
                            deliveredItem = st.item
                            st.item?.coverURL?.let { path ->
                                liveCoverBytes = runCatching { api.fetchCoverBytes(path) }.getOrNull()
                            }
                            break
                        }
                        if (st.status == "failed") {
                            errorText = st.errorDetail.ifBlank { "Generation failed." }
                            break
                        }
                    }
                } catch (_: UnauthorizedException) {
                    errorText = "Session expired. Open SimpleInk to sign in with Google."
                } catch (err: Exception) {
                    errorText = err.localizedMessage ?: "Could not send item."
                } finally {
                    timerJob.cancel()
                    isSending = false
                }
            }
        }

        LaunchedEffect(isSignedIn) {
            if (isSignedIn && payload !is SharedPayload.Empty) {
                startSending()
            }
        }

        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(Color.Black.copy(alpha = 0.25f))
                .clickable(
                    indication = null,
                    interactionSource = remember { MutableInteractionSource() },
                    onClick = onDismiss,
                ),
            contentAlignment = Alignment.BottomCenter,
        ) {
            Surface(
                shape = RoundedCornerShape(topStart = 24.dp, topEnd = 24.dp),
                color = MaterialTheme.colorScheme.surface,
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable(
                        indication = null,
                        interactionSource = remember { MutableInteractionSource() },
                        onClick = {},
                    ),
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .verticalScroll(rememberScrollState())
                        .padding(horizontal = 20.dp, vertical = 18.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = if (isDelivered) "Ready" else "SimpleInk",
                            style = MaterialTheme.typography.titleLarge,
                        )
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            if (isSignedIn && errorText == null) {
                                Text(
                                    text = "${elapsedSeconds.toInt()}s",
                                    style = MaterialTheme.typography.labelMedium,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                                Spacer(modifier = Modifier.width(8.dp))
                            }
                            TextButton(onClick = onDismiss) {
                                Text(if (isDelivered) "Done" else "Close")
                            }
                        }
                    }

                    if (!isSignedIn) {
                        Text(
                            text = "Sign in with Google once inside SimpleInk — sharing will start automatically next time.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            textAlign = TextAlign.Center,
                        )
                        Button(
                            onClick = onOpenMainApp,
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(50.dp),
                        ) {
                            Text("Open SimpleInk to Sign In")
                        }
                    } else if (errorText != null) {
                        Text(
                            text = errorText!!,
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.error,
                            textAlign = TextAlign.Center,
                        )
                        Button(
                            onClick = { startSending() },
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text("Try Again")
                        }
                    } else {
                        // Animated ink-drawing 3:4 cover canvas -> cross-fades to real cover art
                        AnimatedContent(
                            targetState = liveCoverBytes,
                            label = "share_cover_reveal",
                        ) { bytes ->
                            val bmp = remember(bytes) {
                                bytes?.let { BitmapFactory.decodeByteArray(it, 0, it.size) }
                            }
                            if (bmp != null) {
                                Image(
                                    bitmap = bmp.asImageBitmap(),
                                    contentDescription = "Generated cover",
                                    contentScale = ContentScale.Crop,
                                    modifier = Modifier
                                        .width(156.dp)
                                        .aspectRatio(3f / 4f)
                                        .clip(RoundedCornerShape(12.dp)),
                                )
                            } else {
                                CoverDrawingCanvas(
                                    stage = currentStage,
                                    modifier = Modifier.width(156.dp),
                                )
                            }
                        }

                        draftTitle?.let { title ->
                            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                Text(
                                    text = title,
                                    style = MaterialTheme.typography.titleMedium,
                                    textAlign = TextAlign.Center,
                                )
                                draftAuthor?.takeIf { it.isNotBlank() }?.let { author ->
                                    Text(
                                        text = author,
                                        style = MaterialTheme.typography.labelMedium,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                            }
                        }

                        PipelineChecklist(
                            currentStage = currentStage,
                            completedStages = completedStages,
                            isRunning = isSending,
                            stepDetails = stepDetails,
                        )

                        if (isDelivered) {
                            deliveredItem?.takeIf { it.hasEpub }?.let { item ->
                                OutlinedButton(
                                    onClick = { onShareEpub(item) },
                                    shape = RoundedCornerShape(12.dp),
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Icon(Icons.Rounded.Share, contentDescription = null, modifier = Modifier.size(16.dp))
                                    Spacer(modifier = Modifier.width(8.dp))
                                    Text("Share .epub")
                                }
                            }
                            Button(
                                onClick = onDismiss,
                                shape = RoundedCornerShape(14.dp),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = MaterialTheme.colorScheme.primary,
                                    contentColor = MaterialTheme.colorScheme.onPrimary,
                                ),
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(50.dp),
                            ) {
                                Text("Done", fontWeight = FontWeight.SemiBold)
                            }
                        } else if (isQueued) {
                            Button(
                                onClick = onDismiss,
                                shape = RoundedCornerShape(14.dp),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = MaterialTheme.colorScheme.primary,
                                    contentColor = MaterialTheme.colorScheme.onPrimary,
                                ),
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(54.dp),
                            ) {
                                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                    Text("Close — Continues in Background", fontWeight = FontWeight.SemiBold)
                                    Text(
                                        text = "Generation finishes in the cloud",
                                        style = MaterialTheme.typography.labelMedium,
                                        fontWeight = FontWeight.Normal,
                                        color = MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.78f),
                                    )
                                }
                            }
                        }
                    }

                    Spacer(modifier = Modifier.height(6.dp))
                }
            }
        }
    }
}
