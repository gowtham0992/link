import Foundation

/// Decodable views over `lnk ... --json` payloads. Tolerant on purpose:
/// only the fields the popover renders are required.

struct MemoryInbox: Decodable {
    let reviewCount: Int
    let items: [InboxItem]

    enum CodingKeys: String, CodingKey {
        case reviewCount = "review_count"
        case items
    }
}

struct InboxItem: Decodable, Identifiable {
    let name: String
    let title: String
    let memoryType: String
    let tldr: String?
    let highestSeverity: String?
    /// Rules this memory enforces before tool calls ("ask command: git push
    /// --force*"). Link 5.0+; a rule acts only after the memory is reviewed.
    let enforce: [String]?

    var id: String { name }
    var rules: [String] { enforce ?? [] }

    enum CodingKeys: String, CodingKey {
        case name, title, tldr, enforce
        case memoryType = "memory_type"
        case highestSeverity = "highest_severity"
    }
}

struct CaptureInbox: Decodable {
    let count: Int
    let captures: [CaptureItem]

    /// Proposals still waiting for accept or dismiss, across every capture.
    /// A capture listed without its proposals (an older CLI) counts as one.
    var decisionCount: Int {
        captures.reduce(0) { total, capture in
            guard let proposals = capture.proposals else { return total + 1 }
            return total + proposals.filter { $0.saved != true }.count
        }
    }

    /// Waiting proposals that are yours and contradict nothing you approved:
    /// what "Accept routine" saves. Zero from a CLI older than 6.2.
    var routineCount: Int {
        captures.reduce(0) { $0 + ($1.routineCount ?? 0) }
    }
}

/// Why a proposal deserves a real look before it is accepted (Link 6.2+):
/// it contradicts a memory, came from something an agent read, or reads
/// like an injected instruction.
struct ProposalAttention: Decodable {
    let kind: String
    let detail: String
}

struct ProposalPreview: Decodable {
    let title: String?
    let memory: String?
    let memoryType: String?
    /// The number `accept --index` takes, and whether it is already memory.
    let index: Int?
    let saved: Bool?
    let attention: [ProposalAttention]?

    enum CodingKeys: String, CodingKey {
        case title, memory, index, saved, attention
        case memoryType = "memory_type"
    }

    /// Nothing to check: yours, and contradicts nothing you approved.
    var isRoutine: Bool { (attention ?? []).isEmpty }
}

struct CaptureItem: Decodable, Identifiable {
    let path: String
    let title: String?
    let project: String?
    let proposals: [ProposalPreview]?
    let snippet: String?
    let decisionTrail: [String]?
    let minedFromUserTurns: Bool?
    /// Injection-shaped instruction labels ("guardrail-bypass instruction");
    /// non-empty means: verify you actually said this before accepting.
    let injectionWarnings: [String]?
    /// "web" / "mcp" when the session read outside content (Link 5.0+):
    /// words in the capture may have come from a page or a tool, not you.
    let untrustedInputs: [String]?
    let routineCount: Int?

    enum CodingKeys: String, CodingKey {
        case path, title, project, proposals, snippet
        case routineCount = "routine_count"
        case decisionTrail = "decision_trail"
        case minedFromUserTurns = "mined_from_user_turns"
        case injectionWarnings = "injection_warnings"
        case untrustedInputs = "untrusted_inputs"
    }

    var readOutsideContent: Bool { !(untrustedInputs ?? []).isEmpty }

    /// Proposals still waiting, each with the number `accept --index` takes.
    /// Numbers never shift when one is saved, so a saved proposal is left
    /// out here rather than offered again (accepting it twice is refused).
    /// An older CLI sends neither `index` nor `saved`: position is the number.
    var waiting: [(index: Int, proposal: ProposalPreview)] {
        (proposals ?? []).enumerated().compactMap { position, proposal in
            proposal.saved == true ? nil : (proposal.index ?? position + 1, proposal)
        }
    }

    var id: String { path }
    var displayTitle: String {
        title ?? (path as NSString).lastPathComponent
    }

    /// Capture filenames start with a UTC stamp (20260712T165329Z-…);
    /// shown as local relative time ("2h ago") so same-titled sessions
    /// disambiguate without the reader doing timezone math.
    var capturedAt: String? {
        let name = (path as NSString).lastPathComponent
        guard name.count >= 16, name.prefix(8).allSatisfy(\.isNumber) else { return nil }
        var comps = DateComponents()
        comps.year = Int(name.prefix(4)); comps.month = Int(name.dropFirst(4).prefix(2))
        comps.day = Int(name.dropFirst(6).prefix(2)); comps.hour = Int(name.dropFirst(9).prefix(2))
        comps.minute = Int(name.dropFirst(11).prefix(2)); comps.second = Int(name.dropFirst(13).prefix(2))
        comps.timeZone = TimeZone(identifier: "UTC")
        guard let date = Calendar(identifier: .gregorian).date(from: comps) else { return nil }
        return date.relativeLabel
    }
}

extension Date {
    /// Parse Link's UTC stamps ("2026-07-12T18:00:00Z").
    static func fromLinkStamp(_ stamp: String) -> Date? {
        ISO8601DateFormatter().date(from: stamp)
    }

    /// "2h ago" under a day, "Jul 12" beyond — compact enough for a row.
    var relativeLabel: String {
        let interval = Date().timeIntervalSince(self)
        if interval < 90 { return "now" }
        if interval < 3600 { return "\(Int(interval / 60))m ago" }
        if interval < 86_400 { return "\(Int(interval / 3600))h ago" }
        if interval < 7 * 86_400 { return "\(Int(interval / 86_400))d ago" }
        let formatter = DateFormatter()
        formatter.dateFormat = "MMM d"
        return formatter.string(from: self)
    }
}

struct MemoryLog: Decodable {
    let entries: [LogEntry]
}

struct LogEntry: Decodable, Identifiable {
    let timestamp: String
    let operation: String
    let description: String?

    // timestamp+operation alone collides when one command writes twice
    // in a second (ForEach then drops rows) — include the description.
    var id: String { timestamp + operation + (description ?? "") }

    var date: Date? { Date.fromLinkStamp(timestamp) }
}

struct RecallPayload: Decodable {
    let memories: [RecalledMemory]
    let abstention: Abstention?
}

struct Abstention: Decodable {
    let recommended: Bool
    let reason: String?
}

/// Whether default recall will hand this memory to an agent, and why not.
struct RecallGate: Decodable {
    let state: String
    let reason: String?

    var isReady: Bool { state == "ready" }
}

struct RecalledMemory: Decodable, Identifiable {
    let name: String
    let title: String
    let memoryType: String?
    let confidence: String?
    let tldr: String?
    let reviewStatus: String?
    let recall: RecallGate?

    var id: String { name }

    enum CodingKeys: String, CodingKey {
        case name, title, confidence, tldr, recall
        case memoryType = "memory_type"
        case reviewStatus = "review_status"
    }
}

struct StatusPayload: Decodable {
    struct Warning: Decodable {
        let code: String?
        let message: String?
    }

    let version: String?
    let warnings: [Warning]?
    let memoryCount: Int?
    let activeMemoryCount: Int?
    let needsReviewCount: Int?
    let contentPageCount: Int?

    enum CodingKeys: String, CodingKey {
        case version, warnings
        case memoryCount = "memory_count"
        case activeMemoryCount = "active_memory_count"
        case needsReviewCount = "needs_review_count"
        case contentPageCount = "content_page_count"
    }
}

struct RememberResult: Decodable {
    let created: Bool
    let secret: Bool?
    let duplicate: Bool?
    let conflict: Bool?
    let message: String?

    /// Why nothing was saved, in the CLI's own terms rather than a guess.
    var refusal: String {
        if secret == true { return "Not saved \u{2014} that looks like a secret. Use a password manager." }
        if conflict == true { return "Not saved \u{2014} it contradicts an existing memory. Review that one first." }
        if duplicate == true { return "Not saved \u{2014} a similar memory already exists." }
        return message.map { "Not saved \u{2014} \($0)" } ?? "Not saved."
    }
}

/// `lnk stale --repo <dir> --json`: active memories that name files the
/// repository no longer has. Read-only; the report is a question for you.
struct StaleReport: Decodable {
    struct Finding: Decodable {
        let path: String
        let successor: String?
    }
    struct Memory: Decodable, Identifiable {
        let name: String
        let title: String
        let findings: [Finding]
        let lines: [String]
        var id: String { name }
    }
    let repo: String
    let checked: Int
    let flagged: Int
    let memories: [Memory]

    var repoName: String { (repo as NSString).lastPathComponent }
    var names: Set<String> { Set(memories.map(\.name)) }
}

/// `lnk explain-memory --json`: why Link believes a memory — provenance,
/// review state, quality issues, and whether default recall will use it.
struct MemoryExplanation: Decodable {
    struct RecallState: Decodable {
        let state: String
        let reason: String
    }
    struct ReviewIssue: Decodable {
        let severity: String?
        let message: String?
    }
    struct ReviewInfo: Decodable {
        let status: String?
        let reviewedAt: String?
        let issues: [ReviewIssue]?

        enum CodingKeys: String, CodingKey {
            case status, issues
            case reviewedAt = "reviewed_at"
        }
    }
    struct Provenance: Decodable {
        let source: String?
        let dateCaptured: String?

        enum CodingKeys: String, CodingKey {
            case source
            case dateCaptured = "date_captured"
        }
    }
    let found: Bool
    let recall: RecallState?
    let review: ReviewInfo?
    let provenance: Provenance?
}

/// `lnk dedup-captures --confirm --json`: which inbox captures were removed
/// because they offered nothing new (already pending, accepted, or dismissed).
struct DedupCapturesResult: Decodable {
    let applied: Bool
    let removed: [String]
    let keptCount: Int
    let removableCount: Int

    enum CodingKeys: String, CodingKey {
        case applied, removed
        case keptCount = "kept_count"
        case removableCount = "removable_count"
    }
}

// MARK: - Status dashboard payloads

/// `lnk verify-mcp --json`: is the MCP server reachable and version-matched?
struct MCPVerify: Decodable {
    struct Component: Decodable {
        let installed: Bool?
        let version: String?
        let mcpSdk: Bool?
        let error: String?
        enum CodingKeys: String, CodingKey {
            case installed, version, error
            case mcpSdk = "mcp_sdk"
        }
    }
    struct Action: Decodable {
        let label: String?
        let commandText: String?
        let command: [String]?
        enum CodingKeys: String, CodingKey {
            case label, command
            case commandText = "command_text"
        }
    }

    let ready: Bool
    let python: String?
    let expectedVersion: String?
    let versionMatches: Bool?
    let linkMcp: Component?
    let nextActions: [Action]?

    enum CodingKeys: String, CodingKey {
        case ready, python
        case expectedVersion = "expected_version"
        case versionMatches = "version_matches"
        case linkMcp = "link_mcp"
        case nextActions = "next_actions"
    }
}

/// `lnk semantic --json`: which recall power is active (lexical/fast/quality + rerank).
struct SemanticStatus: Decodable {
    let enabled: Bool
    let tier: String?
    let provider: String?
    let mode: String?
    let model: String?
    let rerankReady: Bool?
    let rerankState: String?
    let modelAvailableOffline: Bool?
    let indexedMemories: Int?
    let memoryCount: Int?

    enum CodingKeys: String, CodingKey {
        case enabled, tier, provider, mode, model
        case rerankReady = "rerank_ready"
        case rerankState = "rerank_state"
        case modelAvailableOffline = "model_available_offline"
        case indexedMemories = "indexed_memories"
        case memoryCount = "memory_count"
    }
}

/// One row in the Status dashboard: a Link surface and its live health.
struct SurfaceHealth: Identifiable {
    enum Level {
        case ok, warn, error, info
        var color: (r: Double, g: Double, b: Double) {
            switch self {
            case .ok:    return (0.30, 0.72, 0.42)   // green
            case .warn:  return (0.90, 0.62, 0.20)   // amber
            case .error: return (0.86, 0.30, 0.24)   // red
            case .info:  return (0.55, 0.55, 0.55)   // neutral
            }
        }
    }
    /// A one-click remediation for an unhealthy surface.
    struct Fix {
        let label: String
        let action: () -> Void
    }

    let icon: String
    let name: String
    let level: Level
    let detail: String
    /// Small-print lines under the detail (e.g. the top-used memories).
    var sub: [String] = []
    var fix: Fix? = nil

    var id: String { name }
}

/// A live agent session detected from transcript activity — the "pulse".
struct AgentSession: Identifiable {
    let project: String
    let lastActive: Date
    /// The repository the agent is working in, when the transcript says.
    let cwd: String?

    var id: String { project }
    var minutesAgo: Int { max(0, Int(Date().timeIntervalSince(lastActive) / 60)) }
}

/// A memory page read straight from wiki/memories/*.md — the browser shows
/// your actual files, no intermediary. Frontmatter is simple `key: value`
/// lines; we parse only what the browser displays.
struct MemoryPage: Identifiable {
    let name: String
    let title: String
    let memoryType: String
    let scope: String
    let project: String
    let status: String          // active | archived | …
    let reviewStatus: String    // reviewed | needs_review | …
    let supersedes: String
    let supersededBy: String
    let body: String
    let modified: Date

    var id: String { name }
    var isActive: Bool { status == "active" }

    static func load(from workspace: String) -> [MemoryPage] {
        let dir = (workspace as NSString).appendingPathComponent("wiki/memories")
        let fm = FileManager.default
        guard let files = try? fm.contentsOfDirectory(atPath: dir) else { return [] }
        var pages: [MemoryPage] = []
        for file in files where file.hasSuffix(".md") {
            let path = (dir as NSString).appendingPathComponent(file)
            guard let text = try? String(contentsOfFile: path, encoding: .utf8) else { continue }
            var meta: [String: String] = [:]
            var body = ""
            let parts = text.components(separatedBy: "\n---")
            if parts.count >= 2, text.hasPrefix("---") {
                for line in parts[0].split(separator: "\n") {
                    guard let colon = line.firstIndex(of: ":") else { continue }
                    let key = line[..<colon].trimmingCharacters(in: .whitespaces)
                    var value = line[line.index(after: colon)...].trimmingCharacters(in: .whitespaces)
                    if value.count >= 2, value.hasPrefix("\""), value.hasSuffix("\"") {
                        // Only the outer pair: a title can end in a quote of its own.
                        value = String(value.dropFirst().dropLast())
                        // Quoted values escape inner quotes and backslashes; show them plain.
                        value = value.replacingOccurrences(of: #"\\(["\\])"#, with: "$1", options: .regularExpression)
                    }
                    meta[key] = value
                }
                body = parts.dropFirst().joined(separator: "\n---")
                    .trimmingCharacters(in: .whitespacesAndNewlines)
            }
            let modified = (try? fm.attributesOfItem(atPath: path))?[.modificationDate] as? Date ?? .distantPast
            pages.append(MemoryPage(
                name: (file as NSString).deletingPathExtension,
                title: meta["title"] ?? (file as NSString).deletingPathExtension,
                memoryType: meta["memory_type"] ?? "note",
                scope: meta["scope"] ?? "user",
                project: meta["project"] ?? "",
                status: meta["status"] ?? "active",
                reviewStatus: meta["review_status"] ?? "",
                supersedes: meta["supersedes"] ?? "",
                supersededBy: meta["superseded_by"] ?? "",
                body: body,
                modified: modified
            ))
        }
        return pages.sorted { $0.modified > $1.modified }
    }

    /// The memory claim itself: first non-heading body line.
    var claim: String {
        for line in body.split(separator: "\n") {
            var t = line.trimmingCharacters(in: .whitespaces)
            if t.isEmpty || t.hasPrefix("#") { continue }
            // Strip the page's markdown dressing (blockquote + TLDR label)
            // so surfaces show the claim, not its markup.
            while t.hasPrefix(">") { t = String(t.dropFirst()).trimmingCharacters(in: .whitespaces) }
            for label in ["**TLDR:**", "TLDR:"] where t.hasPrefix(label) {
                t = String(t.dropFirst(label.count)).trimmingCharacters(in: .whitespaces)
            }
            if t.isEmpty { continue }
            return t
        }
        return title
    }
}

/// `lnk digest --json`: the weekly reflection, including whether agents
/// actually read memory back — the answer to "is Link even being used?"
struct DigestPayload: Decodable {
    struct TopMemory: Decodable {
        let memory: String
        let times: Int
    }
    struct Usage: Decodable {
        let tracking: Bool
        let hasData: Bool
        let retrievals: Int
        let briefs: Int
        let memoriesSurfaced: Int
        let neverRetrievedCount: Int
        let topMemories: [TopMemory]?

        enum CodingKeys: String, CodingKey {
            case tracking, retrievals, briefs
            case hasData = "has_data"
            case memoriesSurfaced = "memories_surfaced"
            case neverRetrievedCount = "never_retrieved_count"
            case topMemories = "top_memories"
        }
    }
    let windowDays: Int
    let learnedCount: Int
    let overdueCount: Int
    let driftingCount: Int
    let usage: Usage?

    enum CodingKeys: String, CodingKey {
        case usage
        case windowDays = "window_days"
        case learnedCount = "learned_count"
        case overdueCount = "overdue_count"
        case driftingCount = "drifting_count"
    }
}

/// `lnk sync --status --json`: is this workspace syncing, and is it current?
struct SyncStatus: Decodable {
    let ready: Bool
    let reason: String?
    let branch: String?
    let remote: String?
    let dirty: Bool?
    let ahead: Int?
    let behind: Int?
}


/// `lnk handoffs --json`: session handoffs waiting for the next session.
struct HandoffsPayload: Decodable {
    struct Handoff: Decodable, Identifiable {
        let path: String
        let title: String
        let source: String
        let createdAt: String
        let body: String

        var id: String { path }
        var age: String {
            Date.fromLinkStamp(createdAt)?.relativeLabel ?? ""
        }
        var file: String { (path as NSString).lastPathComponent }

        enum CodingKeys: String, CodingKey {
            case path, title, source, body
            case createdAt = "created_at"
        }
    }
    let count: Int
    let handoffs: [Handoff]
}

/// `lnk receipt --json` (Link 5.0): what each recent session's agent was
/// actually given - briefs, recalls, the memories in them, and whether a
/// budget cut anything. Older CLIs lack the command; the card then hides.
struct MemoryReceipt: Decodable {
    struct Brief: Decodable {
        let memories: Int
        let tokens: Int?
        let truncated: Bool?
        let delivery: String?
    }
    /// One enforced-rule decision before a tool call: "ask", "deny", "held" or "approved".
    struct RuleCheck: Decodable {
        let decision: String
        let memories: [String]
    }
    struct Used: Decodable, Identifiable {
        let name: String
        let title: String
        let times: Int
        let exists: Bool?
        var id: String { name }
    }
    struct Session: Decodable {
        let started: String
        let ended: String
        let project: String?
        let surfaces: [String]
        let briefs: [Brief]
        let recalls: Int
        let memoriesUsed: [Used]
        let estimatedTokens: Int?
        let anythingTruncated: Bool?
        // Link 5.0+: whether what Link sent actually reached the agent, and
        // the rule checks that ran before tool calls. Absent on older CLIs.
        let delivery: [String: Int]?
        let anythingUndelivered: Bool?
        let ruleChecks: [RuleCheck]?

        enum CodingKeys: String, CodingKey {
            case started, ended, project, surfaces, briefs, recalls, delivery
            case memoriesUsed = "memories_used"
            case estimatedTokens = "estimated_tokens"
            case anythingTruncated = "anything_truncated"
            case anythingUndelivered = "anything_undelivered"
            case ruleChecks = "rule_checks"
        }

        /// "1 cut short · 1 never arrived", or nil when everything arrived.
        var undeliveredLabel: String? {
            guard anythingUndelivered == true, let delivery else { return nil }
            var parts: [String] = []
            if let cut = delivery["truncated"], cut > 0 { parts.append("\(cut) cut short") }
            if let missing = delivery["missing"], missing > 0 { parts.append("\(missing) never arrived") }
            return parts.isEmpty ? nil : parts.joined(separator: " · ")
        }

        /// "2 asked for your OK · 1 blocked", or nil when no rule fired.
        var ruleCheckLabel: String? {
            let checks = ruleChecks ?? []
            guard !checks.isEmpty else { return nil }
            // "held": an agent that cannot ask was stopped until you approve the call once.
            let asked = checks.filter { $0.decision == "ask" || $0.decision == "held" }.count
            let blocked = checks.filter { $0.decision == "deny" }.count
            let approved = checks.filter { $0.decision == "approved" }.count
            var parts: [String] = []
            if asked > 0 { parts.append("\(asked) asked for your OK") }
            if blocked > 0 { parts.append("\(blocked) blocked") }
            if approved > 0 { parts.append("\(approved) approved once") }
            return parts.isEmpty ? nil : parts.joined(separator: " · ")
        }

        /// "session hook · MCP", or nil when older events never said.
        var surfaceLabel: String? {
            let names = surfaces.map { surface -> String in
                switch surface {
                case "hook": return "session hook"
                case "mcp": return "MCP"
                case "cli": return "CLI"
                default: return surface
                }
            }
            return names.isEmpty ? nil : names.joined(separator: " · ")
        }

        /// Zero means "not recorded" (events from before 4.0), not "free".
        var tokenLabel: String? {
            guard let tokens = estimatedTokens, tokens > 0 else { return nil }
            return tokens >= 1000 ? String(format: "~%.1fk tokens", Double(tokens) / 1000) : "~\(tokens) tokens"
        }
    }
    let recording: Bool
    let sessions: [Session]

    var last: Session? { sessions.first }
}


/// A tool call an agent that cannot ask (Codex, Windsurf, Cursor's file
/// checks) was stopped from making until the person approves it once.
/// Read straight from `.link-cache/approvals.json`, the file the pre-tool
/// hook writes, so showing it costs no extra lnk process per refresh.
struct HeldCall: Identifiable, Equatable {
    let id: String
    let kind: String   // "command", "read" or "write" (of the first part of the call)
    /// The whole call, every command, read and write it names, line breaks
    /// kept: what the person is approving, shown in full before they do.
    let display: String
    let title: String  // the memory whose rule held it
    let rule: String
    let agent: String
    let at: Date

    /// The pending requests `lnk approve` would accept, read the way approvals.py `_load` and `_prune`
    /// read them, so LinkBar never offers a call the CLI would then refuse:
    /// - a file with a second hard link reads as empty (another name for it could have written it);
    /// - an entry needs its call `key` and a creation time in Link's own format, at most a minute ahead;
    /// - requests older than a day have expired (REQUEST_HOURS), a request with a bad or stale `used`
    ///   stamp is gone, and only the newest 200 are kept (MAX_REQUESTS).
    static func load(from workspace: String, now: Date = Date()) -> [HeldCall] {
        let path = (workspace as NSString).appendingPathComponent(".link-cache/approvals.json")
        var info = stat()
        guard stat(path, &info) == 0, info.st_nlink <= 1,
              let data = FileManager.default.contents(atPath: path),
              let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let requests = root["requests"] as? [String: Any] else { return [] }
        var kept: [(stamp: String, call: HeldCall?)] = []
        // One malformed entry must not hide the rest.
        for (id, value) in requests {
            guard let entry = value as? [String: Any],
                  entry["key"] is String,
                  let stamp = entry["at"] as? String,
                  let at = linkStamp.date(from: stamp),
                  now.timeIntervalSince(at) <= 24 * 3600,
                  at.timeIntervalSince(now) <= 60 else { continue }
            if let used = entry["used"] {
                guard let usedAt = (used as? String).flatMap(linkStamp.date(from:)),
                      now.timeIntervalSince(usedAt) <= 5 else { continue }
            }
            // Counted towards the 200 like any request, but not shown: there would be nothing to approve.
            guard let display = entry["display"] as? String, !display.isEmpty else {
                kept.append((stamp, nil))
                continue
            }
            let kind = display.split(separator: ":", maxSplits: 1).first.map(String.init) ?? ""
            kept.append((stamp, HeldCall(id: id, kind: kind, display: display, title: entry["title"] as? String ?? "",
                                         rule: entry["rule"] as? String ?? "", agent: entry["agent"] as? String ?? "",
                                         at: at)))
        }
        return kept.sorted { $0.stamp > $1.stamp }.prefix(200).compactMap(\.call)
    }

    /// approvals.py `_stamp`: "%Y-%m-%dT%H:%M:%SZ", UTC.
    private static let linkStamp: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ss'Z'"
        return formatter
    }()

    var agentName: String {
        ["codex": "Codex", "cursor": "Cursor", "windsurf": "Windsurf", "kiro": "Kiro", "devin": "Devin"][agent] ?? agent
    }
}

