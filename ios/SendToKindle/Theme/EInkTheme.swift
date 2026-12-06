import SwiftUI

#if canImport(UIKit)
import UIKit
typealias PlatformImage = UIImage
#elseif canImport(AppKit)
import AppKit
typealias PlatformImage = NSImage
#endif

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
    // Fixed paper-and-ink palette for miniature E-Ink book cover previews
    static let paper = Color.white
    static let paperSubtle = Color(red: 0.973, green: 0.973, blue: 0.965) // #F8F8F6
    static let ink = Color(red: 0.067, green: 0.067, blue: 0.067)         // #111111
    static let inkMid = Color(red: 0.290, green: 0.290, blue: 0.290)      // #4A4A4A
    static let inkMuted = Color(red: 0.463, green: 0.463, blue: 0.463)    // #767676
    static let ruleSoft = Color(red: 0.875, green: 0.875, blue: 0.851)    // #DFDFD9
    static let skeleton = Color(red: 0.918, green: 0.918, blue: 0.898)    // #EAEAE5

    // Adaptive Light & Dark Mode semantic tokens for native iOS / macOS chrome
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
