import PhotosUI
import SwiftUI

#if canImport(UIKit)
import UIKit
#elseif canImport(AppKit)
import AppKit
#endif

struct HeroSendBarView: View {
    @Bindable var vm: PressViewModel
    @State private var selectedPhotoItem: PhotosPickerItem?

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            // Active generation or completion status card
            if vm.isLiveStageVisible {
                statusCard
                    .transition(.opacity.combined(with: .move(edge: .top)))
            }

            // Main Composer Card
            VStack(alignment: .leading, spacing: 14) {
                TextField(
                    "Paste a link, X post, or type notes…",
                    text: $vm.inputText,
                    axis: .vertical
                )
                .font(.body)
                .lineLimit(3...8)
                .frame(minHeight: 84, alignment: .topLeading)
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

                    if !vm.inputText.isEmpty {
                        Button("Clear") {
                            vm.inputText = ""
                        }
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .buttonStyle(.plain)
                    }
                }
            }
            .padding(16)
            .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))

            // Cover Style Selector Card
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text("Cover Style")
                        .font(.subheadline.weight(.semibold))
                    Spacer()
                    Text(vm.coverMode.shortDescription)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }

                Picker("Cover Style", selection: $vm.coverMode) {
                    ForEach(CoverMode.allCases) { mode in
                        Text(mode.label).tag(mode)
                    }
                }
                .pickerStyle(.segmented)
            }
            .padding(16)
            .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))

            // Destination summary
            HStack(spacing: 8) {
                Image(systemName: vm.kindleEmail.isEmpty ? "doc.richtext" : "envelope.fill")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                Text(
                    vm.kindleEmail.isEmpty
                        ? "Saves to your Library as a shareable .epub"
                        : "Delivering to \(vm.kindleEmail)"
                )
                .font(.footnote)
                .foregroundStyle(.secondary)
                .lineLimit(1)
                .truncationMode(.middle)
                Spacer()
                if let q = vm.usage, !q.isUnlimited, q.dailyLimit > 0 {
                    Text("\(q.dailyUsed)/\(q.dailyLimit) today")
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(.secondary)
                }
            }
            .padding(.horizontal, 6)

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

            // Primary Send Button
            Button {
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

            // Tip card for Safari / X Share Sheet
            HStack(alignment: .top, spacing: 12) {
                Image(systemName: "square.and.arrow.up")
                    .font(.title3)
                    .foregroundStyle(.primary)
                    .frame(width: 28)

                VStack(alignment: .leading, spacing: 3) {
                    Text("Tip: Send straight from Safari or X")
                        .font(.subheadline.weight(.semibold))
                    Text("Tap the iOS Share icon on any article or post and pick SimpleInk. You can close the sheet right away — we'll notify you when it's ready.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        }
        .animation(.easeOut(duration: 0.2), value: vm.isLiveStageVisible)
        .onChange(of: selectedPhotoItem) { _, newItem in
            guard let newItem else { return }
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
                                    .stroke(Color.black.opacity(0.1), lineWidth: 0.75)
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
                HStack(spacing: 12) {
                    Image(systemName: "bell.badge.fill")
                        .font(.title2)
                        .foregroundStyle(.primary)

                    VStack(alignment: .leading, spacing: 2) {
                        Text("Generating now")
                            .font(.headline)
                        Text(vm.liveHeadline)
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                            .lineLimit(2)
                    }
                    Spacer()
                    Text(String(format: "%.0fs", vm.elapsedSeconds))
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(.secondary)
                }

                ProgressView(value: progressFraction)
                    .tint(.primary)

                Text("Generation will still complete if you close SimpleInk — we'll send you a notification when it's ready.")
                    .font(.caption)
                    .foregroundStyle(.secondary)

                if vm.isQueuedInCloud {
                    Button {
                        vm.selectedTab = .library
                    } label: {
                        Text("Continue in Background")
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

    private var progressFraction: Double {
        if vm.isDelivered { return 1.0 }
        switch vm.currentStage {
        case .ingesting: return 0.2
        case .formatting: return 0.45
        case .sketching: return 0.72
        case .delivering: return 0.9
        }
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
