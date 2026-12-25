import SwiftUI

struct SummaryView: View {
    @Environment(TrainerViewModel.self) private var model
    let result: FinishResult

    var body: some View {
        VStack(spacing: 20) {
            Image(systemName: "flag.checkered")
                .font(.system(size: 48))
                .foregroundStyle(.blue)

            Text("Session complete")
                .font(.title.bold())

            HStack(spacing: 32) {
                SummaryStat(label: "Correct", value: "\(result.right)", color: .green)
                SummaryStat(label: "Wrong", value: "\(result.wrong)", color: .red)
                SummaryStat(label: "Total", value: "\(result.total)", color: .primary)
            }

            if result.wrong > 0 {
                Text("\(result.wrong) mistake\(result.wrong == 1 ? "" : "s") in the «Fehler» folder — repeated automatically in the next session.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
            }

            if let change = result.bandChange {
                Label("Level changed: \(change.from) → \(change.to) (\(Int(change.accuracy * 100))% accuracy)",
                      systemImage: "arrow.up.circle.fill")
                    .padding()
                    .background(.blue.opacity(0.12), in: RoundedRectangle(cornerRadius: 12))
            }

            Button {
                Task { await model.startSession() }
            } label: {
                Label("Next session", systemImage: "play.fill")
                    .font(.title3.bold())
                    .frame(maxWidth: .infinity)
                    .padding()
            }
            .buttonStyle(.borderedProminent)

            Button("Back to home") {
                model.abandonSession()
            }
        }
        .padding()
    }
}

private struct SummaryStat: View {
    let label: String
    let value: String
    let color: Color

    var body: some View {
        VStack {
            Text(value).font(.title.bold()).foregroundStyle(color)
            Text(label).font(.caption).foregroundStyle(.secondary)
        }
    }
}

struct SettingsView: View {
    @Environment(TrainerViewModel.self) private var model
    @State private var urlText: String
    @State private var testResult: String?
    @State private var selectedBand: String
    @State private var selectedSize: Int

    init() {
        _urlText = State(initialValue: UserDefaults.standard.string(forKey: "serverBaseURL") ?? "http://127.0.0.1:8096")
        _selectedBand = State(initialValue: "B1")
        _selectedSize = State(initialValue: 10)
    }

    var body: some View {
        Form {
            Section("Server URL") {
                TextField("http://127.0.0.1:8096", text: $urlText)
                    .autocorrectionDisabled()
                    .textInputAutocapitalization(.never)
                    .keyboardType(.URL)
                Text("Simulator: 127.0.0.1:8096 (shares the Mac). Physical iPhone: use the Mac's LAN IP, e.g. http://192.168.1.20:8096, and start the server with --host 0.0.0.0.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                Button("Save URL") {
                    if let url = URL(string: urlText.trimmingCharacters(in: .whitespaces)) {
                        model.client.baseURL = url
                        model.showToast("Server URL saved")
                    }
                }
                Button("Test connection") {
                    Task {
                        do {
                            let _ = try await model.client.meta()
                            testResult = "Connected ✓"
                        } catch {
                            testResult = "Failed: \(error.localizedDescription)"
                        }
                    }
                }
                if let testResult {
                    Text(testResult)
                        .foregroundStyle(testResult.contains("Connected") ? .green : .red)
                }
            }

            Section("Training") {
                Picker("Level (CEFR)", selection: $selectedBand) {
                    ForEach(model.meta?.bands ?? ["A1", "A2", "B1", "B2", "C1"], id: \.self) { band in
                        Text(band).tag(band)
                    }
                }
                Picker("Session size", selection: $selectedSize) {
                    ForEach([5, 10, 20, 30], id: \.self) { size in
                        Text("\(size)").tag(size)
                    }
                }
                Button("Save settings") {
                    Task { await model.saveSettings(band: selectedBand, sessionSize: selectedSize) }
                }
            }
        }
        .task {
            await model.refresh()
            if let meta = model.meta {
                selectedBand = meta.band
                selectedSize = meta.prefs.sessionSize
            }
        }
    }
}
