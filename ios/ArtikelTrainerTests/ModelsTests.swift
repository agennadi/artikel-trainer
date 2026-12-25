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
}
