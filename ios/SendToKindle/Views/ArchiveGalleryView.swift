import SwiftUI

struct ArchiveGalleryView: View {
    @Bindable var vm: PressViewModel

    private let columns = [
        GridItem(.adaptive(minimum: 155, maximum: 220), spacing: 16, alignment: .top),
    ]

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            // Native pill category filters
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(ArchiveCategory.allCases) { category in
                        let active = vm.activeCategory == category
                        Button {
                            vm.activeCategory = category
                        } label: {
                            Text(category.label)
                                .font(.subheadline.weight(active ? .semibold : .medium))
                                .padding(.horizontal, 14)
                                .padding(.vertical, 7)
                                .foregroundStyle(active ? EInk.primaryButtonFg : Color.primary)
                                .background(
                                    Capsule()
                                        .fill(active ? EInk.primaryButtonBg : EInk.cardBackground)
                                )
                                .overlay(
                                    Capsule()
                                        .stroke(active ? Color.clear : EInk.cardBorder, lineWidth: 1)
                                )
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(.vertical, 2)
            }

            let items = vm.filteredArchiveItems
            if vm.isLoadingArchive && vm.archiveItems.isEmpty {
                VStack(spacing: 12) {
                    ProgressView().tint(.primary)
                    Text("Loading your library…")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 64)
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
                            ? "Share any link from Safari or X, or tap Send below to create your first Kindle book."
                            : "Try clearing your search or switching to All."
                    )
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 16)

                    if vm.archiveItems.isEmpty {
                        Button {
                            vm.selectedTab = .send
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
            } else {
                LazyVGrid(columns: columns, spacing: 20) {
                    ForEach(items) { item in
                        Button {
                            vm.selectedItem = item
                        } label: {
                            BookCoverCardView(item: item, vm: vm)
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
        }
    }
}

struct BookCoverCardView: View {
    let item: ArchiveItem
    let vm: PressViewModel

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            ArchivedCoverImageView(item: item, vm: vm)
                .aspectRatio(3.0 / 4.0, contentMode: .fit)
                .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .stroke(EInk.cardBorder, lineWidth: 0.75)
                )
                .shadow(color: .black.opacity(0.08), radius: 6, y: 3)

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
    @State private var coverData: Data?

    var body: some View {
        ZStack {
            if let coverData, let img = Image(jpegOrPNGData: coverData) {
                img
                    .resizable()
                    .scaledToFill()
            } else {
                fallbackTypographyCover
            }
        }
        .task(id: item.id) {
            guard item.hasCover else { return }
            coverData = await vm.loadCoverData(for: item)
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
