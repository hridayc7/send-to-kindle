import ActivityKit
import SwiftUI
import WidgetKit

struct InkStillLiveActivityWidget: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: InkStillPressAttributes.self) { context in
            // Lock Screen / Notification Center Monochrome E-Ink Banner
            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 10) {
                    Text("IS")
                        .font(.system(size: 13, weight: .bold, design: .serif))
                        .foregroundStyle(.white)
                        .frame(width: 28, height: 28)
                        .background(Color.black)

                    VStack(alignment: .leading, spacing: 2) {
                        Text(statusEyebrow(context.state))
                            .font(.system(size: 9.5, weight: .bold))
                            .tracking(1.2)
                            .foregroundStyle(Color(white: 0.42))
                        Text(context.state.title.isEmpty ? "InkStill Press" : context.state.title)
                            .font(.system(size: 15, weight: .bold, design: .serif))
                            .foregroundStyle(.black)
                            .lineLimit(1)
                    }

                    Spacer(minLength: 8)

                    statusIcon(context.state)
                }

                Text(context.state.headline)
                    .font(.system(size: 12.5))
                    .foregroundStyle(Color(white: 0.25))
                    .lineLimit(1)

                // Crisp E-Ink rectangular progress bar
                GeometryReader { geo in
                    ZStack(alignment: .leading) {
                        Rectangle()
                            .fill(Color(white: 0.92))
                        Rectangle()
                            .fill(Color.black)
                            .frame(width: geo.size.width * min(1.0, max(0.05, context.state.progress)))
                    }
                }
                .frame(height: 5)
            }
            .padding(16)
            .activityBackgroundTint(Color(red: 0.985, green: 0.982, blue: 0.972))
            .activitySystemActionForegroundColor(.black)
        } dynamicIsland: { context in
            DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    HStack(spacing: 6) {
                        Text("IS")
                            .font(.system(size: 11, weight: .bold, design: .serif))
                            .foregroundStyle(.black)
                            .frame(width: 22, height: 22)
                            .background(Color.white)
                            .clipShape(RoundedRectangle(cornerRadius: 4, style: .continuous))
                        Text("INKSTILL")
                            .font(.system(size: 10, weight: .bold))
                            .tracking(1.1)
                            .foregroundStyle(.white.opacity(0.75))
                    }
                }
                DynamicIslandExpandedRegion(.trailing) {
                    Text(progressLabel(context.state))
                        .font(.system(size: 12, weight: .semibold, design: .monospaced))
                        .foregroundStyle(.white)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(context.state.title.isEmpty ? "InkStill Press" : context.state.title)
                            .font(.system(size: 14, weight: .bold, design: .serif))
                            .foregroundStyle(.white)
                            .lineLimit(1)
                        Text(context.state.headline)
                            .font(.system(size: 12))
                            .foregroundStyle(.white.opacity(0.78))
                            .lineLimit(1)
                        ProgressView(value: min(1.0, max(0.05, context.state.progress)))
                            .tint(.white)
                    }
                    .padding(.top, 2)
                }
            } compactLeading: {
                Image(systemName: context.state.isDelivered ? "checkmark.circle.fill" : (context.state.isFailed ? "exclamationmark.triangle.fill" : "book.closed.fill"))
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundStyle(.white)
            } compactTrailing: {
                Text(progressLabel(context.state))
                    .font(.system(size: 11, weight: .semibold, design: .monospaced))
                    .foregroundStyle(.white)
            } minimal: {
                Image(systemName: context.state.isDelivered ? "checkmark" : "book.closed.fill")
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundStyle(.white)
            }
            .keylineTint(.white)
        }
    }

    private func statusEyebrow(_ state: InkStillPressAttributes.ContentState) -> String {
        if state.isDelivered { return "EDITION READY" }
        if state.isFailed { return "PRESS FAILED" }
        return "INKSTILL PRESS · \(Int(round(state.progress * 100)))%"
    }

    private func progressLabel(_ state: InkStillPressAttributes.ContentState) -> String {
        if state.isDelivered { return "Done" }
        if state.isFailed { return "Err" }
        return "\(Int(round(state.progress * 100)))%"
    }

    @ViewBuilder
    private func statusIcon(_ state: InkStillPressAttributes.ContentState) -> some View {
        if state.isDelivered {
            Image(systemName: "checkmark.circle.fill")
                .font(.system(size: 20))
                .foregroundStyle(.black)
        } else if state.isFailed {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.system(size: 18))
                .foregroundStyle(.black)
        } else {
            Text("\(Int(round(state.progress * 100)))%")
                .font(.system(size: 12, weight: .bold, design: .monospaced))
                .foregroundStyle(.black)
        }
    }
}
