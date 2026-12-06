import PhotosUI
import SwiftUI

#if canImport(UIKit)
import UIKit
#elseif canImport(AppKit)
import AppKit
#endif

struct HeroSendBarView: View {
    @Bindable var vm: PressViewModel
    var onContinueInBackground: (() -> Void)? = nil
    @AppStorage("simpleink_dismissed_share_tip") private var dismissedShareTip: Bool = false
    @State private var selectedPhotoItem: PhotosPickerItem?
    @State private var showCoverOptions: Bool = false
    @FocusState private var isComposerFocused: Bool

    private var hasDraftContent: Bool {
        vm.attachedImageData != nil || !vm.inputText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            // Active generation or completion status card
            if vm.isLiveStageVisible {
                statusCard
                    .transition(.opacity.combined(with: .move(edge: .top)))
            }

            // Step 1 (Always visible): Clean, focused composer card
            VStack(alignment: .leading, spacing: 14) {
                TextField(
                    "Paste a link, X post, or type notes…",
                    text: $vm.inputText,
                    axis: .vertical
                )
                .font(.body)
                .lineLimit(3...8)
                .frame(minHeight: 88, alignment: .topLeading)
                .focused($isComposerFocused)
                .disabled(vm.isSending)

                if let data = vm.attachedImageData, let name = vm.attachedImageName {
                    HStack(spacing: 10) {
                        if let preview = Image(jpegOrPNGData: data) {
                            preview
                                .resizable()
                                .scaledToFill()
                                .frame(width: 40, height: 40)
                                .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                        }
                        Text(name)
                            .font(.subheadline)
                            .lineLimit(1)
                            .truncationMode(.middle)
                        Spacer()
                        Button(role: .destructive) {
                            vm.clearAttachment()
                        } label: {
                            Image(systemName: "xmark.circle.fill")
                                .foregroundStyle(.secondary)
                        }
                        .buttonStyle(.plain)
                    }
                    .padding(10)
                    .background(EInk.controlFill, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                }

                Divider()

                HStack(spacing: 10) {
                    Button {
                        isComposerFocused = false
                        pasteFromClipboard()
                    } label: {
                        Label("Paste", systemImage: "doc.on.clipboard")
                            .font(.subheadline.weight(.medium))
                            .padding(.horizontal, 12)
                            .padding(.vertical, 8)
                            .background(EInk.controlFill, in: Capsule())
                    }
                    .buttonStyle(.plain)

                    PhotosPicker(selection: $selectedPhotoItem, matching: .images) {
                        Label("Photo", systemImage: "photo")
                            .font(.subheadline.weight(.medium))
                            .padding(.horizontal, 12)
                            .padding(.vertical, 8)
                            .background(EInk.controlFill, in: Capsule())
                    }
                    .buttonStyle(.plain)

                    Spacer()

                    if hasDraftContent {
                        Button("Clear") {
                            isComposerFocused = false
                            withAnimation(.snappy(duration: 0.2)) {
                                vm.inputText = ""
                                vm.clearAttachment()
                                showCoverOptions = false
                            }
                        }
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .buttonStyle(.plain)
                    }
                }
            }
            .padding(16)
            .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))

            if let error = vm.sendError {
                HStack(alignment: .top, spacing: 10) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundStyle(.red)
                    Text(error)
                        .font(.subheadline)
                        .foregroundStyle(.primary)
                }
                .padding(14)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.red.opacity(0.08), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
            }

            // Step 2 (Progressively disclosed once user enters a link, text, or image)
            if hasDraftContent || vm.isSending {
                VStack(spacing: 12) {
                    VStack(alignment: .leading, spacing: 12) {
                        Button {
                            isComposerFocused = false
                            withAnimation(.snappy(duration: 0.22)) {
                                showCoverOptions.toggle()
                            }
                        } label: {
                            HStack {
                                Label("Cover Style", systemImage: "book.closed")
                                    .font(.subheadline.weight(.medium))
                                    .foregroundStyle(.primary)
                                Spacer()
                                Text(vm.coverMode.label)
                                    .font(.subheadline)
                                    .foregroundStyle(.secondary)
                                Image(systemName: showCoverOptions ? "chevron.up" : "chevron.down")
                                    .font(.caption.weight(.semibold))
                                    .foregroundStyle(.tertiary)
                            }
                        }
                        .buttonStyle(.plain)

                        if showCoverOptions {
                            Picker("Cover Style", selection: $vm.coverMode) {
                                ForEach(CoverMode.allCases) { mode in
                                    Text(mode.label).tag(mode)
                                }
                            }
                            .pickerStyle(.segmented)

                            Text(vm.coverMode.shortDescription)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 13)
                    .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 14, style: .continuous))

                    Button {
                        isComposerFocused = false
                        showCoverOptions = false
                        Task { await vm.submitCurrentInput() }
                    } label: {
                        HStack(spacing: 8) {
                            if vm.isSending {
                                ProgressView()
                                    .controlSize(.small)
                                    .tint(EInk.primaryButtonFg)
                            } else {
                                Image(systemName: "paperplane.fill")
                            }
                            Text(vm.isSending ? "Generating…" : "Send to Kindle")
                                .font(.headline)
                        }
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 15)
                        .foregroundStyle(vm.canSubmit ? EInk.primaryButtonFg : Color.secondary)
                        .background(
                            RoundedRectangle(cornerRadius: 14, style: .continuous)
                                .fill(vm.canSubmit ? EInk.primaryButtonBg : EInk.controlFill)
                        )
                    }
                    .buttonStyle(.plain)
                    .disabled(!vm.canSubmit)

                    HStack(spacing: 6) {
                        Image(systemName: vm.kindleEmail.isEmpty ? "doc.richtext" : "envelope")
                            .font(.caption2)
                        Text(
                            vm.kindleEmail.isEmpty
                                ? "Saves .epub to your Library"
                                : "Delivering to \(vm.kindleEmail)"
                        )
                        .lineLimit(1)
                        .truncationMode(.middle)
                        Spacer()
                        if let q = vm.usage, !q.isUnlimited, q.dailyLimit > 0 {
                            Text("\(q.dailyUsed)/\(q.dailyLimit) today")
                                .monospacedDigit()
                        }
                    }
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, 6)
                }
                .transition(.opacity.combined(with: .move(edge: .top)))
            } else if !dismissedShareTip && !vm.isLiveStageVisible {
                HStack(alignment: .center, spacing: 10) {
                    Image(systemName: "square.and.arrow.up")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)

                    Text("Or share any link directly from Safari or X using the iOS Share menu.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)

                    Spacer(minLength: 4)

                    Button {
                        withAnimation(.snappy(duration: 0.2)) {
                            dismissedShareTip = true
                        }
                    } label: {
                        Image(systemName: "xmark")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(.tertiary)
                            .padding(4)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Dismiss tip")
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 11)
                .background(EInk.cardBackground.opacity(0.75), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                .transition(.opacity)
            }

            // Invisible spacer area so tapping anywhere below the composer cleanly dismisses keyboard
            Color.clear
                .frame(minHeight: 80)
                .contentShape(Rectangle())
                .onTapGesture {
                    isComposerFocused = false
                }
        }
        .animation(.snappy(duration: 0.24), value: hasDraftContent)
        .animation(.snappy(duration: 0.24), value: vm.isLiveStageVisible)
        .toolbar {
            ToolbarItemGroup(placement: .keyboard) {
                Spacer()
                Button("Done") {
                    isComposerFocused = false
                }
                .fontWeight(.semibold)
            }
        }
        .onChange(of: selectedPhotoItem) { _, newItem in
            guard let newItem else { return }
            isComposerFocused = false
            Task {
                if let data = try? await newItem.loadTransferable(type: Data.self) {
                    vm.attachImage(data: data, name: "screenshot.jpg", mimeType: "image/jpeg")
                }
                selectedPhotoItem = nil
            }
        }
    }

    @ViewBuilder
    private var statusCard: some View {
        VStack(alignment: .leading, spacing: 14) {
            if vm.isDelivered {
                HStack(spacing: 14) {
                    if let data = vm.liveCoverData, let img = Image(jpegOrPNGData: data) {
                        img
                            .resizable()
                            .scaledToFill()
                            .frame(width: 58, height: 78)
                            .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                            .overlay(
                                RoundedRectangle(cornerRadius: 8, style: .continuous)
                                    .stroke(EInk.cardBorder, lineWidth: 0.75)
                            )
                    } else {
                        Image(systemName: "checkmark.circle.fill")
                            .font(.system(size: 32))
                            .foregroundStyle(.green)
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        Text(vm.deliveredMessage)
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(.green)
                        Text(vm.liveHeadline)
                            .font(.headline)
                            .lineLimit(2)
                        Text(String(format: "Completed in %.1fs", vm.elapsedSeconds))
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    Spacer(minLength: 0)
                }

                HStack(spacing: 10) {
                    if let item = vm.lastDeliveredItem {
                        Button {
                            onContinueInBackground?()
                            vm.selectedItem = item
                        } label: {
                            Text("View Book")
                                .font(.subheadline.weight(.semibold))
                                .frame(maxWidth: .infinity)
                                .padding(.vertical, 10)
                                .foregroundStyle(EInk.primaryButtonFg)
                                .background(EInk.primaryButtonBg, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        }
                        .buttonStyle(.plain)
                    }

                    Button {
                        vm.dismissLiveStage()
                    } label: {
                        Text("Dismiss")
                            .font(.subheadline.weight(.medium))
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 10)
                            .foregroundStyle(.primary)
                            .background(EInk.controlFill, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                    }
                    .buttonStyle(.plain)
                }
            } else {
                HStack {
                    Text("Generating now")
                        .font(.headline)
                    Spacer()
                    Text(String(format: "%.0fs", vm.elapsedSeconds))
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(.secondary)
                }

                if let title = vm.draftTitle, !title.isEmpty {
                    Text(title)
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(.primary)
                        .lineLimit(2)
                }

                PressStepChecklistView(
                    currentStage: vm.currentStage,
                    completedStages: vm.completedStages,
                    isSending: vm.isSending,
                    stepDetails: vm.stepDetails
                )

                Text("Generation will still complete if you close SimpleInk — we'll notify you when it's ready.")
                    .font(.caption)
                    .foregroundStyle(.secondary)

                if vm.isQueuedInCloud {
                    Button {
                        if let onContinueInBackground {
                            onContinueInBackground()
                        } else {
                            vm.selectedTab = .library
                        }
                    } label: {
                        Text("Close — Continues in Background")
                            .font(.subheadline.weight(.semibold))
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 10)
                            .foregroundStyle(.primary)
                            .background(EInk.controlFill, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .padding(16)
        .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
        .shadow(color: .black.opacity(0.08), radius: 8, y: 3)
    }

    private func pasteFromClipboard() {
        #if canImport(UIKit)
        if let image = UIPasteboard.general.image, let jpeg = image.jpegData(compressionQuality: 0.88) {
            vm.attachImage(data: jpeg, name: "clipboard-image.jpg", mimeType: "image/jpeg")
            return
        }
        if let str = UIPasteboard.general.string {
            vm.inputText = str
        }
        #elseif canImport(AppKit)
        let pb = NSPasteboard.general
        if let imgData = pb.data(forType: .png) {
            vm.attachImage(data: imgData, name: "clipboard-image.png", mimeType: "image/png")
            return
        }
        if let tiff = pb.data(forType: .tiff),
           let rep = NSBitmapImageRep(data: tiff),
           let png = rep.representation(using: .png, properties: [:]) {
            vm.attachImage(data: png, name: "clipboard-image.png", mimeType: "image/png")
            return
        }
        if let str = pb.string(forType: .string) {
            vm.inputText = str
        }
        #endif
    }
}
