import SwiftUI

@main
struct ArtikelTrainerApp: App {
    @State private var model = TrainerViewModel()

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environment(model)
        }
    }
}
