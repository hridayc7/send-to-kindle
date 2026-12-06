import SwiftUI

struct ContentView: View {
    @State private var vm = PressViewModel()
    @AppStorage(AppUIStyle.storageKey) private var uiStyleRaw: String = AppUIStyle.standard.rawValue
    @Environment(\.scenePhase) private var scenePhase
    @State private var isEditingLibrary: Bool = false
    @State private var selectedLibraryIDs: Set<String> = []
    @State private var isBulkDeleting: Bool = false

    private var uiStyle: AppUIStyle {
        AppUIStyle(rawValue: uiStyleRaw) ?? .standard
    }

    var body: some View {
        Group {
            if vm.isCheckingAuth {
                loadingView
            } else if !vm.isUnlocked {
                ScrollView {
                    PassphraseGateView(vm: vm)
                        .padding(.horizontal, 20)
                        .padding(.vertical, 32)
                }
                .background(EInk.groupedBackground)
            } else if vm.needsOnboarding {
                NavigationStack {
                    ScrollView {
                        KindleOnboardingView(vm: vm)
                            .padding(.horizontal, 20)
                            .padding(.vertical, 16)
                    }
                    .background(EInk.groupedBackground)
                    .navigationTitle("Welcome to SimpleInk")
                    #if os(iOS)
                    .navigationBarTitleDisplayMode(.inline)
                    #endif
                }
            } else if uiStyle == .editorial {
                EditorialPressView(vm: vm)
            } else {
                mainTabView
            }
        }
        .tint(.primary)
        .sheet(item: $vm.selectedItem) { item in
            BookDetailSheetView(item: item, vm: vm)
        }
        .task {
            await vm.bootstrap()
        }
        .onChange(of: scenePhase) { _, newPhase in
            if newPhase == .active && vm.isUnlocked && !vm.needsOnboarding {
                Task {
                    await vm.loadArchive()
                    await vm.refreshProfile()
                }
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: .inkStillOpenItem)) { notif in
            if let itemID = notif.userInfo?["item_id"] as? String {
                Task { await vm.openBookByID(itemID) }
            }
        }
    }

    private var loadingView: some View {
        VStack(spacing: 14) {
            Image("InkStillMark")
                .resizable()
                .interpolation(.high)
                .scaledToFit()
                .frame(width: 64, height: 64)
                .clipShape(RoundedRectangle(cornerRadius: 15, style: .continuous))
                .shadow(color: .black.opacity(0.12), radius: 8, y: 3)

            ProgressView()
                .tint(.primary)

            Text("Opening SimpleInk…")
                .font(.subheadline)
                .foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(EInk.groupedBackground)
    }

    private var mainTabView: some View {
        TabView(selection: $vm.selectedTab) {
            libraryTab
                .tabItem {
                    Label("Library", systemImage: "books.vertical")
                }
                .tag(AppTab.library)

            sendTab
                .tabItem {
                    Label("Send", systemImage: "paperplane.fill")
                }
                .tag(AppTab.send)

            profileTab
                .tabItem {
                    Label("Profile", systemImage: "person.crop.circle")
                }
                .tag(AppTab.profile)
        }
    }

    private var libraryTab: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    if vm.isSending {
                        Button {
                            vm.selectedTab = .send
                        } label: {
                            HStack(spacing: 12) {
                                ProgressView()
                                    .controlSize(.small)
                                    .tint(.primary)
                                VStack(alignment: .leading, spacing: 2) {
                                    Text("Generating now")
                                        .font(.subheadline.weight(.semibold))
                                        .foregroundStyle(.primary)
                                    Text(vm.liveHeadline)
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                        .lineLimit(1)
                                }
                                Spacer()
                                Image(systemName: "chevron.right")
                                    .font(.caption.weight(.semibold))
                                    .foregroundStyle(.tertiary)
                            }
                            .padding(14)
                            .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                            .shadow(color: .black.opacity(0.06), radius: 6, y: 2)
                        }
                        .buttonStyle(.plain)
                    }

                    ArchiveGalleryView(
                        vm: vm,
                        isEditing: $isEditingLibrary,
                        selectedIDs: $selectedLibraryIDs
                    )
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)
                .padding(.bottom, isEditingLibrary ? 84 : 32)
            }
            .background(EInk.groupedBackground)
            .navigationTitle(isEditingLibrary ? (selectedLibraryIDs.isEmpty ? "Select Books" : "\(selectedLibraryIDs.count) Selected") : "Library")
            .searchable(text: $vm.searchQuery, prompt: "Title, author, or source")
            .refreshable {
                await vm.loadArchive()
            }
            .safeAreaInset(edge: .bottom) {
                if isEditingLibrary {
                    HStack(spacing: 12) {
                        Button {
                            let visibleIDs = Set(vm.filteredArchiveItems.map(\.id))
                            if selectedLibraryIDs == visibleIDs {
                                selectedLibraryIDs.removeAll()
                            } else {
                                selectedLibraryIDs = visibleIDs
                            }
                        } label: {
                            let allSelected = !vm.filteredArchiveItems.isEmpty
                                && selectedLibraryIDs.count == vm.filteredArchiveItems.count
                            Text(allSelected ? "Deselect All" : "Select All")
                                .font(.subheadline.weight(.medium))
                        }
                        .buttonStyle(.plain)

                        Spacer()

                        Button(role: .destructive) {
                            let ids = selectedLibraryIDs
                            isBulkDeleting = true
                            Task {
                                await vm.deleteItems(ids: ids)
                                selectedLibraryIDs.removeAll()
                                isBulkDeleting = false
                                isEditingLibrary = false
                            }
                        } label: {
                            HStack(spacing: 6) {
                                if isBulkDeleting {
                                    ProgressView().controlSize(.small)
                                } else {
                                    Image(systemName: "trash")
                                }
                                Text(selectedLibraryIDs.isEmpty ? "Delete" : "Delete (\(selectedLibraryIDs.count))")
                                    .font(.subheadline.weight(.semibold))
                            }
                            .padding(.horizontal, 14)
                            .padding(.vertical, 8)
                            .foregroundStyle(selectedLibraryIDs.isEmpty ? Color.secondary : Color.white)
                            .background(
                                Capsule().fill(selectedLibraryIDs.isEmpty ? EInk.controlFill : Color.red)
                            )
                        }
                        .buttonStyle(.plain)
                        .disabled(selectedLibraryIDs.isEmpty || isBulkDeleting)
                    }
                    .padding(.horizontal, 18)
                    .padding(.vertical, 12)
                    .background(.ultraThinMaterial)
                }
            }
            .toolbar {
                if !vm.archiveItems.isEmpty {
                    ToolbarItem(placement: .cancellationAction) {
                        Button(isEditingLibrary ? "Done" : "Select") {
                            withAnimation(.easeOut(duration: 0.18)) {
                                isEditingLibrary.toggle()
                                if !isEditingLibrary {
                                    selectedLibraryIDs.removeAll()
                                }
                            }
                        }
                    }
                }
                if !isEditingLibrary {
                    ToolbarItem(placement: .primaryAction) {
                        Button {
                            vm.selectedTab = .send
                        } label: {
                            Image(systemName: "plus")
                        }
                        .accessibilityLabel("Send new article")
                    }
                }
            }
        }
    }

    private var sendTab: some View {
        NavigationStack {
            ScrollView {
                HeroSendBarView(vm: vm)
                    .padding(.horizontal, 16)
                    .padding(.top, 12)
                    .padding(.bottom, 32)
            }
            .background(EInk.groupedBackground)
            .navigationTitle("Send")
        }
    }

    private var profileTab: some View {
        NavigationStack {
            SettingsSheetView(vm: vm, isEmbeddedInTab: true)
                .navigationTitle("Profile")
        }
    }
}

#Preview {
    ContentView()
}
