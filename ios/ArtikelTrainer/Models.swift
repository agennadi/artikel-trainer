import Foundation

// MARK: - API models (mirror server.py responses)

struct Prefs: Codable, Equatable {
    var sessionSize: Int
    var inputMode: String

    enum CodingKeys: String, CodingKey {
        case sessionSize = "session_size"
        case inputMode = "input_mode"
    }

    init(sessionSize: Int = 10, inputMode: String = "auto") {
        self.sessionSize = sessionSize
        self.inputMode = inputMode
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        sessionSize = try c.decodeIfPresent(Int.self, forKey: .sessionSize) ?? 10
        inputMode = try c.decodeIfPresent(String.self, forKey: .inputMode) ?? "auto"
    }
}

struct DatasetInfo: Codable, Equatable {
    let importedAt: String?
    let words: Int

    enum CodingKeys: String, CodingKey {
        case importedAt = "imported_at"
        case words
    }
}

struct Meta: Codable, Equatable {
    let bands: [String]
    var band: String
    var prefs: Prefs
    let dataset: DatasetInfo
}

struct UserState: Codable, Equatable {
    let band: String
    let prefs: Prefs
    let lastBandChange: String?

    enum CodingKeys: String, CodingKey {
        case band
        case prefs
        case lastBandChange = "last_band_change"
    }
}

struct SessionStart: Codable, Equatable {
    let sessionID: Int?
    let size: Int
    let band: String?
    let message: String?

    enum CodingKeys: String, CodingKey {
        case sessionID = "session_id"
        case size
        case band
        case message
    }
}

struct Prompt: Codable, Identifiable, Equatable {
    // The server returns a minimal {done, pos, total} payload when the
    // queue is exhausted, so everything except done/pos/total is optional.
    let wordID: Int?
    let lemma: String?
    let cefr: String?
    let freqRank: Int?
    let promptType: String?
    let prompt: String?
    let options: [String]?
    let expected: String?
    let done: Bool
    let pos: Int
    let total: Int
    let glossRu: String?
    let fullSentence: String?

    var id: Int { wordID ?? -1 }

    enum CodingKeys: String, CodingKey {
        case wordID = "word_id"
        case lemma
        case cefr
        case freqRank = "freq_rank"
        case promptType = "prompt_type"
        case prompt
        case options
        case expected
        case done
        case pos
        case total
        case glossRu = "gloss_ru"
        case fullSentence = "full_sentence"
    }
}

struct AnswerFeedback: Codable, Equatable {
    let correct: Bool
    let expected: String
    let lemma: String
    let pos: Int
    let total: Int
    let done: Bool
    let explanation: String?
    let glossRu: String?
    let fullSentence: String?
}

struct BandChange: Codable, Equatable {
    let from: String
    let to: String
    let accuracy: Double
}

struct FinishResult: Codable, Equatable {
    let done: Bool
    let bandChange: BandChange?
    let right: Int
    let total: Int
    let wrong: Int

    enum CodingKeys: String, CodingKey {
        case done
        case bandChange = "band_change"
        case right
        case total
        case wrong
    }
}

struct GenderStats: Codable, Equatable {
    let n: Int
    let ok: Int
}

struct StatsSummary: Codable, Equatable {
    let total: Int
    let correct: Int
    let accuracy: Double?
    let accuracyLast30: Double?
    let perGender: [String: GenderStats]
    let learnedCards: Int
    let bankSize: Int
    let band: String

    enum CodingKeys: String, CodingKey {
        case total
        case correct
        case accuracy
        case accuracyLast30 = "accuracy_last30"
        case perGender = "per_gender"
        case learnedCards = "learned_cards"
        case bankSize = "bank_size"
        case band
    }
}

struct Word: Codable, Identifiable, Equatable {
    let id: Int
    let lemma: String
    let gender: String
    let status: String
    let conflict: Int
    let freqRank: Int
    let cefr: String?
    let plural: String?
    let rules: Int
    let amb: Bool

    enum CodingKeys: String, CodingKey {
        case id
        case lemma
        case gender
        case status
        case conflict
        case freqRank = "freq_rank"
        case cefr
        case plural
        case rules
        case amb
    }
}

struct Folder: Codable, Identifiable, Equatable {
    let id: Int
    let name: String
    let system: Int
    let n: Int
    let includeInTraining: Int?

    var isSystem: Bool { system != 0 }

    enum CodingKeys: String, CodingKey {
        case id
        case name
        case system
        case n
        case includeInTraining = "include_in_training"
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id)
        name = try c.decode(String.self, forKey: .name)
        system = try c.decodeIfPresent(Int.self, forKey: .system) ?? 0
        n = try c.decodeIfPresent(Int.self, forKey: .n) ?? 0
        includeInTraining = try c.decodeIfPresent(Int.self, forKey: .includeInTraining)
    }
}

struct ConfusionEntry: Codable, Equatable {
    let expected: String
    let given: String
    let n: Int
}

struct RuleProgress: Codable, Identifiable, Equatable {
    let id: String
    let explanation: String
    let total: Int
    let answers: Int
    let ok: Int

    var shortTitle: String {
        explanation.split(separator: ":").first.map(String.init) ?? explanation
    }

    var accuracy: Double {
        answers > 0 ? Double(ok) / Double(answers) : 0
    }
}
