import SwiftUI

struct StatsView: View {
    @Environment(TrainerViewModel.self) private var model

    private let articles = ["der", "die", "das"]

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                if let stats = model.stats {
                    LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible()), GridItem(.flexible())], spacing: 12) {
                        StatTile(value: "\(stats.total)", label: "Answers total")
                        StatTile(value: stats.accuracy.map { "\(Int($0 * 100))%" } ?? "—", label: "Accuracy")
                        StatTile(value: stats.accuracyLast30.map { "\(Int($0 * 100))%" } ?? "—", label: "Accuracy (30)")
                        StatTile(value: "\(stats.learnedCards)", label: "Learned cards")
                        StatTile(value: stats.band, label: "Level")
                        StatTile(value: "\(stats.bankSize)", label: "Words in bank")
                    }
                }

                VStack(alignment: .leading, spacing: 8) {
                    Text("Confusion matrix")
                        .font(.headline)
                    Text("Expected (rows) vs answered (columns)")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    confusionMatrix
                }

                VStack(alignment: .leading, spacing: 8) {
                    Text("Rule progress")
                        .font(.headline)
                    if model.rules.isEmpty {
                        Text("No rule data yet")
                            .foregroundStyle(.secondary)
                    }
                    ForEach(model.rules) { rule in
                        VStack(alignment: .leading, spacing: 4) {
                            HStack {
                                Text(rule.shortTitle)
                                    .fontWeight(.semibold)
                                Spacer()
                                Text("\(rule.total) words, \(Int(rule.accuracy * 100))% (\(rule.ok)/\(rule.answers))")
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            ProgressView(value: rule.accuracy)
                        }
                    }
                }
            }
            .padding()
        }
        .task { await model.refreshStats() }
        .refreshable { await model.refreshStats() }
    }

    private var confusionMatrix: some View {
        VStack(spacing: 4) {
            HStack {
                Spacer().frame(width: 44)
                ForEach(articles, id: \.self) { a in
                    Text(a).fontWeight(.bold).frame(maxWidth: .infinity)
                }
            }
            ForEach(articles, id: \.self) { expected in
                HStack {
                    Text(expected).fontWeight(.bold).frame(width: 44, alignment: .trailing)
                    ForEach(articles, id: \.self) { given in
                        let n = model.confusion.first { $0.expected == expected && $0.given == given }?.n ?? 0
                        Text(n > 0 ? "\(n)" : "·")
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 6)
                            .background(expected == given ? .green.opacity(0.12) : .clear, in: RoundedRectangle(cornerRadius: 6))
                    }
                }
            }
        }
    }
}

private struct StatTile: View {
    let value: String
    let label: String

    var body: some View {
        VStack(spacing: 4) {
            Text(value).font(.title2.bold())
            Text(label).font(.caption).foregroundStyle(.secondary).multilineTextAlignment(.center)
        }
        .frame(maxWidth: .infinity)
        .padding()
        .background(.quaternary.opacity(0.4), in: RoundedRectangle(cornerRadius: 12))
    }
}
