import SwiftUI

#if canImport(UIKit)
import UIKit
#elseif canImport(AppKit)
import AppKit
#endif

struct SettingsSheetView: View {
    @Bindable var vm: PressViewModel
    @Environment(\.dismiss) private var dismiss

    @State private var kindleEmailInput: String = ""
    @State private var copiedSender: Bool = false
    @State private var showAmazonSettings: Bool = false
    @State private var isSaving: Bool = false
    @State private var savedBanner: Bool = false
    @State private var errorMessage: String?
    @State private var showDeleteConfirm: Bool = false
    @State private var isDeleting: Bool = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("ACCOUNT & KINDLE")
                            .eyebrowStyle()
                        Text("Settings")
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

                // Signed-in identity
                if let user = vm.currentUser {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("SIGNED IN VIA \(user.provider.uppercased())")
                            .font(.system(size: 10, weight: .bold))
                            .tracking(1.3)
                            .foregroundStyle(EInk.inkMuted)
                        Text(user.displayName.isEmpty ? "InkStill Reader" : user.displayName)
                            .font(.system(size: 18, weight: .semibold, design: .serif))
                            .foregroundStyle(EInk.ink)
                        if !user.email.isEmpty {
                            Text(user.email)
                                .font(.system(size: 13))
                                .foregroundStyle(EInk.inkMid)
                        }
                    }
                }

                // Kindle Delivery Section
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

                // Amazon Allowlist Helper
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

                // Sign Out & Delete Account (App Store Guideline 5.1.1(v))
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
        }
        #if canImport(SafariServices) && canImport(UIKit)
        .sheet(isPresented: $showAmazonSettings) {
            InAppSafariView(url: KindleOnboardingView.amazonPersonalDocsURL)
                .ignoresSafeArea()
        }
        #endif
        .alert("Delete InkStill Account?", isPresented: $showDeleteConfirm) {
            Button("Cancel", role: .cancel) {}
            Button("Delete Account", role: .destructive) {
                isDeleting = true
                Task {
                    try? await vm.deleteAccount()
                    isDeleting = false
                    dismiss()
                }
            }
        } message: {
            Text("This permanently deletes your InkStill account and reading shelf. Documents already delivered to your Kindle will not be affected.")
        }
        #if os(macOS)
        .frame(minWidth: 460, minHeight: 540)
        #endif
    }

    private func save() async {
        errorMessage = nil
        savedBanner = false
        isSaving = true
        defer { isSaving = false }
        do {
            try await vm.saveKindleSettings(kindleEmail: kindleEmailInput, completeOnboarding: true)
            savedBanner = true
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
