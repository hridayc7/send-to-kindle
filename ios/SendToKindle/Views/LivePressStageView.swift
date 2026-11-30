import SwiftUI

struct LivePressStageView: View {
    @Bindable var vm: PressViewModel
    @State private var einkFlashing: Bool = false
    @State private var isPreparingEpub: Bool = false
    @State private var epubShareItem: ShareableFileItem?

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .center, spacing: 28) {
                liveCoverCard
                    .frame(width: 245)
                statusColumn
            }
            VStack(alignment: .leading, spacing: 24) {
                HStack {
                    Spacer()
                    liveCoverCard
                        .frame(width: 230)
                    Spacer()
                }
                statusColumn
            }
        }
        .padding(24)
        .frame(maxWidth: 820)
        .inkPrintFrame(borderWidth: 1.5, background: EInk.paperSubtle)
        .onChange(of: vm.coverRevealTrigger) { _, _ in
            // Crisp E-Ink refresh settle pulse when the cover snaps in
            einkFlashing = true
            Task {
                try? await Task.sleep(for: .milliseconds(160))
                withAnimation(.easeOut(duration: 0.25)) {
                    einkFlashing = false
                }
            }
        }
        #if canImport(UIKit)
        .sheet(item: $epubShareItem) { file in
            ActivityShareSheet(fileURL: file.url)
                .presentationDetents([.medium, .large])
        }
        #endif
    }

    // MARK: - Live 3:4 Cover Card

    private var liveCoverCard: some View {
        ZStack {
            if let data = vm.liveCoverData, let coverImg = Image(jpegOrPNGData: data) {
                coverImg
                    .resizable()
                    .scaledToFill()
                    .colorInvertIf(einkFlashing)
                    .contrast(einkFlashing ? 1.4 : 1.0)
            } else {
                draftCoverLayer
            }
        }
        .aspectRatio(3.0 / 4.0, contentMode: .fit)
        .clipped()
        .inkPrintFrame(borderWidth: 1.5, shadowOffset: 5, background: EInk.paper)
    }

    private var draftCoverLayer: some View {
        VStack(alignment: .leading, spacing: 0) {
            // Top typography (skeleton -> live metadata!)
            VStack(alignment: .leading, spacing: 6) {
                if let eyebrow = vm.draftEyebrow {
                    Text(eyebrow)
                        .font(.system(size: 8.5, weight: .bold))
                        .tracking(1.3)
                        .foregroundStyle(EInk.ink)
                } else {
                    SkeletonBar(widthFraction: 0.54, height: 8)
                }

                if let title = vm.draftTitle {
                    Text(title)
                        .font(.system(size: 17, weight: .bold, design: .serif))
                        .foregroundStyle(EInk.ink)
                        .lineLimit(3)
                        .fixedSize(horizontal: false, vertical: true)
                } else {
                    VStack(alignment: .leading, spacing: 5) {
                        SkeletonBar(widthFraction: 0.92, height: 14)
                        SkeletonBar(widthFraction: 0.65, height: 14)
                    }
                    .padding(.top, 2)
                }

                if let author = vm.draftAuthor {
                    Text(author)
                        .font(.system(size: 11.5, design: .serif))
                        .italic()
                        .foregroundStyle(EInk.inkMid)
                        .lineLimit(1)
                } else {
                    SkeletonBar(widthFraction: 0.38, height: 9)
                        .padding(.top, 2)
                }
            }

            Spacer(minLength: 8)

            // Center animated xkcd pen-sketching illustration frame
            if !vm.draftHideSketchBox {
                VStack(spacing: 6) {
                    AnimatedPenSketchCanvas()
                        .frame(height: 110)

                    Text(vm.draftSketchCaption)
                        .font(.system(size: 9.5, design: .monospaced))
                        .foregroundStyle(EInk.inkMid)
                        .multilineTextAlignment(.center)
                        .lineLimit(2)
                }
                .padding(8)
                .frame(maxWidth: .infinity)
                .overlay(
                    Rectangle()
                        .stroke(style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
                        .foregroundStyle(Color(white: 0.80))
                )
            }

            Spacer(minLength: 8)

            // Bottom editorial rule + badge
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 8) {
                    Rectangle()
                        .fill(EInk.ink)
                        .frame(height: 1)
                    Text(vm.draftBadge)
                        .font(.system(size: 7.5, weight: .bold))
                        .tracking(1.1)
                        .foregroundStyle(EInk.ink)
                }
                Text(vm.draftDomain)
                    .font(.system(size: 8.5))
                    .foregroundStyle(EInk.inkMuted)
                    .lineLimit(1)
            }
        }
        .padding(16)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(EInk.paper)
    }

    // MARK: - Right Column: 4-Step Live Checklist

    private var statusColumn: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text(vm.liveStageEyebrow)
                    .eyebrowStyle()
                Spacer()
                Text(String(format: "%.1fs", vm.elapsedSeconds))
                    .font(.system(size: 12, design: .monospaced))
                    .foregroundStyle(EInk.inkMuted)
            }

            Text(vm.liveHeadline)
                .font(.system(size: 23, weight: .bold, design: .serif))
                .foregroundStyle(EInk.ink)
                .fixedSize(horizontal: false, vertical: true)

            if let idea = vm.sketchIdea, !idea.isEmpty {
                HStack(spacing: 10) {
                    Rectangle()
                        .fill(EInk.ink)
                        .frame(width: 2)
                    Text("“\(idea)”")
                        .font(.system(size: 13, design: .serif))
                        .italic()
                        .foregroundStyle(EInk.inkMid)
                }
                .fixedSize(horizontal: false, vertical: true)
                .padding(.vertical, 2)
            }

            VStack(spacing: 0) {
                Divider().overlay(EInk.ruleSoft)
                ForEach(PipelineStage.allCases) { stage in
                    let isDone = vm.completedStages.contains(stage)
                    let isActive = !isDone && vm.isSending && vm.currentStage == stage

                    HStack(spacing: 12) {
                        Text(stage.numberLabel)
                            .font(.system(size: 11, weight: .semibold, design: .monospaced))
                            .foregroundStyle(isDone || isActive ? EInk.ink : EInk.inkMuted)
                            .frame(width: 22, alignment: .leading)

                        VStack(alignment: .leading, spacing: 2) {
                            Text(stage.title)
                                .font(.system(size: 13.5, weight: .semibold))
                                .foregroundStyle(isDone || isActive ? EInk.ink : EInk.inkMuted)
                            Text(vm.stepDetails[stage] ?? stage.defaultDetail)
                                .font(.system(size: 12))
                                .foregroundStyle(isActive ? EInk.inkMid : EInk.inkMuted)
                                .lineLimit(2)
                        }

                        Spacer()

                        stepIndicator(isDone: isDone, isActive: isActive)
                    }
                    .padding(.vertical, 10)
                    Divider().overlay(EInk.ruleSoft)
                }
            }
            .padding(.top, 4)

            if vm.isDelivered {
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text(vm.deliveredMessage.uppercased())
                            .font(.system(size: 10.5, weight: .bold))
                            .tracking(1.3)
                            .foregroundStyle(EInk.ink)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 6)
                            .inkPrintFrame(borderWidth: 1.5, background: EInk.paper)

                        Spacer()

                        Button("DISMISS") {
                            vm.dismissLiveStage()
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 11, weight: .semibold))
                        .tracking(0.9)
                        .foregroundStyle(EInk.inkMid)
                    }

                    if let deliveredItem = vm.lastDeliveredItem, deliveredItem.hasEpub {
                        #if canImport(UIKit)
                        Button {
                            Task {
                                isPreparingEpub = true
                                defer { isPreparingEpub = false }
                                if let url = try? await vm.downloadEpubURL(for: deliveredItem) {
                                    epubShareItem = ShareableFileItem(url: url)
                                }
                            }
                        } label: {
                            HStack(spacing: 6) {
                                Image(systemName: "square.and.arrow.up")
                                Text(isPreparingEpub ? "Preparing .epub…" : "Share .epub (XTEINK / Files)")
                            }
                            .frame(maxWidth: .infinity)
                        }
                        .buttonStyle(InkButtonStyle(secondary: true))
                        .disabled(isPreparingEpub)
                        #endif
                    }
                }
                .padding(.top, 6)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder
    private func stepIndicator(isDone: Bool, isActive: Bool) -> some View {
        if isDone {
            Text("✓")
                .font(.system(size: 13, weight: .bold))
                .foregroundStyle(EInk.ink)
        } else if isActive {
            ProgressView()
                .controlSize(.small)
                .tint(EInk.ink)
        } else {
            Text("○")
                .font(.system(size: 12))
                .foregroundStyle(EInk.ruleSoft)
        }
    }
}

private extension View {
    @ViewBuilder
    func colorInvertIf(_ condition: Bool) -> some View {
        if condition {
            self.colorInvert()
        } else {
            self
        }
    }
}

private struct SkeletonBar: View {
    let widthFraction: CGFloat
    let height: CGFloat
    @State private var pulse = false

    var body: some View {
        GeometryReader { geo in
            Rectangle()
                .fill(EInk.skeleton)
                .frame(width: geo.size.width * widthFraction, height: height)
                .opacity(pulse ? 1.0 : 0.45)
        }
        .frame(height: height)
        .onAppear {
            withAnimation(.easeInOut(duration: 1.2).repeatForever(autoreverses: true)) {
                pulse = true
            }
        }
    }
}

/// Animated fine-liner xkcd-style sketch drawn live while Nano Banana generates the real illustration.
private struct AnimatedPenSketchCanvas: View {
    var body: some View {
        TimelineView(.animation) { timeline in
            let cycle = timeline.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 3.0) / 3.0
            let drawProgress = min(1.0, cycle / 0.72)

            Canvas { ctx, size in
                let sx = size.width / 180.0
                let sy = size.height / 140.0
                let scale = min(sx, sy)
                let ox = (size.width - 180.0 * scale) / 2.0
                let oy = (size.height - 140.0 * scale) / 2.0

                func pt(_ x: CGFloat, _ y: CGFloat) -> CGPoint {
                    CGPoint(x: ox + x * scale, y: oy + y * scale)
                }

                var scene = Path()
                // Ground horizon
                scene.move(to: pt(24, 108))
                scene.addCurve(to: pt(156, 108), control1: pt(60, 105), control2: pt(120, 105))
                // Stick figure head
                scene.addEllipse(in: CGRect(x: ox + 56 * scale, y: oy + 44 * scale, width: 22 * scale, height: 22 * scale))
                // Stick figure torso & limbs
                scene.move(to: pt(67, 66))
                scene.addLine(to: pt(67, 90))
                scene.move(to: pt(67, 74))
                scene.addLine(to: pt(53, 84))
                scene.move(to: pt(67, 74))
                scene.addLine(to: pt(85, 68))
                scene.move(to: pt(67, 90))
                scene.addLine(to: pt(58, 107))
                scene.move(to: pt(67, 90))
                scene.addLine(to: pt(76, 107))
                // Lightbulb / idea
                scene.move(to: pt(100, 76))
                scene.addCurve(to: pt(134, 76), control1: pt(100, 52), control2: pt(134, 52))
                scene.addCurve(to: pt(124, 98), control1: pt(134, 86), control2: pt(124, 91))
                scene.addLine(to: pt(110, 98))
                scene.addCurve(to: pt(100, 76), control1: pt(110, 91), control2: pt(100, 86))
                // Rays
                scene.move(to: pt(117, 38))
                scene.addLine(to: pt(117, 46))
                scene.move(to: pt(94, 50))
                scene.addLine(to: pt(100, 56))
                scene.move(to: pt(140, 50))
                scene.addLine(to: pt(134, 56))
                scene.move(to: pt(111, 104))
                scene.addLine(to: pt(123, 104))

                let trimmed = scene.trimmedPath(from: 0, to: drawProgress)
                ctx.stroke(
                    trimmed,
                    with: .color(EInk.ink),
                    style: StrokeStyle(lineWidth: 2.0, lineCap: .round, lineJoin: .round)
                )

                // Moving pen tip indicator
                if let tip = trimmed.currentPoint {
                    var nib = Path()
                    nib.move(to: tip)
                    nib.addLine(to: CGPoint(x: tip.x + 7 * scale, y: tip.y - 12 * scale))
                    nib.addLine(to: CGPoint(x: tip.x + 12 * scale, y: tip.y - 7 * scale))
                    nib.closeSubpath()
                    ctx.fill(nib, with: .color(EInk.ink))
                }
            }
        }
    }
}
