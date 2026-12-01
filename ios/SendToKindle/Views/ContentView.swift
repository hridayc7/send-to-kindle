import SwiftUI

struct ContentView: View {
    @State private var vm = PressViewModel()
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        ScrollView {
            VStack(spacing: 0) {
                masthead
                    .padding(.bottom, 18)

                Rectangle()
                    .fill(EInk.ink)
                    .frame(height: 1.5)

                if vm.isCheckingAuth {
                    HStack(spacing: 10) {
                        ProgressView().tint(EInk.ink)
                        Text("Opening the press…")
                            .font(.system(size: 15, design: .serif))
                            .italic()
                            .foregroundStyle(EInk.inkMid)
                    }
                    .padding(.vertical, 96)
                } else if !vm.isUnlocked {
                    PassphraseGateView(vm: vm)
                } else if vm.needsOnboarding {
                    KindleOnboardingView(vm: vm)
                } else {
                    VStack(spacing: 32) {
                        HeroSendBarView(vm: vm)
                            .padding(.top, 32)

                        if vm.isLiveStageVisible {
                            LivePressStageView(vm: vm)
                                .transition(.opacity.combined(with: .move(edge: .top)))
                        }

                        ArchiveGalleryView(vm: vm)
                    }
                    .animation(.easeOut(duration: 0.2), value: vm.isLiveStageVisible)
                }
            }
            .frame(maxWidth: 1020)
            .padding(.horizontal, 22)
            .padding(.top, 24)
            .padding(.bottom, 64)
            .frame(maxWidth: .infinity)
        }
        .background(EInk.paper)
        .refreshable {
            await vm.loadArchive()
        }
        .sheet(item: $vm.selectedItem) { item in
            BookDetailSheetView(item: item, vm: vm)
        }
        .sheet(isPresented: $vm.showSettings) {
            SettingsSheetView(vm: vm)
        }
        .task {
            await vm.bootstrap()
        }
        .onChange(of: scenePhase) { _, newPhase in
            if newPhase == .active && vm.isUnlocked && !vm.needsOnboarding {
                Task {
                    await PushAndActivityManager.shared.reconcileActiveActivities()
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

    private var masthead: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .bottom, spacing: 16) {
                mastheadBrand
                Spacer()
                if vm.isUnlocked {
                    mastheadActions
                }
            }
            VStack(alignment: .leading, spacing: 12) {
                mastheadBrand
                if vm.isUnlocked {
                    mastheadActions
                }
            }
        }
    }

    private var mastheadBrand: some View {
        HStack(spacing: 14) {
            PressMastheadMark()

            VStack(alignment: .leading, spacing: 2) {
                Text("PERSONAL READING PRESS")
                    .eyebrowStyle()
                Text("InkStill")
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
            .help("Refresh collection")

            Button {
                vm.showSettings = true
            } label: {
                Image(systemName: "person.crop.circle")
                    .font(.system(size: 16, weight: .medium))
                    .foregroundStyle(EInk.ink)
            }
            .buttonStyle(.plain)
            .help("Profile, limits & Kindle settings")
        }
    }
}

#Preview {
    ContentView()
}
