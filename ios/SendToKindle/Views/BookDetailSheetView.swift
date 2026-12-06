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
        NavigationStack {
            ScrollView {
                VStack(spacing: 20) {
                    ArchivedCoverImageView(item: item, vm: vm)
                        .aspectRatio(3.0 / 4.0, contentMode: .fit)
                        .frame(width: 210)
                        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                        .overlay(
                            RoundedRectangle(cornerRadius: 12, style: .continuous)
                                .stroke(Color.black.opacity(0.12), lineWidth: 0.75)
                        )
                        .shadow(color: .black.opacity(0.12), radius: 12, y: 6)

                    VStack(spacing: 6) {
                        Text("\(item.category.uppercased()) · \(item.readMinutes) MIN READ")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(.secondary)

                        Text(item.title)
                            .font(.title2.weight(.bold))
                            .multilineTextAlignment(.center)

                        Text(item.author)
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }
                    .padding(.horizontal, 12)

                    if !item.summary.isEmpty {
                        Text(item.summary)
                            .font(.subheadline)
                            .foregroundStyle(.primary)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(14)
                            .background(Color.white, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                    }

                    // Action Buttons
                    VStack(spacing: 10) {
                        if item.hasEpub {
                            #if canImport(UIKit)
                            Button {
                                Task { await prepareAndShareEpub() }
                            } label: {
                                HStack(spacing: 8) {
                                    if isPreparingEpub {
                                        ProgressView().controlSize(.small).tint(.white)
                                    } else {
                                        Image(systemName: "square.and.arrow.up")
                                    }
                                    Text(isPreparingEpub ? "Preparing .epub…" : "Share .epub (Kindle / Books / Files)")
                                        .font(.subheadline.weight(.semibold))
                                }
                                .frame(maxWidth: .infinity)
                                .padding(.vertical, 14)
                                .foregroundStyle(.white)
                                .background(EInk.ink, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                            }
                            .buttonStyle(.plain)
                            .disabled(isPreparingEpub)
                            #else
                            if let file = epubShareItem {
                                ShareLink(item: file.url) {
                                    Label("Share .epub", systemImage: "square.and.arrow.up")
                                        .frame(maxWidth: .infinity)
                                        .padding(.vertical, 12)
                                }
                            } else {
                                Button {
                                    Task { await prepareAndShareEpub() }
                                } label: {
                                    Label(isPreparingEpub ? "Preparing .epub…" : "Prepare .epub", systemImage: "arrow.down.doc")
                                        .frame(maxWidth: .infinity)
                                        .padding(.vertical, 12)
                                }
                                .disabled(isPreparingEpub)
                            }
                            #endif
                        }

                        if let epubError {
                            Text(epubError)
                                .font(.footnote)
                                .foregroundStyle(.red)
                        }

                        if let sourceURLString = item.sourceURL, let url = URL(string: sourceURLString) {
                            HStack(spacing: 10) {
                                Link(destination: url) {
                                    Label("Original", systemImage: "safari")
                                        .font(.subheadline.weight(.medium))
                                        .frame(maxWidth: .infinity)
                                        .padding(.vertical, 12)
                                        .foregroundStyle(.primary)
                                        .background(Color.white, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                                }

                                Button {
                                    dismiss()
                                    Task { await vm.resendItem(item) }
                                } label: {
                                    Label("Re-send", systemImage: "arrow.clockwise")
                                        .font(.subheadline.weight(.medium))
                                        .frame(maxWidth: .infinity)
                                        .padding(.vertical, 12)
                                        .foregroundStyle(.primary)
                                        .background(Color.white, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                                }
                                .buttonStyle(.plain)
                                .disabled(vm.isSending)
                            }
                        }
                    }

                    // Metadata Card
                    VStack(spacing: 0) {
                        metaRow("Sent", item.fullDateLabel)
                        Divider().padding(.leading, 14)
                        metaRow("Source", item.domainLabel)
                        if !(item.kindleEmail.isEmpty && vm.kindleEmail.isEmpty) {
                            Divider().padding(.leading, 14)
                            metaRow("Kindle", item.kindleEmail.isEmpty ? vm.kindleEmail : item.kindleEmail)
                        }
                    }
                    .background(Color.white, in: RoundedRectangle(cornerRadius: 14, style: .continuous))

                    // Remove button
                    Button(role: .destructive) {
                        isDeleting = true
                        Task {
                            await vm.deleteItem(item)
                            isDeleting = false
                            dismiss()
                        }
                    } label: {
                        Text(isDeleting ? "Removing…" : "Remove from Library")
                            .font(.subheadline.weight(.medium))
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 12)
                            .background(Color.white, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                    }
                    .disabled(isDeleting)
                }
                .padding(16)
            }
            .background(surfaceGroupedBackground)
            .navigationTitle("Book Details")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Done") { dismiss() }
                }
            }
        }
        .preferredColorScheme(.light)
        #if canImport(UIKit)
        .sheet(item: $epubShareItem) { file in
            ActivityShareSheet(fileURL: file.url)
                .presentationDetents([.medium, .large])
        }
        #endif
    }

    private var surfaceGroupedBackground: Color {
        #if os(iOS)
        return Color(uiColor: .systemGroupedBackground)
        #else
        return EInk.paperSubtle
        #endif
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
        HStack {
            Text(label)
                .font(.subheadline)
                .foregroundStyle(.secondary)
            Spacer()
            Text(value)
                .font(.subheadline)
                .foregroundStyle(.primary)
                .lineLimit(1)
                .truncationMode(.middle)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 11)
    }
}
