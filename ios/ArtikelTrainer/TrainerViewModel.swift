import Foundation
import Observation

@Observable
final class TrainerViewModel {
    let client: APIClient

    var meta: Meta?
    var stats: StatsSummary?
    var confusion: [ConfusionEntry] = []
    var rules: [RuleProgress] = []
    var errorMessage: String?
    var toast: String?

    // Active session
    var sessionID: Int?
    var prompt: Prompt?
    var feedback: AnswerFeedback?
    var finishResult: FinishResult?
    var isLoading = false
    var showingStarSheet = false

    // Folders
    var folders: [Folder] = []
    var openFolder: Folder?
    var folderWords: [Word] = []
    var searchResults: [Word] = []
    var isLoadingFolders = false

    // Tab selection (drill from Folders switches to Training)
    var selectedTab = 0

    private var promptShownAt: Date?
    private var toastTask: Task<Void, Never>?
    /// Guards session operations (start/next/answer) against overlapping
    /// taps, which could otherwise race and cancel each other's requests.
    private var sessionInFlight = false

    init(client: APIClient = APIClient()) {
        self.client = client
    }

    // MARK: - Toast

    func showToast(_ message: String, duration: Duration = .seconds(3)) {
        toast = message
        toastTask?.cancel()
        toastTask = Task { [weak self] in
            try? await Task.sleep(for: duration)
            guard !Task.isCancelled else { return }
            self?.toast = nil
        }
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

    func refreshStats() async {
        do {
            async let s = client.statsSummary()
            async let c = client.confusion()
            async let r = client.rulesProgress()
            stats = try await s
            confusion = try await c
            rules = try await r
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

    func saveSettings(band: String, sessionSize: Int) async {
        var prefs = meta?.prefs ?? Prefs()
        prefs.sessionSize = sessionSize
        do {
            let state = try await client.updateUserState(band: band, prefs: prefs)
            meta?.band = state.band
            meta?.prefs = state.prefs
            showToast("Settings saved")
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    // MARK: - Session flow

    func startSession(mode: String = "mixed", folderID: Int? = nil) async {
        guard !sessionInFlight else { return }
        sessionInFlight = true
        defer { sessionInFlight = false }
        isLoading = true
        defer { isLoading = false }
        do {
            let start = try await client.startSession(mode: mode, folderID: folderID)
            guard let id = start.sessionID else {
                // Server replies with a Russian message; keep the UI English.
                showToast("No words available for this session")
                return
            }
            sessionID = id
            finishResult = nil
            feedback = nil
            await loadNextLocked()
            errorMessage = nil
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func loadNext() async {
        guard !sessionInFlight else { return }
        sessionInFlight = true
        defer { sessionInFlight = false }
        await loadNextLocked()
    }

    private func loadNextLocked() async {
        guard let id = sessionID else { return }
        do {
            let p = try await client.next(sessionID: id)
            guard !p.done else {
                prompt = nil
                await completeSession()
                return
            }
            prompt = p
            feedback = nil
            promptShownAt = Date()
        } catch APIError.staleSession {
            handleStaleSession()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func submitAnswer(_ given: String) async {
        guard !sessionInFlight, let id = sessionID, prompt != nil, feedback == nil else { return }
        sessionInFlight = true
        defer { sessionInFlight = false }
        let ms = promptShownAt.map { Int(Date().timeIntervalSince($0) * 1000) } ?? 0
        do {
            let fb = try await client.answer(sessionID: id, given: given, ms: ms)
            feedback = fb
            if fb.done {
                await completeSession()
            }
        } catch APIError.staleSession {
            handleStaleSession()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    /// End the session early (web: "Beenden" button).
    func endSessionEarly() async {
        guard let id = sessionID else { return }
        await completeSession(id: id)
    }

    private func completeSession(id: Int? = nil) async {
        guard let id = id ?? sessionID else { return }
        do {
            finishResult = try await client.finish(sessionID: id)
            prompt = nil
            sessionID = nil
            await refresh()
            if let change = finishResult?.bandChange {
                showToast("Level changed: \(change.from) → \(change.to) (\(Int(change.accuracy * 100))% accuracy)", duration: .seconds(5))
            }
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func handleStaleSession() {
        abandonSession()
        showToast("This session is no longer available — start a new one.", duration: .seconds(4.5))
    }

    func abandonSession() {
        sessionID = nil
        prompt = nil
        feedback = nil
        finishResult = nil
        showingStarSheet = false
    }

    // MARK: - Star: add current card to a folder

    func openStarSheet() {
        guard prompt != nil else { return }
        Task { await loadFolders() }
        showingStarSheet = true
    }

    func addCurrentWordToFolder(_ folder: Folder) async {
        guard let wordID = prompt?.wordID else { return }
        do {
            try await client.addWordToFolder(folderID: folder.id, wordID: wordID)
            showingStarSheet = false
            showToast("Added to «\(folder.name)»")
            await loadFolders()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func createFolderAndAddCurrentWord(name: String) async {
        guard let wordID = prompt?.wordID else { return }
        do {
            let folder = try await client.createFolder(name: name)
            try await client.addWordToFolder(folderID: folder.id, wordID: wordID)
            showingStarSheet = false
            showToast("Folder «\(name)» created, word added")
            await loadFolders()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    // MARK: - Folders

    func loadFolders() async {
        isLoadingFolders = true
        defer { isLoadingFolders = false }
        do {
            folders = try await client.folders()
            errorMessage = nil
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func createFolder(name: String) async {
        do {
            _ = try await client.createFolder(name: name)
            await loadFolders()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func deleteFolder(_ folder: Folder) async {
        do {
            try await client.deleteFolder(id: folder.id)
            if openFolder?.id == folder.id { openFolder = nil; folderWords = [] }
            await loadFolders()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func openFolder(_ folder: Folder) async {
        openFolder = folder
        searchResults = []
        do {
            folderWords = try await client.words(inFolder: folder.id)
            errorMessage = nil
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func removeWordFromOpenFolder(_ word: Word) async {
        guard let folder = openFolder else { return }
        do {
            try await client.removeWordFromFolder(folderID: folder.id, wordID: word.id)
            folderWords.removeAll { $0.id == word.id }
            await loadFolders()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func searchWords(_ query: String) async {
        let q = query.trimmingCharacters(in: .whitespaces)
        guard !q.isEmpty else { searchResults = []; return }
        do {
            searchResults = try await client.words(query: q, limit: 30)
            errorMessage = nil
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func addSearchResultToOpenFolder(_ word: Word) async {
        guard let folder = openFolder else {
            showToast("Open a folder first")
            return
        }
        do {
            try await client.addWordToFolder(folderID: folder.id, wordID: word.id)
            showToast("«\(word.lemma)» added to «\(folder.name)»")
            await openFolder(folder)
            await loadFolders()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func drillOpenFolder() async {
        guard let folder = openFolder else { return }
        await startSession(mode: "drill", folderID: folder.id)
        if sessionID != nil {
            selectedTab = 0  // Training tab shows the session
        }
    }
}
