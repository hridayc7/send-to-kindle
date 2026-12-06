import PhotosUI
import SwiftUI

#if canImport(UIKit)
import UIKit
#elseif canImport(AppKit)
import AppKit
#endif

/// Classic E-Ink Press monochrome editorial layout (toggleable in Settings/Profile).
struct EditorialPressView: View {
    @Bindable var vm: PressViewModel
    @State private var selectedPhotoItem: PhotosPickerItem?
    @State private var quickShareItem: ShareableFileItem?

    private let columns = [
        GridItem(.adaptive(minimum: 155, maximum: 220), spacing: 20, alignment: .top),
    ]

    var body: some View {
        ScrollView {
            VStack(spacing: 0) {
                masthead
                    .padding(.bottom, 18)

                Rectangle()
                    .fill(EInk.ink)
                    .frame(height: 1.5)

                VStack(spacing: 28) {
                    editorialSendBar
                        .padding(.top, 26)

                    if vm.isLiveStageVisible {
                        editorialStatusCard
                            .transition(.opacity.combined(with: .move(edge: .top)))
                    }

                    editorialArchiveSection
                }
                .animation(.easeOut(duration: 0.2), value: vm.isLiveStageVisible)
            }
            .frame(maxWidth: 1020)
            .padding(.horizontal, 20)
            .padding(.top, 18)
            .padding(.bottom, 56)
            .frame(maxWidth: .infinity)
        }
        .background(EInk.paper)
        .refreshable {
            await vm.loadArchive()
        }
        .sheet(isPresented: $vm.showSettings) {
            EditorialSettingsSheetView(vm: vm)
        }
        #if canImport(UIKit)
        .sheet(item: $quickShareItem) { file in
            ActivityShareSheet(fileURL: file.url)
                .presentationDetents([.medium, .large])
        }
        #endif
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

    // MARK: - Masthead

    private var masthead: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .bottom, spacing: 16) {
                mastheadBrand
                Spacer()
                mastheadActions
            }
            VStack(alignment: .leading, spacing: 12) {
                mastheadBrand
                mastheadActions
            }
        }
    }

    private var mastheadBrand: some View {
        HStack(spacing: 12) {
            Image("InkStillMark")
                .resizable()
                .interpolation(.high)
                .scaledToFit()
                .frame(width: 40, height: 40)
                .clipShape(RoundedRectangle(cornerRadius: 9, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 9, style: .continuous)
                        .stroke(EInk.ink, lineWidth: 1.2)
                )

            VStack(alignment: .leading, spacing: 2) {
                Text("PERSONAL READING PRESS")
                    .eyebrowStyle()
                Text("SimpleInk")
                    .font(.system(size: 27, weight: .bold, design: .serif))
                    .foregroundStyle(EInk.ink)
            }
        }
    }

    private var mastheadActions: some View {
        HStack(spacing: 10) {
            if let q = vm.usage, !q.isUnlimited, q.dailyLimit > 0 {
                Button {
                    vm.showSettings = true
                } label: {
                    Text("\(q.dailyUsed)/\(q.dailyLimit) today")
                        .font(.system(size: 11, weight: .semibold, design: .monospaced))
                        .foregroundStyle(q.dailyRemaining == 0 ? EInk.paper : EInk.ink)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 5)
                        .background(q.dailyRemaining == 0 ? EInk.ink : EInk.paperSubtle)
                        .overlay(Rectangle().stroke(EInk.ink, lineWidth: 1))
                        .lineLimit(1)
                }
                .buttonStyle(.plain)
            } else {
                Button {
                    vm.showSettings = true
                } label: {
                    Text(vm.kindleEmail.isEmpty ? "EPUB Shelf · Setup" : "→ \(vm.kindleEmail)")
                        .font(.system(size: 11.5, design: .monospaced))
                        .foregroundStyle(EInk.inkMid)
                        .padding(.horizontal, 9)
                        .padding(.vertical, 5)
                        .background(EInk.paperSubtle)
                        .overlay(Rectangle().stroke(EInk.ruleSoft, lineWidth: 1))
                        .lineLimit(1)
                }
                .buttonStyle(.plain)
            }

            Button {
                Task { await vm.loadArchive() }
            } label: {
                Image(systemName: "arrow.clockwise")
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(EInk.inkMid)
            }
            .buttonStyle(.plain)

            Button {
                vm.showSettings = true
            } label: {
                Image(systemName: "person.crop.circle")
                    .font(.system(size: 17, weight: .medium))
                    .foregroundStyle(EInk.ink)
            }
            .buttonStyle(.plain)
        }
    }

    // MARK: - Editorial Send Bar

    private var editorialSendBar: some View {
        VStack(alignment: .leading, spacing: 12) {
            VStack(spacing: 0) {
                VStack(alignment: .leading, spacing: 10) {
                    TextField("Paste a link, X article, or text…", text: $vm.inputText, axis: .vertical)
                        .textFieldStyle(.plain)
                        .font(.system(size: 17, design: .serif))
                        .foregroundStyle(EInk.ink)
                        .lineLimit(1...5)
                        .padding(.vertical, 4)

                    HStack(spacing: 8) {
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

                        PhotosPicker(selection: $selectedPhotoItem, matching: .images) {
                            Image(systemName: "photo")
                                .font(.system(size: 15))
                                .foregroundStyle(EInk.inkMid)
                                .frame(width: 36, height: 36)
                                .overlay(Rectangle().stroke(EInk.ruleSoft, lineWidth: 1))
                        }
                        .buttonStyle(.plain)

                        Spacer()

                        Button {
                            Task { await vm.submitCurrentInput() }
                        } label: {
                            Text(vm.isSending ? "Generating…" : "Send to Kindle")
                                .lineLimit(1)
                        }
                        .buttonStyle(InkButtonStyle())
                        .disabled(!vm.canSubmit)
                    }
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 12)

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
                        Spacer()
                        Button("REMOVE") { vm.clearAttachment() }
                            .buttonStyle(.plain)
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundStyle(EInk.inkMid)
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 9)
                    .background(EInk.paperSubtle)
                }
            }
            .inkPrintFrame(borderWidth: 1.5, shadowOffset: 4)

            HStack(spacing: 8) {
                Text("COVER")
                    .font(.system(size: 10, weight: .bold))
                    .tracking(1.4)
                    .foregroundStyle(EInk.inkMuted)

                ForEach(Array(CoverMode.allCases.enumerated()), id: \.element.id) { idx, mode in
                    if idx > 0 {
                        Text("·").foregroundStyle(EInk.inkMuted)
                    }
                    Button {
                        vm.coverMode = mode
                    } label: {
                        Text(mode.label)
                            .font(.system(size: 12, weight: vm.coverMode == mode ? .bold : .medium))
                            .foregroundStyle(vm.coverMode == mode ? EInk.ink : EInk.inkMuted)
                            .underline(vm.coverMode == mode)
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(.horizontal, 2)

            if let error = vm.sendError {
                Text(error)
                    .font(.system(size: 13))
                    .foregroundStyle(EInk.ink)
                    .padding(12)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .inkPrintFrame(borderWidth: 1, background: EInk.paperSubtle)
            }
        }
    }

    // MARK: - Editorial Generating Status Card

    private var editorialStatusCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text(vm.isDelivered ? "EDITION READY" : "GENERATING NOW")
                    .eyebrowStyle()
                Spacer()
                Text(String(format: "%.1fs", vm.elapsedSeconds))
                    .font(.system(size: 11.5, design: .monospaced))
                    .foregroundStyle(EInk.inkMuted)
            }

            if vm.isDelivered {
                HStack(spacing: 14) {
                    if let data = vm.liveCoverData, let img = Image(jpegOrPNGData: data) {
                        img
                            .resizable()
                            .scaledToFill()
                            .frame(width: 56, height: 74)
                            .clipped()
                            .overlay(Rectangle().stroke(EInk.ink, lineWidth: 1))
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        Text(vm.liveHeadline)
                            .font(.system(size: 17, weight: .bold, design: .serif))
                            .foregroundStyle(EInk.ink)
                        Text(vm.deliveredMessage)
                            .font(.system(size: 12.5))
                            .foregroundStyle(EInk.inkMid)
                    }
                    Spacer()
                }
                HStack(spacing: 10) {
                    if let item = vm.lastDeliveredItem {
                        Button("View Book") { vm.selectedItem = item }
                            .buttonStyle(InkButtonStyle())
                    }
                    Button("Dismiss") { vm.dismissLiveStage() }
                        .buttonStyle(InkButtonStyle(secondary: true))
                }
            } else {
                if let title = vm.draftTitle, !title.isEmpty {
                    Text(title)
                        .font(.system(size: 16, weight: .bold, design: .serif))
                        .foregroundStyle(EInk.ink)
                }

                PressStepChecklistView(
                    currentStage: vm.currentStage,
                    completedStages: vm.completedStages,
                    isSending: vm.isSending,
                    stepDetails: vm.stepDetails,
                    isEditorial: true
                )

                Text("Generation will still complete if you close SimpleInk — we'll notify you when your book is ready.")
                    .font(.system(size: 12))
                    .foregroundStyle(EInk.inkMid)
            }
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .inkPrintFrame(borderWidth: 1.5, shadowOffset: 4, background: EInk.paperSubtle)
    }

    // MARK: - Editorial Archive Grid

    private var editorialArchiveSection: some View {
        VStack(alignment: .leading, spacing: 18) {
            Rectangle().fill(EInk.ink).frame(height: 1.5)

            VStack(alignment: .leading, spacing: 12) {
                VStack(alignment: .leading, spacing: 3) {
                    Text("THE COLLECTION").eyebrowStyle()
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

                HStack(spacing: 8) {
                    Image(systemName: "magnifyingglass")
                        .font(.system(size: 12))
                        .foregroundStyle(EInk.inkMuted)
                    TextField("Filter title or author…", text: $vm.searchQuery)
                        .textFieldStyle(.plain)
                        .font(.system(size: 13.5))
                        .foregroundStyle(EInk.ink)
                    if !vm.searchQuery.isEmpty {
                        Button { vm.searchQuery = "" } label: {
                            Image(systemName: "xmark")
                                .font(.system(size: 10, weight: .bold))
                                .foregroundStyle(EInk.inkMuted)
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(.vertical, 7)
                .overlay(alignment: .bottom) {
                    Rectangle().fill(EInk.ink).frame(height: 1.2)
                }
            }
            .padding(.top, 6)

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
                                .overlay(Rectangle().stroke(active ? EInk.ink : EInk.ruleSoft, lineWidth: 1))
                        }
                        .buttonStyle(.plain)
                    }
                }
            }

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
                    Text(vm.archiveItems.isEmpty
                         ? "Paste any link, X article, text, or screenshot above to print your first Kindle edition."
                         : "Try clearing your search or selecting All categories.")
                        .font(.system(size: 13.5))
                        .foregroundStyle(EInk.inkMuted)
                        .multilineTextAlignment(.center)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 44)
                .padding(.horizontal, 20)
                .overlay(Rectangle().stroke(style: StrokeStyle(lineWidth: 1, dash: [5, 4])).foregroundStyle(EInk.ruleSoft))
            } else {
                LazyVGrid(columns: columns, spacing: 24) {
                    ForEach(items) { item in
                        Button {
                            vm.selectedItem = item
                        } label: {
                            VStack(alignment: .leading, spacing: 9) {
                                ArchivedCoverImageView(item: item, vm: vm)
                                    .aspectRatio(3.0 / 4.0, contentMode: .fit)
                                    .clipped()
                                    .inkPrintFrame(borderWidth: 1.25, shadowOffset: 2.5, background: EInk.bookPaper)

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
                        }
                        .buttonStyle(.plain)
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
        if let str = pb.string(forType: .string) {
            vm.inputText = str
        }
        #endif
    }
}

// MARK: - Classic Editorial Settings Sheet (with Interface Style Toggle)

struct EditorialSettingsSheetView: View {
    @Bindable var vm: PressViewModel
    @AppStorage(AppUIStyle.storageKey) private var uiStyleRaw: String = AppUIStyle.standard.rawValue
    @Environment(\.dismiss) private var dismiss

    @State private var kindleEmailInput: String = ""
    @State private var selectedCoverStyle: CoverMode = .sketch
    @State private var copiedSender: Bool = false
    @State private var showAmazonSettings: Bool = false
    @State private var showSetupGuide: Bool = false
    @State private var isSaving: Bool = false
    @State private var isSavingStyle: Bool = false
    @State private var savedBanner: Bool = false
    @State private var savedStyleBanner: Bool = false
    @State private var errorMessage: String?
    @State private var showDeleteConfirm: Bool = false
    @State private var isDeleting: Bool = false

    private var userInitials: String {
        let raw = (vm.currentUser?.displayName ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let parts = raw.split(separator: " ")
        if parts.count >= 2 { return "\(parts[0].prefix(1))\(parts[1].prefix(1))".uppercased() }
        if let first = parts.first, !first.isEmpty { return String(first.prefix(2)).uppercased() }
        return "SI"
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("READER PROFILE & PRESS").eyebrowStyle()
                        Text("Profile")
                            .font(.system(size: 26, weight: .bold, design: .serif))
                            .foregroundStyle(EInk.ink)
                    }
                    Spacer()
                    Button { dismiss() } label: {
                        Image(systemName: "xmark")
                            .font(.system(size: 14, weight: .semibold))
                            .foregroundStyle(EInk.ink)
                            .frame(width: 32, height: 32)
                            .overlay(Rectangle().stroke(EInk.ruleSoft, lineWidth: 1))
                    }
                    .buttonStyle(.plain)
                }

                Rectangle().fill(EInk.ink).frame(height: 1.5)

                // 1. Reader Identity Card
                if let user = vm.currentUser {
                    HStack(spacing: 14) {
                        Text(userInitials)
                            .font(.system(size: 18, weight: .bold, design: .serif))
                            .foregroundStyle(EInk.paper)
                            .frame(width: 48, height: 48)
                            .background(EInk.ink)

                        VStack(alignment: .leading, spacing: 3) {
                            HStack(spacing: 8) {
                                Text(user.displayName.isEmpty ? "SimpleInk Reader" : user.displayName)
                                    .font(.system(size: 18, weight: .bold, design: .serif))
                                    .foregroundStyle(EInk.ink)
                                    .lineLimit(1)

                                Text(vm.usage?.isUnlimited == true ? "OWNER" : "BETA")
                                    .font(.system(size: 9.5, weight: .bold))
                                    .tracking(1.1)
                                    .foregroundStyle(EInk.paper)
                                    .padding(.horizontal, 6)
                                    .padding(.vertical, 2)
                                    .background(EInk.ink)
                            }
                            if !user.email.isEmpty {
                                Text(user.email)
                                    .font(.system(size: 12.5))
                                    .foregroundStyle(EInk.inkMid)
                                    .lineLimit(1)
                            }
                            Text("Signed in via \(user.provider.capitalized)")
                                .font(.system(size: 11, design: .monospaced))
                                .foregroundStyle(EInk.inkMuted)
                        }
                        Spacer(minLength: 0)
                    }
                    .padding(14)
                    .inkPrintFrame(borderWidth: 1.25, background: EInk.paperSubtle)
                }

                // 2. Interface Style Toggle
                VStack(alignment: .leading, spacing: 10) {
                    Text("INTERFACE STYLE").eyebrowStyle()
                    HStack(spacing: 8) {
                        ForEach(AppUIStyle.allCases) { style in
                            let selected = (uiStyleRaw == style.rawValue)
                            Button {
                                uiStyleRaw = style.rawValue
                                if style == .standard {
                                    dismiss()
                                }
                            } label: {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(style.label)
                                        .font(.system(size: 13, weight: .bold))
                                    Text(style.subtitle)
                                        .font(.system(size: 10.5))
                                        .opacity(0.8)
                                        .lineLimit(2)
                                }
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .padding(10)
                                .foregroundStyle(selected ? EInk.paper : EInk.ink)
                                .background(selected ? EInk.ink : EInk.paperSubtle)
                                .overlay(Rectangle().stroke(selected ? EInk.ink : EInk.ruleSoft, lineWidth: 1.25))
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }

                // 3. Usage & Quotas
                usageSection

                // 4. Default Cover Design
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text("DEFAULT COVER DESIGN").eyebrowStyle()
                        Spacer()
                        if isSavingStyle {
                            ProgressView().controlSize(.mini).tint(EInk.ink)
                        } else if savedStyleBanner {
                            Text("Saved ✓")
                                .font(.system(size: 11.5, weight: .semibold))
                                .foregroundStyle(EInk.ink)
                        }
                    }

                    CoverStylePickerView(
                        selection: Binding(
                            get: { selectedCoverStyle },
                            set: { newStyle in
                                selectedCoverStyle = newStyle
                                Task { await saveCoverStyle(newStyle) }
                            }
                        ),
                        isDisabled: isSavingStyle
                    )
                }

                Divider().overlay(EInk.ruleSoft)

                // 5. Kindle Email Delivery
                VStack(alignment: .leading, spacing: 12) {
                    Text("KINDLE EMAIL DELIVERY").eyebrowStyle()

                    TextField("yourname@kindle.com (leave blank for .epub only)", text: $kindleEmailInput)
                        .textFieldStyle(.plain)
                        .font(.system(size: 14, design: .monospaced))
                        .foregroundStyle(EInk.ink)
                        #if os(iOS)
                        .keyboardType(.emailAddress)
                        .textInputAutocapitalization(.never)
                        #endif
                        .autocorrectionDisabled()
                        .padding(12)
                        .inkPrintFrame(borderWidth: 1.5)

                    HStack(spacing: 8) {
                        Button(isSaving ? "Saving…" : "Save Kindle Email") {
                            Task { await save() }
                        }
                        .buttonStyle(InkButtonStyle())
                        .disabled(isSaving)

                        if savedBanner {
                            Text("Saved ✓")
                                .font(.system(size: 12.5, weight: .semibold))
                                .foregroundStyle(EInk.ink)
                        }
                    }

                    if let errorMessage {
                        Text(errorMessage)
                            .font(.system(size: 13))
                            .foregroundStyle(EInk.ink)
                            .padding(10)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .inkPrintFrame(borderWidth: 1, background: EInk.paperSubtle)
                    }
                }

                // 6. Amazon Approved Sender
                VStack(alignment: .leading, spacing: 10) {
                    Text("YOUR PERSONAL SENDER EMAIL").eyebrowStyle()
                    Text("Make sure this address is listed under Amazon → Personal Document Settings → Approved Personal Document E-mail List:")
                        .font(.system(size: 13))
                        .foregroundStyle(EInk.inkMid)

                    HStack(spacing: 8) {
                        Text(vm.senderEmail)
                            .font(.system(size: 12.5, design: .monospaced))
                            .foregroundStyle(EInk.ink)
                            .lineLimit(1)
                            .truncationMode(.middle)
                            .frame(maxWidth: .infinity, alignment: .leading)

                        Button(copiedSender ? "Copied ✓" : "Copy") {
                            copyToClipboard(vm.senderEmail)
                            copiedSender = true
                            Task {
                                try? await Task.sleep(for: .seconds(2))
                                copiedSender = false
                            }
                        }
                        .buttonStyle(InkButtonStyle(secondary: true))
                    }
                    .padding(10)
                    .inkPrintFrame(borderWidth: 1, background: EInk.paperSubtle)

                    #if canImport(SafariServices) && canImport(UIKit)
                    Button {
                        showAmazonSettings = true
                    } label: {
                        HStack(spacing: 6) {
                            Text("Open Amazon Kindle Settings")
                            Image(systemName: "arrow.up.right")
                        }
                        .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(InkButtonStyle(secondary: true))
                    #else
                    Link(destination: KindleOnboardingView.amazonPersonalDocsURL) {
                        Text("Open Amazon Kindle Settings ↗").frame(maxWidth: .infinity)
                    }
                    .buttonStyle(InkButtonStyle(secondary: true))
                    #endif
                }

                // 6.5 Kindle & Share Sheet Setup Guide
                VStack(alignment: .leading, spacing: 10) {
                    Text("HELP & SETUP").eyebrowStyle()

                    Button {
                        showSetupGuide = true
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "book.pages")
                                .font(.system(size: 15, weight: .semibold))
                                .foregroundStyle(EInk.paper)
                                .frame(width: 32, height: 32)
                                .background(EInk.ink)

                            VStack(alignment: .leading, spacing: 2) {
                                Text("Kindle & Share Sheet Setup Guide")
                                    .font(.system(size: 14, weight: .semibold, design: .serif))
                                    .foregroundStyle(EInk.ink)
                                Text("3-step visual guide · @kindle.com, sender & Share Sheet")
                                    .font(.system(size: 11.5))
                                    .foregroundStyle(EInk.inkMid)
                            }

                            Spacer(minLength: 4)

                            Image(systemName: "chevron.right")
                                .font(.system(size: 11, weight: .semibold))
                                .foregroundStyle(EInk.inkMid)
                        }
                        .padding(12)
                        .inkPrintFrame(borderWidth: 1, background: EInk.paperSubtle)
                    }
                    .buttonStyle(.plain)
                }

                Divider().overlay(EInk.ruleSoft)

                // 7. Sign Out & Delete
                VStack(alignment: .leading, spacing: 14) {
                    Button {
                        dismiss()
                        vm.signOut()
                    } label: {
                        Text("Sign Out").frame(maxWidth: .infinity)
                    }
                    .buttonStyle(InkButtonStyle(secondary: true))

                    if vm.currentUser?.provider != "owner" {
                        VStack(alignment: .leading, spacing: 4) {
                            Button(isDeleting ? "DELETING ACCOUNT…" : "DELETE ACCOUNT & ARCHIVE") {
                                showDeleteConfirm = true
                            }
                            .buttonStyle(.plain)
                            .font(.system(size: 11.5, weight: .semibold))
                            .tracking(0.9)
                            .foregroundStyle(EInk.inkMid)
                            .disabled(isDeleting)

                            Text("Permanently deletes your SimpleInk profile and saved archive. Books already on your Kindle remain untouched.")
                                .font(.system(size: 11.5))
                                .foregroundStyle(EInk.inkMuted)
                        }
                    }
                }
            }
            .padding(24)
        }
        .background(EInk.paper)
        .onAppear {
            kindleEmailInput = vm.kindleEmail
            selectedCoverStyle = CoverMode.onboardingStyles.contains(vm.defaultCoverStyle) ? vm.defaultCoverStyle : .sketch
        }
        .task {
            await vm.refreshProfile()
            kindleEmailInput = vm.kindleEmail
            if CoverMode.onboardingStyles.contains(vm.defaultCoverStyle) {
                selectedCoverStyle = vm.defaultCoverStyle
            }
        }
        #if canImport(SafariServices) && canImport(UIKit)
        .sheet(isPresented: $showAmazonSettings) {
            InAppSafariView(url: KindleOnboardingView.amazonPersonalDocsURL).ignoresSafeArea()
        }
        #endif
        .sheet(isPresented: $showSetupGuide) {
            SetupGuideCardsView(vm: vm)
        }
        .alert("Delete SimpleInk Account?", isPresented: $showDeleteConfirm) {
            Button("Cancel", role: .cancel) {}
            Button("Delete Permanently", role: .destructive) {
                Task { await performDelete() }
            }
        } message: {
            Text("This will permanently erase your profile and all books stored in your SimpleInk archive.")
        }
    }

    @ViewBuilder
    private var usageSection: some View {
        let q = vm.usage ?? UsageQuota()
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("PRESS USAGE & LIMITS").eyebrowStyle()
                Spacer()
                Text("\(q.totalBooks) TOTAL")
                    .font(.system(size: 10, weight: .semibold, design: .monospaced))
                    .foregroundStyle(EInk.inkMuted)
            }

            if q.isUnlimited {
                HStack(spacing: 10) {
                    Image(systemName: "infinity")
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundStyle(EInk.ink)
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Unlimited Owner Press")
                            .font(.system(size: 14, weight: .semibold, design: .serif))
                            .foregroundStyle(EInk.ink)
                        Text("Today: \(q.dailyUsed) · This month: \(q.monthlyUsed)")
                            .font(.system(size: 11.5, design: .monospaced))
                            .foregroundStyle(EInk.inkMid)
                    }
                    Spacer()
                }
                .padding(12)
                .inkPrintFrame(borderWidth: 1, background: EInk.paperSubtle)
            } else {
                VStack(alignment: .leading, spacing: 12) {
                    quotaMeterRow(label: "TODAY", used: q.dailyUsed, limit: max(1, q.dailyLimit), detail: "\(q.dailyRemaining) left")
                    quotaMeterRow(label: "THIS MONTH", used: q.monthlyUsed, limit: max(1, q.monthlyLimit), detail: "\(q.monthlyRemaining) left")
                }
                .padding(14)
                .inkPrintFrame(borderWidth: 1, background: EInk.paperSubtle)
            }
        }
    }

    private func quotaMeterRow(label: String, used: Int, limit: Int, detail: String) -> some View {
        let fraction = min(1.0, max(0.0, Double(used) / Double(limit)))
        return VStack(alignment: .leading, spacing: 5) {
            HStack {
                Text(label)
                    .font(.system(size: 10, weight: .bold))
                    .tracking(1.1)
                    .foregroundStyle(EInk.ink)
                Spacer()
                Text("\(used) / \(limit)  ·  \(detail)")
                    .font(.system(size: 11, design: .monospaced))
                    .foregroundStyle(EInk.inkMid)
            }
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    Rectangle().fill(EInk.paper).overlay(Rectangle().stroke(EInk.ruleSoft, lineWidth: 1))
                    Rectangle().fill(EInk.ink).frame(width: geo.size.width * fraction)
                }
            }
            .frame(height: 8)
        }
    }

    private func saveCoverStyle(_ style: CoverMode) async {
        errorMessage = nil
        savedStyleBanner = false
        isSavingStyle = true
        defer { isSavingStyle = false }
        do {
            try await vm.saveDefaultCoverStyle(style)
            savedStyleBanner = true
            Task {
                try? await Task.sleep(for: .seconds(2))
                savedStyleBanner = false
            }
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func save() async {
        errorMessage = nil
        savedBanner = false
        isSaving = true
        defer { isSaving = false }
        do {
            try await vm.saveKindleSettings(kindleEmail: kindleEmailInput, coverStyle: selectedCoverStyle, completeOnboarding: true)
            savedBanner = true
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func performDelete() async {
        errorMessage = nil
        isDeleting = true
        defer { isDeleting = false }
        do {
            try await vm.deleteAccount()
            dismiss()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func copyToClipboard(_ text: String) {
        #if canImport(UIKit)
        UIPasteboard.general.string = text
        #elseif canImport(AppKit)
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
        #endif
    }
}
