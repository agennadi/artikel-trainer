import SwiftUI

struct SessionView: View {
    @Environment(TrainerViewModel.self) private var model
    @State private var showingEndConfirmation = false

    var body: some View {
        if let prompt = model.prompt {
            VStack(spacing: 24) {
                if let error = model.errorMessage {
                    Label(error, systemImage: "wifi.exclamationmark")
                        .padding()
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(.red.opacity(0.1), in: RoundedRectangle(cornerRadius: 10))
                        .foregroundStyle(.red)
                }

                ProgressView(value: Double(prompt.pos), total: Double(prompt.total))
                    .padding(.horizontal)

                Text("\(prompt.pos + 1) / \(prompt.total)")
                    .font(.caption)
                    .foregroundStyle(.secondary)

                PromptCard(prompt: prompt)

                if let feedback = model.feedback {
                    FeedbackBanner(feedback: feedback)
                    Button(feedback.done ? "Finish session" : "Next →") {
                        Task { await model.loadNext() }
                    }
                    .buttonStyle(.borderedProminent)
                } else {
                    HStack(spacing: 12) {
                        ForEach(Array((prompt.options ?? []).enumerated()), id: \.element) { index, option in
                            ArticleButton(article: option, hint: "\(index + 1)") {
                                Task { await model.submitAnswer(option) }
                            }
                        }
                    }
                }

                // Star: add current card to a folder (web keeps it after the answer too).
                Button {
                    model.openStarSheet()
                } label: {
                    Label("Folder", systemImage: "star")
                }
                .buttonStyle(.bordered)

                Spacer()

                HStack {
                    Spacer()
                    Button("End session", role: .destructive) {
                        showingEndConfirmation = true
                    }
                    .font(.caption)
                }
            }
            .padding()
            .confirmationDialog("End this session now?", isPresented: $showingEndConfirmation) {
                Button("End session", role: .destructive) {
                    Task { await model.endSessionEarly() }
                }
                Button("Keep going", role: .cancel) {}
            }
            .sheet(isPresented: Binding(
                get: { model.showingStarSheet },
                set: { model.showingStarSheet = $0 }
            )) {
                StarSheet()
            }
        } else {
            ProgressView("Loading…")
        }
    }
}

struct PromptCard: View {
    let prompt: Prompt

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if prompt.promptType == "sentence_cloze" {
                Text("Fill in the article")
                    .font(.headline)
                    .foregroundStyle(.secondary)
                Text(prompt.prompt ?? "")
                    .font(.title)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: .infinity)
            } else {
                Text("Which article?")
                    .font(.headline)
                    .foregroundStyle(.secondary)
                Text(prompt.prompt ?? "")
                    .font(.largeTitle.bold())
                    .frame(maxWidth: .infinity)
            }
            HStack(spacing: 12) {
                if let cefr = prompt.cefr {
                    Chip(cefr)
                }
                if let rank = prompt.freqRank {
                    Chip("rank #\(rank)")
                }
            }
        }
        .padding()
        .frame(maxWidth: .infinity)
        .background(.quaternary.opacity(0.4), in: RoundedRectangle(cornerRadius: 16))
    }
}

struct ArticleButton: View {
    let article: String
    var hint: String?
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            VStack(spacing: 2) {
                Text(article)
                    .font(.title2.bold())
                if let hint {
                    Text(hint)
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity)
            .padding()
        }
        .buttonStyle(.bordered)
        .tint(tint)
    }

    private var tint: Color {
        switch article {
        case "der": return .blue
        case "die": return .red
        case "das": return .green
        default: return .primary
        }
    }
}

struct FeedbackBanner: View {
    let feedback: AnswerFeedback

    var body: some View {
        VStack(spacing: 8) {
            HStack {
                Image(systemName: feedback.correct ? "checkmark.circle.fill" : "xmark.circle.fill")
                Text(feedback.correct ? "Correct!" : "Wrong — it's \(feedback.expected) \(feedback.lemma)")
                    .fontWeight(.semibold)
            }
            if let gloss = feedback.glossRu {
                Text(gloss).font(.subheadline)
            }
            if let sentence = feedback.fullSentence {
                Text(sentence)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
            }
            if let explanation = feedback.explanation {
                Text(explanation)
                    .font(.subheadline)
                    .padding(.top, 4)
            }
        }
        .padding()
        .frame(maxWidth: .infinity)
        .background(feedback.correct ? .green.opacity(0.12) : .red.opacity(0.12),
                    in: RoundedRectangle(cornerRadius: 12))
        .foregroundStyle(feedback.correct ? .green : .red)
    }
}

private struct Chip: View {
    let text: String
    init(_ text: String) { self.text = text }
    var body: some View {
        Text(text)
            .font(.caption)
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .background(.secondary.opacity(0.15), in: Capsule())
            .foregroundStyle(.secondary)
    }
}

// MARK: - Star sheet: add current card to a folder

struct StarSheet: View {
    @Environment(TrainerViewModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var newFolderName = ""

    var body: some View {
        NavigationStack {
            Form {
                if let prompt = model.prompt {
                    Section("Word") {
                        Text(prompt.lemma ?? "")
                            .font(.headline)
                    }
                }
                Section("Add to folder") {
                    if model.folders.isEmpty {
                        Text("No folders yet — create one below")
                            .foregroundStyle(.secondary)
                    }
                    ForEach(model.folders) { folder in
                        Button {
                            Task { await model.addCurrentWordToFolder(folder) }
                        } label: {
                            HStack {
                                Text(folder.name)
                                Spacer()
                                Text("\(folder.n)")
                                    .foregroundStyle(.secondary)
                            }
                        }
                    }
                }
                Section("New folder") {
                    TextField("Folder name", text: $newFolderName)
                    Button("Create and add") {
                        let name = newFolderName.trimmingCharacters(in: .whitespaces)
                        guard !name.isEmpty else { return }
                        Task { await model.createFolderAndAddCurrentWord(name: name) }
                    }
                    .disabled(newFolderName.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
            .navigationTitle("Add to folder")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
            }
        }
        .task { await model.loadFolders() }
    }
}
