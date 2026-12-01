import Foundation

#if canImport(ActivityKit) && os(iOS)
import ActivityKit

struct InkStillPressAttributes: ActivityAttributes {
    public struct ContentState: Codable, Hashable {
        var stage: String
        var headline: String
        var title: String
        var progress: Double
        var isDelivered: Bool
        var isFailed: Bool
        var itemID: String
    }

    var jobID: String
    var sourceLabel: String
}
#endif
