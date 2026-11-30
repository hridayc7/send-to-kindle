import SwiftUI

struct ArchiveGalleryView: View {
    @Bindable var vm: PressViewModel

    private let columns = [
        GridItem(.adaptive(minimum: 155, maximum: 220), spacing: 20, alignment: .top),
    ]

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            Rectangle()
                .fill(EInk.ink)
                .frame(height: 1.5)

            // Header + Search
            ViewThatFits(in: .horizontal) {
                HStack(alignment: .bottom) {
                    headerBlock
                    Spacer()
                    searchBox.frame(width: 240)
                }
                VStack(alignment: .leading, spacing: 12) {
                    headerBlock
                    searchBox
                }
            }
            .padding(.top, 8)

            // Category filter pills
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(ArchiveCategory.allCases) { category in
                        let active = vm.activeCategory == category
                        Button {
                            vm.activeCategory = category
                        } label: {
                            Text(category.label)
                                .font(.system(size: 11, weight: .semibold))
                                .tracking(1.1)
                                .textCase(.uppercase)
                                .padding(.horizontal, 12)
                                .padding(.vertical, 6)
                                .foregroundStyle(active ? EInk.paper : EInk.inkMid)
                                .background(active ? EInk.ink : EInk.paper)
                                .overlay(
                                    Rectangle()
                                        .stroke(active ? EInk.ink : EInk.ruleSoft, lineWidth: 1)
                                )
                        }
                        .buttonStyle(.plain)
                    }
                }
            }

            // Grid or Empty State
            let items = vm.filteredArchiveItems
            if vm.isLoadingArchive && vm.archiveItems.isEmpty {
                HStack(spacing: 10) {
                    ProgressView().tint(EInk.ink)
                    Text("Loading your Kindle shelf…")
                        .font(.system(size: 14, design: .serif))
                        .italic()
                        .foregroundStyle(EInk.inkMid)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 48)
            } else if items.isEmpty {
                VStack(spacing: 10) {
                    OpenBookSketchView()
                    Text(vm.archiveItems.isEmpty ? "Your reading shelf is empty." : "No matching editions.")
                        .font(.system(size: 19, weight: .semibold, design: .serif))
                        .foregroundStyle(EInk.ink)
                    Text(
                        vm.archiveItems.isEmpty
                            ? "Paste any link, X article, text, or screenshot above to print your first Kindle edition."
                            : "Try clearing your search or selecting All categories."
                    )
                    .font(.system(size: 13.5))
                    .foregroundStyle(EInk.inkMuted)
                    .multilineTextAlignment(.center)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 48)
                .padding(.horizontal, 20)
                .overlay(
                    Rectangle()
                        .stroke(style: StrokeStyle(lineWidth: 1, dash: [5, 4]))
                        .foregroundStyle(EInk.ruleSoft)
                )
            } else {
                LazyVGrid(columns: columns, spacing: 26) {
                    ForEach(items) { item in
                        Button {
                            vm.selectedItem = item
                        } label: {
                            BookCoverCardView(item: item, vm: vm)
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(.top, 4)
            }
        }
    }

    private var headerBlock: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text("THE COLLECTION")
                .eyebrowStyle()

            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text("Sent to Kindle")
                    .font(.system(size: 25, weight: .bold, design: .serif))
                    .foregroundStyle(EInk.ink)

                if !vm.archiveItems.isEmpty {
                    Text("(\(vm.archiveItems.count))")
                        .font(.system(size: 13, design: .monospaced))
                        .foregroundStyle(EInk.inkMuted)
                }
            }
        }
    }

    private var searchBox: some View {
        HStack(spacing: 8) {
            Image(systemName: "magnifyingglass")
                .font(.system(size: 12))
                .foregroundStyle(EInk.inkMuted)
            TextField("Filter title or author…", text: $vm.searchQuery)
                .textFieldStyle(.plain)
                .font(.system(size: 13.5))
                .foregroundStyle(EInk.ink)
            if !vm.searchQuery.isEmpty {
                Button {
                    vm.searchQuery = ""
                } label: {
                    Image(systemName: "xmark")
                        .font(.system(size: 10, weight: .bold))
                        .foregroundStyle(EInk.inkMuted)
                }
                .buttonStyle(.plain)
            }
        }
        .padding(.vertical, 7)
        .overlay(alignment: .bottom) {
            Rectangle()
                .fill(EInk.ink)
                .frame(height: 1.2)
        }
    }
}

struct BookCoverCardView: View {
    let item: ArchiveItem
    let vm: PressViewModel
    @State private var isHovering = false

    var body: some View {
        VStack(alignment: .leading, spacing: 9) {
            ArchivedCoverImageView(item: item, vm: vm)
                .aspectRatio(3.0 / 4.0, contentMode: .fit)
                .clipped()
                .inkPrintFrame(borderWidth: 1.25, shadowOffset: isHovering ? 5 : 2.5, background: EInk.paper)
                .offset(x: isHovering ? -2 : 0, y: isHovering ? -2 : 0)
                .animation(.easeOut(duration: 0.14), value: isHovering)

            VStack(alignment: .leading, spacing: 2) {
                Text(item.title)
                    .font(.system(size: 14.5, weight: .semibold, design: .serif))
                    .foregroundStyle(EInk.ink)
                    .lineLimit(2)
                    .multilineTextAlignment(.leading)

                let meta = [item.author, item.shortDateLabel]
                    .filter { !$0.isEmpty }
                    .joined(separator: " · ")
                Text(meta)
                    .font(.system(size: 11.5))
                    .foregroundStyle(EInk.inkMuted)
                    .lineLimit(1)
            }
        }
        .onHover { hovering in
            isHovering = hovering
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
                .foregroundStyle(EInk.inkMid)

            Text(item.title)
                .font(.system(size: 16, weight: .bold, design: .serif))
                .foregroundStyle(EInk.ink)
                .lineLimit(4)
                .padding(.top, 8)

            Text(item.author)
                .font(.system(size: 11.5, design: .serif))
                .italic()
                .foregroundStyle(EInk.inkMid)
                .lineLimit(2)
                .padding(.top, 4)

            Spacer(minLength: 8)

            Rectangle()
                .fill(EInk.ink)
                .frame(height: 1)
                .padding(.bottom, 5)

            Text(item.domainLabel.uppercased())
                .font(.system(size: 8.5, weight: .semibold))
                .tracking(1.0)
                .foregroundStyle(EInk.inkMuted)
                .lineLimit(1)
        }
        .padding(14)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(EInk.paper)
    }
}
