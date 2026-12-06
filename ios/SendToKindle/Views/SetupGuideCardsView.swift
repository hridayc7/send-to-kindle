import SwiftUI

#if canImport(UIKit)
import UIKit
#elseif canImport(AppKit)
import AppKit
#endif

/// Native swipeable 3-card setup guide for Kindle email discovery,
/// Amazon approved sender whitelisting, and pinning SimpleInk in the iOS Share Sheet.
struct SetupGuideCardsView: View {
    @Bindable var vm: PressViewModel
    var initialStep: Int = 0

    @Environment(\.dismiss) private var dismiss
    @State private var currentStep: Int = 0
    @State private var copiedSender: Bool = false
    @State private var showAmazonSettings: Bool = false

    private let totalSteps = 3

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                pagedCards
                bottomControls
            }
            .background(EInk.groupedBackground.ignoresSafeArea())
            .navigationTitle("Setup Guide")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Text("\(currentStep + 1) of \(totalSteps)")
                        .font(.caption.weight(.semibold).monospacedDigit())
                        .foregroundStyle(.secondary)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") {
                        dismiss()
                    }
                    .fontWeight(.semibold)
                }
            }
        }
        .onAppear {
            currentStep = min(max(0, initialStep), totalSteps - 1)
        }
        #if canImport(SafariServices) && canImport(UIKit)
        .sheet(isPresented: $showAmazonSettings) {
            InAppSafariView(url: KindleOnboardingView.amazonPersonalDocsURL)
                .ignoresSafeArea()
        }
        #endif
    }

    // MARK: - Swipeable Paged Cards

    @ViewBuilder
    private var pagedCards: some View {
        #if os(iOS)
        TabView(selection: $currentStep) {
            cardPage(index: 0) { cardOneFindKindleEmail }
                .tag(0)
            cardPage(index: 1) { cardTwoApproveSender }
                .tag(1)
            cardPage(index: 2) { cardThreePinShareSheet }
                .tag(2)
        }
        .tabViewStyle(.page(indexDisplayMode: .always))
        .indexViewStyle(.page(backgroundDisplayMode: .always))
        #else
        Group {
            switch currentStep {
            case 0: cardPage(index: 0) { cardOneFindKindleEmail }
            case 1: cardPage(index: 1) { cardTwoApproveSender }
            default: cardPage(index: 2) { cardThreePinShareSheet }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        #endif
    }

    private func cardPage<Content: View>(index: Int, @ViewBuilder content: () -> Content) -> some View {
        ScrollView(showsIndicators: false) {
            VStack(alignment: .leading, spacing: 18) {
                content()
            }
            .padding(20)
            .frame(maxWidth: 500, alignment: .leading)
            .background(
                EInk.cardBackground,
                in: RoundedRectangle(cornerRadius: 20, style: .continuous)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 20, style: .continuous)
                    .stroke(EInk.cardBorder, lineWidth: 1)
            )
            .padding(.horizontal, 16)
            .padding(.top, 12)
            .padding(.bottom, 44)
            .frame(maxWidth: .infinity)
        }
    }

    // MARK: - Card 1: Find Your @kindle.com Email

    private var cardOneFindKindleEmail: some View {
        VStack(alignment: .leading, spacing: 16) {
            stepHeader(
                step: 1,
                icon: "envelope.badge.shield.half.filled",
                title: "Find Your @kindle.com Email",
                subtitle: "Every Kindle device and Kindle app has a unique email address where SimpleInk delivers your books."
            )

            amazonFindEmailMockup

            VStack(alignment: .leading, spacing: 10) {
                numberedStep(1, text: "Open **Amazon Manage Your Content & Devices** below and sign in.")
                numberedStep(2, text: "Tap **Preferences**, then open **Personal Document Settings**.")
                numberedStep(3, text: "Under **Send-to-Kindle E-Mail Settings**, copy your device's `@kindle.com` address.")
            }

            openAmazonButton(label: "Open Amazon Kindle Settings", prominent: true)
        }
    }

    private var amazonFindEmailMockup: some View {
        VStack(alignment: .leading, spacing: 10) {
            // Mini browser bar
            HStack(spacing: 6) {
                Image(systemName: "lock.fill")
                    .font(.system(size: 9))
                    .foregroundStyle(.secondary)
                Text("amazon.com/hz/mycd")
                    .font(.system(size: 10.5, weight: .medium, design: .monospaced))
                    .foregroundStyle(.secondary)
                Spacer()
                Text("Preferences")
                    .font(.system(size: 9.5, weight: .semibold))
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(EInk.controlFill, in: Capsule())
            }

            // Breadcrumb path
            HStack(spacing: 4) {
                Text("Preferences")
                    .font(.system(size: 10.5, weight: .medium))
                    .foregroundStyle(.secondary)
                Image(systemName: "chevron.right")
                    .font(.system(size: 8.5, weight: .semibold))
                    .foregroundStyle(.tertiary)
                Text("Personal Document Settings")
                    .font(.system(size: 10.5, weight: .semibold))
                    .foregroundStyle(.primary)
            }

            // Highlighted Kindle email row inside mini card
            VStack(alignment: .leading, spacing: 6) {
                Text("Send-to-Kindle E-Mail Settings")
                    .font(.system(size: 10, weight: .semibold))
                    .foregroundStyle(.secondary)

                HStack(spacing: 10) {
                    Image(systemName: "book.closed.fill")
                        .font(.system(size: 14))
                        .foregroundStyle(.primary)
                        .frame(width: 28, height: 28)
                        .background(EInk.controlFill, in: RoundedRectangle(cornerRadius: 7, style: .continuous))

                    VStack(alignment: .leading, spacing: 1) {
                        Text("Your Kindle")
                            .font(.system(size: 11.5, weight: .semibold))
                        Text("yourname_42@kindle.com")
                            .font(.system(size: 11, weight: .medium, design: .monospaced))
                            .foregroundStyle(.primary)
                    }

                    Spacer(minLength: 4)

                    Text("Use this")
                        .font(.system(size: 9.5, weight: .bold))
                        .foregroundStyle(EInk.primaryButtonFg)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 3)
                        .background(EInk.primaryButtonBg, in: Capsule())
                }
                .padding(10)
                .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .stroke(Color.primary.opacity(0.28), lineWidth: 1.2)
                )
            }
        }
        .padding(12)
        .background(EInk.groupedBackground, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .stroke(EInk.cardBorder, lineWidth: 1)
        )
    }

    // MARK: - Card 2: Approve SimpleInk Sender Email

    private var cardTwoApproveSender: some View {
        VStack(alignment: .leading, spacing: 16) {
            stepHeader(
                step: 2,
                icon: "checkmark.seal",
                title: "Approve SimpleInk on Amazon",
                subtitle: "Amazon only accepts Kindle documents from addresses on your approved list. Add your SimpleInk sender email once."
            )

            // Prominent live sender email + 1-tap Copy card
            VStack(alignment: .leading, spacing: 8) {
                Text("YOUR SIMPLEINK SENDER EMAIL")
                    .font(.caption2.weight(.bold))
                    .tracking(0.8)
                    .foregroundStyle(.secondary)

                HStack(spacing: 10) {
                    Text(vm.senderEmail)
                        .font(.footnote.weight(.medium).monospaced())
                        .lineLimit(1)
                        .truncationMode(.middle)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)

                    Button {
                        copySenderEmail()
                    } label: {
                        HStack(spacing: 5) {
                            Image(systemName: copiedSender ? "checkmark" : "doc.on.doc")
                                .font(.caption.weight(.bold))
                            Text(copiedSender ? "Copied" : "Copy")
                                .font(.subheadline.weight(.semibold))
                        }
                        .foregroundStyle(EInk.primaryButtonFg)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 8)
                        .background(
                            copiedSender ? Color.green : EInk.primaryButtonBg,
                            in: Capsule()
                        )
                    }
                    .buttonStyle(.plain)
                    .animation(.easeOut(duration: 0.18), value: copiedSender)
                }
            }
            .padding(12)
            .background(EInk.groupedBackground, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .stroke(EInk.cardBorder, lineWidth: 1)
            )

            amazonApproveSenderMockup

            VStack(alignment: .leading, spacing: 10) {
                numberedStep(1, text: "Tap **Copy** above to copy your SimpleInk sender address.")
                numberedStep(2, text: "In Amazon's **Personal Document Settings**, scroll to **Approved Personal Document E-mail List**.")
                numberedStep(3, text: "Tap **Add a new approved e-mail address**, paste it, and tap **Add Address**.")
            }

            openAmazonButton(label: "Open Amazon Kindle Settings", prominent: false)
        }
    }

    private var amazonApproveSenderMockup: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                Image(systemName: "list.bullet.rectangle")
                    .font(.system(size: 10.5, weight: .semibold))
                    .foregroundStyle(.secondary)
                Text("Approved Personal Document E-mail List")
                    .font(.system(size: 10.5, weight: .semibold))
                    .foregroundStyle(.primary)
            }

            HStack(spacing: 8) {
                Text(vm.senderEmail)
                    .font(.system(size: 10.5, design: .monospaced))
                    .foregroundStyle(.primary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 9)
                    .padding(.vertical, 7)
                    .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: 8, style: .continuous)
                            .stroke(EInk.cardBorder, lineWidth: 1)
                    )

                Text("Add Address")
                    .font(.system(size: 10, weight: .semibold))
                    .foregroundStyle(EInk.primaryButtonFg)
                    .padding(.horizontal, 9)
                    .padding(.vertical, 7)
                    .background(EInk.primaryButtonBg, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
            }
        }
        .padding(12)
        .background(EInk.groupedBackground, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .stroke(EInk.cardBorder, lineWidth: 1)
        )
    }

    // MARK: - Card 3: Pin SimpleInk in iOS Share Sheet

    private var cardThreePinShareSheet: some View {
        VStack(alignment: .leading, spacing: 16) {
            stepHeader(
                step: 3,
                icon: "square.and.arrow.up",
                title: "Pin SimpleInk in Share Sheet",
                subtitle: "Send articles from Safari, X, or any app in two taps by pinning SimpleInk to the top of your Share Sheet."
            )

            iosShareSheetMockup

            VStack(alignment: .leading, spacing: 10) {
                numberedStep(1, text: "Tap **Share** in Safari, X, or any reading app.")
                numberedStep(2, text: "Scroll the app icons row all the way right and tap **More (•••)**.")
                numberedStep(3, text: "Tap **Edit** (top-right), tap **+** next to **SimpleInk**, then drag **≡** to the top of **Favorites**.")
            }
        }
    }

    private var iosShareSheetMockup: some View {
        VStack(alignment: .leading, spacing: 12) {
            // Part A: Share Sheet app strip scrolling to More (•••)
            VStack(alignment: .leading, spacing: 7) {
                HStack {
                    Text("SHARE SHEET APPS")
                        .font(.system(size: 9.5, weight: .bold))
                        .tracking(0.7)
                        .foregroundStyle(.secondary)
                    Spacer()
                    HStack(spacing: 3) {
                        Text("Scroll right")
                            .font(.system(size: 9.5, weight: .medium))
                            .foregroundStyle(.secondary)
                        Image(systemName: "arrow.right")
                            .font(.system(size: 8.5, weight: .semibold))
                            .foregroundStyle(.secondary)
                    }
                }

                HStack(spacing: 10) {
                    shareMockAppIcon(symbol: "message.fill", label: "Messages", highlighted: false)
                    shareMockAppIcon(symbol: "envelope.fill", label: "Mail", highlighted: false)
                    shareMockAppIcon(symbol: "note.text", label: "Notes", highlighted: false)

                    Spacer(minLength: 0)

                    shareMockAppIcon(symbol: "ellipsis", label: "More", highlighted: true)
                }
            }

            Divider().overlay(EInk.cardBorder)

            // Part B: Edit Favorites mockup
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Text("FAVORITES")
                        .font(.system(size: 9.5, weight: .bold))
                        .tracking(0.7)
                        .foregroundStyle(.secondary)
                    Spacer()
                    Text("Edit → Done")
                        .font(.system(size: 9.5, weight: .semibold))
                        .foregroundStyle(.primary)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2)
                        .background(EInk.controlFill, in: Capsule())
                }

                // Highlighted SimpleInk favorite row
                HStack(spacing: 10) {
                    Image(systemName: "plus.circle.fill")
                        .font(.system(size: 17))
                        .foregroundStyle(.green)

                    Image("InkStillMark")
                        .resizable()
                        .interpolation(.high)
                        .scaledToFit()
                        .frame(width: 26, height: 26)
                        .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                        .overlay(
                            RoundedRectangle(cornerRadius: 6, style: .continuous)
                                .stroke(EInk.cardBorder, lineWidth: 0.75)
                        )

                    VStack(alignment: .leading, spacing: 1) {
                        Text("SimpleInk")
                            .font(.system(size: 12.5, weight: .semibold))
                        Text("Drag to top of Favorites")
                            .font(.system(size: 10))
                            .foregroundStyle(.secondary)
                    }

                    Spacer()

                    Image(systemName: "line.3.horizontal")
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundStyle(.primary)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 8)
                .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .stroke(Color.primary.opacity(0.28), lineWidth: 1.2)
                )

                // Subtle secondary row for visual context
                HStack(spacing: 10) {
                    Image(systemName: "minus.circle.fill")
                        .font(.system(size: 15))
                        .foregroundStyle(.tertiary)
                    RoundedRectangle(cornerRadius: 6, style: .continuous)
                        .fill(EInk.controlFill)
                        .frame(width: 24, height: 24)
                        .overlay(
                            Image(systemName: "message.fill")
                                .font(.system(size: 11))
                                .foregroundStyle(.tertiary)
                        )
                    Text("Messages")
                        .font(.system(size: 12))
                        .foregroundStyle(.secondary)
                    Spacer()
                    Image(systemName: "line.3.horizontal")
                        .font(.system(size: 12))
                        .foregroundStyle(.tertiary)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 4)
            }
        }
        .padding(12)
        .background(EInk.groupedBackground, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .stroke(EInk.cardBorder, lineWidth: 1)
        )
    }

    private func shareMockAppIcon(symbol: String, label: String, highlighted: Bool) -> some View {
        VStack(spacing: 4) {
            ZStack {
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .fill(highlighted ? EInk.primaryButtonBg : EInk.cardBackground)
                    .frame(width: 40, height: 40)
                    .overlay(
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .stroke(highlighted ? Color.clear : EInk.cardBorder, lineWidth: 1)
                    )
                Image(systemName: symbol)
                    .font(.system(size: 16, weight: .semibold))
                    .foregroundStyle(highlighted ? EInk.primaryButtonFg : .secondary)
            }
            Text(label)
                .font(.system(size: 9.5, weight: highlighted ? .bold : .regular))
                .foregroundStyle(highlighted ? .primary : .secondary)
        }
    }

    // MARK: - Bottom Back / Next / Done Navigation

    private var bottomControls: some View {
        VStack(spacing: 0) {
            Divider().overlay(EInk.cardBorder)

            HStack(spacing: 12) {
                if currentStep > 0 {
                    Button {
                        withAnimation(.easeInOut(duration: 0.25)) {
                            currentStep -= 1
                        }
                    } label: {
                        HStack(spacing: 5) {
                            Image(systemName: "chevron.left")
                                .font(.footnote.weight(.semibold))
                            Text("Back")
                                .font(.headline)
                        }
                        .foregroundStyle(.primary)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 14)
                        .background(EInk.controlFill, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                    }
                    .buttonStyle(.plain)
                    .frame(maxWidth: 120)
                    .transition(.opacity.combined(with: .move(edge: .leading)))
                }

                Button {
                    if currentStep < totalSteps - 1 {
                        withAnimation(.easeInOut(duration: 0.25)) {
                            currentStep += 1
                        }
                    } else {
                        dismiss()
                    }
                } label: {
                    HStack(spacing: 6) {
                        Text(currentStep < totalSteps - 1 ? "Next" : "Done")
                            .font(.headline)
                        Image(systemName: currentStep < totalSteps - 1 ? "chevron.right" : "checkmark")
                            .font(.footnote.weight(.bold))
                    }
                    .foregroundStyle(EInk.primaryButtonFg)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 14)
                    .background(EInk.primaryButtonBg, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                }
                .buttonStyle(.plain)
            }
            .padding(.horizontal, 16)
            .padding(.top, 12)
            .padding(.bottom, 16)
            .frame(maxWidth: 532)
            .animation(.easeInOut(duration: 0.22), value: currentStep)
        }
        .frame(maxWidth: .infinity)
        .background(EInk.groupedBackground)
    }

    // MARK: - Shared Card Building Blocks

    private func stepHeader(step: Int, icon: String, title: String, subtitle: String) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                Image(systemName: icon)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(EInk.primaryButtonFg)
                    .frame(width: 30, height: 30)
                    .background(EInk.primaryButtonBg, in: RoundedRectangle(cornerRadius: 8, style: .continuous))

                Text("STEP \(step) OF \(totalSteps)")
                    .font(.caption2.weight(.bold))
                    .tracking(1.0)
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, 9)
                    .padding(.vertical, 4)
                    .background(EInk.controlFill, in: Capsule())
            }

            VStack(alignment: .leading, spacing: 4) {
                Text(title)
                    .font(.title3.weight(.bold))
                    .fixedSize(horizontal: false, vertical: true)
                Text(subtitle)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private func numberedStep(_ number: Int, text: LocalizedStringKey) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Text("\(number)")
                .font(.caption2.weight(.bold).monospacedDigit())
                .foregroundStyle(.primary)
                .frame(width: 20, height: 20)
                .background(EInk.controlFill, in: Circle())
                .padding(.top, 1)

            Text(text)
                .font(.subheadline)
                .foregroundStyle(.primary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    @ViewBuilder
    private func openAmazonButton(label: String, prominent: Bool) -> some View {
        #if canImport(SafariServices) && canImport(UIKit)
        Button {
            showAmazonSettings = true
        } label: {
            amazonButtonLabel(label: label, prominent: prominent)
        }
        .buttonStyle(.plain)
        #else
        Link(destination: KindleOnboardingView.amazonPersonalDocsURL) {
            amazonButtonLabel(label: label, prominent: prominent)
        }
        .buttonStyle(.plain)
        #endif
    }

    private func amazonButtonLabel(label: String, prominent: Bool) -> some View {
        Label(label, systemImage: "arrow.up.right.square")
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(prominent ? EInk.primaryButtonFg : .primary)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 12)
            .background(
                prominent ? EInk.primaryButtonBg : EInk.controlFill,
                in: RoundedRectangle(cornerRadius: 11, style: .continuous)
            )
    }

    private func copySenderEmail() {
        #if canImport(UIKit)
        UIPasteboard.general.string = vm.senderEmail
        UINotificationFeedbackGenerator().notificationOccurred(.success)
        #elseif canImport(AppKit)
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(vm.senderEmail, forType: .string)
        #endif

        copiedSender = true
        Task {
            try? await Task.sleep(for: .seconds(2))
            copiedSender = false
        }
    }
}
