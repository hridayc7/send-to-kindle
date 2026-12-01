import SwiftUI

@main
struct SendToKindleApp: App {
    #if os(iOS)
    @UIApplicationDelegateAdaptor(InkStillAppDelegate.self) var appDelegate
    #endif

    var body: some Scene {
        WindowGroup {
            ContentView()
                #if os(macOS)
                .frame(minWidth: 740, minHeight: 620)
                #endif
        }
        #if os(macOS)
        .defaultSize(width: 980, height: 820)
        #endif
    }
}
