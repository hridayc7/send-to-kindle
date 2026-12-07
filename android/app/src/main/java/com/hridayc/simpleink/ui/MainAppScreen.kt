package com.hridayc.simpleink.ui

import android.graphics.BitmapFactory
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.rounded.Book
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Image
import androidx.compose.material.icons.rounded.KeyboardArrowDown
import androidx.compose.material.icons.rounded.KeyboardArrowUp
import androidx.compose.material.icons.rounded.Person
import androidx.compose.material.icons.rounded.RadioButtonUnchecked
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Share
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import coil.request.ImageRequest
import com.hridayc.simpleink.data.ArchiveItem
import com.hridayc.simpleink.data.CoverMode
import com.hridayc.simpleink.data.PipelineStage
import com.hridayc.simpleink.ui.theme.SimpleInkColors
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MainAppScreen(vm: SimpleInkViewModel) {
    var selectedTab by remember { mutableIntStateOf(0) }
    var showSendSheet by remember { mutableStateOf(false) }
    var selectedBook by remember { mutableStateOf<ArchiveItem?>(null) }
    val snackbarHostState = remember { SnackbarHostState() }

    LaunchedEffect(vm.toastMessage) {
        val msg = vm.toastMessage
        if (!msg.isNullOrBlank()) {
            snackbarHostState.showSnackbar(msg)
            vm.toastMessage = null
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        bottomBar = {
            NavigationBar(
                containerColor = MaterialTheme.colorScheme.surface,
                tonalElevation = 0.dp,
            ) {
                NavigationBarItem(
                    selected = selectedTab == 0,
                    onClick = { selectedTab = 0 },
                    icon = { Icon(Icons.Rounded.Book, contentDescription = "Library") },
                    label = { Text("Library") },
                )
                NavigationBarItem(
                    selected = selectedTab == 1,
                    onClick = { selectedTab = 1 },
                    icon = { Icon(Icons.Rounded.Search, contentDescription = "Search") },
                    label = { Text("Search") },
                )
                NavigationBarItem(
                    selected = selectedTab == 2,
                    onClick = { selectedTab = 2 },
                    icon = { Icon(Icons.Rounded.Person, contentDescription = "Profile") },
                    label = { Text("Profile") },
                )
            }
        },
    ) { innerPadding ->
        Box(modifier = Modifier.padding(bottom = innerPadding.calculateBottomPadding())) {
            when (selectedTab) {
                0 -> LibraryScreen(
                    vm = vm,
                    onOpenSendSheet = {
                        vm.resetSendState()
                        showSendSheet = true
                    },
                    onSelectItem = { selectedBook = it },
                )
                1 -> SearchScreen(
                    vm = vm,
                    onSelectItem = { selectedBook = it },
                )
                else -> ProfileScreen(vm = vm)
            }
        }
    }

    if (showSendSheet) {
        SendToKindleBottomSheet(
            vm = vm,
            onDismiss = { showSendSheet = false },
        )
    }

    selectedBook?.let { book ->
        BookDetailBottomSheet(
            item = book,
            vm = vm,
            onDismiss = { selectedBook = null },
        )
    }

    if (vm.showOnboarding) {
        KindleOnboardingSheet(vm = vm)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SendToKindleBottomSheet(
    vm: SimpleInkViewModel,
    onDismiss: () -> Unit,
) {
    val context = LocalContext.current
    var inputText by remember { mutableStateOf("") }
    var titleHint by remember { mutableStateOf("") }
    var coverMode by remember { mutableStateOf(vm.defaultCoverStyle) }
    var showOptions by remember { mutableStateOf(false) }
    var attachedBytes by remember { mutableStateOf<ByteArray?>(null) }
    var attachedName by remember { mutableStateOf<String?>(null) }

    val photoPicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.PickVisualMedia(),
    ) { uri: Uri? ->
        if (uri != null) {
            runCatching {
                context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
            }.getOrNull()?.let { bytes ->
                attachedBytes = bytes
                attachedName = "Screenshot attached"
            }
        }
    }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = MaterialTheme.colorScheme.surface,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp)
                .padding(bottom = 28.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text("Send to Kindle", style = MaterialTheme.typography.titleLarge)

            if (vm.isSending || vm.sendDeliveredItem != null) {
                Column(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    val liveBytes = vm.sendLiveCoverBytes
                    val liveBitmap = remember(liveBytes) {
                        liveBytes?.let { BitmapFactory.decodeByteArray(it, 0, it.size) }
                    }
                    if (liveBitmap != null) {
                        Image(
                            bitmap = liveBitmap.asImageBitmap(),
                            contentDescription = "Generated cover",
                            contentScale = ContentScale.Crop,
                            modifier = Modifier
                                .width(150.dp)
                                .aspectRatio(3f / 4f)
                                .clip(RoundedCornerShape(12.dp)),
                        )
                    } else {
                        CoverDrawingCanvas(
                            stage = vm.sendStage,
                            modifier = Modifier.width(150.dp),
                        )
                    }

                    vm.sendDraftTitle?.let {
                        Text(
                            text = it,
                            style = MaterialTheme.typography.titleMedium,
                            textAlign = TextAlign.Center,
                        )
                    }

                    PipelineChecklist(
                        currentStage = vm.sendStage,
                        completedStages = vm.completedStages,
                        isRunning = vm.isSending,
                    )

                    vm.sendDeliveredItem?.let { item ->
                        if (item.hasEpub) {
                            OutlinedButton(
                                onClick = { vm.shareEpub(context, item) },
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
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text("Done")
                        }
                    }
                }
            } else {
                OutlinedTextField(
                    value = inputText,
                    onValueChange = { inputText = it },
                    placeholder = { Text("Paste a URL, X post, or article text…") },
                    minLines = 3,
                    maxLines = 6,
                    shape = RoundedCornerShape(14.dp),
                    colors = OutlinedTextFieldDefaults.colors(
                        focusedContainerColor = MaterialTheme.colorScheme.surfaceVariant,
                        unfocusedContainerColor = MaterialTheme.colorScheme.surfaceVariant,
                        focusedBorderColor = MaterialTheme.colorScheme.primary,
                        unfocusedBorderColor = MaterialTheme.colorScheme.outline,
                    ),
                    modifier = Modifier.fillMaxWidth(),
                )

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    TextButton(
                        onClick = {
                            photoPicker.launch(
                                PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly),
                            )
                        },
                    ) {
                        Icon(Icons.Rounded.Image, contentDescription = null, modifier = Modifier.size(18.dp))
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(attachedName ?: "Attach Screenshot")
                    }

                    TextButton(onClick = { showOptions = !showOptions }) {
                        Text("Options")
                        Icon(
                            imageVector = if (showOptions) Icons.Rounded.KeyboardArrowUp else Icons.Rounded.KeyboardArrowDown,
                            contentDescription = null,
                        )
                    }
                }

                AnimatedVisibility(visible = showOptions) {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        OutlinedTextField(
                            value = titleHint,
                            onValueChange = { titleHint = it },
                            placeholder = { Text("Optional custom title") },
                            singleLine = true,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.fillMaxWidth(),
                        )
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            CoverMode.entries.forEach { mode ->
                                val active = coverMode == mode
                                Surface(
                                    shape = CircleShape,
                                    color = if (active) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceVariant,
                                    onClick = { coverMode = mode },
                                    modifier = Modifier.weight(1f),
                                ) {
                                    Text(
                                        text = mode.displayTitle,
                                        style = MaterialTheme.typography.labelMedium,
                                        color = if (active) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface,
                                        textAlign = TextAlign.Center,
                                        modifier = Modifier.padding(vertical = 8.dp),
                                    )
                                }
                            }
                        }
                    }
                }

                vm.sendError?.let { err ->
                    Text(err, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error)
                }

                Button(
                    onClick = {
                        vm.submitSendJob(
                            rawInput = inputText,
                            imageBytes = attachedBytes,
                            titleHint = titleHint,
                            coverMode = coverMode,
                        )
                    },
                    enabled = inputText.isNotBlank() || attachedBytes != null,
                    shape = RoundedCornerShape(14.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = MaterialTheme.colorScheme.primary,
                        contentColor = MaterialTheme.colorScheme.onPrimary,
                    ),
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(50.dp),
                ) {
                    Text("Send to Kindle", fontWeight = FontWeight.SemiBold)
                }
            }
        }
    }
}

@Composable
fun PipelineChecklist(
    currentStage: PipelineStage,
    completedStages: Set<PipelineStage>,
    isRunning: Boolean,
    stepDetails: Map<PipelineStage, String> = emptyMap(),
) {
    Column(
        modifier = Modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        PipelineStage.entries.forEach { stage ->
            val isDone = stage in completedStages
            val isActive = isRunning && stage == currentStage && !isDone
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.fillMaxWidth(),
            ) {
                when {
                    isDone -> Icon(
                        imageVector = Icons.Rounded.CheckCircle,
                        contentDescription = null,
                        tint = SimpleInkColors.AccentGreen,
                        modifier = Modifier.size(20.dp),
                    )
                    isActive -> CircularProgressIndicator(
                        strokeWidth = 2.dp,
                        color = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.size(18.dp),
                    )
                    else -> Icon(
                        imageVector = Icons.Rounded.RadioButtonUnchecked,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.4f),
                        modifier = Modifier.size(20.dp),
                    )
                }
                Spacer(modifier = Modifier.width(12.dp))
                Column {
                    Text(
                        text = stage.title,
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = if (isActive || isDone) FontWeight.SemiBold else FontWeight.Normal,
                        color = if (isActive || isDone) {
                            MaterialTheme.colorScheme.onSurface
                        } else {
                            MaterialTheme.colorScheme.onSurfaceVariant
                        },
                    )
                    val detail = stepDetails[stage] ?: stage.defaultDetail
                    if (isActive || isDone) {
                        Text(
                            text = detail,
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.Normal,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun BookDetailBottomSheet(
    item: ArchiveItem,
    vm: SimpleInkViewModel,
    onDismiss: () -> Unit,
) {
    val context = LocalContext.current
    val token = vm.sessionStore.loadToken()

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = MaterialTheme.colorScheme.surface,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp)
                .padding(bottom = 28.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (item.hasCover && !item.coverURL.isNullOrBlank()) {
                val request = remember(item.coverURL, token) {
                    ImageRequest.Builder(context)
                        .data(vm.api.resolveFullUrl(item.coverURL))
                        .apply {
                            if (!token.isNullOrBlank()) addHeader("Authorization", "Bearer $token")
                        }
                        .build()
                }
                AsyncImage(
                    model = request,
                    contentDescription = item.title,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier
                        .width(156.dp)
                        .aspectRatio(3f / 4f)
                        .clip(RoundedCornerShape(12.dp)),
                )
            }

            Text(
                text = item.title,
                style = MaterialTheme.typography.titleLarge,
                textAlign = TextAlign.Center,
            )

            val meta = listOfNotNull(
                item.author.takeIf { it.isNotBlank() },
                item.domainLabel.takeIf { it.isNotBlank() },
                if (item.readMinutes > 0) "${item.readMinutes} min read" else null,
            ).joinToString(" · ")
            if (meta.isNotBlank()) {
                Text(meta, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }

            if (item.summary.isNotBlank()) {
                Text(
                    text = item.summary,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            HorizontalDivider(color = MaterialTheme.colorScheme.outline)

            if (item.hasEpub) {
                Button(
                    onClick = { vm.shareEpub(context, item) },
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Icon(Icons.Rounded.Share, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(modifier = Modifier.width(8.dp))
                    Text("Share .epub (Kindle / Books / Files)")
                }
            }

            if (!item.sourceURL.isNullOrBlank()) {
                OutlinedButton(
                    onClick = {
                        vm.resendItem(item)
                        onDismiss()
                    },
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Icon(Icons.Rounded.Refresh, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(modifier = Modifier.width(8.dp))
                    Text("Re-send to Kindle")
                }

                TextButton(
                    onClick = { vm.openWebUrl(context, item.sourceURL) },
                ) {
                    Icon(Icons.AutoMirrored.Rounded.OpenInNew, contentDescription = null, modifier = Modifier.size(16.dp))
                    Spacer(modifier = Modifier.width(6.dp))
                    Text("Open Original Link")
                }
            }

            TextButton(
                onClick = {
                    vm.deleteItems(listOf(item.id))
                    onDismiss()
                },
            ) {
                Icon(Icons.Rounded.Delete, contentDescription = null, tint = MaterialTheme.colorScheme.error)
                Spacer(modifier = Modifier.width(6.dp))
                Text("Delete from Library", color = MaterialTheme.colorScheme.error)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun KindleOnboardingSheet(vm: SimpleInkViewModel) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var kindleEmail by remember { mutableStateOf(vm.kindleEmail) }
    var isSaving by remember { mutableStateOf(false) }

    ModalBottomSheet(
        onDismissRequest = { vm.skipOnboarding() },
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = MaterialTheme.colorScheme.surface,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp)
                .padding(bottom = 28.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text("Connect Your Kindle", style = MaterialTheme.typography.headlineMedium)
            Text(
                text = "Add your personal SimpleInk sender to Amazon's Approved Personal Document E-mail List, then save your @kindle.com address.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )

            if (vm.senderEmail.isNotBlank()) {
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = MaterialTheme.colorScheme.surfaceVariant,
                    border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(
                        text = vm.senderEmail,
                        fontFamily = FontFamily.Monospace,
                        modifier = Modifier.padding(14.dp),
                    )
                }
            }

            OutlinedTextField(
                value = kindleEmail,
                onValueChange = { kindleEmail = it },
                placeholder = { Text("yourname@kindle.com") },
                singleLine = true,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.fillMaxWidth(),
            )

            Button(
                onClick = {
                    scope.launch {
                        isSaving = true
                        vm.saveKindleSettings(kindleEmail, vm.defaultCoverStyle, completeOnboarding = true)
                        isSaving = false
                    }
                },
                enabled = !isSaving && kindleEmail.isNotBlank(),
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(48.dp),
            ) {
                Text(if (isSaving) "Saving…" else "Save & Start Reading")
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                TextButton(
                    onClick = { vm.openWebUrl(context, SimpleInkViewModel.AMAZON_PERSONAL_DOCS_URL) },
                ) {
                    Text("Amazon Kindle Settings")
                }
                TextButton(onClick = { vm.skipOnboarding() }) {
                    Text("Skip for now")
                }
            }
        }
    }
}
