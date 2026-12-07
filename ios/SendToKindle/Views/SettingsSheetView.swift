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
    @Environment(\.dismiss) private var dismiss

    @State private var kindleEmailInput: String = ""
    @State private var selectedCoverStyle: CoverMode = .sketch
    @State private var copiedSender: Bool = false
    @State private var activeWebSheetURL: IdentifiableURL?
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
                    activeWebSheetURL = IdentifiableURL(url: KindleOnboardingView.amazonPersonalDocsURL)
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

            // 6. Legal & Support
            Section {
                webLinkRow(title: "Privacy Policy", icon: "hand.raised", path: "/privacy")
                webLinkRow(title: "Terms of Use", icon: "doc.text", path: "/terms")
                webLinkRow(title: "Support & FAQ", icon: "questionmark.circle", path: "/support")
            } header: {
                Text("Legal & Support")
            }

            // 7. Account Actions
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
        .sheet(item: $activeWebSheetURL) { target in
            InAppSafariView(url: target.url)
                .ignoresSafeArea()
        }
        #endif
        .alert("Delete SimpleInk Account?", isPresented: $showDeleteConfirm) {
            Button("Cancel", role: .cancel) {}
            Button("Delete Permanently", role: .destructive) {
                Task { await performDelete() }
            }
        } message: {
            Text("This will permanently erase your profile and all books stored in your SimpleInk archive.")
        }
    }

    private func legalURL(for path: String) -> URL {
        let base = vm.serverBaseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        return URL(string: "\(base)\(path)") ?? URL(string: "https://simpleink.app\(path)")!
    }

    @ViewBuilder
    private func webLinkRow(title: String, icon: String, path: String) -> some View {
        let destination = legalURL(for: path)
        #if canImport(SafariServices) && canImport(UIKit)
        Button {
            activeWebSheetURL = IdentifiableURL(url: destination)
        } label: {
            HStack {
                Label(title, systemImage: icon)
                    .foregroundStyle(.primary)
                Spacer()
                Image(systemName: "arrow.up.right")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.tertiary)
            }
        }
        #else
        Link(destination: destination) {
            Label(title, systemImage: icon)
        }
        #endif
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
