import XCTest
@testable import ArtikelTrainer

final class ModelsTests: XCTestCase {
    func testDecodePromptChoice() throws {
        let json = """
        {"word_id": 42, "lemma": "Haus", "cefr": "A1", "freq_rank": 123,
         "prompt_type": "choice", "prompt": "___ Haus",
         "options": ["der", "die", "das"], "expected": "das",
         "done": false, "pos": 0, "total": 10}
        """.data(using: .utf8)!
        let p = try JSONDecoder().decode(Prompt.self, from: json)
        XCTAssertEqual(p.lemma, "Haus")
        XCTAssertEqual(p.expected, "das")
        XCTAssertEqual(p.pos, 0)
        XCTAssertEqual(p.total, 10)
        XCTAssertFalse(p.done)
    }

    func testDecodeSentenceCloze() throws {
        let json = """
        {"word_id": 7, "lemma": "Geist", "cefr": "B2", "freq_rank": 900,
         "prompt_type": "sentence_cloze", "prompt": "___ Geist spricht",
         "options": ["der", "die", "das"], "expected": "der",
         "done": false, "pos": 3, "total": 10,
         "gloss_ru": "дух", "full_sentence": "der Geist spricht"}
        """.data(using: .utf8)!
        let p = try JSONDecoder().decode(Prompt.self, from: json)
        XCTAssertEqual(p.promptType, "sentence_cloze")
        XCTAssertEqual(p.glossRu, "дух")
        XCTAssertEqual(p.fullSentence, "der Geist spricht")
    }

    func testDecodeMetaWithPartialPrefs() throws {
        let json = """
        {"bands": ["A1", "A2", "B1", "B2", "C1"], "band": "B1",
         "prefs": {"session_size": 20},
         "dataset": {"imported_at": "2026-12-13T18:00:00", "words": 7558}}
        """.data(using: .utf8)!
        let m = try JSONDecoder().decode(Meta.self, from: json)
        XCTAssertEqual(m.band, "B1")
        XCTAssertEqual(m.prefs.sessionSize, 20)
        XCTAssertEqual(m.prefs.inputMode, "auto") // default when absent
        XCTAssertEqual(m.dataset.words, 7558)
    }

    func testDecodeFinishWithBandChange() throws {
        let json = """
        {"done": true, "band_change": {"from": "B1", "to": "B2", "accuracy": 0.9},
         "right": 9, "total": 10, "wrong": 1}
        """.data(using: .utf8)!
        let f = try JSONDecoder().decode(FinishResult.self, from: json)
        XCTAssertEqual(f.bandChange?.to, "B2")
        XCTAssertEqual(f.right, 9)
    }

    func testDecodeStatsSummary() throws {
        let json = """
        {"total": 100, "correct": 85, "accuracy": 0.85, "accuracy_last30": 0.9,
         "per_gender": {"m": {"n": 40, "ok": 34}, "f": {"n": 35, "ok": 30}},
         "learned_cards": 12, "bank_size": 7558, "band": "B1"}
        """.data(using: .utf8)!
        let s = try JSONDecoder().decode(StatsSummary.self, from: json)
        XCTAssertEqual(s.perGender["m"]?.ok, 34)
        XCTAssertEqual(s.learnedCards, 12)
    }

    func testDecodeSessionStartEmpty() throws {
        let json = #"{"session_id": null, "size": 0, "message": "нет слов для тренировки"}"#
            .data(using: .utf8)!
        let s = try JSONDecoder().decode(SessionStart.self, from: json)
        XCTAssertNil(s.sessionID)
        XCTAssertEqual(s.size, 0)
    }

    func testDecodeDonePromptMinimalPayload() throws {
        // Server returns only {done, pos, total} when the queue is exhausted.
        let json = #"{"done": true, "pos": 10, "total": 10}"#.data(using: .utf8)!
        let p = try JSONDecoder().decode(Prompt.self, from: json)
        XCTAssertTrue(p.done)
        XCTAssertEqual(p.pos, 10)
        XCTAssertNil(p.wordID)
        XCTAssertNil(p.options)
    }

    func testDecodeFolderList() throws {
        let json = """
        [{"id": 1, "user_id": 1, "name": "Fehler", "include_in_training": 1, "system": 1, "n": 0},
         {"id": 2, "name": "Berufe", "n": 5}]
        """.data(using: .utf8)!
        let folders = try JSONDecoder().decode([Folder].self, from: json)
        XCTAssertEqual(folders.count, 2)
        XCTAssertTrue(folders[0].isSystem)
        XCTAssertEqual(folders[0].n, 0)
        XCTAssertFalse(folders[1].isSystem)
        XCTAssertEqual(folders[1].n, 5)
    }

    func testDecodeConfusion() throws {
        let json = #"[{"expected": "die", "given": "das", "n": 7}, {"expected": "der", "given": "der", "n": 40}]"#
            .data(using: .utf8)!
        let entries = try JSONDecoder().decode([ConfusionEntry].self, from: json)
        XCTAssertEqual(entries.first?.n, 7)
        XCTAssertEqual(entries.last?.given, "der")
    }

    func testDecodeRuleProgress() throws {
        let json = """
        [{"id": "e_final", "explanation": "Vielsilbige Wörter auf -e sind oft feminin: die Lampe",
          "total": 1046, "answers": 15, "ok": 13}]
        """.data(using: .utf8)!
        let rules = try JSONDecoder().decode([RuleProgress].self, from: json)
        XCTAssertEqual(rules.first?.shortTitle, "Vielsilbige Wörter auf -e sind oft feminin")
        XCTAssertEqual(rules.first?.accuracy ?? -1, 13.0 / 15.0, accuracy: 0.001)
    }
}
