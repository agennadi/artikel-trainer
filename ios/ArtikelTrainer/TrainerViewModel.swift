import Foundation
import Observation

@Observable
final class TrainerViewModel {
    let client: APIClient

    var meta: Meta?
    var stats: StatsSummary?
    var errorMessage: String?

    // Active session
    var sessionID: Int?
    var prompt: Prompt?
    var feedback: AnswerFeedback?
    var finishResult: FinishResult?
    var isLoading = false

    private var promptShownAt: Date?

    init(client: APIClient = APIClient()) {
        self.client = client
    }

    // MARK: - Home / settings

    func refresh() async {
        isLoading = true
        defer { isLoading = false }
        do {
            async let m = client.meta()
            async let s = client.statsSummary()
            meta = try await m
            stats = try await s
            errorMessage = nil
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func setBand(_ band: String) async {
        do {
            let state = try await client.updateUserState(band: band)
            meta?.band = state.band
            errorMessage = nil
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func setSessionSize(_ size: Int) async {
        var prefs = meta?.prefs ?? Prefs()
        prefs.sessionSize = size
        do {
            let state = try await client.updateUserState(prefs: prefs)
            meta?.prefs = state.prefs
            errorMessage = nil
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    // MARK: - Session flow

    func startSession() async {
        isLoading = true
        defer { isLoading = false }
        do {
            let start = try await client.startSession()
            guard let id = start.sessionID else {
                errorMessage = start.message ?? "No words available for this session"
                return
            }
            sessionID = id
            finishResult = nil
            feedback = nil
            await loadNext()
            errorMessage = nil
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func loadNext() async {
        guard let id = sessionID else { return }
        do {
            let p = try await client.next(sessionID: id)
            guard !p.done else {
                prompt = nil
                return
            }
            prompt = p
            feedback = nil
            promptShownAt = Date()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func submitAnswer(_ given: String) async {
        guard let id = sessionID, prompt != nil, feedback == nil else { return }
        let ms = promptShownAt.map { Int(Date().timeIntervalSince($0) * 1000) } ?? 0
        do {
            let fb = try await client.answer(sessionID: id, given: given, ms: ms)
            feedback = fb
            if fb.done {
                await completeSession()
            }
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func completeSession() async {
        guard let id = sessionID else { return }
        do {
            finishResult = try await client.finish(sessionID: id)
            prompt = nil
            await refresh()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func abandonSession() {
        sessionID = nil
        prompt = nil
        feedback = nil
        finishResult = nil
    }
}
