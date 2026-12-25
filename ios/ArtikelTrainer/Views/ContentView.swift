import SwiftUI

struct ContentView: View {
    @Environment(TrainerViewModel.self) private var model

    var body: some View {
        TabView(selection: Binding(
            get: { model.selectedTab },
            set: { model.selectedTab = $0 }
        )) {
            NavigationStack {
                Group {
                    if model.sessionID != nil, model.finishResult == nil {
                        SessionView()
                    } else if let result = model.finishResult {
                        SummaryView(result: result)
                    } else {
                        HomeView()
                    }
                }
                .navigationTitle("Training")
            }
            .tabItem { Label("Training", systemImage: "graduationcap") }
            .tag(0)

            NavigationStack {
                FoldersView()
                    .navigationTitle("Folders")
            }
            .tabItem { Label("Folders", systemImage: "folder") }
            .tag(1)

            NavigationStack {
                StatsView()
                    .navigationTitle("Statistics")
            }
            .tabItem { Label("Statistics", systemImage: "chart.bar") }
            .tag(2)

            NavigationStack {
                SettingsView()
                    .navigationTitle("Settings")
            }
            .tabItem { Label("Settings", systemImage: "gearshape") }
            .tag(3)
        }
        .task { await model.refresh() }
        .overlay(alignment: .bottom) {
            if let toast = model.toast {
                Text(toast)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 10)
                    .background(.thinMaterial, in: Capsule())
                    .foregroundStyle(.primary)
                    .padding(.bottom, 90)
                    .transition(.move(edge: .bottom).combined(with: .opacity))
            }
        }
        .animation(.easeInOut(duration: 0.25), value: model.toast)
    }
}
