import SwiftUI

struct BookDetailSheetView: View {
    let item: ArchiveItem
    let vm: PressViewModel
    @Environment(\.dismiss) private var dismiss
    @State private var isDeleting = false
    @State private var isPreparingEpub = false
    @State private var epubShareItem: ShareableFileItem?
    @State private var epubError: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                HStack {
                    Text("\(item.category.uppercased()) · \(item.readMinutes) MIN READ")
                        .eyebrowStyle()
                    Spacer()
                    Button {
                        dismiss()
                    } label: {
                        Image(systemName: "xmark")
                            .font(.system(size: 14, weight: .semibold))
                            .foregroundStyle(EInk.ink)
                            .frame(width: 32, height: 32)
                            .overlay(Rectangle().stroke(EInk.ruleSoft, lineWidth: 1))
                    }
                    .buttonStyle(.plain)
                }

                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .top, spacing: 28) {
                        coverPreview.frame(width: 240)
                        detailsColumn
                    }
                    VStack(alignment: .leading, spacing: 22) {
                        HStack {
                            Spacer()
                            coverPreview.frame(width: 220)
                            Spacer()
                        }
                        detailsColumn
                    }
                }
            }
            .padding(28)
        }
        .background(EInk.paper)
        .preferredColorScheme(.light)
        #if canImport(UIKit)
        .sheet(item: $epubShareItem) { file in
            ActivityShareSheet(fileURL: file.url)
                .presentationDetents([.medium, .large])
        }
        #endif
        #if os(macOS)
        .frame(minWidth: 660, idealWidth: 720, minHeight: 460)
        #endif
    }

    private var coverPreview: some View {
        ArchivedCoverImageView(item: item, vm: vm)
            .aspectRatio(3.0 / 4.0, contentMode: .fit)
            .clipped()
            .inkPrintFrame(borderWidth: 1.5, shadowOffset: 5, background: EInk.paper)
    }

    private var detailsColumn: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text(item.title)
                .font(.system(size: 26, weight: .bold, design: .serif))
                .foregroundStyle(EInk.ink)
                .fixedSize(horizontal: false, vertical: true)

            Text(item.author)
                .font(.system(size: 16, design: .serif))
                .italic()
                .foregroundStyle(EInk.inkMid)

            if !item.summary.isEmpty {
                Text(item.summary)
                    .font(.system(size: 14.5, design: .serif))
                    .foregroundStyle(EInk.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }

            VStack(spacing: 8) {
                Divider().overlay(EInk.ruleSoft)
                metaRow("SENT", item.fullDateLabel)
                metaRow("SOURCE", item.sourceURL ?? item.domainLabel)
                metaRow("DELIVERED TO", item.kindleEmail.isEmpty ? vm.kindleEmail : item.kindleEmail)
                Divider().overlay(EInk.ruleSoft)
            }
            .padding(.vertical, 4)

            if !item.coverSketchIdea.isEmpty {
                HStack(spacing: 10) {
                    Rectangle()
                        .fill(EInk.ink)
                        .frame(width: 2)
                    Text("Cover concept: “\(item.coverSketchIdea)”")
                        .font(.system(size: 13.5, design: .serif))
                        .italic()
                        .foregroundStyle(EInk.inkMid)
                }
                .fixedSize(horizontal: false, vertical: true)
            }

            VStack(alignment: .leading, spacing: 10) {
                if item.hasEpub {
                    #if canImport(UIKit)
                    Button {
                        Task { await prepareAndShareEpub() }
                    } label: {
                        HStack(spacing: 8) {
                            if isPreparingEpub {
                                ProgressView().controlSize(.small).tint(EInk.paper)
                            } else {
                                Image(systemName: "square.and.arrow.up")
                            }
                            Text(isPreparingEpub ? "Preparing .epub…" : "Share .epub (XTEINK / Files)")
                        }
                        .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(InkButtonStyle())
                    .disabled(isPreparingEpub)
                    #else
                    if let file = epubShareItem {
                        ShareLink(item: file.url) {
                            Label("Share .epub", systemImage: "square.and.arrow.up")
                                .frame(maxWidth: .infinity)
                        }
                        .buttonStyle(InkButtonStyle())
                    } else {
                        Button {
                            Task { await prepareAndShareEpub() }
                        } label: {
                            Label(
                                isPreparingEpub ? "Preparing .epub…" : "Prepare .epub",
                                systemImage: "arrow.down.doc"
                            )
                            .frame(maxWidth: .infinity)
                        }
                        .buttonStyle(InkButtonStyle())
                        .disabled(isPreparingEpub)
                    }
                    #endif
                } else if item.sourceURL != nil {
                    Text("Tap Re-send once to save a shareable .epub copy for XTEINK or Files.")
                        .font(.system(size: 11.5))
                        .foregroundStyle(EInk.inkMuted)
                }

                if let epubError {
                    Text(epubError)
                        .font(.system(size: 12.5))
                        .foregroundStyle(EInk.ink)
                        .padding(8)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .inkPrintFrame(borderWidth: 1, background: EInk.paperSubtle)
                }

                if let sourceURLString = item.sourceURL, let url = URL(string: sourceURLString) {
                    HStack(spacing: 10) {
                        Link(destination: url) {
                            Text("Open Original ↗")
                        }
                        .buttonStyle(InkButtonStyle(secondary: true))

                        Button("Re-send to Kindle") {
                            dismiss()
                            Task { await vm.resendItem(item) }
                        }
                        .buttonStyle(InkButtonStyle(secondary: item.hasEpub))
                        .disabled(vm.isSending)
                    }
                }
            }
            .padding(.top, 4)

            Divider().overlay(EInk.ruleSoft).padding(.top, 8)

            VStack(alignment: .leading, spacing: 4) {
                Button(isDeleting ? "REMOVING…" : "REMOVE FROM ARCHIVE") {
                    isDeleting = true
                    Task {
                        await vm.deleteItem(item)
                        isDeleting = false
                        dismiss()
                    }
                }
                .buttonStyle(.plain)
                .font(.system(size: 11.5, weight: .semibold))
                .tracking(0.9)
                .foregroundStyle(EInk.inkMid)
                .disabled(isDeleting)

                Text("Removes from this shelf only — copies on your Kindle remain untouched.")
                    .font(.system(size: 11.5))
                    .foregroundStyle(EInk.inkMuted)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func prepareAndShareEpub() async {
        isPreparingEpub = true
        epubError = nil
        defer { isPreparingEpub = false }

        do {
            let fileURL = try await vm.downloadEpubURL(for: item)
            epubShareItem = ShareableFileItem(url: fileURL)
        } catch {
            epubError = error.localizedDescription
        }
    }

    private func metaRow(_ label: String, _ value: String) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Text(label)
                .font(.system(size: 10.5, weight: .semibold))
                .tracking(0.9)
                .foregroundStyle(EInk.inkMuted)
                .frame(width: 96, alignment: .leading)
                .padding(.top, 2)

            Text(value)
                .font(.system(size: 13))
                .foregroundStyle(EInk.ink)
                .textSelection(.enabled)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}
