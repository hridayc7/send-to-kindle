import SwiftUI

#if canImport(UIKit)
import UIKit
#elseif canImport(AppKit)
import AppKit
#endif

struct ArchiveGalleryView: View {
    @Bindable var vm: PressViewModel
    @Binding var isEditing: Bool
    @Binding var selectedIDs: Set<String>
    var showCategoryPills: Bool = true
    @State private var quickShareItem: ShareableFileItem?
    @Namespace private var categoryPillNamespace

    private let columns = [
        GridItem(.adaptive(minimum: 155, maximum: 220), spacing: 16, alignment: .top),
    ]

    var body: some View {
        let items = vm.filteredArchiveItems
        let itemIDs = items.map(\.id)

        VStack(alignment: .leading, spacing: 16) {
            if showCategoryPills {
                // Smooth sliding category filter pills
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(ArchiveCategory.allCases) { category in
                            let active = vm.activeCategory == category
                            Button {
                                withAnimation(.snappy(duration: 0.26, extraBounce: 0.04)) {
                                    vm.activeCategory = category
                                }
                            } label: {
                                Text(category.label)
                                    .font(.subheadline.weight(active ? .semibold : .medium))
                                    .padding(.horizontal, 14)
                                    .padding(.vertical, 7)
                                    .foregroundStyle(active ? EInk.primaryButtonFg : Color.primary)
                                    .background {
                                        if active {
                                            Capsule()
                                                .fill(EInk.primaryButtonBg)
                                                .matchedGeometryEffect(id: "activeCategoryPill", in: categoryPillNamespace)
                                        } else {
                                            Capsule()
                                                .fill(EInk.cardBackground)
                                                .overlay(
                                                    Capsule()
                                                        .stroke(EInk.cardBorder, lineWidth: 1)
                                                )
                                        }
                                    }
                            }
                            .buttonStyle(.plain)
                        }
                    }
                    .padding(.vertical, 2)
                }
            }

            if vm.isLoadingArchive && vm.archiveItems.isEmpty {
                VStack(spacing: 12) {
                    ProgressView().tint(.primary)
                    Text("Loading your library…")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 64)
                .transition(.opacity)
            } else if items.isEmpty {
                VStack(spacing: 12) {
                    Image(systemName: vm.archiveItems.isEmpty ? "books.vertical" : "magnifyingglass")
                        .font(.system(size: 36, weight: .light))
                        .foregroundStyle(.secondary)

                    Text(vm.archiveItems.isEmpty ? "Your Library is Empty" : "No Matching Books")
                        .font(.headline)
                        .foregroundStyle(.primary)

                    Text(
                        vm.archiveItems.isEmpty
                            ? "Share any link from Safari or X, or tap + above to create your first Kindle book."
                            : "Try a different keyword or switch back to All."
                    )
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 16)

                    if vm.archiveItems.isEmpty {
                        Button {
                            vm.showSendSheet = true
                        } label: {
                            Label("Send First Article", systemImage: "paperplane.fill")
                                .font(.subheadline.weight(.semibold))
                                .padding(.horizontal, 18)
                                .padding(.vertical, 10)
                                .foregroundStyle(EInk.primaryButtonFg)
                                .background(EInk.primaryButtonBg, in: Capsule())
                        }
                        .buttonStyle(.plain)
                        .padding(.top, 4)
                    }
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 48)
                .padding(.horizontal, 20)
                .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
                .transition(.opacity.combined(with: .scale(scale: 0.97)))
            } else {
                LazyVGrid(columns: columns, spacing: 20) {
                    ForEach(items) { item in
                        let isSelected = selectedIDs.contains(item.id)
                        Button {
                            if isEditing {
                                toggleSelection(item.id)
                            } else {
                                vm.selectedItem = item
                            }
                        } label: {
                            BookCoverCardView(
                                item: item,
                                vm: vm,
                                isEditing: isEditing,
                                isSelected: isSelected
                            )
                        }
                        .buttonStyle(.plain)
                        .transition(.opacity.combined(with: .scale(scale: 0.94)))
                        .contextMenu {
                            if item.hasEpub {
                                Button {
                                    Task {
                                        if let url = try? await vm.downloadEpubURL(for: item) {
                                            quickShareItem = ShareableFileItem(url: url)
                                        }
                                    }
                                } label: {
                                    Label("Share .epub", systemImage: "square.and.arrow.up")
                                }
                            }

                            if let urlString = item.sourceURL, !urlString.isEmpty {
                                Button {
                                    Task { await vm.resendItem(item) }
                                } label: {
                                    Label("Re-send to Kindle", systemImage: "arrow.clockwise")
                                }
                            }

                            Divider()

                            Button(role: .destructive) {
                                Task { await vm.deleteItem(item) }
                            } label: {
                                Label("Delete", systemImage: "trash")
                            }
                        }
                    }
                }
            }
        }
        .animation(.snappy(duration: 0.28, extraBounce: 0.04), value: itemIDs)
        #if canImport(UIKit)
        .sheet(item: $quickShareItem) { file in
            ActivityShareSheet(fileURL: file.url)
                .presentationDetents([.medium, .large])
        }
        #endif
    }

    private func toggleSelection(_ id: String) {
        withAnimation(.snappy(duration: 0.16)) {
            if selectedIDs.contains(id) {
                selectedIDs.remove(id)
            } else {
                selectedIDs.insert(id)
            }
        }
    }
}

struct BookCoverCardView: View {
    let item: ArchiveItem
    let vm: PressViewModel
    var isEditing: Bool = false
    var isSelected: Bool = false

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            ZStack(alignment: .topTrailing) {
                ArchivedCoverImageView(item: item, vm: vm)
                    .aspectRatio(3.0 / 4.0, contentMode: .fit)
                    .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .stroke(isSelected ? Color.primary : EInk.cardBorder, lineWidth: isSelected ? 2.5 : 0.75)
                    )
                    .opacity(isEditing && !isSelected ? 0.72 : 1.0)
                    .shadow(color: .black.opacity(0.08), radius: 6, y: 3)

                if isEditing {
                    Image(systemName: isSelected ? "checkmark.circle.fill" : "circle")
                        .font(.system(size: 22, weight: .semibold))
                        .foregroundStyle(isSelected ? EInk.primaryButtonFg : Color.white)
                        .background(
                            Circle()
                                .fill(isSelected ? EInk.primaryButtonBg : Color.black.opacity(0.35))
                                .padding(2)
                        )
                        .padding(8)
                        .transition(.scale.combined(with: .opacity))
                }
            }
            .animation(.snappy(duration: 0.18), value: isEditing)
            .animation(.snappy(duration: 0.14), value: isSelected)

            VStack(alignment: .leading, spacing: 2) {
                Text(item.title)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(.primary)
                    .lineLimit(2)
                    .multilineTextAlignment(.leading)

                let meta = [item.author, item.shortDateLabel]
                    .filter { !$0.isEmpty }
                    .joined(separator: " · ")
                Text(meta)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
        }
    }
}

struct ArchivedCoverImageView: View {
    let item: ArchiveItem
    let vm: PressViewModel
    @State private var loadedImage: PlatformImage?

    private var resolvedImage: PlatformImage? {
        loadedImage ?? CoverMemoryCache.shared.image(forKey: item.id)
    }

    var body: some View {
        ZStack {
            if let img = resolvedImage {
                #if canImport(UIKit)
                Image(uiImage: img)
                    .resizable()
                    .scaledToFill()
                #elseif canImport(AppKit)
                Image(nsImage: img)
                    .resizable()
                    .scaledToFill()
                #endif
            } else {
                fallbackTypographyCover
            }
        }
        .task(id: item.id) {
            guard item.hasCover else { return }
            if let cached = CoverMemoryCache.shared.image(forKey: item.id) {
                if loadedImage == nil { loadedImage = cached }
                return
            }
            _ = await vm.loadCoverData(for: item)
            if let decoded = CoverMemoryCache.shared.image(forKey: item.id) {
                withAnimation(.easeOut(duration: 0.16)) {
                    loadedImage = decoded
                }
            }
        }
    }

    private var fallbackTypographyCover: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("\(item.category.uppercased()) · \(item.readMinutes) MIN")
                .font(.system(size: 8.5, weight: .bold))
                .tracking(1.1)
                .foregroundStyle(EInk.bookInkMid)

            Text(item.title)
                .font(.system(size: 16, weight: .bold, design: .serif))
                .foregroundStyle(EInk.bookInk)
                .lineLimit(4)
                .padding(.top, 8)

            Text(item.author)
                .font(.system(size: 11.5, design: .serif))
                .italic()
                .foregroundStyle(EInk.bookInkMid)
                .lineLimit(2)
                .padding(.top, 4)

            Spacer(minLength: 8)

            Rectangle()
                .fill(EInk.bookInk)
                .frame(height: 1)
                .padding(.bottom, 5)

            Text(item.domainLabel.uppercased())
                .font(.system(size: 8.5, weight: .semibold))
                .tracking(1.0)
                .foregroundStyle(EInk.bookInkMuted)
                .lineLimit(1)
        }
        .padding(14)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(EInk.bookPaper)
    }
}
