import SwiftUI

#if canImport(SafariServices) && canImport(UIKit)
import SafariServices
import UIKit

struct InAppSafariView: UIViewControllerRepresentable {
    let url: URL

    func makeUIViewController(context: Context) -> SFSafariViewController {
        let vc = SFSafariViewController(url: url)
        vc.preferredControlTintColor = .black
        return vc
    }

    func updateUIViewController(_ uiViewController: SFSafariViewController, context: Context) {}
}
#endif

struct KindleOnboardingView: View {
    @Bindable var vm: PressViewModel
    @State private var selectedCoverStyle: CoverMode = .sketch
    @State private var kindleEmailInput: String = ""
    @State private var copiedSender: Bool = false
    @State private var showAmazonSettings: Bool = false
    @State private var isSaving: Bool = false
    @State private var errorMessage: String?

    static let amazonPersonalDocsURL = URL(string: "https://www.amazon.com/hz/mycd/myx#/home/settings/pdoc")!

    var body: some View {
        VStack {
            VStack(alignment: .leading, spacing: 20) {
                VStack(alignment: .leading, spacing: 6) {
                    Text("PERSONAL PRESS SETUP · 60 SECONDS")
                        .eyebrowStyle()

                    Text("Set Up Your Press")
                        .font(.system(size: 28, weight: .bold, design: .serif))
                        .foregroundStyle(EInk.ink)

                    Text("Pick your default E-Ink book cover style and optionally connect your Kindle — you can change both anytime in Profile.")
                        .font(.system(size: 14))
                        .foregroundStyle(EInk.inkMid)
                }

                // Step 1: Pick Default Cover Design (3 options)
                VStack(alignment: .leading, spacing: 10) {
                    Text("01 · CHOOSE YOUR COVER DESIGN")
                        .font(.system(size: 10.5, weight: .bold))
                        .tracking(1.3)
                        .foregroundStyle(EInk.ink)

                    CoverStylePickerView(selection: $selectedCoverStyle, isDisabled: isSaving)
                }

                Divider().overlay(EInk.ruleSoft)

                // Step 2: Copy sender email & open Amazon Settings
                VStack(alignment: .leading, spacing: 10) {
                    Text("02 · APPROVE SENDER ON AMAZON")
                        .font(.system(size: 10.5, weight: .bold))
                        .tracking(1.3)
                        .foregroundStyle(EInk.ink)

                    Text("Add this address to your Amazon Approved Personal Document E-mail List:")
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
                    Link(destination: Self.amazonPersonalDocsURL) {
                        Text("Open Amazon Kindle Settings ↗")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(InkButtonStyle(secondary: true))
                    #endif
                }

                Divider().overlay(EInk.ruleSoft)

                // Step 3: Enter @kindle.com address
                VStack(alignment: .leading, spacing: 10) {
                    Text("03 · ENTER YOUR KINDLE EMAIL")
                        .font(.system(size: 10.5, weight: .bold))
                        .tracking(1.3)
                        .foregroundStyle(EInk.ink)

                    Text("Found on the same Amazon page under Send-to-Kindle E-Mail Settings.")
                        .font(.system(size: 13))
                        .foregroundStyle(EInk.inkMid)

                    TextField("yourname@kindle.com", text: $kindleEmailInput)
                        .textFieldStyle(.plain)
                        .font(.system(size: 15, design: .monospaced))
                        .foregroundStyle(EInk.ink)
                        #if os(iOS)
                        .keyboardType(.emailAddress)
                        .textInputAutocapitalization(.never)
                        #endif
                        .autocorrectionDisabled()
                        .padding(12)
                        .inkPrintFrame(borderWidth: 1.5)

                    if let errorMessage {
                        Text(errorMessage)
                            .font(.system(size: 13))
                            .foregroundStyle(EInk.ink)
                            .padding(10)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .inkPrintFrame(borderWidth: 1, background: EInk.paperSubtle)
                    }

                    Button {
                        Task { await saveEmail() }
                    } label: {
                        Text(isSaving ? "Saving…" : "Save & Start Reading")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(InkButtonStyle())
                    .disabled(isSaving || kindleEmailInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }

                // Zero-setup manual share option
                Button {
                    Task { await skipEmailSetup() }
                } label: {
                    Text("Skip for now — I'll use Share .epub (Kindle App / XTEINK)")
                        .font(.system(size: 12.5, weight: .medium))
                        .foregroundStyle(EInk.inkMid)
                        .underline()
                        .frame(maxWidth: .infinity)
                        .padding(.top, 4)
                }
                .buttonStyle(.plain)
                .disabled(isSaving)
            }
            .padding(26)
            .frame(maxWidth: 500)
            .inkPrintFrame(borderWidth: 1.5, shadowOffset: 6)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 24)
        .onAppear {
            kindleEmailInput = vm.kindleEmail
            selectedCoverStyle = CoverMode.onboardingStyles.contains(vm.defaultCoverStyle)
                ? vm.defaultCoverStyle
                : .sketch
        }
        #if canImport(SafariServices) && canImport(UIKit)
        .sheet(isPresented: $showAmazonSettings) {
            InAppSafariView(url: Self.amazonPersonalDocsURL)
                .ignoresSafeArea()
        }
        #endif
    }

    private func saveEmail() async {
        errorMessage = nil
        isSaving = true
        defer { isSaving = false }
        do {
            try await vm.saveKindleSettings(
                kindleEmail: kindleEmailInput,
                coverStyle: selectedCoverStyle,
                completeOnboarding: true
            )
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func skipEmailSetup() async {
        errorMessage = nil
        isSaving = true
        defer { isSaving = false }
        do {
            try await vm.saveKindleSettings(
                kindleEmail: "",
                coverStyle: selectedCoverStyle,
                completeOnboarding: true
            )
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
