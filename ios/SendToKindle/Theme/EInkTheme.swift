import SwiftUI

#if canImport(UIKit)
import UIKit
typealias PlatformImage = UIImage
#elseif canImport(AppKit)
import AppKit
typealias PlatformImage = NSImage
#endif

enum AppUIStyle: String, CaseIterable, Identifiable {
    case standard
    case editorial

    static let storageKey = "simpleink_ui_style"

    var id: String { rawValue }

    var label: String {
        switch self {
        case .standard: return "Standard iOS"
        case .editorial: return "E-Ink Press"
        }
    }

    var subtitle: String {
        switch self {
        case .standard: return "Clean native 3-tab iPhone layout"
        case .editorial: return "Classic monochrome print-press layout"
        }
    }
}

extension Image {
    init?(jpegOrPNGData data: Data) {
        #if canImport(UIKit)
        guard let uiImage = UIImage(data: data) else { return nil }
        self.init(uiImage: uiImage)
        #elseif canImport(AppKit)
        guard let nsImage = NSImage(data: data) else { return nil }
        self.init(nsImage: nsImage)
        #endif
    }
}

enum EInk {
    #if os(iOS)
    private static func adaptive(light: UIColor, dark: UIColor) -> Color {
        Color(uiColor: UIColor { traits in
            traits.userInterfaceStyle == .dark ? dark : light
        })
    }
    #endif

    // Adaptive E-Ink Press palette (paper white in Light Mode, Kindle Dark Mode obsidian in Dark Mode)
    #if os(iOS)
    static let paper = adaptive(
        light: UIColor.white,
        dark: UIColor(red: 0.075, green: 0.075, blue: 0.078, alpha: 1) // #131314
    )
    static let paperSubtle = adaptive(
        light: UIColor(red: 0.973, green: 0.973, blue: 0.965, alpha: 1), // #F8F8F6
        dark: UIColor(red: 0.118, green: 0.118, blue: 0.125, alpha: 1)   // #1E1E20
    )
    static let ink = adaptive(
        light: UIColor(red: 0.067, green: 0.067, blue: 0.067, alpha: 1), // #111111
        dark: UIColor(red: 0.945, green: 0.941, blue: 0.925, alpha: 1)   // #F1F0EC
    )
    static let inkMid = adaptive(
        light: UIColor(red: 0.290, green: 0.290, blue: 0.290, alpha: 1),
        dark: UIColor(red: 0.720, green: 0.720, blue: 0.710, alpha: 1)
    )
    static let inkMuted = adaptive(
        light: UIColor(red: 0.463, green: 0.463, blue: 0.463, alpha: 1),
        dark: UIColor(red: 0.560, green: 0.560, blue: 0.550, alpha: 1)
    )
    static let ruleSoft = adaptive(
        light: UIColor(red: 0.875, green: 0.875, blue: 0.851, alpha: 1),
        dark: UIColor(red: 0.230, green: 0.230, blue: 0.240, alpha: 1)
    )
    static let skeleton = adaptive(
        light: UIColor(red: 0.918, green: 0.918, blue: 0.898, alpha: 1),
        dark: UIColor(red: 0.180, green: 0.180, blue: 0.190, alpha: 1)
    )
    #else
    static let paper = Color(nsColor: .textBackgroundColor)
    static let paperSubtle = Color(nsColor: .controlBackgroundColor)
    static let ink = Color.primary
    static let inkMid = Color.secondary
    static let inkMuted = Color.secondary.opacity(0.8)
    static let ruleSoft = Color.primary.opacity(0.16)
    static let skeleton = Color.primary.opacity(0.08)
    #endif

    // Fixed paper-and-ink colors strictly for book cover miniature previews
    static let bookPaper = Color.white
    static let bookInk = Color(red: 0.067, green: 0.067, blue: 0.067)
    static let bookInkMid = Color(red: 0.290, green: 0.290, blue: 0.290)
    static let bookInkMuted = Color(red: 0.463, green: 0.463, blue: 0.463)

    // Adaptive Light & Dark Mode semantic tokens for Standard iOS chrome
    #if os(iOS)
    static let groupedBackground = Color(uiColor: .systemGroupedBackground)
    static let cardBackground = Color(uiColor: .secondarySystemGroupedBackground)
    static let controlFill = Color(uiColor: .tertiarySystemFill)
    static let primaryButtonBg = Color.primary
    static let primaryButtonFg = Color(uiColor: .systemBackground)
    #else
    static let groupedBackground = Color(nsColor: .windowBackgroundColor)
    static let cardBackground = Color(nsColor: .controlBackgroundColor)
    static let controlFill = Color.primary.opacity(0.06)
    static let primaryButtonBg = Color.primary
    static let primaryButtonFg = Color(nsColor: .windowBackgroundColor)
    #endif
    static let cardBorder = Color.primary.opacity(0.12)
}

// MARK: - Reusable Print Modifiers & Button Styles

struct InkPrintFrame: ViewModifier {
    var borderWidth: CGFloat = 1.5
    var shadowOffset: CGFloat = 0
    var background: Color = EInk.paper

    func body(content: Content) -> some View {
        content
            .background(background)
            .overlay(
                Rectangle()
                    .stroke(EInk.ink, lineWidth: borderWidth)
            )
            .background(
                Group {
                    if shadowOffset > 0 {
                        Rectangle()
                            .fill(EInk.ink)
                            .offset(x: shadowOffset, y: shadowOffset)
                    }
                }
            )
    }
}

extension View {
    func inkPrintFrame(
        borderWidth: CGFloat = 1.5,
        shadowOffset: CGFloat = 0,
        background: Color = EInk.paper
    ) -> some View {
        modifier(InkPrintFrame(borderWidth: borderWidth, shadowOffset: shadowOffset, background: background))
    }

    func eyebrowStyle() -> some View {
        self
            .font(.system(size: 11, weight: .bold))
            .tracking(1.6)
            .textCase(.uppercase)
            .foregroundStyle(EInk.inkMid)
    }
}

struct InkButtonStyle: ButtonStyle {
    var secondary: Bool = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 13, weight: .semibold))
            .tracking(0.5)
            .padding(.horizontal, 18)
            .padding(.vertical, 11)
            .foregroundStyle(secondary ? EInk.ink : EInk.paper)
            .background(secondary ? EInk.paper : EInk.ink)
            .overlay(
                Rectangle()
                    .stroke(EInk.ink, lineWidth: 1.5)
            )
            .background(
                Rectangle()
                    .fill(EInk.ink)
                    .offset(x: configuration.isPressed ? 0 : 2.5, y: configuration.isPressed ? 0 : 2.5)
                    .opacity(configuration.isPressed ? 0 : 0.9)
            )
            .offset(x: configuration.isPressed ? 1.5 : 0, y: configuration.isPressed ? 1.5 : 0)
            .animation(.easeOut(duration: 0.1), value: configuration.isPressed)
    }
}

struct ShareableFileItem: Identifiable {
    let id = UUID()
    let url: URL
}

#if canImport(UIKit)
struct ActivityShareSheet: UIViewControllerRepresentable {
    let fileURL: URL

    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: [fileURL], applicationActivities: nil)
    }

    func updateUIViewController(_ uiViewController: UIActivityViewController, context: Context) {}
}
#endif

// MARK: - Hand-Drawn Minimalist Monochrome Marks

struct PressMastheadMark: View {
    var body: some View {
        Canvas { ctx, size in
            let w = size.width
            let h = size.height
            let stroke = StrokeStyle(lineWidth: 1.5, lineCap: .round, lineJoin: .round)

            let bookRect = CGRect(x: w * 0.14, y: h * 0.12, width: w * 0.56, height: h * 0.74)
            ctx.stroke(Path(bookRect), with: .color(EInk.ink), style: stroke)

            var lines = Path()
            lines.move(to: CGPoint(x: w * 0.26, y: h * 0.32))
            lines.addLine(to: CGPoint(x: w * 0.56, y: h * 0.32))
            lines.move(to: CGPoint(x: w * 0.26, y: h * 0.44))
            lines.addLine(to: CGPoint(x: w * 0.48, y: h * 0.44))
            ctx.stroke(lines, with: .color(EInk.ink), style: stroke)

            var pen = Path()
            pen.move(to: CGPoint(x: w * 0.58, y: h * 0.72))
            pen.addLine(to: CGPoint(x: w * 0.86, y: h * 0.44))
            pen.addLine(to: CGPoint(x: w * 0.92, y: h * 0.50))
            pen.addLine(to: CGPoint(x: w * 0.64, y: h * 0.78))
            pen.addLine(to: CGPoint(x: w * 0.53, y: h * 0.82))
            pen.closeSubpath()
            ctx.fill(pen, with: .color(EInk.paper))
            ctx.stroke(pen, with: .color(EInk.ink), style: stroke)
        }
        .frame(width: 28, height: 28)
        .padding(6)
        .inkPrintFrame(borderWidth: 1.5)
    }
}

struct OpenBookSketchView: View {
    var body: some View {
        Canvas { ctx, size in
            let w = size.width
            let h = size.height
            let stroke = StrokeStyle(lineWidth: 1.8, lineCap: .round, lineJoin: .round)

            var book = Path()
            book.move(to: CGPoint(x: w * 0.14, y: h * 0.76))
            book.addQuadCurve(to: CGPoint(x: w * 0.50, y: h * 0.78), control: CGPoint(x: w * 0.32, y: h * 0.68))
            book.addQuadCurve(to: CGPoint(x: w * 0.86, y: h * 0.76), control: CGPoint(x: w * 0.68, y: h * 0.68))
            book.addLine(to: CGPoint(x: w * 0.86, y: h * 0.28))
            book.addQuadCurve(to: CGPoint(x: w * 0.50, y: h * 0.31), control: CGPoint(x: w * 0.68, y: h * 0.20))
            book.addQuadCurve(to: CGPoint(x: w * 0.14, y: h * 0.28), control: CGPoint(x: w * 0.32, y: h * 0.20))
            book.closeSubpath()
            ctx.stroke(book, with: .color(EInk.ink), style: stroke)

            var spine = Path()
            spine.move(to: CGPoint(x: w * 0.50, y: h * 0.31))
            spine.addLine(to: CGPoint(x: w * 0.50, y: h * 0.78))
            ctx.stroke(spine, with: .color(EInk.ink), style: stroke)

            var textLines = Path()
            for row in [0.43, 0.54] {
                textLines.move(to: CGPoint(x: w * 0.22, y: h * row))
                textLines.addLine(to: CGPoint(x: w * 0.42, y: h * row))
                textLines.move(to: CGPoint(x: w * 0.58, y: h * row))
                textLines.addLine(to: CGPoint(x: w * 0.78, y: h * row))
            }
            ctx.stroke(textLines, with: .color(EInk.ink), style: StrokeStyle(lineWidth: 1.3, lineCap: .round))
        }
        .frame(width: 84, height: 60)
    }
}

// MARK: - Calm 4-Step Progressing Checkmark Checklist (Shared by App + Share Sheet)

struct PressStepChecklistView: View {
    let currentStage: PipelineStage
    let completedStages: Set<PipelineStage>
    let isSending: Bool
    let stepDetails: [PipelineStage: String]
    var isEditorial: Bool = false

    var body: some View {
        VStack(spacing: 0) {
            ForEach(Array(PipelineStage.allCases.enumerated()), id: \.element.id) { idx, stage in
                let isDone = completedStages.contains(stage)
                let isActive = !isDone && isSending && currentStage == stage

                if idx > 0 {
                    Divider()
                        .overlay(isEditorial ? EInk.ruleSoft : Color.primary.opacity(0.08))
                }

                HStack(spacing: 12) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(stage.title)
                            .font(isEditorial ? .system(size: 13.5, weight: .semibold, design: .serif) : .subheadline.weight(isActive || isDone ? .semibold : .regular))
                            .foregroundStyle(isDone || isActive ? .primary : .secondary)

                        if isActive || isDone {
                            Text(stepDetails[stage] ?? stage.defaultDetail)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                                .lineLimit(1)
                        }
                    }

                    Spacer(minLength: 8)

                    Group {
                        if isDone {
                            Image(systemName: isEditorial ? "checkmark.square.fill" : "checkmark.circle.fill")
                                .font(.system(size: 19))
                                .foregroundStyle(.primary)
                                .transition(.scale.combined(with: .opacity))
                        } else if isActive {
                            ProgressView()
                                .controlSize(.small)
                                .tint(.primary)
                        } else {
                            Image(systemName: isEditorial ? "square" : "circle")
                                .font(.system(size: 19, weight: .light))
                                .foregroundStyle(.tertiary)
                        }
                    }
                    .frame(width: 22, height: 22)
                }
                .padding(.vertical, 10)
                .animation(.easeOut(duration: 0.2), value: isDone)
            }
        }
    }
}
