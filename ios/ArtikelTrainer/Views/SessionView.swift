import SwiftUI

struct SessionView: View {
    @Environment(TrainerViewModel.self) private var model

    var body: some View {
        if let prompt = model.prompt {
            VStack(spacing: 24) {
                ProgressView(value: Double(prompt.pos), total: Double(prompt.total))
                    .padding(.horizontal)

                Text("\(prompt.pos + 1) / \(prompt.total)")
                    .font(.caption)
                    .foregroundStyle(.secondary)

                PromptCard(prompt: prompt)

                if let feedback = model.feedback {
                    FeedbackBanner(feedback: feedback)
                    Button("Next") {
                        Task { await model.loadNext() }
                    }
                    .buttonStyle(.borderedProminent)
                } else {
                    HStack(spacing: 12) {
                        ForEach(prompt.options, id: \.self) { option in
                            ArticleButton(article: option) {
                                Task { await model.submitAnswer(option) }
                            }
                        }
                    }
                }

                Spacer()

                Button("Abandon session", role: .destructive) {
                    model.abandonSession()
                }
                .font(.caption)
            }
            .padding()
        } else {
            ProgressView("Loading…")
        }
    }
}

struct PromptCard: View {
    let prompt: Prompt

    var body: some View {
        VStack(spacing: 12) {
            if prompt.promptType == "sentence_cloze" {
                Text("Fill in the article")
                    .font(.headline)
                    .foregroundStyle(.secondary)
                Text(prompt.prompt)
                    .font(.title)
                    .multilineTextAlignment(.center)
            } else {
                Text("Which article?")
                    .font(.headline)
                    .foregroundStyle(.secondary)
                Text(prompt.prompt)
                    .font(.largeTitle.bold())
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
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(article)
                .font(.title2.bold())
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
