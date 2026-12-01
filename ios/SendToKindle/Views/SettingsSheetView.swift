import SwiftUI

#if canImport(UIKit)
import UIKit
#elseif canImport(AppKit)
import AppKit
#endif

/// Full User Profile, Usage Limits, Cover Style Preferences & Kindle Settings sheet.
struct SettingsSheetView: View {
    @Bindable var vm: PressViewModel
    @Environment(\.dismiss) private var dismiss

    @State private var kindleEmailInput: String = ""
    @State private var selectedCoverStyle: CoverMode = .sketch
    @State private var copiedSender: Bool = false
    @State private var showAmazonSettings: Bool = false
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
        return "IS"
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                // Header
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("READER PROFILE & PRESS")
                            .eyebrowStyle()
                        Text("Profile")
                            .font(.system(size: 26, weight: .bold, design: .serif))
                            .foregroundStyle(EInk.ink)
                    }
                    Spacer()
                    Button {
                        dismiss()
                    } label: {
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
                                Text(user.displayName.isEmpty ? "InkStill Reader" : user.displayName)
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

                // 2. Press Usage & Quotas Card
                usageSection

                // 3. Default Cover Design (3 options)
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text("DEFAULT COVER DESIGN")
                            .eyebrowStyle()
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

                // 4. Kindle Delivery Section
                VStack(alignment: .leading, spacing: 12) {
                    Text("KINDLE EMAIL DELIVERY")
                        .eyebrowStyle()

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

                // 5. Amazon Allowlist Helper
                VStack(alignment: .leading, spacing: 10) {
                    Text("AMAZON APPROVED SENDER")
                        .eyebrowStyle()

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
                        Text("Open Amazon Kindle Settings ↗")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(InkButtonStyle(secondary: true))
                    #endif
                }

                Divider().overlay(EInk.ruleSoft)

                // 6. Sign Out & Delete Account (App Store Guideline 5.1.1(v))
                VStack(alignment: .leading, spacing: 14) {
                    Button {
                        dismiss()
                        vm.signOut()
                    } label: {
                        Text("Sign Out")
                            .frame(maxWidth: .infinity)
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

                            Text("Permanently deletes your InkStill profile and saved archive. Books already on your Kindle remain untouched.")
                                .font(.system(size: 11.5))
                                .foregroundStyle(EInk.inkMuted)
                        }
                        .padding(.top, 4)
                    }
                }
            }
            .padding(24)
        }
        .background(EInk.paper)
        .preferredColorScheme(.light)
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
        .alert("Delete InkStill Account?", isPresented: $showDeleteConfirm) {
            Button("Cancel", role: .cancel) {}
            Button("Delete Permanently", role: .destructive) {
                Task { await performDelete() }
            }
        } message: {
            Text("This will permanently erase your profile and all books stored in your InkStill archive.")
        }
    }

    @ViewBuilder
    private var usageSection: some View {
        let q = vm.usage ?? UsageQuota()
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("PRESS USAGE & LIMITS")
                    .eyebrowStyle()
                Spacer()
                Text("\(q.totalBooks) TOTAL PRESSED")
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
                    quotaMeterRow(
                        label: "TODAY",
                        used: q.dailyUsed,
                        limit: max(1, q.dailyLimit),
                        detail: "\(q.dailyRemaining) left today"
                    )
                    quotaMeterRow(
                        label: "THIS MONTH",
                        used: q.monthlyUsed,
                        limit: max(1, q.monthlyLimit),
                        detail: "\(q.monthlyRemaining) left this month"
                    )
                    Text("TestFlight beta quota protects AI & cover generation capacity. Daily limits reset at UTC midnight.")
                        .font(.system(size: 11))
                        .foregroundStyle(EInk.inkMuted)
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
                    Rectangle()
                        .fill(EInk.paper)
                        .overlay(Rectangle().stroke(EInk.ruleSoft, lineWidth: 1))
                    Rectangle()
                        .fill(EInk.ink)
                        .frame(width: geo.size.width * fraction)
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
            try await vm.saveKindleSettings(
                kindleEmail: kindleEmailInput,
                coverStyle: selectedCoverStyle,
                completeOnboarding: true
            )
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
