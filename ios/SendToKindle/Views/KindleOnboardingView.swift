import SwiftUI

#if canImport(SafariServices) && canImport(UIKit)
import SafariServices
import UIKit

struct InAppSafariView: UIViewControllerRepresentable {
    let url: URL

    func makeUIViewController(context: Context) -> SFSafariViewController {
        let vc = SFSafariViewController(url: url)
        vc.preferredControlTintColor = .label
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
    @State private var showSetupGuide: Bool = false
    @State private var isSaving: Bool = false
    @State private var errorMessage: String?

    static let amazonPersonalDocsURL = URL(string: "https://www.amazon.com/hz/mycd/myx#/home/settings/pdoc")!

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            VStack(alignment: .leading, spacing: 6) {
                Text("Quick Setup")
                    .font(.title2.weight(.bold))
                Text("Pick your default cover style and optionally connect your Kindle email. You can change either anytime in Profile.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            }

            // Visual Setup Guide (3 Swipeable Cards)
            Button {
                showSetupGuide = true
            } label: {
                HStack(spacing: 12) {
                    Image(systemName: "book.pages")
                        .font(.system(size: 17, weight: .semibold))
                        .foregroundStyle(EInk.primaryButtonFg)
                        .frame(width: 36, height: 36)
                        .background(EInk.primaryButtonBg, in: RoundedRectangle(cornerRadius: 10, style: .continuous))

                    VStack(alignment: .leading, spacing: 2) {
                        Text("Visual Setup Guide (3 Steps)")
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(.primary)
                        Text("Find @kindle.com, approve sender & pin Share Sheet")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .lineLimit(2)
                    }

                    Spacer(minLength: 4)

                    Image(systemName: "chevron.right")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(.tertiary)
                }
                .padding(14)
                .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 16, style: .continuous)
                        .stroke(EInk.cardBorder, lineWidth: 1)
                )
            }
            .buttonStyle(.plain)

            // Step 1: Cover Style
            VStack(alignment: .leading, spacing: 10) {
                Text("1. Default Cover Style")
                    .font(.subheadline.weight(.semibold))
                CoverStylePickerView(selection: $selectedCoverStyle, isDisabled: isSaving)
            }
            .padding(16)
            .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))

            // Step 2: Approve Personal Sender Email
            VStack(alignment: .leading, spacing: 10) {
                Text("2. Approve Your Sender Email on Amazon")
                    .font(.subheadline.weight(.semibold))

                Text("Add this address to Amazon → Personal Document Settings → Approved Personal Document E-mail List:")
                    .font(.caption)
                    .foregroundStyle(.secondary)

                HStack(spacing: 8) {
                    Text(vm.senderEmail)
                        .font(.footnote.monospaced())
                        .lineLimit(1)
                        .truncationMode(.middle)
                        .frame(maxWidth: .infinity, alignment: .leading)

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
                .padding(12)
                .background(EInk.controlFill, in: RoundedRectangle(cornerRadius: 10, style: .continuous))

                #if canImport(SafariServices) && canImport(UIKit)
                Button {
                    showAmazonSettings = true
                } label: {
                    Label("Open Amazon Kindle Settings", systemImage: "arrow.up.right.square")
                        .font(.subheadline.weight(.semibold))
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 11)
                        .background(EInk.controlFill, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                }
                .buttonStyle(.plain)
                #else
                Link(destination: Self.amazonPersonalDocsURL) {
                    Label("Open Amazon Kindle Settings", systemImage: "arrow.up.right.square")
                        .font(.subheadline.weight(.semibold))
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 11)
                        .background(EInk.controlFill, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                }
                .buttonStyle(.plain)
                #endif
            }
            .padding(16)
            .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))

            // Step 3: Enter @kindle.com address
            VStack(alignment: .leading, spacing: 12) {
                Text("3. Your Kindle Email")
                    .font(.subheadline.weight(.semibold))

                TextField("yourname@kindle.com", text: $kindleEmailInput)
                    .font(.body.monospaced())
                    #if os(iOS)
                    .keyboardType(.emailAddress)
                    .textInputAutocapitalization(.never)
                    #endif
                    .autocorrectionDisabled()
                    .padding(12)
                    .background(EInk.controlFill, in: RoundedRectangle(cornerRadius: 10, style: .continuous))

                if let errorMessage {
                    Text(errorMessage)
                        .font(.footnote)
                        .foregroundStyle(.red)
                }

                let isEmailEmpty = kindleEmailInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                Button {
                    Task { await saveEmail() }
                } label: {
                    Text(isSaving ? "Saving…" : "Save & Start Reading")
                        .font(.headline)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 14)
                        .foregroundStyle(isEmailEmpty ? Color.secondary : EInk.primaryButtonFg)
                        .background(
                            RoundedRectangle(cornerRadius: 12, style: .continuous)
                                .fill(isEmailEmpty ? EInk.controlFill : EInk.primaryButtonBg)
                        )
                }
                .buttonStyle(.plain)
                .disabled(isSaving || isEmailEmpty)
            }
            .padding(16)
            .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 16, style: .continuous))

            Button {
                Task { await skipEmailSetup() }
            } label: {
                Text("Skip for now — I'll use Share .epub")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 6)
            }
            .buttonStyle(.plain)
            .disabled(isSaving)
        }
        .frame(maxWidth: 500)
        .frame(maxWidth: .infinity)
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
        .sheet(isPresented: $showSetupGuide) {
            SetupGuideCardsView(vm: vm)
        }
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
