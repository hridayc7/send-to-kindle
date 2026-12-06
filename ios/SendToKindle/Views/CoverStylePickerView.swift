import SwiftUI

/// Visual 3-card monochrome E-Ink cover design selector used during Onboarding and in Profile.
struct CoverStylePickerView: View {
    @Binding var selection: CoverMode
    var isDisabled: Bool = false

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            ForEach(CoverMode.onboardingStyles) { style in
                let isSelected = (selection == style)
                Button {
                    selection = style
                } label: {
                    VStack(alignment: .leading, spacing: 8) {
                        miniatureCover(for: style)
                            .aspectRatio(3.0 / 4.0, contentMode: .fit)
                            .frame(maxWidth: .infinity)
                            .background(EInk.bookPaper)
                            .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                            .overlay(
                                RoundedRectangle(cornerRadius: 8, style: .continuous)
                                    .stroke(isSelected ? Color.primary : EInk.cardBorder, lineWidth: isSelected ? 2 : 1)
                            )

                        VStack(alignment: .leading, spacing: 2) {
                            HStack(spacing: 4) {
                                Text(style.displayTitle)
                                    .font(.system(size: 11.5, weight: .bold))
                                    .foregroundStyle(.primary)
                                    .lineLimit(1)
                                    .minimumScaleFactor(0.85)
                                Spacer(minLength: 0)
                                if isSelected {
                                    Image(systemName: "checkmark")
                                        .font(.system(size: 9.5, weight: .bold))
                                        .foregroundStyle(.primary)
                                }
                            }
                            Text(style.shortDescription)
                                .font(.system(size: 10))
                                .foregroundStyle(.secondary)
                                .lineLimit(2)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .padding(8)
                    .background(isSelected ? EInk.controlFill : Color.clear, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: 12, style: .continuous)
                            .stroke(isSelected ? Color.primary : EInk.cardBorder, lineWidth: isSelected ? 1.75 : 1)
                    )
                }
                .buttonStyle(.plain)
                .disabled(isDisabled)
            }
        }
    }

    @ViewBuilder
    private func miniatureCover(for style: CoverMode) -> some View {
        switch style {
        case .sketch:
            VStack(alignment: .leading, spacing: 4) {
                Text("ESSAY · 6M")
                    .font(.system(size: 6, weight: .bold))
                    .tracking(0.8)
                    .foregroundStyle(EInk.bookInkMid)
                Text("The Art of\nDeep Focus")
                    .font(.system(size: 9.5, weight: .bold, design: .serif))
                    .foregroundStyle(EInk.bookInk)
                    .lineSpacing(0.5)
                Text("M. Montaigne")
                    .font(.system(size: 7, design: .serif))
                    .italic()
                    .foregroundStyle(EInk.bookInkMid)
                Spacer(minLength: 2)
                HStack {
                    Spacer()
                    Image(systemName: "pencil.and.outline")
                        .font(.system(size: 20, weight: .ultraLight))
                        .foregroundStyle(EInk.bookInk)
                    Spacer()
                }
                Spacer(minLength: 2)
                Rectangle().fill(EInk.bookInk).frame(height: 1)
                Text("simpleink")
                    .font(.system(size: 5.5, design: .monospaced))
                    .foregroundStyle(EInk.bookInkMuted)
            }
            .padding(7)

        case .woodcut:
            ZStack {
                Rectangle()
                    .stroke(EInk.bookInk, lineWidth: 1.5)
                    .padding(3)
                Rectangle()
                    .stroke(EInk.bookInkMid, lineWidth: 0.5)
                    .padding(5.5)

                VStack(spacing: 3) {
                    Text("ESSAY")
                        .font(.system(size: 5.5, weight: .bold))
                        .tracking(1)
                        .foregroundStyle(EInk.bookInkMid)
                    Text("The Art of\nDeep Focus")
                        .font(.system(size: 9, weight: .bold, design: .serif))
                        .multilineTextAlignment(.center)
                        .foregroundStyle(EInk.bookInk)
                    Rectangle().fill(EInk.bookInk).frame(width: 18, height: 1)
                    Spacer(minLength: 1)
                    ZStack {
                        RoundedRectangle(cornerRadius: 1)
                            .stroke(EInk.bookInk, lineWidth: 0.75)
                            .frame(width: 30, height: 28)
                        Image(systemName: "building.columns")
                            .font(.system(size: 16, weight: .regular))
                            .foregroundStyle(EInk.bookInk)
                    }
                    Spacer(minLength: 1)
                    Rectangle().fill(EInk.bookInkMid).frame(height: 0.75)
                    Text("EX LIBRIS")
                        .font(.system(size: 5, weight: .semibold))
                        .tracking(0.8)
                        .foregroundStyle(EInk.bookInkMuted)
                }
                .padding(.horizontal, 9)
                .padding(.vertical, 9)
            }

        case .minimal, .none:
            VStack(alignment: .leading, spacing: 4) {
                Rectangle().fill(EInk.bookInk).frame(height: 2.5)
                Text("ESSAY · 6M")
                    .font(.system(size: 6, weight: .bold))
                    .tracking(0.8)
                    .foregroundStyle(EInk.bookInkMid)
                    .padding(.top, 1)
                Text("The Art of\nDeep Focus")
                    .font(.system(size: 11.5, weight: .bold, design: .serif))
                    .foregroundStyle(EInk.bookInk)
                    .lineSpacing(0.5)
                    .padding(.top, 2)
                Rectangle().fill(EInk.bookInk).frame(width: 16, height: 1.25)
                Text("M. Montaigne")
                    .font(.system(size: 7.5, design: .serif))
                    .italic()
                    .foregroundStyle(EInk.bookInkMid)
                Spacer(minLength: 4)
                Rectangle().fill(EInk.bookInk).frame(height: 1)
                Text("editorial · fast")
                    .font(.system(size: 5.5, design: .monospaced))
                    .foregroundStyle(EInk.bookInkMuted)
            }
            .padding(7)
        }
    }
}
