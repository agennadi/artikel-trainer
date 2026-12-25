import Foundation

enum APIError: LocalizedError {
    case invalidURL
    case http(Int, String)
    case decoding(Error, path: String, body: String)
    case transport(Error)
    case staleSession

    var errorDescription: String? {
        switch self {
        case .invalidURL: return "Invalid server URL"
        case .http(let code, let body): return "Server error \(code): \(body)"
        case .decoding(let e, let path, let body):
            let snippet = body.isEmpty ? "(empty body)" : String(body.prefix(200))
            return "Bad response from \(path): \(e.localizedDescription) — got: \(snippet)"
        case .transport(let e): return "Connection failed: \(e.localizedDescription)"
        case .staleSession: return "This session is no longer available — start a new one."
        }
    }
}

/// Thin async client over the artikel-trainer Python backend.
/// Simulator default: http://127.0.0.1:8096 (shares host networking).
/// Physical device: set the Mac's LAN IP in Settings.
final class APIClient {
    /// Anonymous per-device identity, generated once and kept in
    /// UserDefaults. Sent as X-User-Id so progress is per device, no sign-up.
    var userID: String {
        get {
            if let id = UserDefaults.standard.string(forKey: "userID"), !id.isEmpty {
                return id
            }
            let id = UUID().uuidString
            UserDefaults.standard.set(id, forKey: "userID")
            return id
        }
    }

    var baseURL: URL {
        get { URL(string: UserDefaults.standard.string(forKey: "serverBaseURL") ?? "http://127.0.0.1:8096")! }
        set { UserDefaults.standard.set(newValue.absoluteString, forKey: "serverBaseURL") }
    }

    private let session: URLSession

    init(session: URLSession = .shared) {
        self.session = session
    }

    // MARK: - Public API

    func meta() async throws -> Meta {
        try await request(path: "/api/meta")
    }

    func userState() async throws -> UserState {
        try await request(path: "/api/user/state")
    }

    func updateUserState(band: String? = nil, prefs: Prefs? = nil) async throws -> UserState {
        var body: [String: Any] = [:]
        if let band { body["band"] = band }
        if let prefs { body["prefs"] = ["session_size": prefs.sessionSize, "input_mode": prefs.inputMode] }
        return try await request(path: "/api/user/state", method: "PUT", body: body)
    }

    func startSession(mode: String = "mixed", size: Int? = nil, folderID: Int? = nil) async throws -> SessionStart {
        var body: [String: Any] = ["mode": mode]
        if let size { body["size"] = size }
        if let folderID { body["folder_id"] = folderID }
        return try await request(path: "/api/sessions", method: "POST", body: body)
    }

    func next(sessionID: Int) async throws -> Prompt {
        try await request(path: "/api/sessions/\(sessionID)/next")
    }

    func answer(sessionID: Int, given: String, ms: Int) async throws -> AnswerFeedback {
        try await request(path: "/api/sessions/\(sessionID)/answer", method: "POST",
                          body: ["given": given, "ms": ms])
    }

    func finish(sessionID: Int) async throws -> FinishResult {
        try await request(path: "/api/sessions/\(sessionID)/finish", method: "POST", body: [:])
    }

    func statsSummary() async throws -> StatsSummary {
        try await request(path: "/api/stats/summary")
    }

    func words(query: String, limit: Int = 50) async throws -> [Word] {
        var comps = URLComponents(string: "/api/words")!
        comps.queryItems = [
            URLQueryItem(name: "q", value: query),
            URLQueryItem(name: "limit", value: String(limit)),
        ]
        return try await request(components: comps)
    }

    func words(inFolder folderID: Int, limit: Int = 200) async throws -> [Word] {
        var comps = URLComponents(string: "/api/words")!
        comps.queryItems = [
            URLQueryItem(name: "folder_id", value: String(folderID)),
            URLQueryItem(name: "limit", value: String(limit)),
        ]
        return try await request(components: comps)
    }

    // MARK: - Folders

    func folders() async throws -> [Folder] {
        try await request(path: "/api/folders")
    }

    func createFolder(name: String) async throws -> Folder {
        try await request(path: "/api/folders", method: "POST", body: ["name": name])
    }

    func deleteFolder(id: Int) async throws {
        let _: EmptyResponse = try await request(path: "/api/folders/\(id)", method: "DELETE")
    }

    func addWordToFolder(folderID: Int, wordID: Int) async throws {
        let _: EmptyResponse = try await request(path: "/api/folders/\(folderID)/words",
                                                 method: "POST", body: ["word_id": wordID])
    }

    func removeWordFromFolder(folderID: Int, wordID: Int) async throws {
        let _: EmptyResponse = try await request(path: "/api/folders/\(folderID)/words/\(wordID)",
                                                 method: "DELETE")
    }

    // MARK: - Stats

    func confusion() async throws -> [ConfusionEntry] {
        try await request(path: "/api/stats/confusion")
    }

    func rulesProgress() async throws -> [RuleProgress] {
        try await request(path: "/api/stats/rules")
    }

    // MARK: - Plumbing

    private func request<T: Decodable>(path: String, method: String = "GET", body: [String: Any]? = nil) async throws -> T {
        var comps = URLComponents(string: path)!
        return try await request(components: comps, method: method, body: body)
    }

    private func request<T: Decodable>(components: URLComponents, method: String = "GET", body: [String: Any]? = nil) async throws -> T {
        guard let url = components.url(relativeTo: baseURL) else { throw APIError.invalidURL }
        var req = URLRequest(url: url)
        req.httpMethod = method
        req.setValue(userID, forHTTPHeaderField: "X-User-Id")
        if let body {
            req.httpBody = try JSONSerialization.data(withJSONObject: body)
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        // Retry transient transport failures once (cancelled tasks, dropped
        // connections) instead of surfacing "Connection failed: cancelled".
        var lastError: Error?
        for attempt in 0..<2 {
            do {
                let (data, response) = try await session.data(for: req)
                return try decode(data, response, path: components.path)
            } catch let error as APIError {
                throw error  // HTTP/decode errors are not transient
            } catch let error as URLError where Self.isTransient(error) && attempt == 0 {
                lastError = error
                try? await Task.sleep(for: .milliseconds(400))
                continue
            } catch {
                throw APIError.transport(error)
            }
        }
        throw APIError.transport(lastError ?? URLError(.unknown))
    }

    private static func isTransient(_ error: URLError) -> Bool {
        switch error.code {
        case .cancelled, .timedOut, .networkConnectionLost,
             .cannotConnectToHost, .cannotFindHost, .dnsLookupFailed,
             .badServerResponse:
            return true
        default:
            return false
        }
    }

    private func decode<T: Decodable>(_ data: Data, _ response: URLResponse, path: String) throws -> T {
        guard let http = response as? HTTPURLResponse else { throw APIError.transport(URLError(.badServerResponse)) }
        let bodyText = String(data: data, encoding: .utf8) ?? ""
        guard (200..<300).contains(http.statusCode) else {
            if http.statusCode == 404 && bodyText.contains("\"stale\"") {
                throw APIError.staleSession
            }
            throw APIError.http(http.statusCode, bodyText)
        }
        do {
            return try JSONDecoder().decode(T.self, from: data)
        } catch {
            throw APIError.decoding(error, path: path, body: bodyText)
        }
    }
}

private struct EmptyResponse: Decodable {}
