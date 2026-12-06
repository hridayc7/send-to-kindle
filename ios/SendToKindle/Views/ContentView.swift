import SwiftUI

struct ContentView: View {
    @State private var vm = PressViewModel()
    @Environment(\.scenePhase) private var scenePhase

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
                .background(surfaceGroupedBackground)
            } else if vm.needsOnboarding {
                NavigationStack {
                    ScrollView {
                        KindleOnboardingView(vm: vm)
                            .padding(.horizontal, 20)
                            .padding(.vertical, 16)
                    }
                    .background(surfaceGroupedBackground)
                    .navigationTitle("Welcome to SimpleInk")
                    #if os(iOS)
                    .navigationBarTitleDisplayMode(.inline)
                    #endif
                }
            } else {
                mainTabView
            }
        }
        .tint(EInk.ink)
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
        .preferredColorScheme(.light)
    }

    private var surfaceGroupedBackground: Color {
        #if os(iOS)
        return Color(uiColor: .systemGroupedBackground)
        #else
        return EInk.paperSubtle
        #endif
    }

    private var loadingView: some View {
        VStack(spacing: 14) {
            Image("InkStillMark")
                .resizable()
                .interpolation(.high)
                .scaledToFit()
                .frame(width: 64, height: 64)
                .clipShape(RoundedRectangle(cornerRadius: 15, style: .continuous))
                .shadow(color: .black.opacity(0.08), radius: 8, y: 3)

            ProgressView()
                .tint(EInk.ink)

            Text("Opening SimpleInk…")
                .font(.subheadline)
                .foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(surfaceGroupedBackground)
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
                                    .tint(EInk.ink)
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
                            .background(Color.white, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                            .shadow(color: .black.opacity(0.04), radius: 6, y: 2)
                        }
                        .buttonStyle(.plain)
                    }

                    ArchiveGalleryView(vm: vm)
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)
                .padding(.bottom, 32)
            }
            .background(surfaceGroupedBackground)
            .navigationTitle("Library")
            .searchable(text: $vm.searchQuery, prompt: "Title, author, or source")
            .refreshable {
                await vm.loadArchive()
            }
            .toolbar {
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

    private var sendTab: some View {
        NavigationStack {
            ScrollView {
                HeroSendBarView(vm: vm)
                    .padding(.horizontal, 16)
                    .padding(.top, 12)
                    .padding(.bottom, 32)
            }
            .background(surfaceGroupedBackground)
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
