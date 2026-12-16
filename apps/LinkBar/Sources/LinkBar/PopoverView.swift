import SwiftUI

struct PopoverView: View {
    enum Tab { case inbox, memory, status, settings }

    @EnvironmentObject var store: LinkStore
    @State private var query = ""
    @State private var memoryQuery = ""
    // Snapshot aid: LINKBAR_EXPLAIN=<memory-name> opens with that row's
    // "why does Link believe this" card expanded.
    @State private var expandedMemory: String? =
        ProcessInfo.processInfo.environment["LINKBAR_EXPLAIN"]
    @State private var memoryTypeFilter: String? = nil
    @State private var showArchived = false
    @FocusState private var recallFocused: Bool
    // Snapshot aid: LINKBAR_TAB=status opens straight to the Status tab.
    @State private var tab: Tab =
        ProcessInfo.processInfo.environment["LINKBAR_TAB"] == "status" ? .status
        : ProcessInfo.processInfo.environment["LINKBAR_TAB"] == "memory" ? .memory
        : ProcessInfo.processInfo.environment["LINKBAR_TAB"] == "settings" ? .settings : .inbox

    private var isFullyIdle: Bool {
        store.heldCalls.isEmpty
            && (store.inbox?.items.isEmpty ?? true)
            && (store.captures?.captures.isEmpty ?? true)
            && store.recallResults.isEmpty
            && store.searchedQuery == nil
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
                .padding(.horizontal, LinkBrand.pad)
                .padding(.top, LinkBrand.pad)
            tabBar
                .padding(.horizontal, LinkBrand.pad)
                .padding(.top, 10)
            Divider().opacity(0.35).padding(.top, 8)

            Group {
                switch tab {
                case .inbox: inboxTab
                case .memory: memoryTab
                case .status: ScrollView { statusTab }
                case .settings:
                    ScrollView {
                        SettingsPane(done: { tab = .inbox })
                            .environmentObject(store)
                    }
                }
            }
            .frame(height: Self.contentHeight, alignment: .top)
            .animation(.easeOut(duration: 0.18), value: store.pendingCount)

            footer
                .padding(.horizontal, LinkBrand.pad)
                .padding(.bottom, LinkBrand.pad)
        }
        .frame(width: 380)
        .onChange(of: store.requestedTab) { _, requested in
            guard let requested else { return }
            tab = requested
            if requested == .memory, let title = store.focusMemoryTitle {
                memoryQuery = title
                expandedMemory = store.memories.first { $0.title == title }?.name
                store.focusMemoryTitle = nil
            }
            if requested == .status { store.refreshHealth() }
            store.requestedTab = nil
        }
    }

    /// Every tab gets the same height, and scrolls within it. A menu bar
    /// window that sizes to its content broke both ways on macOS 27: a
    /// ScrollView proposes no height of its own, so the inbox opened empty,
    /// and a window that changed height on a tab switch was resized from its
    /// bottom edge, which pulled its top away from the menu bar. Short
    /// enough to stay on screen on a 13" laptop.
    private static var contentHeight: CGFloat {
        let visible = NSScreen.main?.visibleFrame.height ?? 800
        return min(540, max(340, visible - 220))
    }

    // MARK: tab bar

    private var tabBar: some View {
        HStack(spacing: 4) {
            tabButton("Inbox", .inbox, badge: store.pendingCount)
            tabButton("Memory", .memory)
            tabButton("Status", .status, alert: store.anyUnhealthy)
            tabButton("Settings", .settings)
            Spacer()
        }
    }

    private func tabButton(_ label: String, _ value: Tab, badge: Int = 0, alert: Bool = false) -> some View {
        let active = tab == value
        return Button {
            tab = value
            if value == .status { store.refreshHealth() }
        } label: {
            HStack(spacing: 4) {
                Text(label)
                    .font(.system(size: 12, weight: active ? .semibold : .regular))
                if badge > 0 {
                    Text("\(badge)")
                        .font(.system(size: 9, weight: .bold))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 4).padding(.vertical, 1)
                        .background(LinkBrand.rust, in: Capsule())
                } else if alert {
                    Circle().fill(LinkBrand.amber).frame(width: 6, height: 6)
                }
            }
            .foregroundStyle(active ? AnyShapeStyle(LinkBrand.rust) : AnyShapeStyle(.secondary))
            .padding(.horizontal, 9).padding(.vertical, 4)
            .background(active ? AnyShapeStyle(LinkBrand.rust.opacity(0.12)) : AnyShapeStyle(.clear),
                        in: RoundedRectangle(cornerRadius: 7))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    // MARK: inbox tab (the original memory view)

    private var inboxTab: some View {
        ScrollViewReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: LinkBrand.betweenSections) {
                    if let handoff = store.handoffsWaiting.first {
                        handoffBanner(handoff)
                    }
                    if !store.activeSessions.isEmpty {
                        pulseRow
                    }
                    if let warning = store.runtimeWarning {
                        runtimeBanner(warning)
                    }
                    if !store.heldCalls.isEmpty {
                        heldCallsSection
                    }
                    recallField
                    if store.searchedQuery != nil || !store.recallResults.isEmpty {
                        recallSection
                    }
                    if isFullyIdle {
                        idleState
                    } else {
                        inboxSection
                        if let captures = store.captures, !captures.captures.isEmpty {
                            capturesSection(captures)
                        }
                    }
                    if let session = store.receipt?.last,
                       !session.memoriesUsed.isEmpty || session.recalls > 0
                        || session.anythingUndelivered == true || !(session.ruleChecks ?? []).isEmpty {
                        receiptSection(session)
                    }
                    if !store.activity.isEmpty && !isFullyIdle {
                        activitySection
                    }
                }
                .padding(LinkBrand.pad)
            }
            .frame(maxHeight: .infinity)
            .onAppear {
                recallFocused = true
                scrollToFocusedHeldCall(proxy)
            }
            .onChange(of: store.focusedHeldCall) { _, _ in scrollToFocusedHeldCall(proxy) }
        }
    }

    /// A held call opened from its notification: bring its whole text into view.
    private func scrollToFocusedHeldCall(_ proxy: ScrollViewProxy) {
        guard let id = store.focusedHeldCall, store.heldCalls.contains(where: { $0.id == id }) else { return }
        withAnimation(.easeOut(duration: 0.2)) { proxy.scrollTo("held-\(id)", anchor: .top) }
    }


    /// The reason this session exists: a previous session (possibly a
    /// different agent) handed the task here. Outranks everything visually.
    private func handoffBanner(_ handoff: HandoffsPayload.Handoff) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Image(systemName: "arrow.right.circle.fill")
                    .foregroundStyle(LinkBrand.rust)
                Text("HANDOFF WAITING")
                    .font(.system(size: 10.5, weight: .bold))
                    .kerning(0.8)
                    .foregroundStyle(LinkBrand.rust)
                Text("\(handoff.age) \u{00B7} from \(handoff.source)")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                Spacer()
                Button("Clear") { store.clearHandoff(handoff) }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .help("Clear after the task is picked up")
            }
            Text(handoff.title)
                .font(.system(size: 12.5, weight: .semibold))
            Text(handoff.body.replacingOccurrences(of: "## ", with: ""))
                .font(.caption)
                .foregroundStyle(.secondary)
                .lineLimit(4)
                .fixedSize(horizontal: false, vertical: true)
            if store.handoffsWaiting.count > 1 {
                Text("\(store.handoffsWaiting.count - 1) older handoff(s) also pending")
                    .font(.caption2)
                    .foregroundStyle(.tertiary)
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: 8)
                .fill(LinkBrand.rust.opacity(0.10))
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(LinkBrand.rust.opacity(0.35), lineWidth: 1))
        )
    }

    /// Live agent pulse: which sessions are writing transcripts right now,
    /// and when memory last changed — the ambient "memory is being made" row.
    private var pulseRow: some View {
        HStack(spacing: 8) {
            PulseDot()
            Text(pulseText)
                .font(.caption)
                .foregroundStyle(.secondary)
                .lineLimit(1)
            Spacer()
            if let last = store.activity.first?.date {
                Text("memory · \(last.relativeLabel)")
                    .font(.system(size: 10))
                    .foregroundStyle(.tertiary)
            }
        }
        .padding(.horizontal, 10).padding(.vertical, 7)
        .background(Color.green.opacity(0.07), in: RoundedRectangle(cornerRadius: 8))
    }

    private var pulseText: String {
        let sessions = store.activeSessions
        let names = sessions.prefix(3).map(\.project).joined(separator: ", ")
        let count = sessions.count == 1 ? "1 agent" : "\(sessions.count) agents"
        return "\(count) active · \(names)"
    }

    // MARK: memory tab (browse every memory file)

    private var filteredMemories: [MemoryPage] {
        let staleNames = store.memoryFilterStale ? (store.stale?.names ?? []) : nil
        return store.memories.filter { page in
            (showArchived || page.isActive)
            && (staleNames == nil || staleNames!.contains(page.name))
            && (memoryTypeFilter == nil || page.memoryType == memoryTypeFilter)
            && (memoryQuery.isEmpty
                || page.title.localizedStandardContains(memoryQuery)
                || page.claim.localizedStandardContains(memoryQuery))
        }
    }

    private var memoryTab: some View {
        VStack(alignment: .leading, spacing: LinkBrand.inGroup) {
            HStack(spacing: 5) {
                Image(systemName: "magnifyingglass")
                    .font(.system(size: 11)).foregroundStyle(.tertiary)
                TextField("Filter memories…", text: $memoryQuery)
                    .textFieldStyle(.plain).font(.system(size: 12.5))
                if !memoryQuery.isEmpty {
                    Button { memoryQuery = "" } label: {
                        Image(systemName: "xmark.circle.fill")
                            .font(.system(size: 11)).foregroundStyle(.tertiary)
                    }.buttonStyle(.borderless)
                }
            }
            .padding(.horizontal, 8).padding(.vertical, 6)
            .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: 7))

            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 5) {
                    filterChip("all", nil)
                    // The exceptional state goes first: a chip at the end of a
                    // horizontally scrolling row is a chip nobody sees.
                    if let stale = store.stale, stale.flagged > 0 {
                        Button { store.memoryFilterStale.toggle() } label: {
                            HStack(spacing: 3) {
                                Image(systemName: "clock.badge.exclamationmark").font(.system(size: 9))
                                Text("stale \(stale.flagged)")
                            }
                            .font(.system(size: 10.5, weight: store.memoryFilterStale ? .semibold : .regular))
                            .foregroundStyle(store.memoryFilterStale ? AnyShapeStyle(Color.white) : AnyShapeStyle(LinkBrand.amber))
                            .padding(.horizontal, 8).padding(.vertical, 3)
                            .background(store.memoryFilterStale ? AnyShapeStyle(LinkBrand.amber) : AnyShapeStyle(LinkBrand.amber.opacity(0.14)), in: Capsule())
                        }
                        .buttonStyle(.plain)
                        .help("Memories that name files, scripts or code \(stale.repoName) no longer has")
                    }
                    ForEach(["preference", "decision", "note", "project", "procedure", "fact"], id: \.self) { t in
                        filterChip(t, t)
                    }
                    Divider().frame(height: 14)
                    Button { showArchived.toggle() } label: {
                        Text("archived")
                            .font(.system(size: 10.5, weight: showArchived ? .semibold : .regular))
                            .foregroundStyle(showArchived ? AnyShapeStyle(.primary) : AnyShapeStyle(.tertiary))
                            .padding(.horizontal, 8).padding(.vertical, 3)
                            .background(showArchived ? AnyShapeStyle(.quaternary.opacity(0.7)) : AnyShapeStyle(.clear), in: Capsule())
                    }.buttonStyle(.plain)
                }
            }

            SectionHeader(title: "Memories", count: filteredMemories.count)
            if filteredMemories.isEmpty {
                Label(store.memories.isEmpty ? "No memories yet — say something worth keeping."
                                             : "Nothing matches this filter.",
                      systemImage: "tray")
                    .font(.caption).foregroundStyle(.secondary)
                    .padding(.horizontal, 8)
            }
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 2) {
                    ForEach(filteredMemories) { page in
                        memoryRow(page)
                    }
                }
            }
            .frame(maxHeight: .infinity)
        }
        .padding(LinkBrand.pad)
    }

    private func filterChip(_ label: String, _ value: String?) -> some View {
        let active = memoryTypeFilter == value
        return Button { memoryTypeFilter = value } label: {
            Text(label)
                .font(.system(size: 10.5, weight: active ? .semibold : .regular))
                .foregroundStyle(active ? AnyShapeStyle(Color.white) : AnyShapeStyle(.secondary))
                .padding(.horizontal, 8).padding(.vertical, 3)
                .background(active ? AnyShapeStyle(LinkBrand.rust) : AnyShapeStyle(.quaternary.opacity(0.5)), in: Capsule())
        }.buttonStyle(.plain)
    }

    private func memoryRow(_ page: MemoryPage) -> some View {
        HoverRow {
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                    Text(page.title)
                        .font(.system(size: 12.5, weight: .medium))
                        .lineLimit(1)
                        .foregroundStyle(page.isActive ? AnyShapeStyle(.primary) : AnyShapeStyle(.secondary))
                    Spacer()
                    if store.stale?.names.contains(page.name) == true {
                        Text("stale")
                            .font(.system(size: 9)).foregroundStyle(LinkBrand.amber)
                            .help((store.stale?.memories.first { $0.name == page.name }?.lines ?? []).joined(separator: "\n"))
                    } else if !page.supersededBy.isEmpty {
                        Text("superseded")
                            .font(.system(size: 9)).foregroundStyle(.orange)
                    } else if page.reviewStatus == "needs_review" {
                        Text("review")
                            .font(.system(size: 9)).foregroundStyle(LinkBrand.rust)
                    }
                    Text(page.modified.relativeLabel)
                        .font(.system(size: 9.5)).foregroundStyle(.quaternary)
                }
                HStack(spacing: 6) {
                    Text(page.memoryType).font(.system(size: 10)).foregroundStyle(LinkBrand.rust)
                    Text(page.scope + (page.project.isEmpty ? "" : " · \(page.project)"))
                        .font(.system(size: 10)).foregroundStyle(.tertiary)
                    if !page.supersedes.isEmpty {
                        Image(systemName: "arrow.triangle.branch")
                            .font(.system(size: 8.5)).foregroundStyle(.tertiary)
                            .help("Supersedes: \(page.supersedes)")
                    }
                    Spacer()
                    Image(systemName: expandedMemory == page.name ? "chevron.up" : "questionmark.circle")
                        .font(.system(size: 9.5)).foregroundStyle(.tertiary)
                        .help("Why does Link believe this?")
                }
                if expandedMemory == page.name {
                    explainCard(page)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
            .contextMenu {
                Button("Copy text") { store.copyText(page.claim) }
                Button("Reveal in Finder") { store.revealMemory(named: page.name) }
                Divider()
                if page.isActive {
                    Button("Archive") { store.archiveMemory(named: page.name) }
                } else {
                    Button("Restore") { store.restoreMemory(named: page.name) }
                }
            }
            .onTapGesture(count: 2) { store.revealMemory(named: page.name) }
            .onTapGesture {
                if expandedMemory == page.name {
                    expandedMemory = nil
                } else {
                    expandedMemory = page.name
                    store.explainMemory(named: page.name)
                }
            }
        }
        .help(page.claim)
    }

    /// Why does Link believe this — the review gate's receipt, inline.
    @ViewBuilder
    private func explainCard(_ page: MemoryPage) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(page.claim)
                .font(.caption).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            if let explanation = store.explanations[page.name] {
                if let recall = explanation.recall {
                    HStack(spacing: 5) {
                        Circle()
                            .fill(recall.state == "ready" ? Color.green
                                  : recall.state == "needs_review" ? LinkBrand.amber
                                  : Color.orange)
                            .frame(width: 5, height: 5)
                        Text(recall.reason)
                            .font(.caption2).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                HStack(spacing: 8) {
                    if let source = explanation.provenance?.source, !source.isEmpty {
                        Label(source, systemImage: "arrow.down.doc")
                            .font(.caption2).foregroundStyle(.tertiary)
                            .help("Where this memory came from")
                    }
                    if let captured = explanation.provenance?.dateCaptured, captured.count >= 10 {
                        Text("captured \(captured.prefix(10))")
                            .font(.caption2).foregroundStyle(.tertiary)
                    }
                    if let reviewed = explanation.review?.reviewedAt, reviewed.count >= 10 {
                        Text("reviewed \(reviewed.prefix(10))")
                            .font(.caption2).foregroundStyle(.tertiary)
                    }
                }
                if let issues = explanation.review?.issues, !issues.isEmpty {
                    ForEach(Array(issues.enumerated()), id: \.offset) { _, issue in
                        HStack(alignment: .firstTextBaseline, spacing: 4) {
                            Text(issue.severity == "high" ? "!" : "·")
                                .font(.caption2.weight(.bold))
                                .foregroundStyle(issue.severity == "high" ? .orange : .secondary)
                            Text(issue.message ?? "")
                                .font(.caption2).foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
            } else {
                HStack(spacing: 5) {
                    ProgressView().controlSize(.mini)
                    Text("Asking Link why…").font(.caption2).foregroundStyle(.tertiary)
                }
            }
        }
        .padding(8)
        .background(.quaternary.opacity(0.35), in: RoundedRectangle(cornerRadius: 7))
        .padding(.top, 3)
        // Fetch on appear (not only on tap): covers the snapshot harness and
        // any future path that expands a row programmatically.
        .onAppear { store.explainMemory(named: page.name) }
    }

    // MARK: status tab (health of every Link surface)

    private var statusTab: some View {
        VStack(alignment: .leading, spacing: LinkBrand.inGroup) {
            HStack {
                SectionHeader(title: "Link status")
                Spacer()
                Text(store.anyUnhealthy ? "Needs attention" : "All systems go")
                    .font(.system(size: 10, weight: .medium))
                    .foregroundStyle(store.anyUnhealthy ? LinkBrand.amber : LinkBrand.green)
            }
            ForEach(store.surfaces()) { surface in
                StatusRow(surface: surface)
            }
        }
        .padding(LinkBrand.pad)
    }

    // MARK: header

    private var header: some View {
        HStack(spacing: 2) {
            Wordmark()
            Spacer()
            if store.busy {
                ProgressView().controlSize(.small).padding(.trailing, 4)
            }
            toolbarButton("doc.on.clipboard", help: "Remember clipboard — saved as pending review") {
                store.rememberClipboard()
            }
            toolbarButton("gauge.with.needle", help: "Open the Memory Dashboard") {
                store.openDashboard()
            }
            toolbarButton("folder", help: "Open the workspace in Finder") {
                store.openWorkspace()
            }
            toolbarButton("arrow.clockwise", help: "Refresh (⌘R)") {
                store.refresh()
                store.refreshHealth()
            }
            .keyboardShortcut("r", modifiers: .command)
        }
    }

    private func toolbarButton(_ symbol: String, help: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.system(size: 12, weight: .medium))
                .frame(width: 24, height: 22)
                .contentShape(Rectangle())
        }
        .buttonStyle(.borderless)
        .foregroundStyle(.secondary)
        .help(help)
        .accessibilityLabel(help)
    }

    /// The post-upgrade drift warning, with its one-click repair.
    private func runtimeBanner(_ warning: String) -> some View {
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: "exclamationmark.triangle.fill")
                .foregroundStyle(.yellow)
                .font(.caption)
            Text(warning)
                .font(.caption)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 4)
            Button("Fix") { store.repairRuntime() }
                .controlSize(.small)
                .tint(LinkBrand.rust)
                .help("Refresh the workspace runtime (lnk init)")
        }
        .padding(10)
        .background(.yellow.opacity(0.1), in: RoundedRectangle(cornerRadius: 8))
    }

    // MARK: ask / remember

    private var recallField: some View {
        HStack(spacing: 6) {
            HStack(spacing: 5) {
                Image(systemName: "magnifyingglass")
                    .font(.system(size: 11))
                    .foregroundStyle(.tertiary)
                TextField("Ask your memory — or type something to keep…", text: $query)
                    .textFieldStyle(.plain)
                    .font(.system(size: 12.5))
                    .focused($recallFocused)
                    .onSubmit { store.recall(query) }
                if !query.isEmpty || store.searchedQuery != nil {
                    Button {
                        query = ""
                        store.clearSearch()
                    } label: {
                        Image(systemName: "xmark.circle.fill")
                            .font(.system(size: 11))
                            .foregroundStyle(.tertiary)
                    }
                    .buttonStyle(.borderless)
                    .help("Clear the search")
                }
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 6)
            .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: 7))
            Button {
                store.rememberText(query)
                query = ""
            } label: {
                Image(systemName: "plus.circle.fill")
                    .font(.system(size: 17))
                    .foregroundStyle(
                        query.trimmingCharacters(in: .whitespaces).isEmpty
                            ? AnyShapeStyle(.quaternary) : AnyShapeStyle(LinkBrand.rust)
                    )
            }
            .buttonStyle(.borderless)
            .keyboardShortcut(.return, modifiers: .command)
            .disabled(query.trimmingCharacters(in: .whitespaces).isEmpty)
            .help("Remember this text (⌘↩) — saved as pending review")
        }
    }

    private var recallSection: some View {
        VStack(alignment: .leading, spacing: LinkBrand.inGroup) {
            SectionHeader(title: "Recall", count: store.recallResults.isEmpty ? nil : store.recallResults.count)
            if store.recallResults.isEmpty, store.abstention?.recommended != true,
               let searched = store.searchedQuery {
                Label("No matches for \u{201C}\(searched)\u{201D} — try different words.", systemImage: "questionmark.circle")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, 8)
            }
            if let abstention = store.abstention, abstention.recommended {
                Label("Nothing reliable on this — the honest answer is \u{201C}don't know\u{201D}.", systemImage: "hand.raised")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, 8)
            }
            ForEach(store.recallResults.prefix(5)) { memory in
                HoverRow {
                    VStack(alignment: .leading, spacing: 2) {
                        HStack(alignment: .firstTextBaseline, spacing: 6) {
                            Text(memory.title)
                                .font(.system(size: 12.5, weight: .medium))
                                .lineLimit(1)
                            if let gate = memory.recall, !gate.isReady {
                                // Found, but default recall would hold it back
                                // (needs review, expired…). Say so instead of
                                // presenting it as something agents will use.
                                Circle().fill(LinkBrand.amber).frame(width: 5, height: 5)
                                    .help(gate.reason ?? "Held back from default recall")
                            }
                            Spacer()
                            if let confidence = memory.confidence {
                                confidenceChip(confidence)
                            }
                        }
                        if let tldr = memory.tldr {
                            Text(tldr).font(.caption).foregroundStyle(.secondary).lineLimit(2)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .contentShape(Rectangle())
                    .contextMenu {
                        Button("Copy text") { store.copyText(memory.tldr ?? memory.title) }
                        Button("Reveal in Finder") { store.revealMemory(named: memory.name) }
                    }
                    .onTapGesture(count: 2) { store.revealMemory(named: memory.name) }
                }
                .help("Double-click to open · right-click to copy")
            }
            if store.recallResults.count > 5 {
                Button("\(store.recallResults.count - 5) more in the dashboard") {
                    store.openDashboard(path: "/memory")
                }
                .buttonStyle(.borderless).font(.caption).foregroundStyle(LinkBrand.rust)
                .padding(.horizontal, 8)
            }
        }
    }

    private func confidenceChip(_ value: String) -> some View {
        Text(value)
            .font(.system(size: 10, weight: .medium))
            .foregroundStyle(confidenceColor(value))
            .padding(.horizontal, 6)
            .padding(.vertical, 1.5)
            .background(confidenceColor(value).opacity(0.13))
            .clipShape(Capsule())
    }

    // MARK: held tool calls

    /// Calls an agent that cannot ask was stopped from making. The agent is
    /// waiting on the person: this outranks the review inbox.
    private var heldCallsSection: some View {
        VStack(alignment: .leading, spacing: LinkBrand.inGroup) {
            SectionHeader(title: "Waiting for your OK", count: store.heldCalls.count, highlight: true)
            ForEach(store.heldCalls) { call in
                HoverRow {
                    HStack(alignment: .center, spacing: 8) {
                        VStack(alignment: .leading, spacing: 3) {
                                HStack(alignment: .top, spacing: 5) {
                                Image(systemName: call.kind == "command" ? "terminal"
                                      : call.kind == "write" ? "square.and.pencil" : "doc.text")
                                    .font(.system(size: 10.5))
                                    .foregroundStyle(LinkBrand.amber)
                                // The whole call, wrapped, never truncated: approving
                                // something you could not fully see is not approving it.
                                Text(call.display)
                                    .font(.system(size: 11.5, design: .monospaced))
                                    .fixedSize(horizontal: false, vertical: true)
                                    .textSelection(.enabled)
                            }
                            Text("\(call.agentName) \u{00B7} \(call.title)")
                                .font(.caption2)
                                .foregroundStyle(.secondary)
                                .lineLimit(1)
                        }
                        .help("\(call.agentName) was stopped by \(call.rule) (\(call.title)). " +
                              "Approving lets exactly this call through once, within 10 minutes.")
                        Spacer(minLength: 6)
                        Button("Approve once") { store.approveHeldCall(id: call.id) }
                            .buttonStyle(.borderedProminent)
                            .tint(LinkBrand.rust)
                            .controlSize(.small)
                            .help("Let exactly this call through once; anything different is held again")
                    }
                }
                .overlay(
                    RoundedRectangle(cornerRadius: 7)
                        .stroke(LinkBrand.amber, lineWidth: store.focusedHeldCall == call.id ? 1.5 : 0)
                )
                .id("held-\(call.id)")
            }
        }
    }

    // MARK: review inbox

    private var inboxSection: some View {
        VStack(alignment: .leading, spacing: LinkBrand.inGroup) {
            let items = store.inbox?.items ?? []
            SectionHeader(
                title: "Review inbox",
                count: store.inbox?.reviewCount ?? 0,
                highlight: (store.inbox?.reviewCount ?? 0) > 0
            )
            if items.isEmpty {
                Label("Nothing waiting — your memory is fully reviewed.", systemImage: "checkmark.seal")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, 8)
            }
            // Every pending item is reachable: the tab scrolls, so a
            // 12-item inbox no longer shows five and hides seven.
            ForEach(items) { item in
                HoverRow {
                    HStack(alignment: .center, spacing: 8) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(item.title)
                                .font(.system(size: 12.5, weight: .medium))
                                .lineLimit(1)
                            HStack(spacing: 6) {
                                Text(item.memoryType)
                                    .font(.system(size: 10.5))
                                    .foregroundStyle(LinkBrand.rust)
                                if let tldr = item.tldr {
                                    Text(tldr).font(.caption2).foregroundStyle(.tertiary).lineLimit(1)
                                }
                            }
                            // A rule acts on the agent's tool calls once this
                            // memory is reviewed: show exactly what is being approved.
                            ForEach(item.rules, id: \.self) { rule in
                                ruleLine(rule)
                            }
                        }
                        .contentShape(Rectangle())
                        .contextMenu {
                            Button("Reveal in Finder") { store.revealMemory(named: item.name) }
                        }
                        Spacer(minLength: 6)
                        Button {
                            store.markReviewed(item)
                        } label: { Image(systemName: "checkmark").accessibilityLabel(Text("Mark reviewed")) }
                            .buttonStyle(.borderedProminent)
                            .tint(LinkBrand.rust)
                            .controlSize(.small)
                            .help("Mark reviewed — confirm this memory is accurate")
                        Button {
                            store.openDashboard(path: "/inbox")
                        } label: { Image(systemName: "pencil").accessibilityLabel(Text("Edit")) }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                            .help("Edit — opens the review inbox in the viewer, where edits get the same conflict checks")
                        Button {
                            store.archive(item)
                        } label: { Image(systemName: "archivebox").accessibilityLabel(Text("Archive")) }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                            .help("Archive — keep it out of recall, never deleted")
                    }
                }
            }
        }
    }

    // MARK: captures

    private func capturesSection(_ captures: CaptureInbox) -> some View {
        VStack(alignment: .leading, spacing: LinkBrand.inGroup) {
            HStack(spacing: 8) {
                SectionHeader(title: "Session captures", count: captures.decisionCount, highlight: captures.decisionCount > 0)
                    .fixedSize()
                    .layoutPriority(1)
                Spacer(minLength: 4)
                if captures.routineCount > 0 {
                    Button("Accept \(captures.routineCount) routine") { store.acceptRoutine(captures) }
                        .fixedSize()
                        .buttonStyle(.borderedProminent)
                        .tint(LinkBrand.rust)
                        .controlSize(.small)
                        .help("Save the standing rules you stated that contradict nothing you approved. " +
                              "Anything that conflicts with a memory, came from something an agent read, or may be a one-off stays here for a look.")
                }
                if captures.count > 0 {
                    if captures.routineCount > 0 {
                        Button { store.openDashboard(path: "/captures") } label: {
                            Image(systemName: "list.bullet.rectangle").accessibilityLabel(Text("Review all"))
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                        .help("Review all — open the full capture review in the local viewer")
                    } else {
                        Button("Review all") { store.openDashboard(path: "/captures") }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                            .help("Open the full capture review in the local viewer")
                    }
                }
                if captures.count >= 3 {
                    Button("Clean up") { store.dedupCaptures() }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                        .help("Remove captures that repeat what's already pending, accepted, or dismissed")
                }
            }
            // The whole backlog is reviewable, not just the top of it — a
            // 20-item inbox behind a 3-row window is a wall, not a review.
            captureRows(captures)
        }
    }

    @ViewBuilder
    private func captureRows(_ captures: CaptureInbox) -> some View {
        // The inbox tab itself scrolls now; a second scroll view nested in
        // it would fight the outer one for the wheel.
        captureRowList(captures)
    }

    /// Why this proposal needs a real look, in the words the CLI gave.
    @ViewBuilder
    private func attentionLabel(_ proposal: ProposalPreview) -> some View {
        if let first = proposal.attention?.first {
            Label {
                Text("Look first: \(first.detail)")
                    .font(.caption2)
                    .lineLimit(2)
            } icon: {
                Image(systemName: first.kind == "conflict" ? "arrow.triangle.branch" : first.kind == "secret" ? "key" : "exclamationmark.shield")
                    .font(.system(size: 9.5))
            }
            .foregroundStyle(first.kind == "injection" ? Color.orange : LinkBrand.amber)
            .help((proposal.attention ?? []).map(\.detail).joined(separator: "\n"))
        }
    }

    /// "2 routine · 1 to look at": how a collapsed capture splits, so the
    /// one that needs reading is never hidden behind a menu.
    @ViewBuilder
    private func triageSummary(_ capture: CaptureItem) -> some View {
        let flagged = capture.waiting.filter { !$0.proposal.isRoutine }.count
        let shown = capture.waiting.filter { $0.proposal.attention != nil }.count
        if shown > 0 {
            let routine = capture.routineCount ?? (capture.waiting.count - flagged)
            HStack(spacing: 4) {
                if routine > 0 { Text("\(routine) routine") }
                if routine > 0 && flagged > 0 { Text("·") }
                if flagged > 0 {
                    Text("\(flagged) to look at").foregroundStyle(LinkBrand.amber)
                }
            }
            .fixedSize()
            .font(.caption2)
            .foregroundStyle(.tertiary)
            .help("Click to see each proposal. Routine ones are your own words and contradict nothing you approved.")
        }
    }

    /// Captures whose full proposal list is expanded (keyed by path).
    @State private var expandedCaptures: Set<String> = []

    private func captureRowList(_ captures: CaptureInbox) -> some View {
        ForEach(captures.captures) { capture in
                HoverRow {
                    HStack(alignment: .center, spacing: 8) {
                        VStack(alignment: .leading, spacing: 2) {
                            HStack(spacing: 6) {
                                Image(systemName: expandedCaptures.contains(capture.path) ? "chevron.down" : "chevron.right")
                                    .font(.system(size: 8.5, weight: .semibold))
                                    .foregroundStyle(.tertiary)
                                Text(capture.displayTitle)
                                    .font(.system(size: 12.5, weight: .medium))
                                    .lineLimit(1)
                                if let stamp = capture.capturedAt {
                                    Text(stamp).font(.system(size: 10.5)).foregroundStyle(.tertiary)
                                }
                            }
                            if let first = capture.waiting.first?.proposal, let memory = first.memory {
                                (Text("Will save: ").foregroundStyle(.tertiary)
                                    + Text(memory).foregroundStyle(.secondary))
                                    .font(.caption)
                                    .lineLimit(2)
                                if capture.waiting.count == 1 {
                                    attentionLabel(first)
                                } else {
                                    triageSummary(capture)
                                }
                            } else if let snippet = capture.snippet, !snippet.isEmpty {
                                Text(snippet)
                                    .font(.caption)
                                    .foregroundStyle(.tertiary)
                                    .lineLimit(2)
                            }
                            if capture.readOutsideContent {
                                Label {
                                    Text("session read \((capture.untrustedInputs ?? []).map { $0 == "mcp" ? "MCP" : $0 }.joined(separator: "/")) content — check these are your words")
                                        .font(.caption2)
                                } icon: {
                                    Image(systemName: "globe")
                                        .font(.system(size: 9.5))
                                }
                                .foregroundStyle(LinkBrand.amber)
                                .help("This session read web pages or MCP tool output. Text from those can end up in a " +
                                      "proposal; accept it only if it says what you meant.")
                            }
                            if let warnings = capture.injectionWarnings, !warnings.isEmpty {
                                Label {
                                    Text("\(warnings[0]) — verify you actually said this")
                                        .font(.caption2)
                                } icon: {
                                    Image(systemName: "exclamationmark.shield")
                                        .font(.system(size: 9.5))
                                }
                                .foregroundStyle(.orange)
                                .help("This session contains injection-shaped instructions (" +
                                      warnings.joined(separator: ", ") +
                                      "). Confirm the words are yours before accepting them as memory.")
                            }
                            if let trail = capture.decisionTrail, !trail.isEmpty {
                                DisclosureGroup {
                                    VStack(alignment: .leading, spacing: 2) {
                                        ForEach(Array(trail.enumerated()), id: \.offset) { _, step in
                                            Text("• \(step)")
                                                .font(.caption2)
                                                .foregroundStyle(.tertiary)
                                                .fixedSize(horizontal: false, vertical: true)
                                        }
                                    }
                                    .padding(.top, 2)
                                } label: {
                                    Text("How Link read this session")
                                        .font(.caption2)
                                        .foregroundStyle(LinkBrand.rust)
                                }
                            }
                            if expandedCaptures.contains(capture.path), capture.waiting.count > 1 {
                                VStack(alignment: .leading, spacing: 4) {
                                    ForEach(capture.waiting, id: \.index) { number, proposal in
                                        HStack(alignment: .top, spacing: 6) {
                                            Text("\(number).")
                                                .font(.caption2).foregroundStyle(.tertiary)
                                                .frame(width: 18, alignment: .trailing)
                                            VStack(alignment: .leading, spacing: 1) {
                                                Text(proposal.memory ?? proposal.title ?? "")
                                                    .font(.caption)
                                                    .foregroundStyle(.secondary)
                                                    .lineLimit(2)
                                                    .fixedSize(horizontal: false, vertical: true)
                                                attentionLabel(proposal)
                                            }
                                            Spacer(minLength: 4)
                                            Button("Accept") { store.acceptCapture(capture, index: number) }
                                                .buttonStyle(.borderless)
                                                .font(.caption)
                                                .foregroundStyle(LinkBrand.rust)
                                        }
                                    }
                                }
                                .padding(.top, 4)
                                .padding(.leading, 2)
                            }
                        }
                        .contentShape(Rectangle())
                        .onTapGesture {
                            guard capture.waiting.count > 1 else { return }
                            if expandedCaptures.contains(capture.path) {
                                expandedCaptures.remove(capture.path)
                            } else {
                                expandedCaptures.insert(capture.path)
                            }
                        }
                        .contextMenu {
                            Button("Reveal in Finder") { store.revealCapture(capture) }
                        }
                        Spacer(minLength: 6)
                        if capture.waiting.count > 1 {
                            Menu("Accept") {
                                ForEach(capture.waiting, id: \.index) { number, proposal in
                                    Button(proposal.title ?? proposal.memory?.prefix(60).description ?? "Proposal \(number)") {
                                        store.acceptCapture(capture, index: number)
                                    }
                                }
                            }
                            .menuStyle(.borderedButton)
                            .controlSize(.small)
                            .frame(width: 76)
                            .help("\(capture.waiting.count) proposals are waiting — pick one to accept")
                        } else {
                            Button("Accept") { store.acceptCapture(capture, index: capture.waiting.first?.index ?? 1) }
                                .buttonStyle(.borderedProminent)
                                .tint(LinkBrand.rust)
                                .controlSize(.small)
                                .help("Save the proposal as a memory. Accepting it is your review.")
                        }
                        Button {
                            store.openDashboard(path: "/captures")
                        } label: { Image(systemName: "pencil").accessibilityLabel(Text("Edit")) }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                            .help("Edit — opens the captures page in the viewer to change a proposal before saving it")
                        Button {
                            store.deleteCapture(capture)
                        } label: { Image(systemName: "trash").accessibilityLabel(Text("Discard capture")) }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                            .help("Discard this capture — Link remembers the dismissal and won't re-propose it")
                    }
                }
            }
        }

    // MARK: memory receipt (lnk receipt)

    /// What the agent was actually handed last session - the answer to "is
    /// my agent even using this?" without opening a terminal.
    private func receiptSection(_ session: MemoryReceipt.Session) -> some View {
        VStack(alignment: .leading, spacing: LinkBrand.inGroup) {
            HStack(alignment: .firstTextBaseline) {
                SectionHeader(title: "Last session")
                if let when = Date.fromLinkStamp(session.ended)?.relativeLabel {
                    Text(when)
                        .font(.system(size: 10.5))
                        .foregroundStyle(.tertiary)
                        .fixedSize()
                }
            }
            VStack(alignment: .leading, spacing: 3) {
                Text(receiptHeadline(session))
                    .font(.system(size: 12.5, weight: .medium))
                let details = [session.surfaceLabel, session.tokenLabel].compactMap { $0 }
                if !details.isEmpty {
                    Text(details.joined(separator: " · "))
                        .font(.caption2)
                        .foregroundStyle(.tertiary)
                }
                if let missed = session.undeliveredLabel {
                    Label("The agent didn't get all of its memory: \(missed)", systemImage: "exclamationmark.triangle")
                        .font(.system(size: 10.5, weight: .medium))
                        .foregroundStyle(LinkBrand.amber)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(LinkBrand.amber.opacity(0.14), in: Capsule())
                        .padding(.top, 2)
                        .help("Link sent memory the agent's session never showed, or showed only in part. " +
                              "`lnk receipt` lists which brief or reminder was affected.")
                }
                if let rules = session.ruleChecks, let label = session.ruleCheckLabel {
                    Label("Enforced rules: \(label)", systemImage: "hand.raised")
                        .font(.system(size: 10.5))
                        .foregroundStyle(.secondary)
                        .padding(.top, 1)
                        .help("Enforced rules (lnk enforce) checked the agent's tool calls \(rules.count) time(s) last session")
                }
                if session.anythingTruncated == true {
                    Label("A size budget left some memories out", systemImage: "scissors")
                        .font(.system(size: 10.5, weight: .medium))
                        .foregroundStyle(LinkBrand.amber)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(LinkBrand.amber.opacity(0.14), in: Capsule())
                        .padding(.top, 2)
                        .help("A brief or recall hit its size budget, so some memories were left out")
                }
            }
            .padding(.horizontal, 8)
            VStack(alignment: .leading, spacing: 0) {
                ForEach(session.memoriesUsed.prefix(4)) { used in
                    receiptRow(used)
                }
            }
            if session.memoriesUsed.count > 4 {
                Text("+\(session.memoriesUsed.count - 4) more · lnk receipt")
                    .font(.caption2)
                    .foregroundStyle(.tertiary)
                    .padding(.horizontal, 8)
                    .textSelection(.enabled)
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Text("Last session: \(receiptHeadline(session))"))
    }

    private func ruleLine(_ rule: String) -> some View {
        let parts = rule.split(separator: " ", maxSplits: 1).map(String.init)
        let action = parts.first ?? ""
        let rest = parts.count > 1 ? parts[1] : ""
        return HStack(spacing: 5) {
            Text(action == "deny" ? "blocks" : "asks")
                .font(.system(size: 9.5, weight: .semibold))
                .foregroundStyle(action == "deny" ? LinkBrand.rust : LinkBrand.amber)
                .padding(.horizontal, 4)
                .padding(.vertical, 1)
                .background((action == "deny" ? LinkBrand.rust : LinkBrand.amber).opacity(0.14), in: Capsule())
            Text(rest)
                .font(.system(size: 10.5, design: .monospaced))
                .foregroundStyle(.secondary)
                .lineLimit(1)
                .truncationMode(.middle)
        }
        .help("Once reviewed, this memory \(action == "deny" ? "blocks" : "asks you before") the agent's " +
              "tool call: \(rest)")
        .accessibilityElement(children: .combine)
    }

    private func receiptHeadline(_ session: MemoryReceipt.Session) -> String {
        let count = session.memoriesUsed.count
        let memories = count == 1 ? "1 memory" : "\(count) memories"
        let recalls = session.recalls == 1 ? "1 recall" : "\(session.recalls) recalls"
        switch (count, session.recalls) {
        case (0, _): return "No memories given · \(recalls)"
        case (_, 0): return "Your agent was given \(memories)"
        default: return "Your agent was given \(memories) · \(recalls)"
        }
    }

    private func receiptRow(_ used: MemoryReceipt.Used) -> some View {
        let gone = used.exists == false
        return HoverRow {
            HStack(spacing: 8) {
                Circle()
                    .fill(gone ? AnyShapeStyle(.quaternary) : AnyShapeStyle(LinkBrand.rust.opacity(0.7)))
                    .frame(width: 5, height: 5)
                Text(used.title.isEmpty ? used.name : used.title)
                    .font(.system(size: 12))
                    .foregroundStyle(gone ? AnyShapeStyle(.tertiary) : AnyShapeStyle(.primary))
                    .strikethrough(gone)
                    .lineLimit(1)
                Spacer(minLength: 6)
                if used.times > 1 {
                    Text("×\(used.times)")
                        .font(.system(size: 10.5).monospacedDigit())
                        .foregroundStyle(.tertiary)
                }
                if !gone {
                    Image(systemName: "chevron.right")
                        .font(.system(size: 9, weight: .semibold))
                        .foregroundStyle(.quaternary)
                }
            }
            .contentShape(Rectangle())
            .onTapGesture { if !gone { store.showMemory(titled: used.title) } }
        }
        .help(gone ? "This memory has since been deleted" : "Show this memory and why Link believes it")
        .accessibilityAddTraits(gone ? [] : .isButton)
    }

    // MARK: activity, idle, footer

    private var activitySection: some View {
        VStack(alignment: .leading, spacing: LinkBrand.inGroup) {
            SectionHeader(title: "Recent activity")
            VStack(alignment: .leading, spacing: 4) {
                ForEach(store.activity.prefix(3)) { entry in
                    HStack(spacing: 6) {
                        Text(entry.operation)
                            .font(.system(size: 10, weight: .medium))
                            .foregroundStyle(.secondary)
                            .padding(.horizontal, 5)
                            .padding(.vertical, 1)
                            .background(.quaternary.opacity(0.6))
                            .clipShape(Capsule())
                        Text(entry.description ?? "")
                            .font(.caption)
                            .foregroundStyle(.tertiary)
                            .lineLimit(1)
                    }
                }
            }
            .padding(.horizontal, 8)
        }
    }

    /// Everything reviewed, nothing captured, nothing searched — show the
    /// workspace at a glance instead of an empty room: counts, the last
    /// fortnight's pulse, and the most recent thing Link did.
    private var idleState: some View {
        VStack(alignment: .leading, spacing: LinkBrand.inGroup) {
            SectionHeader(title: "Your memory")
            HStack(spacing: 0) {
                StatChip(
                    value: "\(store.stats?.activeMemoryCount ?? 0)",
                    label: "active",
                    tint: LinkBrand.rust
                )
                StatChip(value: "\(store.stats?.memoryCount ?? 0)", label: "memories")
                StatChip(value: "\(store.stats?.contentPageCount ?? 0)", label: "wiki pages")
                StatChip(value: "\(store.stats?.needsReviewCount ?? 0)", label: "to review")
            }
            .padding(.vertical, 6)
            HStack(alignment: .center, spacing: 10) {
                Sparkline(values: store.activityPulse())
                VStack(alignment: .leading, spacing: 1) {
                    Text("Last 14 days")
                        .font(.system(size: 9.5, weight: .medium))
                        .foregroundStyle(.tertiary)
                    if let last = store.activity.first {
                        Text("Latest: \(last.operation)\(last.date.map { " · \($0.relativeLabel)" } ?? "")")
                            .font(.system(size: 9.5))
                            .foregroundStyle(.tertiary)
                            .lineLimit(1)
                    }
                }
                Spacer()
                Image(systemName: "checkmark.seal")
                    .font(.system(size: 15, weight: .light))
                    .foregroundStyle(LinkBrand.rust.opacity(0.75))
                    .help("Everything is reviewed")
            }
            .padding(.horizontal, 8)
        }
    }

    private var footer: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let flash = store.flash {
                HStack(spacing: 5) {
                    Circle()
                        .fill(store.flashTone == .success ? Color.green : Color.secondary)
                        .frame(width: 5, height: 5)
                    Text(flash)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(.quaternary.opacity(0.5), in: Capsule())
                .transition(.opacity.combined(with: .move(edge: .bottom)))
            }
            if let error = store.lastError {
                // No workspace yet, or no lnk: a step to take, not a failure.
                let setupStep = error.hasPrefix("No Link workspace") || error.hasPrefix("lnk not found")
                Label(error, systemImage: setupStep ? "arrow.right.circle" : "exclamationmark.triangle")
                    .font(.caption2)
                    .foregroundStyle(setupStep ? AnyShapeStyle(.secondary) : AnyShapeStyle(.red))
                    .lineLimit(2)
            }
            Divider()
            HStack {
                Text(LinkCLI.abbreviated(store.workspacePath))
                    .font(.system(size: 10.5))
                    .foregroundStyle(.quaternary)
                    .lineLimit(1)
                    .truncationMode(.head)
                    .help(store.workspacePath)
                Spacer()
                Text("LinkBar \(LinkBrand.version)" + (store.linkVersion.isEmpty ? "" : " · Link \(store.linkVersion)"))
                    .font(.system(size: 10.5))
                    .foregroundStyle(.tertiary)
                Button("Quit") { NSApplication.shared.terminate(nil) }
                    .buttonStyle(.borderless)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .keyboardShortcut("q", modifiers: .command)
            }
        }
        .animation(.easeOut(duration: 0.2), value: store.flash)
    }

    private func confidenceColor(_ value: String) -> Color {
        switch value {
        case "strong": return .green
        case "moderate": return .orange
        default: return .gray
        }
    }
}

struct SettingsPane: View {
    @EnvironmentObject var store: LinkStore
    let done: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 7) {
                Wordmark()
                Text("Settings")
                    .font(.system(size: 15, weight: .medium))
                    .foregroundStyle(.secondary)
            }

            Toggle(isOn: Binding(
                get: { store.launchAtLogin },
                set: { store.setLaunchAtLogin($0) }
            )) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Launch at login")
                    Text("Keep the review gate in your menu bar.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
            .tint(LinkBrand.rust)

            VStack(alignment: .leading, spacing: 4) {
                Text("Workspace").font(.subheadline)
                HStack(spacing: 8) {
                    Text(LinkCLI.abbreviated(store.workspacePath))
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .textSelection(.enabled)
                        .lineLimit(1)
                        .truncationMode(.middle)
                    Spacer()
                    if LinkCLI.workspaceFromEnvironment == nil {
                        Button("Choose\u{2026}") { store.chooseWorkspace() }
                            .controlSize(.small)
                        if LinkCLI.workspaceIsCustom {
                            Button("Use ~/link") { store.setWorkspace(nil) }
                                .controlSize(.small)
                        }
                    }
                }
                Text(LinkCLI.workspaceFromEnvironment != nil
                     ? "Set by LINK_WORKSPACE for this launch."
                     : "The folder that contains wiki/. Every tab, the palette and notifications follow it.")
                    .font(.caption2)
                    .foregroundStyle(.tertiary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            VStack(alignment: .leading, spacing: 2) {
                Text("Live updates").font(.subheadline)
                Text("LinkBar refreshes the moment your workspace changes — session hooks, agents, and edits all show up instantly.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }

            HStack {
                if !store.linkVersion.isEmpty {
                    Text("LinkBar \(LinkBrand.version) · Link \(store.linkVersion)")
                        .font(.caption)
                        .foregroundStyle(.tertiary)
                }
                Spacer()
                Button("Done") { done() }
                    .keyboardShortcut(.defaultAction)
                    .tint(LinkBrand.rust)
            }
        }
        .padding(16)
    }
}
