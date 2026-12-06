import SwiftUI

#if canImport(UIKit)
import UIKit
#elseif canImport(AppKit)
import AppKit
#endif

/// Standard iOS inset-grouped Profile & Settings view.
struct SettingsSheetView: View {
    @Bindable var vm: PressViewModel
    var isEmbeddedInTab: Bool = false
    @AppStorage(AppUIStyle.storageKey) private var uiStyleRaw: String = AppUIStyle.standard.rawValue
    @Environment(\.dismiss) private var dismiss

    @State private var kindleEmailInput: String = ""
    @State private var selectedCoverStyle: CoverMode = .sketch
    @State private var copiedSender: Bool = false
    @State private var showAmazonSettings: Bool = false
    @State private var showSetupGuide: Bool = false
    @State private var showOnboardingPreview: Bool = false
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
        if parts.count >= 2 {
            return "\(parts[0].prefix(1))\(parts[1].prefix(1))".uppercased()
        }
        if let first = parts.first, !first.isEmpty {
            return String(first.prefix(2)).uppercased()
        }
        return "SI"
    }

    var body: some View {
        List {
            // 1. Reader Account Card
            if let user = vm.currentUser {
                Section {
                    HStack(spacing: 14) {
                        Text(userInitials)
                            .font(.headline)
                            .foregroundStyle(EInk.primaryButtonFg)
                            .frame(width: 46, height: 46)
                            .background(EInk.primaryButtonBg, in: Circle())

                        VStack(alignment: .leading, spacing: 3) {
                            HStack(spacing: 8) {
                                Text(user.displayName.isEmpty ? "SimpleInk Reader" : user.displayName)
                                    .font(.headline)
                                    .lineLimit(1)

                                Text(vm.usage?.isUnlimited == true ? "OWNER" : "BETA")
                                    .font(.caption2.weight(.bold))
                                    .foregroundStyle(EInk.primaryButtonFg)
                                    .padding(.horizontal, 7)
                                    .padding(.vertical, 2)
                                    .background(EInk.primaryButtonBg, in: Capsule())
                            }
                            if !user.email.isEmpty {
                                Text(user.email)
                                    .font(.subheadline)
                                    .foregroundStyle(.secondary)
                                    .lineLimit(1)
                            }
                            Text("Signed in with \(user.provider.capitalized)")
                                .font(.caption)
                                .foregroundStyle(.tertiary)
                        }
                    }
                    .padding(.vertical, 4)
                }
            }

            // 1.5 Appearance / Interface Style Toggle
            Section {
                Picker("Interface Style", selection: $uiStyleRaw) {
                    ForEach(AppUIStyle.allCases) { style in
                        Text(style.label).tag(style.rawValue)
                    }
                }
                .pickerStyle(.segmented)
            } header: {
                Text("Interface Style")
            } footer: {
                Text((AppUIStyle(rawValue: uiStyleRaw) ?? .standard).subtitle + " — switch anytime.")
            }

            // 2. Usage & Limits
            Section {
                let q = vm.usage ?? UsageQuota()
                if q.isUnlimited {
                    LabeledContent("Plan", value: "Unlimited Owner")
                    LabeledContent("Books Sent Today", value: "\(q.dailyUsed)")
                    LabeledContent("Books This Month", value: "\(q.monthlyUsed)")
                    LabeledContent("Total Books", value: "\(q.totalBooks)")
                } else {
                    quotaRow(title: "Today", used: q.dailyUsed, limit: max(1, q.dailyLimit))
                    quotaRow(title: "This Month", used: q.monthlyUsed, limit: max(1, q.monthlyLimit))
                    LabeledContent("Total Books", value: "\(q.totalBooks)")
                }
            } header: {
                Text("Usage")
            } footer: {
                if vm.usage?.isUnlimited != true {
                    Text("Beta quota protects AI formatting & cover generation capacity. Daily limits reset at UTC midnight.")
                }
            }

            // 3. Default Cover Style
            Section {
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
                .padding(.vertical, 6)
            } header: {
                HStack {
                    Text("Default Cover Style")
                    Spacer()
                    if isSavingStyle {
                        ProgressView().controlSize(.mini)
                    } else if savedStyleBanner {
                        Text("Saved")
                            .font(.caption)
                            .foregroundStyle(.green)
                    }
                }
            }

            // 4. Kindle Email & Personal Sender
            Section {
                TextField("yourname@kindle.com", text: $kindleEmailInput)
                    .font(.body.monospaced())
                    #if os(iOS)
                    .keyboardType(.emailAddress)
                    .textInputAutocapitalization(.never)
                    #endif
                    .autocorrectionDisabled()

                Button {
                    Task { await save() }
                } label: {
                    HStack {
                        Text(isSaving ? "Saving…" : "Save Kindle Email")
                            .fontWeight(.semibold)
                        Spacer()
                        if savedBanner {
                            Label("Saved", systemImage: "checkmark.circle.fill")
                                .font(.subheadline)
                                .foregroundStyle(.green)
                        }
                    }
                }
                .disabled(isSaving)

                if let errorMessage {
                    Text(errorMessage)
                        .font(.footnote)
                        .foregroundStyle(.red)
                }
            } header: {
                Text("Kindle Delivery")
            } footer: {
                Text("Leave blank if you prefer downloading .epub files directly to Apple Books, Kindle app, or XTEINK.")
            }

            // 5. Personal Approved Sender Email
            Section {
                HStack(spacing: 10) {
                    Text(vm.senderEmail)
                        .font(.footnote.monospaced())
                        .lineLimit(1)
                        .truncationMode(.middle)
                    Spacer()
                    Button(copiedSender ? "Copied" : "Copy") {
                        copyToClipboard(vm.senderEmail)
                        copiedSender = true
                        Task {
                            try? await Task.sleep(for: .seconds(2))
                            copiedSender = false
                        }
                    }
                    .font(.subheadline.weight(.semibold))
                }

                #if canImport(SafariServices) && canImport(UIKit)
                Button {
                    showAmazonSettings = true
                } label: {
                    Label("Open Amazon Kindle Settings", systemImage: "arrow.up.right.square")
                }
                #else
                Link(destination: KindleOnboardingView.amazonPersonalDocsURL) {
                    Label("Open Amazon Kindle Settings", systemImage: "arrow.up.right.square")
                }
                #endif
            } header: {
                Text("Your Personal Sender Email")
            } footer: {
                Text("Add this address to Amazon → Personal Document Settings → Approved Personal Document E-mail List so Kindle accepts your books.")
            }

            // 5.5 Setup Guide
            Section {
                Button {
                    showSetupGuide = true
                } label: {
                    HStack(spacing: 12) {
                        Image(systemName: "book.pages")
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(EInk.primaryButtonFg)
                            .frame(width: 30, height: 30)
                            .background(EInk.primaryButtonBg, in: RoundedRectangle(cornerRadius: 8, style: .continuous))

                        VStack(alignment: .leading, spacing: 2) {
                            Text("Kindle & Share Sheet Setup Guide")
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(.primary)
                            Text("3-step visual guide: @kindle.com, sender & Share Sheet")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }

                        Spacer(minLength: 4)

                        Image(systemName: "chevron.right")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(.tertiary)
                    }
                    .padding(.vertical, 2)
                }
                .buttonStyle(.plain)

                Button {
                    showOnboardingPreview = true
                } label: {
                    HStack(spacing: 12) {
                        Image(systemName: "sparkles")
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(.primary)
                            .frame(width: 30, height: 30)
                            .background(EInk.controlFill, in: RoundedRectangle(cornerRadius: 8, style: .continuous))

                        VStack(alignment: .leading, spacing: 2) {
                            Text("Preview Welcome Onboarding")
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(.primary)
                            Text("View the full first-time setup screen")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }

                        Spacer(minLength: 4)

                        Image(systemName: "chevron.right")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(.tertiary)
                    }
                    .padding(.vertical, 2)
                }
                .buttonStyle(.plain)
            } header: {
                Text("Help & Setup")
            }

            // 6. Account Actions
            Section {
                Button("Sign Out") {
                    if !isEmbeddedInTab { dismiss() }
                    vm.signOut()
                }

                if vm.currentUser?.provider != "owner" {
                    Button(role: .destructive) {
                        showDeleteConfirm = true
                    } label: {
                        Text(isDeleting ? "Deleting Account…" : "Delete Account & Archive")
                    }
                    .disabled(isDeleting)
                }
            } footer: {
                if vm.currentUser?.provider != "owner" {
                    Text("Deleting your account permanently removes your SimpleInk profile and cloud archive. Books already on your Kindle remain untouched.")
                }
            }
        }
        #if os(iOS)
        .listStyle(.insetGrouped)
        #endif
        .onAppear {
            kindleEmailInput = vm.kindleEmail
            selectedCoverStyle = CoverMode.onboardingStyles.contains(vm.defaultCoverStyle)
                ? vm.defaultCoverStyle
                : .sketch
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
            InAppSafariView(url: KindleOnboardingView.amazonPersonalDocsURL)
                .ignoresSafeArea()
        }
        #endif
        .sheet(isPresented: $showSetupGuide) {
            SetupGuideCardsView(vm: vm)
        }
        .sheet(isPresented: $showOnboardingPreview) {
            NavigationStack {
                ScrollView {
                    KindleOnboardingView(vm: vm)
                        .padding(.horizontal, 20)
                        .padding(.vertical, 16)
                }
                .scrollDismissesKeyboard(.interactively)
                .background(EInk.groupedBackground)
                .navigationTitle("Welcome to SimpleInk")
                #if os(iOS)
                .navigationBarTitleDisplayMode(.inline)
                #endif
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button("Done") {
                            showOnboardingPreview = false
                        }
                    }
                }
            }
            .tint(.primary)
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

    private func quotaRow(title: String, used: Int, limit: Int) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(title)
                    .font(.subheadline)
                Spacer()
                Text("\(used) / \(limit)")
                    .font(.subheadline.monospacedDigit())
                    .foregroundStyle(.secondary)
            }
            ProgressView(value: min(1.0, Double(used) / Double(limit)))
                .tint(.primary)
        }
        .padding(.vertical, 2)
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
            try await vm.saveKindleSettings(
                kindleEmail: kindleEmailInput,
                coverStyle: selectedCoverStyle,
                completeOnboarding: true
            )
            savedBanner = true
            Task {
                try? await Task.sleep(for: .seconds(2))
                savedBanner = false
            }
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
            if !isEmbeddedInTab { dismiss() }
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
