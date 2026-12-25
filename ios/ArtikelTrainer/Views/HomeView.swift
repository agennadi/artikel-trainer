import SwiftUI

struct ContentView: View {
    @Environment(TrainerViewModel.self) private var model

    var body: some View {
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
            .navigationTitle("Artikel Trainer")
            .task { await model.refresh() }
        }
    }
}

struct HomeView: View {
    @Environment(TrainerViewModel.self) private var model
    @State private var showingSettings = false

    var body: some View {
        ScrollView {
            VStack(spacing: 20) {
                if let stats = model.stats {
                    StatsCard(stats: stats)
                }

                Button {
                    Task { await model.startSession() }
                } label: {
                    Label("Start session", systemImage: "play.fill")
                        .font(.title2.bold())
                        .frame(maxWidth: .infinity)
                        .padding()
                }
                .buttonStyle(.borderedProminent)
                .disabled(model.isLoading)

                if let meta = model.meta {
                    VStack(alignment: .leading, spacing: 12) {
                        Text("Level (CEFR)")
                            .font(.headline)
                        Picker("Level", selection: Binding(
                            get: { meta.band },
                            set: { band in Task { await model.setBand(band) } }
                        )) {
                            ForEach(meta.bands, id: \.self) { band in
                                Text(band).tag(band)
                            }
                        }
                        .pickerStyle(.segmented)

                        Text("Session size")
                            .font(.headline)
                        Picker("Session size", selection: Binding(
                            get: { meta.prefs.sessionSize },
                            set: { size in Task { await model.setSessionSize(size) } }
                        )) {
                            ForEach([5, 10, 20, 30], id: \.self) { size in
                                Text("\(size)").tag(size)
                            }
                        }
                        .pickerStyle(.segmented)

                        if let dataset = meta.dataset.words as Int? {
                            Text("Word bank: \(dataset) words")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                    .padding()
                    .background(.quaternary.opacity(0.4), in: RoundedRectangle(cornerRadius: 12))
                }

                Button {
                    showingSettings = true
                } label: {
                    Label("Server settings", systemImage: "server.rack")
                }
                .sheet(isPresented: $showingSettings) {
                    SettingsView()
                }
            }
            .padding()
        }
        .overlay {
            if let error = model.errorMessage {
                VStack {
                    Label(error, systemImage: "wifi.exclamationmark")
                        .padding()
                        .background(.red.opacity(0.1), in: RoundedRectangle(cornerRadius: 10))
                        .foregroundStyle(.red)
                    Spacer()
                }
                .padding(.top)
            }
        }
    }
}

struct StatsCard: View {
    let stats: StatsSummary

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("Progress")
                    .font(.headline)
                Spacer()
                Text("Band \(stats.band)")
                    .font(.subheadline.bold())
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(.blue.opacity(0.15), in: Capsule())
            }
            HStack(spacing: 24) {
                Stat(label: "Answered", value: "\(stats.total)")
                Stat(label: "Accuracy", value: stats.accuracy.map { "\(Int($0 * 100))%" } ?? "—")
                Stat(label: "Last 30", value: stats.accuracyLast30.map { "\(Int($0 * 100))%" } ?? "—")
                Stat(label: "Learned", value: "\(stats.learnedCards)")
            }
            if !stats.perGender.isEmpty {
                Divider()
                ForEach(stats.perGender.sorted(by: { $0.key < $1.key }), id: \.key) { gender, s in
                    HStack {
                        Text(article(for: gender))
                            .fontWeight(.semibold)
                        Spacer()
                        Text("\(s.ok)/\(s.n)")
                            .foregroundStyle(.secondary)
                    }
                    .font(.subheadline)
                }
            }
        }
        .padding()
        .background(.quaternary.opacity(0.4), in: RoundedRectangle(cornerRadius: 12))
    }

    private func article(for gender: String) -> String {
        switch gender {
        case "m": return "der"
        case "f": return "die"
        case "n": return "das"
        default: return gender
        }
    }
}

private struct Stat: View {
    let label: String
    let value: String
    var body: some View {
        VStack(alignment: .leading) {
            Text(value).font(.title2.bold())
            Text(label).font(.caption).foregroundStyle(.secondary)
        }
    }
}
