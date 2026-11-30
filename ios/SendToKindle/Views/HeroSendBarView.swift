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
    #if os(iOS)
    @Environment(\.horizontalSizeClass) private var horizontalSizeClass
    #endif

    private var isCompactWidth: Bool {
        #if os(iOS)
        return horizontalSizeClass == .compact
        #else
        return false
        #endif
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            VStack(spacing: 0) {
                if isCompactWidth {
                    VStack(alignment: .leading, spacing: 10) {
                        smartTextField
                        HStack(spacing: 8) {
                            pasteButton
                            photoPickerButton
                            Spacer()
                            sendButton
                        }
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 12)
                } else {
                    HStack(alignment: .bottom, spacing: 10) {
                        smartTextField
                        HStack(spacing: 6) {
                            pasteButton
                            photoPickerButton
                            sendButton
                        }
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 10)
                }

                if let data = vm.attachedImageData, let name = vm.attachedImageName {
                    Divider().overlay(EInk.ruleSoft)
                    HStack(spacing: 10) {
                        if let preview = Image(jpegOrPNGData: data) {
                            preview
                                .resizable()
                                .scaledToFill()
                                .frame(width: 32, height: 32)
                                .clipped()
                                .saturation(0)
                                .overlay(Rectangle().stroke(EInk.ink, lineWidth: 1))
                        }

                        Text(name)
                            .font(.system(size: 12, design: .monospaced))
                            .foregroundStyle(EInk.ink)
                            .lineLimit(1)
                            .truncationMode(.middle)

                        Spacer()

                        Button("REMOVE") {
                            vm.clearAttachment()
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 11, weight: .semibold))
                        .tracking(0.8)
                        .foregroundStyle(EInk.inkMid)
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 9)
                    .background(EInk.paperSubtle)
                }
            }
            .inkPrintFrame(borderWidth: 1.5, shadowOffset: 4)

            // Subtle single-line cover selector + auto-detect hint
            ViewThatFits(in: .horizontal) {
                HStack {
                    coverSelectorRow
                    Spacer()
                    hintText
                }
                VStack(alignment: .leading, spacing: 6) {
                    coverSelectorRow
                    hintText
                }
            }
            .padding(.horizontal, 2)

            if let error = vm.sendError {
                Text(error)
                    .font(.system(size: 13))
                    .foregroundStyle(EInk.ink)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(12)
                    .inkPrintFrame(borderWidth: 1, background: EInk.paperSubtle)
            }
        }
        .frame(maxWidth: 820)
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

    private var smartTextField: some View {
        TextField(
            "Paste a link, X article, or text…",
            text: $vm.inputText,
            axis: .vertical
        )
        .textFieldStyle(.plain)
        .font(.system(size: 17, design: .serif))
        .foregroundStyle(EInk.ink)
        .lineLimit(1...5)
        .padding(.vertical, 6)
        .frame(maxWidth: .infinity, alignment: .leading)
        .onSubmit {
            if vm.canSubmit {
                Task { await vm.submitCurrentInput() }
            }
        }
    }

    private var pasteButton: some View {
        Button {
            pasteFromClipboard()
        } label: {
            Image(systemName: "doc.on.clipboard")
                .font(.system(size: 15))
                .foregroundStyle(EInk.inkMid)
                .frame(width: 36, height: 36)
                .overlay(Rectangle().stroke(EInk.ruleSoft, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .help("Paste link, text, or image from clipboard")
    }

    private var photoPickerButton: some View {
        PhotosPicker(selection: $selectedPhotoItem, matching: .images) {
            Image(systemName: "photo")
                .font(.system(size: 15))
                .foregroundStyle(EInk.inkMid)
                .frame(width: 36, height: 36)
                .overlay(Rectangle().stroke(EInk.ruleSoft, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .help("Attach screenshot or image")
    }

    private var sendButton: some View {
        Button {
            Task { await vm.submitCurrentInput() }
        } label: {
            Text(vm.isSending ? "Sending…" : "Send to Kindle")
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
        }
        .buttonStyle(InkButtonStyle())
        .disabled(!vm.canSubmit)
    }

    private var coverSelectorRow: some View {
        HStack(spacing: 8) {
            Text("COVER")
                .font(.system(size: 10, weight: .bold))
                .tracking(1.4)
                .foregroundStyle(EInk.inkMuted)
                .padding(.trailing, 2)

            ForEach(Array(CoverMode.allCases.enumerated()), id: \.element.id) { index, mode in
                if index > 0 {
                    Text("·")
                        .font(.system(size: 12))
                        .foregroundStyle(EInk.inkMuted)
                }
                Button {
                    vm.coverMode = mode
                } label: {
                    Text(mode.label)
                        .font(.system(size: 12, weight: vm.coverMode == mode ? .bold : .medium))
                        .foregroundStyle(vm.coverMode == mode ? EInk.ink : EInk.inkMuted)
                        .overlay(alignment: .bottom) {
                            if vm.coverMode == mode {
                                Rectangle()
                                    .fill(EInk.ink)
                                    .frame(height: 1.5)
                                    .offset(y: 3)
                            }
                        }
                }
                .buttonStyle(.plain)
            }
        }
    }

    private var hintText: some View {
        Text(vm.inputModeHint)
            .font(.system(size: 12))
            .foregroundStyle(EInk.inkMuted)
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
